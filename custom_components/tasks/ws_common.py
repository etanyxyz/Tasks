"""Shared helpers for the Tasks WebSocket commands."""
from __future__ import annotations

from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util

from .const import DOMAIN, SIGNAL_UPDATED
from .store import TasksStore

Msg = dict[str, Any]


def get_store(hass: HomeAssistant) -> TasksStore:
    """Return the loaded store, or a WS-visible error when not set up."""
    store = hass.data.get(DOMAIN)
    if store is None:
        raise HomeAssistantError("Tasks is not set up")
    return store


async def commit(hass: HomeAssistant, store: TasksStore) -> None:
    """Persist a mutation and notify listeners (panel + todo entities)."""
    await store.async_save()
    async_dispatcher_send(hass, SIGNAL_UPDATED)


async def async_users(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Return active HA users as {id, name} for owner pickers."""
    users = await hass.auth.async_get_users()
    return [
        {"id": user.id, "name": user.name}
        for user in users
        if user.is_active and not user.system_generated
    ]


async def build_state(hass: HomeAssistant, store: TasksStore) -> dict[str, Any]:
    """The full panel state: lists, tasks, settings, users, server time."""
    return {
        "lists": store.lists(),
        "tasks": store.tasks(),
        "settings": store.settings(),
        "users": await async_users(hass),
        "server_now": dt_util.utcnow().isoformat(),
    }


def send_state(
    connection: websocket_api.connection.ActiveConnection,
    msg_id: int,
    state: dict[str, Any],
) -> None:
    """Push a state event on a subscription."""
    connection.send_message(websocket_api.event_message(msg_id, state))
