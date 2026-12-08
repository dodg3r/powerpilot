"""Debug log to a file (pure)."""
from __future__ import annotations

from datetime import date
import logging

from custom_components.powerpilot.debug_log import (
    DailyFileHandler,
    DebugLog,
    log_file_name,
    old_log_files,
)


def test_old_log_files():
    names = ["2026-11-26.log", "2026-11-13.log", "2026-11-12.log", "2026-01-01.log", "notes.txt", "2026-13-01.log"]
    assert old_log_files(names, date(2026, 11, 26), keep_days=14) == ["2026-01-01.log", "2026-11-12.log"]
    assert log_file_name(date(2026, 11, 26)) == "2026-11-26.log"


def test_daily_file_handler_rotates_and_cleans(tmp_path):
    day = {"value": date(2026, 11, 26)}
    (tmp_path / "2026-11-01.log").write_text("old\n")
    handler = DailyFileHandler(str(tmp_path), keep_days=14, today=lambda: day["value"])
    logger = logging.getLogger("powerpilot_test_rotate")
    logger.propagate = False
    logger.setLevel(logging.DEBUG)
    logger.addHandler(handler)
    try:
        logger.debug("first %s", 1)
        day["value"] = date(2026, 11, 27)
        logger.info("second")
    finally:
        logger.removeHandler(handler)
        handler.close()
    assert "first 1" in (tmp_path / "2026-11-26.log").read_text()
    assert "second" in (tmp_path / "2026-11-27.log").read_text()
    assert not (tmp_path / "2026-11-01.log").exists()


def test_debug_log_on_and_off(tmp_path):
    name = "powerpilot_test_debug"
    logger = logging.getLogger(name)
    logger.setLevel(logging.WARNING)
    log = DebugLog(name)
    assert log.enable(str(tmp_path)) is True
    assert log.enable(str(tmp_path)) is False
    assert log.enabled
    assert log.path.startswith(str(tmp_path))
    logging.getLogger(f"{name}.hub").debug("prices read")
    assert log.disable() is True
    assert log.disable() is False
    # The level and propagation are back as before.
    assert logger.level == logging.WARNING
    assert logger.propagate is True
    files = list(tmp_path.glob("*.log"))
    assert len(files) == 1
    assert "prices read" in files[0].read_text()


def test_move_logs_to_the_config_folder(tmp_path):
    """v0.86.0: the day files leave the integration's folder (an update
    through HACS replaces it)."""
    from custom_components.powerpilot.debug_log import move_logs

    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    (old / "2026-12-07.log").write_text("a")
    (old / "2026-12-08.log").write_text("b")
    new.mkdir()
    (new / "2026-12-08.log").write_text("kept")
    assert move_logs(str(old), str(new)) == 1
    assert (new / "2026-12-07.log").read_text() == "a"
    assert (new / "2026-12-08.log").read_text() == "kept"
    assert move_logs(str(tmp_path / "missing"), str(new)) == 0
