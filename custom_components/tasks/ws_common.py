"""Shared helpers for the Tasks WebSocket commands."""
from __future__ import annotations

import re
from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util

from .const import DOMAIN, SIGNAL_UPDATED, VERSION
from .store import TasksStore

Msg = dict[str, Any]


def get_store(hass: HomeAssistant) -> TasksStore:
    """Return the loaded store, or a WS-visible error when not set up."""
    store = hass.data.get(DOMAIN)
    if store is None:
        raise HomeAssistantError("Tasks is not set up")
    return store


def hidden_users(store: TasksStore) -> set[str]:
    """User ids hidden in the app (Settings → People)."""
    return set(store.settings().get("hidden_users", []))


async def commit(hass: HomeAssistant, store: TasksStore) -> None:
    """Persist a mutation and notify listeners (panel + todo entities)."""
    await store.async_save()
    async_dispatcher_send(hass, SIGNAL_UPDATED)


async def all_users(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Return all active human HA users as {id, name} (unfiltered)."""
    users = await hass.auth.async_get_users()
    return [
        {"id": user.id, "name": user.name}
        for user in users
        if user.is_active and not user.system_generated
    ]


async def async_users(hass: HomeAssistant, store: TasksStore) -> list[dict[str, Any]]:
    """Return the HA users shown in the app, as {id, name} for owner pickers.

    Users hidden in Settings → People are excluded, so they disappear from
    pickers, quick-add matching, stats and digests everywhere at once.
    """
    hidden = hidden_users(store)
    return [u for u in await all_users(hass) if u["id"] not in hidden]


async def build_state(hass: HomeAssistant, store: TasksStore) -> dict[str, Any]:
    """The full panel state: lists, tasks, settings, users, server time."""
    return {
        "lists": store.lists(),
        "tasks": store.tasks(),
        "settings": store.settings(),
        "users": await async_users(hass, store),
        # unfiltered, so the Settings → People card can re-show hidden users
        "all_users": await all_users(hass),
        "notify_devices": async_notify_devices(hass),
        "server_now": dt_util.utcnow().isoformat(),
        "version": VERSION,
    }


def async_notify_devices(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Companion-app notify entities, as {id, name} for the panel and router.

    Detection is by entity-registry platform, not entity_id: users can (and
    do) rename `notify.mobile_app_*` entities, which would make a perfectly
    working phone invisible to a prefix check.
    """
    registry = er.async_get(hass)
    devices = []
    for entry in registry.entities.values():
        if entry.platform != "mobile_app" or entry.disabled_by:
            continue
        if entry.entity_id.split(".", 1)[0] != "notify":
            continue
        state = hass.states.get(entry.entity_id)
        name = entry.name or (state.attributes.get("friendly_name") if state else None)
        if not name and entry.device_id:
            dev = dr.async_get(hass).devices.get(entry.device_id)
            name = dev.name_by_user or dev.name if dev else None
        name = name or entry.original_name or entry.entity_id.split(".", 1)[1]
        name = re.sub(r"^mobile[_-]?app[_-]?|^mobile_app[_-]?|^companion[_-]?", "", name, flags=re.IGNORECASE)
        name = name.replace("_", " ").strip() or entry.entity_id
        devices.append({"id": entry.entity_id, "name": name})
    return devices


def send_state(
    connection: websocket_api.connection.ActiveConnection,
    msg_id: int,
    state: dict[str, Any],
) -> None:
    """Push a state event on a subscription."""
    connection.send_message(websocket_api.event_message(msg_id, state))
