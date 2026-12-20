"""The comparison report tool (tools/battery_compare.py, v0.64.0)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import importlib.util
import json
import sys
from pathlib import Path

_TOOL = Path(__file__).resolve().parent.parent / "tools" / "battery_compare.py"
_spec = importlib.util.spec_from_file_location("battery_compare", _TOOL)
bc = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = bc
_spec.loader.exec_module(bc)

TZ = timezone(timedelta(hours=1))
CAP = 10.0


def _price(hour: int) -> float:
    if hour < 6:
        return 0.5
    if 17 <= hour < 21:
        return 3.0
    return 1.5


def _log(days: int = 3, ai_follows: bool = False) -> dict:
    """A day log: the AI charges 02-04 and covers the house 17-20; the plan
    charges 01-03 and covers 17-20 (or the same as the AI)."""
    out: dict = {}
    soc = 20.0
    for d in range(days):
        day = date(2026, 11, 1) + timedelta(days=d)
        hours = {}
        for hour in range(24):
            start = datetime(day.year, day.month, day.day, hour, tzinfo=TZ)
            house = 1.0
            if hour in (2, 3, 4) and soc < 100:
                stored, actual = 2.5, "charge"
            elif 17 <= hour < 21 and soc > 20:
                stored, actual = -1.0 / 0.9487, "discharge"
            else:
                stored, actual = 0.0, "idle"
            stored = max(-(soc - 10) / 100 * CAP, min((100 - soc) / 100 * CAP, stored))
            soc += stored / CAP * 100
            meter = stored / 0.9487 if stored > 0 else stored * 0.9487
            net = house + meter
            planned = actual if ai_follows else (
                "charge" if hour in (1, 2, 3) else
                "discharge" if 17 <= hour < 21 else "idle"
            )
            hours[start.isoformat()] = {
                "price": _price(hour), "spot": 0.4, "house_kwh": house, "solar_kwh": 0.0,
                "import_kwh": max(0.0, net), "export_kwh": max(0.0, -net),
                "battery_kwh": round(meter, 3), "soc": round(soc, 1),
                "planned": planned, "planned_reason": "cheap_hour", "actual": actual,
                "planned_kwh": 2.5 if planned == "charge" else None,
                "plan_load_kwh": 1.2, "plan_solar_kwh": 0.0,
            }
        out[day.isoformat()] = hours
    return out


def test_reads_the_storage_file_and_the_period(tmp_path):
    path = tmp_path / "powerpilot.x.days"
    path.write_text(json.dumps({"version": 1, "data": {"days": _log()}}))
    days = bc.read_days(path)
    hours, skipped = bc.hours_between(days, date(2026, 11, 2), date(2026, 11, 3))
    assert len(hours) == 48 and skipped == 0
    # The level before the period's first hour comes from the day before.
    assert hours[0].soc_start == days["2026-11-01"][
        datetime(2026, 11, 1, 23, tzinfo=TZ).isoformat()]["soc"]
    # Price rank within the day: the night hours are the cheapest.
    assert hours[0].rank < 6 and hours[18].rank >= 20


def test_estimates_the_battery_from_the_log():
    hours, _ = bc.hours_between(_log(), date(2026, 11, 1), date(2026, 11, 3))
    bat = bc.estimate_battery(hours)
    assert abs(bat.capacity - CAP) < 1.5
    assert set(bat.estimated) == {"capacity", "charge_kw", "discharge_kw", "min_soc"}
    given = bc.estimate_battery(hours, capacity=10, charge_kw=3, discharge_kw=3, min_soc=10)
    assert given.estimated == []


def test_same_decisions_agree_and_cost_the_same():
    hours, _ = bc.hours_between(_log(ai_follows=True), date(2026, 11, 1), date(2026, 11, 3))
    bat = bc.Battery(CAP, 2.5, 2.5, min_soc=10)
    result = bc.compare(hours, bat)
    assert result["patterns"]["verdicts"] == {"same": 72}
    t = result["totals"]
    assert abs(t["actual"]["saving"] - t["powerpilot"]["saving"]) < 0.5
    # Nobody beats hindsight (a step of the planner's levels aside).
    assert t["hindsight"]["saving"] >= t["actual"]["saving"] - 0.5
    assert t["actual"]["saving"] > 0


def test_differences_are_judged_by_hindsight():
    hours, _ = bc.hours_between(_log(), date(2026, 11, 1), date(2026, 11, 3))
    result = bc.compare(hours, bc.Battery(CAP, 2.5, 2.5, min_soc=10))
    pat = result["patterns"]
    assert "charge->idle" in pat["disagreements"] or "idle->charge" in pat["disagreements"]
    assert sum(pat["verdicts"].values()) == 72
    row = next(r for r in result["hours"] if r["hour"] == 1)
    assert row["pp_direction"] == "up" and row["ai_direction"] == "rest"
    assert row["load_error_kwh"] == -0.2
    assert pat["forecasts"]["load_bias_kwh"] == -0.2
    assert pat["energy"]["ai"]["charge_price"] == 0.5
    assert len(result["days"]) == 3


def test_replay_keeps_the_battery_in_its_limits():
    hours, _ = bc.hours_between(_log(), date(2026, 11, 1), date(2026, 11, 3))
    for h in hours:
        h.planned = "charge"
        h.planned_kwh = None
    sim = bc.replay(hours, bc.Battery(CAP, 4.0, 4.0, min_soc=10), 50.0)
    assert max(s["soc_end"] for s in sim) == 100.0
    for h in hours:
        h.planned = "sell"
    sim = bc.replay(hours, bc.Battery(CAP, 4.0, 4.0, min_soc=10), 50.0)
    assert min(s["soc_end"] for s in sim) == 10.0
    assert sim[0]["sold"] > 0


def test_writes_the_three_reports(tmp_path):
    path = tmp_path / "days.json"
    path.write_text(json.dumps({"days": _log()}))
    out = tmp_path / "out"
    assert bc.main([str(path), "--month", "2026-11", "--capacity", "10", "--out", str(out)]) == 0
    data = json.loads((out / "report.json").read_text())
    assert data["period"]["hours"] == 72 and len(data["hours"]) == 72
    assert "Batteriets AI" in (out / "report.html").read_text()
    assert "## Definitions" in (out / "report.md").read_text()
    assert bc.main([str(path), "--month", "2026-10", "--out", str(out)]) == 1


def test_from_a_clock_time_and_wear_cost(tmp_path):
    """v0.65.0: ``--from 2026-11-02T09:00`` starts at that hour; ``--wear-cost``
    goes to the hindsight plan."""
    path = tmp_path / "powerpilot.x.days"
    path.write_text(json.dumps({"version": 1, "data": {"days": _log()}}))
    args = bc.argparse.Namespace(month=None, start="2026-11-02T09:00", to="2026-11-02")
    first, last, since = bc.period(args)
    assert first == last == date(2026, 11, 2) and since == datetime(2026, 11, 2, 9)
    hours, _ = bc.hours_between(bc.read_days(path), first, last, since)
    assert len(hours) == 15 and hours[0].start.hour == 9
    out = tmp_path / "out"
    assert bc.main([str(path), "--from", "2026-11-02T09:00", "--to", "2026-11-03",
                    "--capacity", str(CAP), "--wear-cost", "0", "--out", str(out)]) == 0
    report = json.loads((out / "report.json").read_text())
    assert report["battery"]["wear_cost"] == 0
    assert report["period"]["since"] == "2026-11-02T09:00"


def test_hours_contradicting_the_level_are_left_out():
    log = _log()
    day = log["2026-11-02"]
    bad = datetime(2026, 11, 2, 18, tzinfo=TZ).isoformat()
    # The level fell 30 % of 10 kWh while the meters say nothing.
    prev = datetime(2026, 11, 2, 17, tzinfo=TZ).isoformat()
    day[prev]["soc"] = 60.0
    day[bad].update({"soc": 30.0, "battery_kwh": 0.0})
    hours, _ = bc.hours_between(log, date(2026, 11, 2), date(2026, 11, 2))
    kept, flagged = bc.without_contradictions(hours, CAP)
    assert bad in flagged
    assert len(kept) == len(hours) - len(flagged)


def test_hour_by_hour_from_the_real_level():
    """v0.101.1: each hour PowerPilot's decision starts from the real level
    it was made on, so a battery the AI kept full does not drain the
    comparison: the same decisions give no gain, a different hour is worth
    its money and the energy stored more or less."""
    hours, _ = bc.hours_between(_log(ai_follows=True), date(2026, 11, 1), date(2026, 11, 3))
    bat = bc.Battery(CAP, 2.5, 2.5, min_soc=10)
    each = bc.hour_by_hour(hours, bat, 1.0)
    assert all(abs(x["gain"]) < 0.05 for x in each if x["own"])
    # The AI charged at 02, PowerPilot would have rested: 2.5 kWh not
    # bought at 0.5, worth 1.0 each when stored.
    h = next(h for h in hours if h.start.hour == 2)
    h.planned = "idle"
    x = bc.hour_by_hour([h], bat, 1.0)[0]
    stored = bc.real_stored(h, bat)
    assert x["stored"] == 0.0 and x["gain"] == round(h.cost - 0.5 - stored, 4)
    # Without a level the hour counts as the real one.
    h.soc_start = None
    assert bc.hour_by_hour([h], bat, 1.0)[0]["gain"] == 0.0
    result = bc.compare(hours, bat)
    t = result["totals"]
    assert t["powerpilot"]["cost"] is None and "powerpilot_period" in t
    assert "pp_gain_kr" in result["days"][0] and "pp_gain_kr" in result["hours"][0]
