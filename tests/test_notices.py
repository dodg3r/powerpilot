"""Notifications to the mobile app (pure, v0.22.0)."""
from __future__ import annotations

from datetime import datetime, timedelta

from custom_components.powerpilot.notices import (
    EVENT_CHARGING,
    EVENT_FUSE_OVERLOAD,
    EVENT_HARD_TRIP,
    EVENT_PLUG_IN,
    EVENT_PRICES_MISSING,
    EVENT_TARGET_REACHED,
    EVENT_TARGET_RISK,
    ChargerView,
    HouseView,
    Notifier,
)

NOW = datetime(2026, 11, 27, 12, 0)
READY = datetime(2026, 11, 28, 7, 0)


def _view(mono, now=NOW, **charger):
    base = dict(slug="garage", name="Garage", charging=False, car="Volvo", target=80, deadline=READY)
    base.update(charger)
    return HouseView(now=now, mono=mono, chargers=[ChargerView(**base)])


def test_charging_needs_a_minute_and_not_at_start():
    n = Notifier("en")
    assert n.check(_view(0, charging=True, power_w=7400)) == []      # found at start
    assert n.check(_view(10, charging=False)) == []
    assert n.check(_view(40, charging=True)) == []                   # a short dip is forgotten
    assert n.check(_view(50, charging=False)) == []
    out = n.check(_view(115, charging=False, charged_today_kwh=12.3))
    assert [x.event for x in out] == [EVENT_CHARGING]
    assert out[0].title == "Garage: charging stopped" and "12.3 kWh" in out[0].message
    # Started again soon after: held back by the 10 min gap.
    n.check(_view(200, charging=True, power_w=3600))
    assert n.check(_view(270, charging=True, power_w=3600)) == []
    n.check(_view(800, charging=False))
    assert n.check(_view(870, charging=False))[0].event == EVENT_CHARGING


def test_swedish_texts():
    n = Notifier("sv")
    n.check(_view(0))
    n.check(_view(10, charging=True, power_w=7400))
    out = n.check(_view(80, charging=True, power_w=7400))
    assert out[0].title == "Garage: laddningen startade" and "7.4 kW" in out[0].message


def test_target_reached_once_and_not_at_start():
    n = Notifier("en")
    assert n.check(_view(0, reached=True)) == []                     # already reached at start
    assert n.check(_view(10, reached=True)) == []
    later = READY + timedelta(days=1)
    n.check(_view(20, deadline=later))
    out = n.check(_view(30, deadline=later, reached=True))
    assert [x.event for x in out] == [EVENT_TARGET_REACHED]
    assert n.check(_view(40, deadline=later, reached=True)) == []


def test_target_reached_again_after_a_drive():
    """v0.128.2: charged, driven and charged again for the same ready time."""
    n = Notifier("en")
    n.check(_view(0))
    assert len(n.check(_view(10, reached=True))) == 1
    # A percent less on the road is no drive to tell of.
    assert n.check(_view(20, connected=False, needed_kwh=0.6, planned_kwh=0.6)) == []
    assert n.check(_view(30, connected=False, reached=True)) == []
    assert n.check(_view(40, connected=False, needed_kwh=25.0, planned_kwh=25.0)) == []
    assert n.check(_view(50, needed_kwh=25.0, planned_kwh=25.0)) == []
    out = n.check(_view(60, reached=True))
    assert [x.event for x in out] == [EVENT_TARGET_REACHED]


def test_target_risk_once_per_ready_time():
    n = Notifier("en")
    out = n.check(_view(0, needed_kwh=30, planned_kwh=22))
    assert [x.event for x in out] == [EVENT_TARGET_RISK] and "8.0 kWh" in out[0].message
    assert n.check(_view(10, needed_kwh=30, planned_kwh=20)) == []
    assert n.check(_view(20, deadline=READY + timedelta(days=1), needed_kwh=30, planned_kwh=29.5)) == []


def test_plug_in_from_20():
    n = Notifier("en")
    args = dict(needed_kwh=12, planned_kwh=12, connected=False, has_status=True)
    assert n.check(_view(0, **args)) == []
    evening = NOW.replace(hour=20, minute=5)
    out = n.check(_view(10, now=evening, **args))
    assert [x.event for x in out] == [EVENT_PLUG_IN]
    assert n.check(_view(20, now=evening, **args)) == []
    # Without a status sensor nothing is known about the plug.
    n2 = Notifier("en")
    assert n2.check(_view(0, now=evening, needed_kwh=12, planned_kwh=12, connected=False)) == []


