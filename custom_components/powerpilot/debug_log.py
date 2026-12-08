"""Debug log to a file (v0.12.0, like EV Smart Charger's file logging).

When switched on, everything PowerPilot logs (debug and up) is also written
to ``<config>/powerpilot_logs/<YYYY-MM-DD>.log`` (v0.86.0; was
``custom_components/powerpilot/logs``, which an update through HACS
replaces with the integration's folder): one file per day,
the last ``KEEP_DAYS`` days are kept. Home Assistant's own log keeps its own
level, so it is not flooded. The file is written from a background thread
(``QueueListener``), never from the event loop.

Pure: only the standard library, so it is tested without Home Assistant.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
import logging
import logging.handlers
import os
import queue
import re
import threading

LOGGER_NAME = "custom_components.powerpilot"
KEEP_DAYS = 14
_NAME = re.compile(r"^(\d{4})-(\d{2})-(\d{2})\.log$")
_FORMAT = "%(asctime)s %(levelname)-7s [%(name)s] %(message)s"


def log_file_name(day: date) -> str:
    return f"{day.isoformat()}.log"


def old_log_files(names, today: date, keep_days: int = KEEP_DAYS) -> list[str]:
    """The day files older than ``keep_days`` days (other files are left)."""
    first_kept = today - timedelta(days=keep_days - 1)
    old = []
    for name in names:
        match = _NAME.match(name)
        if not match:
            continue
        try:
            day = date(int(match[1]), int(match[2]), int(match[3]))
        except ValueError:
            continue
        if day < first_kept:
            old.append(name)
    return sorted(old)


LOG_DIR_NAME = "powerpilot_logs"


def move_logs(old_dir: str, new_dir: str) -> int:
    """Move the day files from the folder before v0.86.0 to the new one
    (a file already there is left); the old folder is removed when empty.
    Returns how many files were moved."""
    try:
        names = os.listdir(old_dir)
    except OSError:
        return 0
    moved = 0
    for name in names:
        if not _NAME.match(name):
            continue
        target = os.path.join(new_dir, name)
        if os.path.exists(target):
            continue
        try:
            os.makedirs(new_dir, exist_ok=True)
            os.replace(os.path.join(old_dir, name), target)
            moved += 1
        except OSError:
            continue
    try:
        os.rmdir(old_dir)
    except OSError:
        pass
    return moved


class DailyFileHandler(logging.Handler):
    """Writes to ``<directory>/<YYYY-MM-DD>.log``, a new file each day."""

    def __init__(self, directory: str, keep_days: int = KEEP_DAYS, today=None) -> None:
        super().__init__(logging.DEBUG)
        self.directory = directory
        self.keep_days = keep_days
        self._today = today or (lambda: datetime.now().date())
        self._day: date | None = None
        self._stream = None
        self.setFormatter(logging.Formatter(_FORMAT))

    @property
    def path(self) -> str:
        return os.path.join(self.directory, log_file_name(self._today()))

    def _open(self, day: date) -> None:
        self._close_stream()
        os.makedirs(self.directory, exist_ok=True)
        self._stream = open(  # noqa: SIM115 - kept open until the next day
            os.path.join(self.directory, log_file_name(day)), "a", encoding="utf-8"
        )
        self._day = day
        for name in old_log_files(os.listdir(self.directory), day, self.keep_days):
            try:
                os.remove(os.path.join(self.directory, name))
            except OSError:
                pass

    def _close_stream(self) -> None:
        if self._stream is not None:
            self._stream.close()
            self._stream = None

    def emit(self, record: logging.LogRecord) -> None:
        try:
            day = self._today()
            if self._stream is None or day != self._day:
                self._open(day)
            self._stream.write(self.format(record) + "\n")
            self._stream.flush()
        except Exception:  # noqa: BLE001 - logging must never raise
            self.handleError(record)

    def close(self) -> None:
        self.acquire()
        try:
            self._close_stream()
        finally:
            self.release()
        super().close()


class _UpstreamHandler(logging.Handler):
    """Passes records on to the parent loggers' handlers (Home Assistant's
    log) at the level the package had before, while the package itself is
    lowered to DEBUG for the file."""

    def __init__(self, logger: logging.Logger, level: int) -> None:
        super().__init__(level)
        self._logger = logger

    def emit(self, record: logging.LogRecord) -> None:
        parent = self._logger.parent
        while parent is not None:
            for handler in parent.handlers:
                if record.levelno >= handler.level:
                    handler.handle(record)
            if not parent.propagate:
                break
            parent = parent.parent


class DebugLog:
    """Switches the debug file on and off for the whole package."""

    def __init__(self, logger_name: str = LOGGER_NAME) -> None:
        self._logger = logging.getLogger(logger_name)
        self._lock = threading.Lock()
        self._listener: logging.handlers.QueueListener | None = None
        self._queue_handler: logging.Handler | None = None
        self._upstream: logging.Handler | None = None
        self._file: DailyFileHandler | None = None
        self._saved_level = logging.NOTSET
        self._saved_propagate = True

    @property
    def enabled(self) -> bool:
        return self._listener is not None

    @property
    def path(self) -> str | None:
        return self._file.path if self._file is not None else None

    def enable(self, directory: str) -> bool:
        """True when it was switched on now (False: already on)."""
        with self._lock:
            if self._listener is not None:
                return False
            self._file = DailyFileHandler(directory)
            records: queue.SimpleQueue = queue.SimpleQueue()
            self._listener = logging.handlers.QueueListener(records, self._file)
            self._queue_handler = logging.handlers.QueueHandler(records)
            self._saved_level = self._logger.level
            self._saved_propagate = self._logger.propagate
            self._upstream = _UpstreamHandler(
                self._logger, self._logger.getEffectiveLevel()
            )
            self._listener.start()
            self._logger.addHandler(self._queue_handler)
            self._logger.addHandler(self._upstream)
            self._logger.propagate = False
            self._logger.setLevel(logging.DEBUG)
            return True

    def disable(self) -> bool:
        """True when it was switched off now (False: already off). Blocks
        until the queued lines are written (run it in an executor)."""
        with self._lock:
            if self._listener is None:
                return False
            self._logger.removeHandler(self._queue_handler)
            self._logger.removeHandler(self._upstream)
            self._logger.setLevel(self._saved_level)
            self._logger.propagate = self._saved_propagate
            self._listener.stop()
            self._file.close()
            self._listener = None
            self._queue_handler = None
            self._upstream = None
            self._file = None
            return True


# One debug file for the whole integration.
DEBUG_LOG = DebugLog()
