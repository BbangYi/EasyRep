"""Synthetic Pi wire fixtures. No connections to live sensors or pumps."""
import copy
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase, override_settings
from django.utils import timezone
from habitat import camera_ir
from habitat.models import Store

from . import forecast
from .models import CommandState, CurrentState, HumidityForecast, Measurement
from . import tests as edge_tests


def fixture_batch(now):
    origin = forecast.bucket(now)
    body = copy.deepcopy(edge_tests.FIXTURE)
    body["sent_at"] = now.isoformat()
    body["gateway"]["transport"] = "mqtt"
    cage = body["gateway"]["cages"][0]
    cage["configuration"]["id"] = "CAGE-002"
    cage["state"].update(transport="mqtt", cage_id="CAGE-002")
    sample = cage["state"]["telemetry"]
    sample.update(data_source="sensor", sampled_at=now.isoformat(), received_at=now.isoformat())
    template = body["events"][0]
    body["events"] = []
    for i in range(30):
        t = origin - timedelta(minutes=29-i, seconds=3)
        event = copy.deepcopy(template)
        event.update(cage_id="CAGE-002", event_sequence=i+1, event_id=str(uuid4()),
                     created_at=t.isoformat())
        p = event["payload"]
        p.update(message_id=str(uuid4()), data_source="sensor", sampled_at=t.isoformat(),
                 received_at=(t+timedelta(seconds=1)).isoformat())
        p["readings"]["RH1"]["value"] = 70 - i/5
        body["events"].append(event)
    return body


