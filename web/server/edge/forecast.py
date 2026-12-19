"""Five-hour sensor forecast. Only a committed Pi sync can issue a forecast."""
from datetime import datetime, timedelta
from functools import lru_cache
from importlib.util import module_from_spec, spec_from_file_location
import hashlib
import json
import logging
import math

from django.conf import settings
from django.utils import timezone

from .mist_policy import assess_misting
from .models import Binding, HumidityForecast, Measurement

logger = logging.getLogger(__name__)
MODEL_ID = "20261203-final-smooth-l1"
WEIGHT_SHA = "156a50e081a28bb69bc04a6807ac187f5ba29963ef54e6db162753ce439c3259"
CHANNELS = ("T1", "RH1", "T2", "T3")
HORIZONS = list(range(5, 301, 5))
CADENCE = timedelta(minutes=5)


@lru_cache(maxsize=1)
def load_release():
    # Use the frozen CLI implementation rather than a second copy of its math.
    base = settings.BASE_DIR.parents[1] / "models/environment-mlp/2026-12-03-smooth-l1-final"
    manifest = json.loads((base / "model_manifest.json").read_text(encoding="utf8"))
    if (manifest["artifact_version"] != MODEL_ID or
            hashlib.sha256((base / "predict.py").read_bytes()).hexdigest() != manifest["file_sha256"]["predict.py"] or
            manifest["final_weights"]["sha256"] != WEIGHT_SHA or
            manifest["final_weights"]["file"] != "final_mlp_smooth_l1_seed17.npz" or
            manifest["inputs"]["channels"] != list(CHANNELS) or
            manifest["outputs"]["minutes_ahead"] != HORIZONS):
        raise ValueError("Unexpected humidity release")
    spec = spec_from_file_location("easyrep_humidity", base / "predict.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.predict_history, module.load_model()


def enabled(item, gateway):
    return bool(gateway and item.pk == settings.HUMIDITY_FORECAST_ENCLOSURE
                and item.edge_cage_id == "CAGE-002" and gateway.edge_gateway_id == "PI-001"
                and item.store_id == gateway.store_id)


def unavailable(reason):
    return {"status": "unavailable", "reason": reason, "origin_at": None,
            "measured_at": None, "generated_at": None, "expires_at": None,
            "model_id": MODEL_ID, "model_sha256": WEIGHT_SHA, "observed_rh": None,
            "minutes_ahead": [], "predicted_rh_percent": [],
            "decision": assess_misting([], [])}


class MissingData(Exception):
    pass


def read_row(payload, sensors):
    if payload.get("data_source") != "sensor":
        raise MissingData("simulation")
    if payload.get("geometry_revision") != 1 or payload.get("placement_revision") != 1:
        raise MissingData("configuration_changed")
    row = []
    for name in CHANNELS:
        sensor = sensors.get(name)
        unit = "percent_rh" if name == "RH1" else "degC"
        if not sensor or sensor.get("unit") != unit:
            raise MissingData("configuration_changed")
        reading = payload.get("readings", {}).get(name, {})
        value = reading.get("value")
        if (reading.get("quality") != "valid" or type(value) not in (int, float)
                or not math.isfinite(value) or not sensor["min_value"] <= value <= sensor["max_value"]
                or (name == "RH1" and not 0 <= value <= 100)):
            raise MissingData("sensor_error")
        row.append(value)
    return row


def check_current(item, now):
    binding = getattr(item, "edge_binding", None)
    if not binding or not enabled(item, binding.gateway):
        raise MissingData("not_configured")
    gw = binding.gateway
    if (not gw.active or not gw.last_received_at
            or not 0 <= (now - gw.last_received_at).total_seconds() <= gw.offline_after_s):
        raise MissingData("offline")
    if gw.snapshot.get("transport") != "mqtt":
        raise MissingData("simulation")
    snapshot = next((s["state"] for s in gw.snapshot.get("cages", [])
                     if s["configuration"]["id"] == item.edge_cage_id), None)
    if not gw.snapshot.get("healthy") or not snapshot or not snapshot.get("transport_connected"):
        raise MissingData("offline")
    state = getattr(item, "current_state", None)
    if not state or not state.sampled_at:
        raise MissingData("waiting")
    cfg = state.configuration
    if (cfg.get("id") != item.edge_cage_id or cfg.get("node_id") != snapshot["node_id"]
            or (binding.node_id and binding.node_id != cfg.get("node_id"))
            or cfg.get("geometry_revision") != 1 or cfg.get("placement_revision") != 1):
        raise MissingData("configuration_changed")
    if not 0 <= (now - state.sampled_at).total_seconds() <= cfg["stale_after_s"]:
        raise MissingData("stale")
    sensors = {s["id"]: s for s in cfg["sensors"]}
    read_row(state.telemetry, sensors)
    return sensors


def history_at(rows, sensors, origin):
    """Pick the last measurement available at each minute, never a future donor."""
    first = origin - timedelta(minutes=29)
    slots = {}
    for sampled, payload in rows:
        boundary = sampled.replace(second=0, microsecond=0)
        if boundary < sampled:
            boundary += timedelta(minutes=1)
        if not first <= boundary <= origin or boundary - sampled > timedelta(seconds=30):
            continue
        received = datetime.fromisoformat(payload["received_at"])
        if received.utcoffset() is None or received > boundary:
            continue
        previous = slots.get(boundary)
        if previous and previous[0] == sampled and previous[1] != payload:
            raise MissingData("sensor_error")
        if previous is None or sampled > previous[0]:
            slots[boundary] = sampled, payload
    if len(slots) != 30:
        raise MissingData("history_incomplete")
    return [read_row(slots[t][1], sensors) for t in sorted(slots)], slots[origin][0]


def predict(rows, sensors, origin, now):
    history, measured = history_at(rows, sensors, origin)
    infer, weights = load_release()
    curve = infer(history, weights).tolist()
    if len(curve) != 60 or not all(math.isfinite(x) and 0 <= x <= 100 for x in curve):
        raise MissingData("model_unavailable")
    return {"status": "ready", "reason": None, "model_id": MODEL_ID, "model_sha256": WEIGHT_SHA,
            "origin_at": origin.isoformat(), "measured_at": measured.isoformat(),
            "generated_at": now.isoformat(), "expires_at": (origin + CADENCE).isoformat(),
            "observed_rh": history[-1][1], "minutes_ahead": HORIZONS,
            "predicted_rh_percent": curve, "decision": assess_misting(history, curve, sensor_ok=True)}


def bucket(now):
    return now.replace(minute=now.minute // 5 * 5, second=0, microsecond=0)


def refresh(gateway_id, enclosure_id, *, backfill=False):
    binding = Binding.objects.select_related(
        "gateway", "enclosure__current_state"
    ).filter(gateway_id=gateway_id, enclosure_id=enclosure_id).first()
    if not binding:
        return
    item = binding.enclosure
    now = timezone.now()
    origin = bucket(now)
    try:
        sensors = check_current(item, now)
    except MissingData:
        return
    if item.current_state.sampled_at < origin:
        return  # Wait until the Pi has sent the first sample after the boundary.
    key = dict(enclosure_id=enclosure_id, gateway_id=gateway_id, origin_at=origin, model_sha256=WEIGHT_SHA)
    issued = HumidityForecast.objects.filter(**key)
    if issued.exists() and not (backfill and issued.filter(result__reason="history_incomplete").exists()):
        return
    rows = Measurement.objects.filter(
        gateway_id=gateway_id, enclosure_id=enclosure_id, received_at__lte=now,
        sampled_at__gte=origin - timedelta(minutes=29, seconds=30), sampled_at__lte=origin,
    ).order_by("sampled_at").values_list("sampled_at", "payload")
    try:
        result = predict(rows.iterator(), sensors, origin, now)
    except MissingData as error:
        result = unavailable(str(error))
    except (OSError, ImportError, ValueError, KeyError, TypeError):
        logger.error("Humidity model or input unavailable for %s", enclosure_id)
        result = unavailable("model_unavailable")
    fields = dict(generated_at=now, node_id=item.current_state.configuration["node_id"], result=result)
    entry, created = HumidityForecast.objects.get_or_create(**key, defaults=fields)
    if not created and result["reason"] != "history_incomplete":
        # A delayed Pi batch may fill a gap, but never overwrite a published curve.
        issued.filter(pk=entry.pk, result__reason="history_incomplete").update(**fields)


def current_forecast(item, now):
    try:
        check_current(item, now)
    except MissingData as error:
        return unavailable(str(error))
    issued = HumidityForecast.objects.filter(
        enclosure=item, gateway=item.edge_binding.gateway, node_id=item.current_state.configuration["node_id"],
        origin_at=bucket(now), generated_at__lte=now, model_sha256=WEIGHT_SHA,
    ).first()
    return issued.result if issued else unavailable("waiting")
