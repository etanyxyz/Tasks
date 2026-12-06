"""WebSocket commands for task CRUD, completion, reorder and snooze."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .const import PRIORITIES
from .quickadd import parse_quickadd
from .ws_common import async_users, commit, get_store

# Shared optional task-field schema pieces (None clears a value).
_TASK_FIELD_SCHEMAS: dict[str, Any] = {
    vol.Optional("title"): cv.string,
    vol.Optional("list_id"): cv.string,
    vol.Optional("notes"): vol.Any(cv.string, None),
    vol.Optional("icon"): vol.Any(cv.string, None),
    vol.Optional("owners"): vol.Any([cv.string], None),
    vol.Optional("due_date"): vol.Any(cv.string, None),
    vol.Optional("due_time"): vol.Any(cv.string, None),
    vol.Optional("reminders"): vol.Any([vol.Coerce(int)], None),
    vol.Optional("recurrence"): vol.Any(dict, None),
    vol.Optional("priority"): vol.Any(vol.In(PRIORITIES), None),
    vol.Optional("tags"): vol.Any([cv.string], None),
    vol.Optional("subtasks"): vol.Any([dict], None),
}


def _fields(msg: dict[str, Any]) -> dict[str, Any]:
    """Extract the task fields present in a validated message."""
    keys = (
        "title", "list_id", "notes", "icon", "owners", "due_date", "due_time",
        "reminders", "recurrence", "priority", "tags", "subtasks",
    )
    return {key: msg[key] for key in keys if key in msg}


@websocket_api.websocket_command(
    {
        vol.Required("type"): "tasks/add",
        vol.Optional("list_id"): cv.string,
        vol.Optional("title"): cv.string,
        vol.Optional("text"): cv.string,
        **_TASK_FIELD_SCHEMAS,
    }
)
@websocket_api.async_response
async def ws_add(hass: HomeAssistant, connection, msg) -> None:
    """Add a task, optionally from a quick-add string."""
    store = get_store(hass)
    fields = _fields(msg)
    list_id = fields.pop("list_id", None)
    title = fields.pop("title", None)
    if msg.get("text"):
        parsed = parse_quickadd(
            hass, msg["text"], await async_users(hass, store), store.lists()
        )
        title = parsed["title"]
        list_id = list_id or parsed["list_id"]
        for key in ("owners", "tags", "priority", "due_date", "due_time"):
            if parsed[key] and not fields.get(key):
                fields[key] = parsed[key]
    if not list_id:
        lists = store.lists()
        if not lists:
            connection.send_error(msg["id"], "invalid_format", "no lists exist")
            return
        list_id = lists[0]["id"]
    if not title:
        connection.send_error(msg["id"], "invalid_format", "title must not be empty")
        return
    # New tasks with a due date inherit the default reminder offsets.
    if fields.get("due_date") and "reminders" not in fields:
        fields["reminders"] = list(store.settings().get("default_reminders", []))
    fields.setdefault("created_by", connection.user.id if connection.user else None)
    try:
        task = store.add_task(list_id, title, **fields)
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_format", str(err))
        return
    await commit(hass, store)
    connection.send_result(msg["id"], {"task": task})


@websocket_api.websocket_command(
    {vol.Required("type"): "tasks/update", vol.Required("task_id"): cv.string,
     **_TASK_FIELD_SCHEMAS}
)
@websocket_api.async_response
async def ws_update(hass: HomeAssistant, connection, msg) -> None:
    """Update task fields."""
    store = get_store(hass)
    fields = _fields(msg)
    try:
        task = store.update_task(msg["task_id"], **fields)
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_format", str(err))
        return
    await commit(hass, store)
    connection.send_result(msg["id"], {"task": task})


@websocket_api.websocket_command(
    {vol.Required("type"): "tasks/delete", vol.Required("ids"): [cv.string]}
)
@websocket_api.async_response
async def ws_delete(hass: HomeAssistant, connection, msg) -> None:
    """Delete tasks."""
    store = get_store(hass)
    store.delete_tasks(msg["ids"])
    await commit(hass, store)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "tasks/complete",
        vol.Required("task_id"): cv.string,
        vol.Required("completed"): bool,
    }
)
@websocket_api.async_response
async def ws_complete(hass: HomeAssistant, connection, msg) -> None:
    """Complete or reopen a task (recurrence spawns the next occurrence)."""
    store = get_store(hass)
    user_id = connection.user.id if connection.user else None
    try:
        task, spawned = store.set_completed(msg["task_id"], msg["completed"], user_id)
    except ValueError as err:
        connection.send_error(msg["id"], "not_found", str(err))
        return
    await commit(hass, store)
    connection.send_result(msg["id"], {"task": task, "spawned": spawned})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "tasks/reorder",
        vol.Required("list_id"): cv.string,
        vol.Required("ids"): [cv.string],
    }
)
@websocket_api.async_response
async def ws_reorder(hass: HomeAssistant, connection, msg) -> None:
    """Set the manual order of tasks in a list."""
    store = get_store(hass)
    try:
        store.reorder_tasks(msg["list_id"], msg["ids"])
    except ValueError as err:
        connection.send_error(msg["id"], "not_found", str(err))
        return
    await commit(hass, store)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "tasks/snooze",
        vol.Required("task_id"): cv.string,
        vol.Optional("minutes"): vol.Coerce(int),
        vol.Optional("until"): cv.string,
    }
)
@websocket_api.async_response
async def ws_snooze(hass: HomeAssistant, connection, msg) -> None:
    """Snooze reminders: by minutes from now, or until an ISO instant."""
    store = get_store(hass)
    if msg.get("until"):
        until_iso = msg["until"]
    else:
        minutes = msg.get("minutes", 60)
        until_iso = (dt_util.utcnow() + timedelta(minutes=minutes)).isoformat()
    try:
        task = store.snooze(msg["task_id"], until_iso)
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_format", str(err))
        return
    await commit(hass, store)
    connection.send_result(msg["id"], {"task": task})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "tasks/parse",
        vol.Required("text"): cv.string,
        vol.Optional("list_id"): vol.Any(cv.string, None),
    }
)
@websocket_api.async_response
async def ws_parse(hass: HomeAssistant, connection, msg) -> None:
    """Preview quick-add parsing without creating anything."""
    store = get_store(hass)
    parsed = parse_quickadd(hass, msg["text"], await async_users(hass, store), store.lists())
    connection.send_result(msg["id"], parsed)


def register(hass: HomeAssistant) -> None:
    """Register the task commands."""
    for command in (
        ws_add, ws_update, ws_delete, ws_complete, ws_reorder, ws_snooze, ws_parse
    ):
        websocket_api.async_register_command(hass, command)