@override_settings(SECURE_SSL_REDIRECT=False, HUMIDITY_FORECAST_ENCLOSURE="received-cage",
                   PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ForecastTests(TestCase):
    send = edge_tests.EdgeTests.send
    login = edge_tests.EdgeTests.login
    url = "/api/enclosures/received-cage/forecast/"

    def setUp(self):
        edge_tests.EdgeTests.setUp(self)
        self.cage.edge_cage_id = "CAGE-002"
        self.cage.save()
        self.now = forecast.bucket(timezone.now())+timedelta(seconds=7)
        clock = patch("django.utils.timezone.now", return_value=self.now)
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        self.body = fixture_batch(self.now)

    def upload(self):
        with self.captureOnCommitCallbacks(execute=True):
            r = self.send()
            self.assertEqual(r.status_code, 200)
            self.assertEqual(len(r.json()["accepted_event_ids"]), len(self.body["events"]))

    def get(self, reason=None):
        response = self.browser.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        data = response.json()
        self.assertFalse(data["decision"]["hardware_execution_allowed"])
        if reason:
            self.assertEqual(data["reason"], reason)
            self.assertEqual(data["predicted_rh_percent"], [])
        return data

    def test_sync_model_storage_scope_and_idempotent_replay(self):
        self.upload()
        self.assertEqual(Measurement.objects.count(), 31)
        self.assertEqual(self.browser.get(self.url).status_code, 401)
        self.login()
        self.assertTrue(self.browser.get("/api/enclosures/").json()["items"][0]["forecastEnabled"])
        data = self.get()
        self.assertEqual(data["status"], "ready")
        self.assertEqual(data["minutes_ahead"], list(range(5,301,5)))
        self.assertEqual(data["model_sha256"], forecast.WEIGHT_SHA)
        self.assertEqual(data["decision"]["reason"], "unverified_uncertainty")
        self.assertEqual(data["observed_rh"], 64.2)
        infer, weights = forecast.load_release()
        self.assertEqual(data["predicted_rh_percent"],
                         infer([[24,70-i/5,24,24] for i in range(30)], weights).tolist())
        self.assertEqual(HumidityForecast.objects.get().result, data)
        with patch.object(forecast, "predict") as duplicate:
            self.upload()
            self.assertEqual(self.get(), data)
            duplicate.assert_not_called()
        self.assertEqual(HumidityForecast.objects.count(), 1)
        self.assertFalse(CommandState.objects.exists())
        self.login("manager", Store.objects.create(name="Other"))
        self.assertEqual(self.browser.get(self.url).status_code, 404)

    def test_no_substitution_for_gap_or_late_packet(self):
        self.body["events"][3]["payload"]["received_at"] = self.now.isoformat()
        self.upload()
        self.login()
        self.get("history_incomplete")

    def test_delayed_sync_fills_gap_in_same_window(self):
        missing = self.body["events"].pop(4)
        self.upload()
        self.login()
        self.get("history_incomplete")
        self.body["events"] = [missing]
        self.upload()
        self.assertEqual(self.get()["status"], "ready")
        self.assertEqual(HumidityForecast.objects.count(), 1)

    def upload_next_window(self):
        self.clock.return_value = self.now + timedelta(minutes=5)
        self.body = fixture_batch(self.clock.return_value)
        self.body["gateway"]["cages"][0]["state"]["telemetry"]["message_id"] = str(uuid4())
        self.body["events"] = self.body["events"][-5:]
        for event in self.body["events"]:
            event["event_sequence"] += 5
        self.upload()

    def test_rolling_forecast_preserves_previous_curve(self):
        self.upload()
        self.login()
        original = self.get()
        self.upload_next_window()
        current = self.get()
        self.assertEqual(current["status"], "ready")
        self.assertEqual(current["origin_at"], original["expires_at"])
        self.assertEqual(HumidityForecast.objects.count(), 2)
        self.assertEqual(HumidityForecast.objects.earliest("origin_at").result, original)

    def test_camera_outage_does_not_block_next_forecast(self):
        self.upload()
        self.login()
        original = self.get()
        config = {"gateway": {"site_id": "STORE-001", "gateway_id": "PI-001",
                              "cage_ids": ["CAGE-001"]},
                  "camera_roles": {"CAGE-001": {"front": "CAGE-001-FRONT"}}}
        url = "/api/camera/hls/CAGE-001-FRONT/index.m3u8"
        cache = camera_ir.InventoryCache(clock=lambda: timezone.now().timestamp())
        with (patch.object(camera_ir, "_config", return_value=(config, "https://pi.example")),
              patch.object(camera_ir, "_inventory_cache", cache),
              patch.object(camera_ir, "_client") as client):
            inventory = (200, b'{"site_id":"STORE-001","gateway_id":"PI-001","cage_ids":["CAGE-001"],'
                              b'"cameras":[{"id":"CAGE-001-FRONT","cage_id":"CAGE-001"}]}')
            playlist = (200, b"#EXTM3U\n#EXTINF:2,\nb2274a89-8f2a-4e2b-a1be-309f3ba80d44/12.ts\n")
            client.return_value.request.side_effect = [
                inventory, camera_ir.CameraError("camera_upstream_unavailable", 503), inventory, playlist,
            ]
            self.assertEqual(self.browser.get(url).status_code, 503)
            self.upload_next_window()
            updated = self.get()
            self.assertEqual(updated["origin_at"], original["expires_at"])
            self.assertEqual(len(updated["predicted_rh_percent"]), 60)
            response = self.browser.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.content, playlist[1])
            self.assertEqual(self.get(), updated)
            self.assertEqual(self.browser.get("/api/enclosures/received-cage/camera/").status_code, 404)
            self.assertFalse(CommandState.objects.exists())

    def test_bad_sensor_invalidates_window(self):
        self.body["events"][11]["payload"]["readings"]["T2"].update(value=None, quality="crc_error")
        self.upload()
        self.login()
        self.get("sensor_error")

    def test_simulation_and_moved_sensor_excluded(self):
        self.body["events"][4]["payload"]["data_source"] = "simulation"
        self.upload()
        self.login()
        self.get("simulation")
        state = CurrentState.objects.get()
        state.configuration["placement_revision"] = 2
        state.save()
        self.get("configuration_changed")

    def test_freshness_revocation_and_expiry(self):
        self.upload()
        self.login()
        self.clock.return_value = self.now + timedelta(seconds=17)
        self.get("stale")
        self.clock.return_value = self.now + timedelta(minutes=5)
        self.get("offline")
        self.gateway.refresh_from_db()
        self.gateway.last_received_at = self.clock.return_value
        self.gateway.save()
        CurrentState.objects.update(sampled_at=self.clock.return_value)
        self.get("waiting")
        self.gateway.active = False
        self.gateway.save()
        self.get("offline")

    def test_model_failure_preserves_telemetry(self):
        with patch.object(forecast, "load_release", side_effect=ValueError("bad weights")):
            with self.assertLogs("edge.forecast", level="ERROR"):
                self.upload()
        self.login()
        self.get("model_unavailable")
        self.assertEqual(Measurement.objects.count(), 31)

    @override_settings(HUMIDITY_FORECAST_ENCLOSURE="")
    def test_unconfigured_scope_is_not_forecast(self):
        self.upload()
        self.login()
        self.get("not_configured")
        self.assertFalse(HumidityForecast.objects.exists())
