"""PowerPilot's own data files (v0.86.0): names, adoption and versions.

What PowerPilot learns and counts lives in Home Assistant's storage
(``.storage``). Up to v0.85.0 each file carried the config entry's id in
its name (``powerpilot.<entry id>.history``), so removing the integration
and adding it again started over: the old files stayed on disk, but the new
entry looked for other names. Since v0.86.0 the files have fixed names
(PowerPilot allows one entry), a new entry adopts the newest file left by an
earlier one, and nothing is deleted when the integration is removed.

Each file has a version. ``migrate`` brings an older file up to the version
this code writes, step by step. A file written by a newer PowerPilot (after
a downgrade) is read as it is, since every loader ignores keys it does not
know, and the caller keeps a copy of it first, so going back up loses
nothing.

Pure: only the standard library, so it is tested without Home Assistant.
"""
from __future__ import annotations

import re
from typing import Callable

from .day_history import DAY_LOG_VERSION
from .history import HISTORY_VERSION

DOMAIN = "powerpilot"

# The kinds of file and the version this code writes.
HISTORY = "history"
DAYS = "days"
VERSIONS = {HISTORY: HISTORY_VERSION, DAYS: DAY_LOG_VERSION}

# Steps from one version to the next, per kind: MIGRATIONS[kind][n] turns a
# version n file into a version n + 1 file. Empty while every file is still
# at its first version; a change of a file's layout adds a step here and
# raises its version above.
MIGRATIONS: dict[str, dict[int, Callable[[dict], dict]]] = {HISTORY: {}, DAYS: {}}


def store_key(kind: str) -> str:
    """The file's name in ``.storage`` since v0.86.0."""
    return f"{DOMAIN}.{kind}"


def legacy_key(kind: str, entry_id: str) -> str:
    """The file's name up to v0.85.0, with the config entry's id."""
    return f"{DOMAIN}.{entry_id}.{kind}"


def _legacy_pattern(kind: str) -> re.Pattern:
    return re.compile(rf"^{re.escape(DOMAIN)}\.([^.]+)\.{re.escape(kind)}$")


def pick_legacy(files: dict[str, float], kind: str, entry_id: str) -> str | None:
    """The old file to adopt: this entry's own, else the newest one an
    earlier entry left (``files`` maps a name in ``.storage`` to its
    modification time). None when there is none."""
    own = legacy_key(kind, entry_id)
    if own in files:
        return own
    pattern = _legacy_pattern(kind)
    found = [(mtime, name) for name, mtime in files.items() if pattern.match(name)]
    if not found:
        return None
    return max(found)[1]


def other_legacy(files, kind: str, picked: str | None) -> list[str]:
    """Old files of this kind that were not adopted (left alone, logged)."""
    pattern = _legacy_pattern(kind)
    return sorted(n for n in files if pattern.match(n) and n != picked)


class NewerFile(Exception):
    """The file was written by a newer PowerPilot."""


def migrate(kind: str, version: int, data):
    """Bring ``data`` of ``version`` up to ``VERSIONS[kind]``.

    Raises ``NewerFile`` for a file from a newer version: the caller keeps
    a copy and reads it as it is. A missing step leaves the data as it is
    (a layout that did not change)."""
    current = VERSIONS[kind]
    if version > current:
        raise NewerFile(f"{kind} version {version} is newer than {current}")
    steps = MIGRATIONS.get(kind, {})
    while version < current:
        step = steps.get(version)
        if step is not None and isinstance(data, dict):
            data = step(data)
        version += 1
    return data


def backup_name(key: str, tag) -> str:
    """Where a newer (``tag`` = its version) or unreadable (``tag`` =
    "broken") file is copied before it is written over."""
    tag = f"v{tag}" if isinstance(tag, int) else str(tag)
    return f"{key}.{tag}.bak"