def test_hard_trip_and_prices():
    n = Notifier("en")
    view = HouseView(now=NOW.replace(hour=16), mono=0, hard_trip=True, hard_limit_a=30,
                     trip_phase=2, trip_current_a=31.24, trip_stopped=True, trip_charging=True,
                     has_price_sensor=True, tomorrow_prices=False)
    out = n.check(view)
    assert {x.event for x in out} == {EVENT_HARD_TRIP, EVENT_PRICES_MISSING}
    trip = [x for x in out if x.event == EVENT_HARD_TRIP][0]
    assert "L2 reached 31.2 A" in trip.message and "(30 A)" in trip.message
    assert "chargers were stopped" in trip.message
    view.mono = 10
    assert n.check(view) == []
    morning = HouseView(now=NOW.replace(hour=9), mono=20, has_price_sensor=True, tomorrow_prices=False)
    assert n.check(morning) == []


def _trip(mono, **kw):
    base = dict(now=NOW, mono=mono, hard_trip=True, hard_limit_a=30,
                trip_phase=1, trip_current_a=30.8)
    base.update(kw)
    return HouseView(**base)


def test_fuse_overload_without_a_charger_charging():
    """v0.75.0: nothing was charging, so nothing was stopped: its own notice."""
    n = Notifier("en")
    out = n.check(_trip(0))
    assert [x.event for x in out] == [EVENT_FUSE_OVERLOAD]
    assert out[0].title == "Main fuse: phase above the limit"
    assert "L1 reached 30.8 A" in out[0].message
    assert "No charger was charging" in out[0].message
    assert "stopped" not in out[0].message
    # Once on the step up, again only after the gap.
    assert n.check(_trip(10)) == []
    assert n.check(HouseView(now=NOW, mono=20)) == []
    assert n.check(_trip(30)) == []
    assert [x.event for x in n.check(HouseView(now=NOW, mono=700)) + n.check(_trip(701))] == [
        EVENT_FUSE_OVERLOAD]


def test_fuse_overload_with_chargers_not_controlled():
    n = Notifier("en")
    out = n.check(_trip(0, trip_charging=True))
    assert [x.event for x in out] == [EVENT_FUSE_OVERLOAD]
    assert "not controlled by PowerPilot" in out[0].message


def test_fuse_trip_swedish():
    n = Notifier("sv")
    out = n.check(_trip(0))
    assert out[0].title == "Huvudsäkring: fas över gränsen"
    assert "L1 nådde 30,8 A, över den hårda gränsen (30 A)" in out[0].message
    stopped = Notifier("sv").check(_trip(0, trip_stopped=True, trip_charging=True))
    assert stopped[0].event == EVENT_HARD_TRIP
    assert "Laddarna stoppades" in stopped[0].message


# ---------- The home battery (v0.26.0) ----------

from custom_components.powerpilot.notices import (  # noqa: E402
    EVENT_BATTERY_MISMATCH,
    EVENT_BATTERY_PLAN,
    EVENT_BATTERY_STATE,
    EVENTS,
    EVENTS_OFF_BY_DEFAULT,
    BatteryView,
    battery_state,
    follows_plan,
)


def _bview(mono, now=NOW, **battery):
    base = dict(power_w=0.0, soc=50.0, action="idle", reason="hold", price=1.2)
    base.update(battery)
    return HouseView(now=now, mono=mono, battery=BatteryView(**base))


def _events(out):
    """Without battery_state (its own test; off by default in the hub)."""
    return [x.event for x in out if x.event != EVENT_BATTERY_STATE]


def test_battery_state_and_follows_plan():
    assert battery_state(None) is None
    assert battery_state(50) == "idle" and battery_state(-80) == "idle"
    assert battery_state(2000) == "charging" and battery_state(-1500) == "discharging"
    assert follows_plan("charge", "charging") is True
    assert follows_plan("charge", "idle") is False
    assert follows_plan("solar", "idle") is True          # less sun than forecast
    assert follows_plan("discharge", "charging") is False
    assert follows_plan("idle", "idle") is True
    assert follows_plan(None, "idle") is None and follows_plan("idle", None) is None


