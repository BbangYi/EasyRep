from unittest import TestCase

from .forecast import load_release
from .mist_policy import assess_misting, simulate_cycle


class MistPolicyTests(TestCase):
    def setUp(self):
        # Synthetic simulation only. No site parameters or wetness labels are inferred.
        self.history = [[23, 40, 24, 25] for _ in range(30)]
        self.forecast = [42] * 60
        self.context = dict(
            uncertainty_verified=True, upper_rh=[45] * 60, status_fresh=True,
            connected=True, water_ok=True, leak_free=True, restart_reconciled=True,
            idle_confirmed=True, no_pending_command=True, request_unique=True,
            wall="dry", floor="not_wetted", since_confirmed_mist_s=600,
            cooldown_s=600, pulse_s=2, max_on_s=3, min_temp_c=18, max_temp_c=27, min_rh=48,
        )

    def evaluate(self, **changes):
        result = assess_misting(self.history, self.forecast, sensor_ok=True,
                                context={**self.context, **changes})
        self.assertIs(result["hardware_execution_allowed"], False)
        return result["state"], result["reason"]

    def test_model_to_virtual_cutoff(self):
        infer, weights = load_release()
        curve = infer(self.history, weights).tolist()
        options = dict(context=self.context, sensor_ok=True)
        normal = simulate_cycle(self.history, curve, **options)
        self.assertEqual((normal["simulated_on_s"], normal["stop_reason"]), (2, "timer"))
        stopped = simulate_cycle(self.history, curve, faults=[(1, "leak"), (0.5, "low_water")], **options)
        self.assertEqual((stopped["simulated_on_s"], stopped["stop_reason"]), (0.5, "low_water"))
        self.assertIs(stopped["hardware_execution_allowed"], False)
        self.context["wall"] = "wet"
        self.assertEqual(simulate_cycle(self.history, curve, **options)["simulated_on_s"], 0)

    def test_live_prediction_without_context_never_recommends_action(self):
        self.assertEqual(assess_misting(self.history, self.forecast, sensor_ok=True),
                         {"state": "unavailable", "reason": "unverified_uncertainty",
                          "hardware_execution_allowed": False})
        self.assertEqual(assess_misting(self.history, self.forecast, context=self.context)["state"],
                         "unavailable")

    def test_all_inputs_are_required(self):
        for key in self.context:
            with self.subTest(key=key):
                self.assertEqual(self.evaluate(**{key: None})[0], "unavailable")
        for value in (float("nan"), float("inf"), True, -1, 101, 10**400):
            self.history[0][1] = value
            self.assertEqual(self.evaluate(), ("unavailable", "sensor_unavailable"))
        self.history[0][1] = 40
        self.forecast.pop()
        self.assertEqual(self.evaluate(), ("unavailable", "invalid_forecast"))

    def test_five_hour_upper_bound_and_observations_matter(self):
        self.assertEqual(self.evaluate(), ("review", "sustained_shortfall"))
        self.assertEqual(self.evaluate(upper_rh=[45] * 59 + [48])[0], "hold")
        self.assertEqual(self.evaluate(upper_rh=[41] * 60)[0], "unavailable")
        self.forecast[20] = 49
        self.assertEqual(self.evaluate(), ("unavailable", "invalid_uncertainty"))
        self.forecast[20] = 42
        self.history[-1][1] = 48
        self.assertEqual(self.evaluate(), ("hold", "no_sustained_shortfall"))
        self.history[-1][3] = 28
        self.assertEqual(self.evaluate(), ("hold", "temperature_guard"))

    def test_interlocks_cancel_simulated_review(self):
        for flag in ("connected", "water_ok", "leak_free", "request_unique", "status_fresh",
                     "idle_confirmed", "restart_reconciled", "no_pending_command"):
            with self.subTest(flag=flag):
                self.assertEqual(self.evaluate()[0], "review")
                self.assertEqual(self.evaluate(**{flag: False}), ("hold", "interlock_" + flag))
        self.assertEqual(self.evaluate(pulse_s=4), ("hold", "duration_limit"))
        self.assertEqual(self.evaluate(since_confirmed_mist_s=599), ("hold", "cooldown"))
        self.assertEqual(self.evaluate(wall="wet"), ("hold", "surface_wet"))
        self.assertEqual(self.evaluate(floor="wet"), ("hold", "surface_wet"))
        self.assertEqual(self.evaluate(wall="unknown"), ("unavailable", "surface_unknown"))
