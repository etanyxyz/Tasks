"""The Tasks integration.

A shared, multi-user to-do list for Home Assistant: Python backend (store,
CRUD, reminders, notifications, WebSocket API, todo entities, services) and
a mobile-first custom panel. See PLAN.md in the repository root.
"""
from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components.frontend import async_remove_panel
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.panel_custom import async_register_panel
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.typing import ConfigType

from . import websocket_api
from .const import (
    DOMAIN,
    PANEL_MODULE_URL,
    PANEL_STATIC_URL,
    PANEL_URL_PATH,
    PANEL_WEBCOMPONENT,
)
from .reminders import ReminderManager
from .services import async_register_services, async_unregister_services
from .store import TasksStore

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.TODO]

PANEL_DIR = Path(__file__).parent / "frontend"
REMINDERS_KEY = f"{DOMAIN}_reminders"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up Tasks (no YAML configuration)."""
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Tasks from a config entry."""
    if DOMAIN in hass.data:
        return True

    store = TasksStore(hass)
    await store.async_load()
    pruned = store.prune_history(int(store.settings().get("history_retention_days", 0)))
    if pruned:
        await store.async_save()
    hass.data[DOMAIN] = store

    websocket_api.async_register(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    async_register_services(hass)

    # Serve the panel assets and register the sidebar panel.
    # Note: HA 2025.1 StaticPathConfig has no should_cache flag; cache
    # busting is done via the ?v=VERSION query on the module URLs instead.
    await hass.http.async_register_static_paths(
        [StaticPathConfig(url_path=PANEL_STATIC_URL, path=str(PANEL_DIR))]
    )
    await async_register_panel(
        hass,
        PANEL_URL_PATH,
        PANEL_WEBCOMPONENT,
        sidebar_title="Tasks",
        sidebar_icon="mdi:format-list-checks",
        module_url=PANEL_MODULE_URL,
        config={},
        require_admin=False,
    )

    manager = ReminderManager(hass, store)
    await manager.async_start()
    hass.data[REMINDERS_KEY] = manager

    _LOGGER.debug("Tasks set up (entry: %s)", entry.title)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    manager = hass.data.pop(REMINDERS_KEY, None)
    if manager is not None:
        manager.async_stop()
    async_remove_panel(hass, PANEL_URL_PATH)
    async_unregister_services(hass)
    # WebSocket commands stay registered (HA has no unregister API); every
    # handler resolves the store via get_store(), which returns a clean
    # "Tasks is not set up" error while unloaded.
    hass.data.pop(DOMAIN, None)
    return True