def test_battery_plan_change_held_and_not_at_start():
    n = Notifier("en")
    assert n.check(_bview(0)) == []                                   # found at start
    assert n.check(_bview(10, action="charge", reason="cheap_hour")) == []
    assert n.check(_bview(60, action="idle")) == []                   # a short flip is forgotten
    assert n.check(_bview(70, action="charge", reason="cheap_hour")) == []
    out = n.check(_bview(200, action="charge", reason="cheap_hour", price=0.85,
                         next_action="idle", next_at=NOW.replace(hour=15)))
    assert _events(out) == [EVENT_BATTERY_PLAN]
    assert out[0].title == "Battery: charge from the grid"
    msg = out[0].message
    assert "(cheap hour, 0.85 kr/kWh)" in msg and "is idle, 50 %" in msg
    assert "Check that it follows the plan." in msg and "Next change at 15:00: rest." in msg
    assert n.check(_bview(210, action="charge", reason="cheap_hour")) == []


def test_battery_plan_gap_sends_later():
    n = Notifier("en")
    n.check(_bview(0))
    n.check(_bview(10, action="discharge", reason="expensive_hour", power_w=-2000))
    out = n.check(_bview(140, action="discharge", reason="expensive_hour", power_w=-2000))
    out = [x for x in out if x.event != EVENT_BATTERY_STATE]
    assert _events(out) == [EVENT_BATTERY_PLAN] and "That matches." in out[0].message
    assert "discharging 2.0 kW" in out[0].message
    # Back to idle soon after: held by the 10 min gap, told once it is over.
    n.check(_bview(200))
    assert _events(n.check(_bview(400))) == []
    out = n.check(_bview(745))
    out = [x for x in out if x.event != EVENT_BATTERY_STATE]
    assert _events(out) == [EVENT_BATTERY_PLAN] and out[0].title == "Battery: rest"


def test_battery_plan_silent_without_plan():
    n = Notifier("en")
    n.check(_bview(0, action=None, reason="read_mode"))
    assert n.check(_bview(300, action=None)) == []
    # Shadow switched on: the new decision is told once held.
    n.check(_bview(400, action="charge", reason="cheap_hour", power_w=3000))
    out = n.check(_bview(530, action="charge", reason="cheap_hour", power_w=3000))
    assert _events(out) == [EVENT_BATTERY_PLAN]


def test_battery_mismatch_once_per_decision():
    n = Notifier("en")
    args = dict(action="discharge", reason="expensive_hour", power_w=1500)  # charging instead
    n.check(_bview(0, **args))
    assert n.check(_bview(300, **args)) == []
    out = n.check(_bview(610, now=NOW.replace(minute=10), **args))
    assert _events(out) == [EVENT_BATTERY_MISMATCH]
    assert out[0].message == ("Since 12:00, the battery has been charging 1.5 kW, 50 %, "
                              "but the plan wants it to cover the house.")
    assert n.check(_bview(1300, **args)) == []                        # once per decision
    # Following for a while resets the clock, not the once.
    n2 = Notifier("en")
    n2.check(_bview(0, **args))
    n2.check(_bview(500, action="discharge", power_w=-1500))
    assert n2.check(_bview(700, **args)) == []
    assert _events(n2.check(_bview(1310, **args))) == [EVENT_BATTERY_MISMATCH]


def test_battery_state_changes():
    n = Notifier("sv")
    n.check(_bview(0, action=None))
    n.check(_bview(10, action=None, power_w=-2200))
    out = n.check(_bview(140, action=None, power_w=-2200, soc=61))
    assert [x.event for x in out] == [EVENT_BATTERY_STATE]
    assert out[0].title == "Batteri: laddar ur" and out[0].message == "Batteriet laddar ur 2.2 kW, 61 %."


def test_battery_swedish_plan_text():
    n = Notifier("sv")
    n.check(_bview(0))
    n.check(_bview(10, action="solar", reason="solar_surplus", power_w=900, price=None))
    out = n.check(_bview(140, action="solar", reason="solar_surplus", power_w=900, price=None))
    assert out[0].title == "Batteri: ladda från solen"
    assert out[0].message == ("Planen vill att batteriet ska ladda från solen nu (solöverskott). "
                              "Batteriet laddar 0.9 kW, 50 %. Det stämmer.")


def test_battery_state_kind_off_by_default():
    assert EVENT_BATTERY_STATE in EVENTS and EVENTS_OFF_BY_DEFAULT == (EVENT_BATTERY_STATE,)


# ---------- Recent notices (v0.27.0) ----------

from custom_components.powerpilot.notices import RECENT_KEPT, Notice, RecentNotices  # noqa: E402


