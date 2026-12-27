"""PowerPilot's data files in Home Assistant's storage (v0.86.0).

``async_open`` opens a file under its fixed name (``data_files.store_key``)
and, the first time, adopts the file an earlier config entry left
(``data_files.pick_legacy``): it is saved under the new name and the old one
removed. ``PowerPilotStore`` brings older files up to date
(``data_files.migrate``) and keeps a copy of a file it cannot read or that
a newer PowerPilot wrote, before anything is written over it.

Nothing here is removed when the integration is removed: a later entry
adopts it. Settings → Delete history deletes the history itself.
"""
from __future__ import annotations

import inspect
import logging
import os
import shutil

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .data_files import (
    VERSIONS,
    NewerFile,
    backup_name,
    legacy_key,
    migrate,
    other_legacy,
    pick_legacy,
    store_key,
)

_LOGGER = logging.getLogger(__name__)
# Newer Home Assistant refuses a file of a newer version before
# ``_async_migrate_func`` is asked; this lets it through to there.
_READ_NEWER = (
    {"max_readable_version": 10**6}
    if "max_readable_version" in inspect.signature(Store.__init__).parameters
    else {}
)


def _storage_files(directory: str) -> dict[str, float]:
    """Names in ``.storage`` with their modification times."""
    try:
        names = os.listdir(directory)
    except OSError:
        return {}
    out = {}
    for name in names:
        try:
            out[name] = os.path.getmtime(os.path.join(directory, name))
        except OSError:
            continue
    return out


def _copy(path: str, target: str) -> bool:
    try:
        shutil.copy2(path, target)
    except OSError:
        return False
    return True


class PowerPilotStore(Store):
    """A PowerPilot data file with its kind's version and migrations."""

    def __init__(self, hass: HomeAssistant, kind: str, key: str) -> None:
        super().__init__(hass, VERSIONS[kind], key, **_READ_NEWER)
        self.kind = kind

    async def async_keep_copy(self, tag) -> str | None:
        """Copy the file as it is on disk (``data_files.backup_name``)."""
        target = os.path.join(os.path.dirname(self.path), backup_name(self.key, tag))
        if not os.path.exists(self.path):
            return None
        done = await self.hass.async_add_executor_job(_copy, self.path, target)
        return target if done else None

    async def _async_migrate_func(self, old_major_version, old_minor_version, old_data):
        try:
            return migrate(self.kind, old_major_version, old_data)
        except NewerFile:
            # Read as it is (unknown keys are ignored); the copy keeps what
            # this version will not write back.
            kept = await self.async_keep_copy(old_major_version)
            _LOGGER.warning(
                "%s was written by a newer PowerPilot (version %s); read as it is, "
                "a copy is kept in %s",
                self.key, old_major_version, kept,
            )
            return old_data


async def _async_load(store: PowerPilotStore):
    try:
        return await store.async_load()
    except Exception:  # noqa: BLE001 - a broken file is a fresh start, kept aside
        kept = await store.async_keep_copy("broken")
        _LOGGER.exception("Reading %s failed; a copy is kept in %s", store.key, kept)
        return None


def new_store(hass: HomeAssistant, kind: str) -> PowerPilotStore:
    """The kind's store under its fixed name (nothing read yet)."""
    return PowerPilotStore(hass, kind, store_key(kind))


async def async_open(store: PowerPilotStore, entry_id: str):
    """The store's data, None for a fresh start; the first time, the file an
    earlier config entry left is adopted: this entry's own (an update from
    v0.85.0 or older), else the newest one in ``.storage`` (the integration
    removed and added again)."""
    hass, kind = store.hass, store.kind
    data = await _async_load(store)
    if data is not None:
        return data
    own = legacy_key(kind, entry_id)
    name, data = own, await _async_load(PowerPilotStore(hass, kind, own))
    files: dict[str, float] = {}
    if data is None:
        files = await hass.async_add_executor_job(
            _storage_files, hass.config.path(".storage")
        )
        files.pop(own, None)
        name = pick_legacy(files, kind, entry_id)
        if name is not None:
            data = await _async_load(PowerPilotStore(hass, kind, name))
    if data is not None and name is not None:
        await store.async_save(data)
        await PowerPilotStore(hass, kind, name).async_remove()
        _LOGGER.info("Adopted %s as %s", name, store.key)
    others = other_legacy(files, kind, name)
    if others:
        _LOGGER.info("Older PowerPilot files left alone: %s", ", ".join(others))
    return data
