"""Quarter-hour prices (v0.65.0): read from the price sensor, on the price
sensor for the chart, in the battery plan and in what the day log counts."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.util import dt as dt_util

from custom_components.powerpilot.const import CONF_HP_RUNNING, CONF_PRICE_SENSOR, DOMAIN
from custom_components.powerpilot.day_history import HourMeter
from custom_components.powerpilot.hour_lock import cover_first_hour
from custom_components.powerpilot.planner import (
    ACTION_CHARGE,
    ACTION_IDLE,
    BatterySpec,
    PlanHour,
    hour_flows,
    idle_cost,
    plan_battery,
    plan_saving,
    quarter_action,
    remaining_hour,
    remaining_quarters,
    split_quarters,
)
from custom_components.powerpilot.price import (
    PriceCache,
    buy_prices,
    price_settings,
    quarter_series,
    sell_prices,
)
from custom_components.powerpilot.price_source import (
    async_read_price_points,
    points_from_attributes,
    quarter_prices,
)

from .panel_source import panel_text

TZ = timezone(timedelta(hours=1))
SPEC = BatterySpec(
    capacity_kwh=15.6, max_kw=7.4, max_charge_kw=7.4, max_discharge_kw=5.2, min_soc=10,
)


def _midnight(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time()).replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)


# ---------- reading ----------


def test_quarters_kept_from_raw_entries_and_plain_lists():
    today = date(2026, 12, 2)
    start = _midnight(today)
    raw = [{"start": (start + timedelta(minutes=15 * i)).isoformat(), "value": i / 10}
           for i in range(96)]
    points = points_from_attributes({"raw_today": raw}, today)
    quarters = quarter_prices(points)
    assert len(quarters) == 96
    assert quarters[start + timedelta(minutes=15)] == 0.1
    plain = quarter_prices(points_from_attributes({"today": [1.0] * 96}, today))
    assert len(plain) == 96


def test_hourly_prices_give_no_quarters():
    today = date(2026, 12, 2)
    assert quarter_prices(points_from_attributes({"today": [1.0] * 24}, today)) == {}
    assert quarter_prices([]) == {}


async def test_read_price_points(hass):
    hass.states.async_set("sensor.q", "1.0", {"today": [1.0] * 92 + [2.0] * 4})
    hourly, quarters, _source = await async_read_price_points(hass, "sensor.q")
    assert len(hourly) == 24 and len(quarters) == 96
    hass.states.async_set("sensor.h", "1.0", {"today": [1.0] * 24})
    hourly, quarters, _source = await async_read_price_points(hass, "sensor.h")
    assert len(hourly) == 24 and quarters == {}


# ---------- the price sensor ----------


def test_quarter_series_is_compact_from_midnight():
    now = datetime(2026, 12, 2, 21, 7, tzinfo=TZ)
    midnight = now.replace(hour=0, minute=0)
    buy = {midnight + timedelta(minutes=15 * i): 1.0 + i / 100 for i in range(96)}
    del buy[midnight + timedelta(minutes=30)]
    sell = {k: 0.5 for k in buy}
    series = quarter_series(buy, sell, now)
    assert series["start"] == midnight.isoformat() and series["step"] == 15
    assert len(series["buy"]) == 96
    assert series["buy"][2] is None and series["buy"][3] == 1.03
    assert series["sell"][3] == 0.5
    assert quarter_series({}, {}, now) is None


def test_price_cache_works_out_quarters():
    cache = PriceCache()
    settings = price_settings({})
    at = datetime(2026, 12, 2, 21, 0, tzinfo=TZ)
    buy, sell = cache.get(1, settings, {at: 1.0}, spot_quarters={at: 2.0})
    assert cache.buy_quarters == buy_prices({at: 2.0}, settings, lambda x: x)
    assert cache.sell_quarters == sell_prices({at: 2.0}, settings, lambda x: x)
    assert cache.buy_quarters[at] > buy[at]


async def test_price_sensor_and_resolution_select(hass):
    today = dt_util.now().date()
    quarters = [2.0] * 96
    quarters[84] = 1.0  # 21:00-21:15
    hass.states.async_set("sensor.nord_pool", "2.0", {"today": quarters})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot", CONF_PRICE_SENSOR: "sensor.nord_pool", CONF_HP_RUNNING: None,
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    attrs = hass.states.get("sensor.powerpilot_price").attributes
    series = attrs["quarters"]
    assert series["start"] == _midnight(today).isoformat()
    assert len(series["buy"]) == 96
    assert series["buy"][84] < series["buy"][85]
    select = hass.states.get("select.powerpilot_price_resolution")
    assert select is not None and select.state == "hour"
    await hass.services.async_call(
        "select", "select_option",
        {"entity_id": "select.powerpilot_price_resolution", "option": "quarter"}, blocking=True,
    )
    assert hass.states.get("select.powerpilot_price_resolution").state == "quarter"


# ---------- the battery plan ----------


def _hours(quarters: bool, dip: float = 2.65) -> list[PlanHour]:
    t0 = datetime(2026, 12, 2, 18, tzinfo=TZ)
    prices = [3.4, 3.3, 3.2, 3.1, 3.0, 3.1, 3.6, 3.5]
    out = []
    for i, price in enumerate(prices):
        qs = ()
        if quarters:
            each = [price] * 4
            if i == 3:  # 21:00: a dip in the first quarter, the hour averages 3.1
                each = [dip, 3.25, 3.25, 3.25]
            qs = tuple((p, 0.5, 0.25) for p in each)
        out.append(PlanHour(start=t0 + timedelta(hours=i), price=price, load_kwh=2.5,
                            sell_price=0.5, quarters=qs))
    return out


def test_quarter_dip_is_charged_in():
    hourly = plan_battery(_hours(False), 20, SPEC)
    quarter = plan_battery(_hours(True), 20, SPEC)
    assert hourly[3].action == ACTION_IDLE
    assert quarter[3].action == ACTION_CHARGE
    # The dip quarter takes the most it can (a quarter of 7.4 kW).
    assert quarter[3].quarter_kwh[0] == 1.85
    assert plan_saving(_hours(True), quarter, SPEC) > plan_saving(_hours(False), hourly, SPEC)


def test_flat_quarters_plan_as_hours():
    hours = _hours(False)
    flat = [PlanHour(start=h.start, price=h.price, load_kwh=h.load_kwh, sell_price=h.sell_price,
                     quarters=tuple((h.price, h.sell_price, 0.25) for _ in range(4)))
            for h in hours]
    a, b = plan_battery(hours, 50, SPEC), plan_battery(flat, 50, SPEC)
    assert [p.battery_kwh for p in a] == [p.battery_kwh for p in b]
    assert abs(plan_saving(hours, a, SPEC) - plan_saving(flat, b, SPEC)) <= 0.011
    for h, f in zip(hours, flat):
        assert abs(idle_cost(h) - idle_cost(f)) < 1e-9


def test_discharge_takes_the_dearest_quarters_first():
    hour = PlanHour(start=datetime(2026, 12, 2, 17, tzinfo=TZ), price=3.0, load_kwh=4.0,
                    quarters=((2.0, 0, 0.25), (4.0, 0, 0.25), (3.0, 0, 0.25), (3.0, 0, 0.25)))
    split = split_quarters(hour, -1.0, 1.0, 1.0, discharge_kw=5.2)
    assert split[1] == -1.0 and split[0] == 0.0
    grid, _fg, _exp, _sold, cost, _s = hour_flows(hour, -1.0, 1.0, 1.0, discharge_kw=5.2)
    assert grid == 3.0 and abs(cost - (2.0 + 0 + 3.0 + 3.0)) < 1e-9


def test_the_hour_now_keeps_only_its_quarters_left():
    shares = remaining_quarters(((1, 0, 0.25),) * 4, 0.6)
    assert [s for _b, _s2, s in shares] == [0.0, 0.1, 0.25, 0.25]
    hour = _hours(True)[3]
    left = remaining_hour(hour, 0.5)
    plan = plan_battery([left] + _hours(True)[4:], 20, SPEC, first_fraction=0.5)
    # The dip (21:00-21:15) is past: what is left of the hour costs 3.25.
    assert plan[0].quarter_kwh[0] == 0.0


def test_quarter_action_now():
    plan = plan_battery(_hours(True), 20, SPEC)
    dip_hour = plan[3]
    assert quarter_action(dip_hour, 0)[0] == ACTION_CHARGE
    assert quarter_action(dip_hour, 3) == (ACTION_IDLE, "hold")
    assert quarter_action(plan[1], 2) == (plan[1].action, plan[1].reason)


def test_cover_first_hour_with_quarters():
    hours = _hours(True)
    plan, saving = cover_first_hour(hours, 80, SPEC)
    assert plan and saving is not None
    assert abs(sum(plan[0].quarter_kwh) - plan[0].battery_kwh) < 0.002


# ---------- the day log ----------


def test_hour_meter_counts_each_quarter_at_its_price():
    meter = HourMeter()
    hour = datetime(2026, 12, 2, 21, tzinfo=TZ)
    w = {"import": 4000.0, "export": 0.0}
    for minute in range(31):
        meter.add(hour + timedelta(minutes=minute), hour, w, 3.1, 0.5,
                  price_now=2.65 if minute < 15 else 3.25)
    done = meter.finish()
    # 1 kWh at 2.65 and 1 kWh at 3.25.
    assert done["import_kwh"] == 2.0
    assert abs(done["import_cost"] - 5.9) < 1e-6
    assert done["price"] == 3.1


def test_hour_meter_keeps_each_quarter_for_the_comparison():
    """v0.102.0: each quarter's prices and kWh per path are kept in the
    hour, so the comparison tool can work per quarter."""
    from custom_components.powerpilot.day_history import clean_hour, merge_hours
    from custom_components.powerpilot.energy_flow import FLOW_KEYS

    meter = HourMeter()
    hour = datetime(2026, 12, 2, 21, tzinfo=TZ)
    for minute in range(61):
        # The battery covers the house in the first half, the grid after.
        w = ({"import": 0.0, "export": 0.0, "house": 4000.0, "battery": -4000.0}
             if minute < 30 else
             {"import": 4000.0, "export": 0.0, "house": 4000.0, "battery": 0.0})
        now = hour + timedelta(minutes=minute)
        done = meter.add(now, now.replace(minute=0), w, 3.1, 0.5,
                         price_now=2.0 + minute // 15, spot_now=0.4)
    assert done is not None
    assert done["q_price"] == [2.0, 3.0, 4.0, 5.0] and done["q_sell"] == [0.4] * 4
    q = [dict(zip(FLOW_KEYS, v)) for v in done["q_flows"]]
    assert abs(q[0]["battery_load"] - 1.0) < 0.01 and q[0]["grid_load"] < 0.01
    assert abs(q[3]["grid_load"] - 1.0) < 0.01 and q[3]["battery_load"] < 0.01
    assert clean_hour(done)["q_flows"] == done["q_flows"]
    # A restart inside the hour: quarters added up, prices where known.
    part = {"q_price": [2.0, None, None, None], "q_flows": [q0 := done["q_flows"][0], None, None, None]}
    merged = merge_hours(part, {"q_price": [None, 3.0, 4.0, 5.0], "q_flows": [q0, None, None, None]})
    assert merged["q_price"] == [2.0, 3.0, 4.0, 5.0]
    assert merged["q_flows"][0] == [round(2 * v, 4) for v in q0] and merged["q_flows"][1] is None


def test_the_page_may_set_the_resolution():
    """v0.65.1: the page's own-select list holds the resolution select, so
    a tap on 15 min is sent (it only flickered before)."""
    from pathlib import Path
    import re

    panel = panel_text()
    own = re.search(r"const SELECTS_OWN = \[([^\]]*)\]", panel).group(1)
    assert "RESOLUTION" in own and "HOUSE_STYLE" in own
    assert "SELECTS_OWN.includes(entityId)" in panel
    # v0.65.1: an energy statistics box with nothing through it is greyed.
    assert '${empty ? " empty" : ""}' in panel and ".flow-node.empty" in panel


def test_a_finger_drag_reads_the_chart():
    """v0.65.3: a touch pointer dragged along the chart moves the readout."""
    from pathlib import Path

    panel = panel_text()
    assert 'querySelectorAll(".np-chart").forEach' in panel
    assert 'chart.addEventListener("pointermove", follow)' in panel
    assert "touch-action: pan-y" in panel
