"""Live activities on the phone's lock screen (pure, v0.101.0)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from custom_components.powerpilot.live_activity import (
    BATTERY_TAG,
    KIND_BATTERY_GRID,
    KIND_BATTERY_SELL,
    KIND_CHARGING,
    KIND_ECO,
    KIND_WAITING,
    LIVE_SETTINGS,
    MIN_UPDATE_S,
    RESTART_COOLDOWN_S,
    BatteryLive,
    ChargerLive,
    EcoLive,
    LivePhone,
    battery_card,
    battery_flow,
    cards,
    charger_card,
    eco_card,
    payload,
    tracker_of,
)

TZ = timezone(timedelta(hours=1))
NOW = datetime(2026, 12, 21, 1, 43, tzinfo=TZ)
READY = datetime(2026, 12, 21, 5, 30, tzinfo=TZ)
PLAN = [datetime(2026, 12, 21, h, tzinfo=TZ) for h in (1, 2, 3, 4)]
ON = dict(LIVE_SETTINGS)


def _charger(**kw):
    base = dict(slug="garage", name="Garage", charging=True, connected=True, car="EX90",
                power_w=7200, soc=54, target=80, deadline=READY, planned=PLAN, price=0.41)
    base.update(kw)
    return ChargerLive(**base)


def test_charging_card_in_swedish():
    card = charger_card(_charger(), NOW, ON, "sv")
    assert card.kind == KIND_CHARGING and card.tag == "powerpilot_garage"
    assert card.title == "EX90 laddar"
    assert card.message == "7,2 kW · 54 % → 80 % · klar 05:30 · Laddplan 01–05 · 0,41 kr/kWh"
    assert card.critical == "54 %" and card.progress == 54 and card.when == READY


def test_charging_card_in_english_without_car():
    card = charger_card(_charger(car=None, price=None, planned=[]), NOW, ON, "en")
    assert card.title == "Garage charging"
    assert card.message == "7.2 kW · 54 % → 80 % · ready 05:30"


def test_waiting_only_when_turned_on():
    late = [datetime(2026, 12, 21, h, tzinfo=TZ) for h in (1, 2)]
    evening = datetime(2026, 12, 20, 22, 15, tzinfo=TZ)
    c = _charger(charging=False, planned=late)
    assert charger_card(c, evening, ON, "sv") is None
    card = charger_card(c, evening, {**ON, "live_charging_waiting": True}, "sv")
    assert card.kind == KIND_WAITING and card.title == "EX90 väntar på laddplanen"
    assert card.critical == "01:00" and card.when == late[0]
    assert "Laddar 01–03" in card.message
    # Not plugged in, or charging off: no card.
    assert charger_card(_charger(charging=False, connected=False), evening,
                        {**ON, "live_charging_waiting": True}, "sv") is None
    assert charger_card(_charger(), NOW, {**ON, "live_charging": False}, "sv") is None


def test_battery_flow_splits_solar_and_battery():
    # Discharging 5 kW, house 0.2 kW, no sun: 4.8 kW sold from the battery.
    assert battery_flow(BatteryLive(battery_w=-5000, grid_w=-4800, house_w=200)) == (4800, 0)
    # The sun covers the house and part of the export.
    sold, _ = battery_flow(BatteryLive(battery_w=-3000, grid_w=-4000, solar_w=2000, house_w=1000))
    assert sold == 3000
    # Charging 5 kW, the sun gives 1 kW over the house: 4 kW from the grid.
    assert battery_flow(BatteryLive(battery_w=5000, grid_w=4500, solar_w=1500, house_w=500)) == (0, 4000)
    # Charging from the sun only.
    assert battery_flow(BatteryLive(battery_w=2000, grid_w=-500, solar_w=3000, house_w=500)) == (0, 0)


def test_battery_card_selling_and_hold():
    until = datetime(2026, 12, 20, 19, tzinfo=TZ)
    b = BatteryLive(battery_w=-5000, grid_w=-4800, house_w=200, soc=78,
                    plan_action="sell", plan_until=until, sell_price=2.86)
    card = battery_card(b, ON, "sv")
    assert card.kind == KIND_BATTERY_SELL and card.tag == BATTERY_TAG
    assert card.title == "Batteriet säljer"
    assert card.message == "4,8 kW till nätet · 2,86 kr/kWh · Enligt planen till 19:00"
    assert card.when == until and card.critical == "78 %"
    # 200 W: not enough to start, enough to keep showing.
    low = BatteryLive(battery_w=-400, grid_w=-200, house_w=200, soc=60)
    assert battery_card(low, ON, "sv") is None
    assert battery_card(low, ON, "sv", showing=KIND_BATTERY_SELL) is not None
    # The plan rests: no end time.
    assert "planen" not in battery_card(BatteryLive(battery_w=-5000, grid_w=-4800, house_w=200,
                                                    plan_action="idle", plan_until=until), ON, "sv").message
    assert battery_card(b, {**ON, "live_battery": False}, "sv") is None


def test_battery_card_grid_charging():
    b = BatteryLive(battery_w=5000, grid_w=5600, house_w=600, soc=35, plan_action="charge",
                    plan_until=datetime(2026, 12, 21, 4, tzinfo=TZ), buy_price=0.38)
    card = battery_card(b, ON, "en")
    assert card.kind == KIND_BATTERY_GRID and card.title == "Battery charging from the grid"
    assert card.message == "5.0 kW · 0.38 kr/kWh · As planned until 04:00"


def test_eco_card_only_in_control_and_turned_on():
    now = datetime(2026, 12, 20, 17, 33, tzinfo=TZ)
    hours = [datetime(2026, 12, 20, h, tzinfo=TZ) for h in (17, 18)]
    e = EcoLive(slug="vp", name="Värmepumpen", on=True, hours=hours, now=now, price=2.93)
    assert eco_card(e, ON, "sv") is None
    card = eco_card(e, {**ON, "live_heat_pump_eco": True}, "sv")
    assert card.kind == KIND_ECO and card.title == "Värmepumpen kör Eco"
    assert card.message == "Eco 17–19 enligt planen · 2,93 kr/kWh"
    assert card.when == datetime(2026, 12, 20, 19, tzinfo=TZ)
    e.on = False
    assert eco_card(e, {**ON, "live_heat_pump_eco": True}, "sv") is None


def test_phone_starts_updates_and_clears():
    phone = LivePhone()
    first = charger_card(_charger(), NOW, ON, "sv")
    assert [(p.action, p.tag) for p in phone.step([first], 0, True, True)] == [("start", "powerpilot_garage")]
    # Same signature, a little more power: not before 5 min.
    more = charger_card(_charger(power_w=7400), NOW, ON, "sv")
    assert phone.step([more], 60, True, True) == []
    assert [p.action for p in phone.step([more], MIN_UPDATE_S + 1, True, True)] == ["update"]
    # A new target: pushed after 30 s.
    target = charger_card(_charger(power_w=7400, target=90), NOW, ON, "sv")
    assert phone.step([target], MIN_UPDATE_S + 10, True, True) == []
    assert [p.action for p in phone.step([target], MIN_UPDATE_S + 40, True, True)] == ["update"]
    # A short pause keeps the card, a long one clears it.
    assert phone.step([], 400, True, True) == []
    assert phone.step([target], 420, True, True) == []
    phone.step([], 500, True, True)
    assert [p.action for p in phone.step([], 600, True, True)] == ["clear"]
    # A new card for the same tag waits for the cooldown.
    assert phone.step([first], 610, True, True) == []
    assert [p.action for p in phone.step([first], 600 + RESTART_COOLDOWN_S, True, True)] == ["start"]


def test_phone_away_does_not_start_but_follows():
    phone = LivePhone()
    card = charger_card(_charger(), NOW, ON, "sv")
    assert phone.step([card], 0, False, True) == []
    assert [p.action for p in phone.step([card], 1, False, False)] == ["start"]
    # Already shown: the phone leaving does not stop the updates.
    soc = charger_card(_charger(soc=70), NOW, ON, "sv")
    assert [p.action for p in phone.step([soc], MIN_UPDATE_S + 2, False, True)] == ["update"]
    # Unknown tracker: counts as home.
    assert [p.action for p in LivePhone().step([card], 0, None, True)] == ["start"]
    assert [p.action for p in phone.clear_all(1000)] == ["clear"]


def test_payload_start_update_clear():
    card = charger_card(_charger(), NOW, ON, "sv")
    phone = LivePhone()
    start = payload(phone.step([card], 0, True, True)[0])
    assert start["title"] == "EX90 laddar"
    data = start["data"]
    assert data["tag"] == "powerpilot_garage" and data["live_update"] is True
    assert data["progress"] == 54 and data["progress_max"] == 100
    assert data["chronometer"] is True and data["when"] == int(READY.timestamp())
    assert data["critical_text"] == "54 %" and "silent" not in data
    upd = payload(phone.step([charger_card(_charger(soc=60), NOW, ON, "sv")], MIN_UPDATE_S, True, True)[0])
    assert upd["data"]["silent"] is True
    clear = payload(phone.clear_all(MIN_UPDATE_S + 1)[0])
    assert clear == {"message": "clear_notification", "data": {"tag": "powerpilot_garage"}}


def test_cards_and_tracker():
    b = BatteryLive(battery_w=-5000, grid_w=-4800, house_w=200)
    out = cards(NOW, [_charger()], b, [], ON, "sv")
    assert [c.kind for c in out] == [KIND_CHARGING, KIND_BATTERY_SELL]
    assert tracker_of("mobile_app_pixel_9") == "device_tracker.pixel_9"
    assert tracker_of("notify.mobile_app_iphone") == "device_tracker.iphone"
