"""Persistence and read access for the Tasks integration.

``TasksStore`` wraps ``homeassistant.helpers.storage.Store``. Mutating CRUD
helpers live in ``crud.py`` (mixed in via ``Crud``); they mutate the payload
only. Callers must ``await async_save()`` and fire the dispatcher signal
(see ``ws_common.commit``).
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import (
    DEFAULT_LISTS,
    DEFAULT_SETTINGS,
    STORAGE_KEY,
    STORAGE_VERSION,
    default_data,
)
from .crud import Crud
from .models import new_id, normalise_icon, now_iso

_LOGGER = logging.getLogger(__name__)


class TasksStore(Crud):
    """Load, save and expose the Tasks data."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Create the store wrapper."""
        self._hass = hass
        self._store = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._data: dict[str, Any] | None = None

    @property
    def data(self) -> dict[str, Any]:
        """Return the in-memory store payload."""
        if self._data is None:
            self._data = default_data()
        return self._data

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    async def async_load(self) -> None:
        """Load data from disk, seeding defaults on first run."""
        try:
            stored = await self._store.async_load()
        except Exception:  # noqa: BLE001 - a corrupt file must not break setup
            _LOGGER.warning("Could not load %s; starting with defaults", STORAGE_KEY)
            stored = None
        if stored is None:
            self._data = self._seed()
            await self.async_save()
        else:
            self._data = stored
            if self._migrate():
                await self.async_save()

    async def async_save(self) -> None:
        """Persist the in-memory payload to disk."""
        await self._store.async_save(self.data)

    def _seed(self) -> dict[str, Any]:
        """Build the first-run payload with the default lists."""
        data = default_data()
        for order, (name, icon) in enumerate(DEFAULT_LISTS):
            data["lists"].append(
                {
                    "id": new_id(),
                    "name": name,
                    "icon": icon,
                    "order": order,
                    "created_at": now_iso(),
                }
            )
        return data

    def _migrate(self) -> bool:
        """Upgrade older store payloads. Returns True when changed."""
        changed = False
        version = self._data.get("version", 0)
        if version > STORAGE_VERSION:
            _LOGGER.warning(
                "Store version %s is newer than supported %s; using as-is",
                version,
                STORAGE_VERSION,
            )
            return False
        # Future migrations go here (version ladder).
        if version < STORAGE_VERSION:
            self._data["version"] = STORAGE_VERSION
            changed = True
        # Repair icon values corrupted by the old searchIcons() bug, which
        # leaked "icon,keywords" pairs into stored data.
        for task in self._data.get("tasks", []):
            icon = task.get("icon")
            if icon and icon != normalise_icon(icon):
                task["icon"] = normalise_icon(icon)
                changed = True
        for lst in self._data.get("lists", []):
            icon = lst.get("icon")
            if icon and icon != normalise_icon(icon, "mdi:format-list-checks"):
                lst["icon"] = normalise_icon(icon, "mdi:format-list-checks")
                changed = True
        # Fill any settings keys added since the payload was written.
        settings = self._data.setdefault("settings", {})
        for key, value in DEFAULT_SETTINGS.items():
            if key not in settings:
                settings[key] = value
                changed = True
        self._data.setdefault("lists", [])
        self._data.setdefault("tasks", [])
        return changed

    # ------------------------------------------------------------------
    # Read access
    # ------------------------------------------------------------------

    def lists(self) -> list[dict[str, Any]]:
        """Return all lists in display order."""
        return sorted(self.data["lists"], key=lambda entry: entry.get("order", 0))

    def list(self, list_id: str) -> dict[str, Any] | None:
        """Return one list by id."""
        for entry in self.data["lists"]:
            if entry["id"] == list_id:
                return entry
        return None

    def list_by_name(self, name: str) -> dict[str, Any] | None:
        """Return one list by (case-insensitive) name."""
        wanted = " ".join(name.lower().split())
        for entry in self.data["lists"]:
            if " ".join(entry["name"].lower().split()) == wanted:
                return entry
        return None

    def tasks(self) -> list[dict[str, Any]]:
        """Return all tasks (open and completed)."""
        return self.data["tasks"]

    def task(self, task_id: str) -> dict[str, Any] | None:
        """Return one task by id."""
        for entry in self.data["tasks"]:
            if entry["id"] == task_id:
                return entry
        return None

    def settings(self) -> dict[str, Any]:
        """Return the current settings."""
        return self.data["settings"]
