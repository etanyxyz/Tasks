"""WebSocket commands for list management."""
from __future__ import annotations

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv

from .ws_common import commit, get_store


@websocket_api.websocket_command(
    {
        vol.Required("type"): "tasks/lists/add",
        vol.Required("name"): cv.string,
        vol.Optional("icon", default="mdi:format-list-checks"): vol.Any(cv.string, None),
    }
)
@websocket_api.async_response
async def ws_lists_add(hass: HomeAssistant, connection, msg) -> None:
    """Create a list."""
    store = get_store(hass)
    try:
        entry = store.add_list(msg["name"], msg["icon"] or "mdi:format-list-checks")
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_format", str(err))
        return
    await commit(hass, store)
    connection.send_result(msg["id"], {"list": entry})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "tasks/lists/update",
        vol.Required("list_id"): cv.string,
        vol.Optional("name"): cv.string,
        vol.Optional("icon"): vol.Any(cv.string, None),
    }
)
@websocket_api.async_response
async def ws_lists_update(hass: HomeAssistant, connection, msg) -> None:
    """Rename / re-icon a list."""
    store = get_store(hass)
    try:
        entry = store.update_list(msg["list_id"], msg.get("name"), msg.get("icon"))
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_format", str(err))
        return
    await commit(hass, store)
    connection.send_result(msg["id"], {"list": entry})


@websocket_api.websocket_command(
    {vol.Required("type"): "tasks/lists/delete", vol.Required("list_id"): cv.string}
)
@websocket_api.async_response
async def ws_lists_delete(hass: HomeAssistant, connection, msg) -> None:
    """Delete a list and its tasks."""
    store = get_store(hass)
    try:
        store.delete_list(msg["list_id"])
    except ValueError as err:
        connection.send_error(msg["id"], "not_found", str(err))
        return
    await commit(hass, store)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {vol.Required("type"): "tasks/lists/reorder", vol.Required("ids"): [cv.string]}
)
@websocket_api.async_response
async def ws_lists_reorder(hass: HomeAssistant, connection, msg) -> None:
    """Set list display order."""
    store = get_store(hass)
    try:
        store.reorder_lists(msg["ids"])
    except ValueError as err:
        connection.send_error(msg["id"], "not_found", str(err))
        return
    await commit(hass, store)
    connection.send_result(msg["id"])


def register(hass: HomeAssistant) -> None:
    """Register the list commands."""
    for command in (ws_lists_add, ws_lists_update, ws_lists_delete, ws_lists_reorder):
        websocket_api.async_register_command(hass, command)
