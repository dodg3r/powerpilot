"""What keeps failing is logged once, then once an hour (v0.92.0)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.powerpilot.const import CONF_GRID_POWER, DOMAIN
from custom_components.powerpilot.problems import REPEAT_SECONDS, ProblemLog, error_text

T0 = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


def test_first_failure_then_once_an_hour():
    log = ProblemLog()
    assert log.failed("ev", ValueError("bad"), T0) == "first"
    assert log.failed("ev", ValueError("bad"), T0 + timedelta(seconds=2)) is None
    assert log.failed("ev", ValueError("bad"), T0 + timedelta(seconds=REPEAT_SECONDS)) == "repeat"
    assert log.failed("ev", ValueError("bad"), T0 + timedelta(seconds=REPEAT_SECONDS + 2)) is None
    [active] = log.active()
    assert active["area"] == "ev" and active["count"] == 4
    assert active["error"] == "ValueError: bad"
    assert active["since"] == T0.isoformat()


def test_another_error_is_logged_in_full_and_ok_clears():
    log = ProblemLog()
    log.failed("plan", ValueError("a"), T0)
    assert log.failed("plan", KeyError("b"), T0 + timedelta(seconds=5)) == "first"
    log.failed("eco", RuntimeError(), T0 + timedelta(seconds=6))
    assert [p["area"] for p in log.active()] == ["plan", "eco"]
    solved = log.ok("plan")
    assert solved is not None and solved.count == 2
    assert log.ok("plan") is None
    assert [p["area"] for p in log.active()] == ["eco"]


def test_error_text_is_short():
    assert error_text(RuntimeError()) == "RuntimeError"
    assert len(error_text(ValueError("x" * 1000))) == 300


async def test_hub_logs_a_failing_part_once(hass, caplog):
    hass.states.async_set("sensor.grid", "1000", {"unit_of_measurement": "W"})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
                            data={"name": "PowerPilot", CONF_GRID_POWER: "sensor.grid"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hub = hass.data[DOMAIN][entry.entry_id]
    original = hub._update_cars

    def broken():
        raise ValueError("car list broken")

    hub._update_cars = broken
    caplog.clear()
    with caplog.at_level(logging.DEBUG, logger="custom_components.powerpilot"):
        for _ in range(5):
            hub.refresh()
    errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(errors) == 1 and errors[0].exc_info is not None
    assert "Car selection failed" in errors[0].getMessage()
    [problem] = hub.problems.active()
    assert problem["area"] == "cars" and problem["count"] == 5
    # The rest of the refresh still ran: the listeners were told.
    assert hub.house_snapshot is not None

    hub._update_cars = original
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="custom_components.powerpilot"):
        hub.refresh()
    assert hub.problems.active() == []
    assert any("Works again after 5 failures" in r.getMessage() for r in caplog.records)