def test_recent_notices_newest_first_and_capped():
    recent = RecentNotices()
    for i in range(RECENT_KEPT + 5):
        recent.add(NOW + timedelta(minutes=i), Notice("charging", f"T{i}", "m"), i % 2 == 0)
    assert len(recent.items) == RECENT_KEPT
    assert recent.items[0]["title"] == f"T{RECENT_KEPT + 4}"
    assert recent.items[0]["sent"] is True and recent.items[1]["sent"] is False


def test_recent_notices_load_skips_broken_rows():
    recent = RecentNotices()
    recent.load([
        {"time": NOW.isoformat(), "event": "charging", "title": "Ok", "message": "m", "sent": True},
        {"time": "nope", "title": "Bad time"},
        {"time": NOW.isoformat(), "title": ""},
        "junk",
    ])
    assert [x["title"] for x in recent.items] == ["Ok"]
    recent.load(None)
    assert [x["title"] for x in recent.items] == ["Ok"]


def test_heat_pump_eco_failed_notice():
    from custom_components.powerpilot.notices import EVENT_HEAT_PUMP_ECO, Notifier as _N
    assert EVENT_HEAT_PUMP_ECO in EVENTS and EVENT_HEAT_PUMP_ECO not in EVENTS_OFF_BY_DEFAULT
    notice = _N("sv").eco_failed("Värmepump", "NIBE driftläge", 4)
    assert notice.event == EVENT_HEAT_PUMP_ECO
    assert notice.title == "Värmepump: Eco gick inte att sätta"
    assert "4 gånger" in notice.message and "NIBE driftläge" in notice.message
    en = _N("en").eco_failed("Heat pump", "switch.eco", 4)
    assert en.title == "Heat pump: Eco could not be set"


def test_heat_pump_give_back_failed_notices():
    """v0.41.1: Eco not left / heat pump not turned on after the retries."""
    from custom_components.powerpilot.notices import (
        EVENT_HEAT_PUMP_ECO, EVENT_HEAT_PUMP_POWER, Notifier as _N,
    )
    sv = _N("sv").eco_back_failed("Värmepump", "NIBE driftläge", 4)
    assert sv.event == EVENT_HEAT_PUMP_ECO
    assert sv.title == "Värmepump: står kvar i Eco"
    assert "4 gånger" in sv.message
    en = _N("en").power_back_failed("Heat pump", "climate.hp", 4)
    assert en.event == EVENT_HEAT_PUMP_POWER
    assert en.title == "Heat pump: could not be turned on"


def test_battery_plan_follows_the_hour_and_names_its_quarters():
    """v0.67.0: an hour planned on quarter prices charges only in its
    cheapest quarter; the notice follows the hour's decision, names that
    quarter, and resting in the other quarters is not a mismatch."""
    n = Notifier("en")
    windows = [(NOW.replace(minute=45), NOW.replace(hour=13, minute=0))]
    args = dict(action="charge", reason="cheap_hour", quarter_action="idle", windows=windows)
    n.check(_bview(0))
    n.check(_bview(10, **args))
    out = n.check(_bview(140, **args))
    assert _events(out) == [EVENT_BATTERY_PLAN]
    assert "Check that it follows the plan. It does so 12:45–13:00." in out[0].message
    # Resting in a quarter the hour does not use: no mismatch.
    assert _events(n.check(_bview(800, **args))) == []
    # Charging in that quarter matches too; discharging does not.
    assert _events(n.check(_bview(900, power_w=3000, **args))) == []
    n.check(_bview(1000, power_w=-2000, **args))
    assert _events(n.check(_bview(1700, power_w=-2000, **args))) == [EVENT_BATTERY_MISMATCH]
    sv = Notifier("sv")
    sv.check(_bview(0))
    sv.check(_bview(10, **args))
    out = sv.check(_bview(140, **args))
    assert "Det sker kl. 12:45–13:00." in out[0].message


def test_target_reached_says_when_only_the_charger_says_so():
    """v0.122.0: on the car's last known level no level is promised."""
    for lang in ("en", "sv"):
        n = Notifier(lang)
        n.check(_view(0))
        plain = n.check(_view(10, reached=True))[0]
        n = Notifier(lang)
        n.check(_view(0))
        done = n.check(_view(10, reached=True, finished=True))[0]
        assert done.event == EVENT_TARGET_REACHED
        assert done.message != plain.message and "{" not in done.message
