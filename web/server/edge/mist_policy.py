"""Offline misting review only. No output from this module authorizes a device."""
from math import isfinite
from numbers import Real


def _decision(state, reason):
    return {"state": state, "reason": reason, "hardware_execution_allowed": False}


def _finite(value):
    try:
        return isinstance(value, Real) and not isinstance(value, bool) and isfinite(value)
    except OverflowError:
        return False


def _rh_curve(values):
    return (isinstance(values, (list, tuple)) and len(values) == 60
            and all(_finite(v) and 0 <= v <= 100 for v in values))


def assess_misting(history, predicted_rh_percent, *, sensor_ok=False, context=None):
    """Evaluate 30 chronological T1/RH1/T2/T3 rows and 60 five-minute RH estimates.

    The caller checks timestamps and quality. The optional simulation context must
    describe this issuance, with site limits and independently validated RH upper
    bounds. A low prediction does not establish that a surface has dried.
    """
    if (sensor_ok is not True or not isinstance(history, (list, tuple)) or len(history) != 30
            or not all(isinstance(row, (list, tuple)) and len(row) == 4
                       and all(_finite(x) for x in row) and 0 <= row[1] <= 100 for row in history)):
        return _decision("unavailable", "sensor_unavailable")
    if not _rh_curve(predicted_rh_percent):
        return _decision("unavailable", "invalid_forecast")
    if not isinstance(context, dict) or context.get("uncertainty_verified") is not True:
        return _decision("unavailable", "unverified_uncertainty")
    upper = context.get("upper_rh")
    if not _rh_curve(upper) or any(u < y for u, y in zip(upper, predicted_rh_percent)):
        return _decision("unavailable", "invalid_uncertainty")

    for flag in ("status_fresh", "connected", "water_ok", "leak_free", "restart_reconciled",
                 "idle_confirmed", "no_pending_command", "request_unique"):
        if type(context.get(flag)) is not bool:
            return _decision("unavailable", "missing_interlock")
        if not context[flag]:
            return _decision("hold", "interlock_" + flag)

    wall, floor = context.get("wall"), context.get("floor")
    if wall not in ("wet", "dry") or floor not in ("wet", "dry", "not_wetted"):
        return _decision("unavailable", "surface_unknown")
    if wall == "wet" or floor == "wet":
        return _decision("hold", "surface_wet")
    elapsed = context.get("since_confirmed_mist_s")
    if not _finite(elapsed) or elapsed < 0:
        return _decision("unavailable", "missing_mist_history")
    limits = ("cooldown_s", "pulse_s", "max_on_s", "min_temp_c", "max_temp_c", "min_rh")
    if not all(_finite(context.get(k)) for k in limits):
        return _decision("unavailable", "invalid_limits")
    cooldown, pulse, maximum, low, high, minimum = (context[k] for k in limits)
    if not (cooldown > 0 and pulse > 0 and maximum > 0 and low < high and 0 < minimum < 100):
        return _decision("unavailable", "invalid_limits")
    if pulse > maximum:
        return _decision("hold", "duration_limit")
    if elapsed < cooldown:
        return _decision("hold", "cooldown")
    t1, rh, t2, t3 = history[-1]
    if not all(low <= t <= high for t in (t1, t2, t3)):
        return _decision("hold", "temperature_guard")
    # Conservative simulation: the entire upper envelope must remain below the floor.
    if rh >= minimum or max(upper) >= minimum:
        return _decision("hold", "no_sustained_shortfall")
    return _decision("review", "sustained_shortfall")


def simulate_cycle(history, predicted_rh_percent, *, sensor_ok, context, faults=()):
    """Replay one virtual pulse. Fault times are seconds after the proposed start."""
    decision = assess_misting(history, predicted_rh_percent, sensor_ok=sensor_ok, context=context)
    result = {**decision, "simulated_on_s": 0, "stop_reason": "not_started"}
    if decision["state"] != "review":
        return result
    duration, reason = context["pulse_s"], "timer"
    for seconds, fault in faults:
        if not _finite(seconds) or seconds < 0 or not isinstance(fault, str) or not fault:
            raise ValueError("Expected a non-negative fault time and a fault name")
        if seconds < duration:
            duration, reason = seconds, fault
    return {**result, "simulated_on_s": duration, "stop_reason": reason}
