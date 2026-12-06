"""HA services for Tasks (automations, scripts and Assist voice commands)."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .const import DOMAIN, PRIORITIES
from .quickadd import parse_quickadd
from .store import TasksStore
from .ws_common import async_users, commit

SERVICE_ADD_TASK = "add_task"
SERVICE_COMPLETE_TASK = "complete_task"
SERVICE_SNOOZE_TASK = "snooze_task"
SERVICE_LIST_TASKS = "list_tasks"

ADD_TASK_SCHEMA = vol.Schema(
    {
        vol.Optional("list"): cv.string,
        vol.Optional("title"): cv.string,
        vol.Optional("text"): cv.string,
        vol.Optional("due_date"): cv.string,
        vol.Optional("due_time"): cv.string,
        vol.Optional("owner"): cv.string,
        vol.Optional("priority"): vol.In(PRIORITIES),
        vol.Optional("icon"): cv.string,
        vol.Optional("notes"): cv.string,
    }
)
COMPLETE_TASK_SCHEMA = vol.Schema(
    {vol.Required("task"): cv.string, vol.Optional("list"): cv.string}
)
SNOOZE_TASK_SCHEMA = vol.Schema(
    {
        vol.Required("task"): cv.string,
        vol.Optional("minutes", default=60): vol.All(vol.Coerce(int), vol.Range(min=1)),
    }
)
LIST_TASKS_SCHEMA = vol.Schema(
    {
        vol.Optional("filter", default="today"): vol.In(["all", "today", "overdue"]),
        vol.Optional("list"): cv.string,
    }
)


def _store(hass: HomeAssistant) -> TasksStore:
    store = hass.data.get(DOMAIN)
    if store is None:
        raise HomeAssistantError("Tasks is not set up")
    return store


def _resolve_list(store: TasksStore, name: str | None) -> dict[str, Any]:
    if name:
        entry = store.list_by_name(name)
        if entry is None:
            raise HomeAssistantError(f"unknown list: {name}")
        return entry
    lists = store.lists()
    if not lists:
        raise HomeAssistantError("no lists exist")
    return lists[0]


def _resolve_task(store: TasksStore, ref: str, list_name: str | None) -> dict[str, Any]:
    """Resolve a task by uid or (case-insensitive) title."""
    task = store.task(ref)
    if task is not None:
        return task
    wanted = " ".join(ref.lower().split())
    candidates = [
        task
        for task in store.tasks()
        if task["status"] == "open"
        and " ".join(task["title"].lower().split()) == wanted
        and (not list_name or store.list(task["list_id"])["name"].lower() == list_name.lower())
    ]
    if not candidates:
        raise HomeAssistantError(f"no open task matching: {ref}")
    if len(candidates) > 1:
        raise HomeAssistantError(f"multiple tasks match '{ref}'; use the task id")
    return candidates[0]


async def _async_add_task(call: ServiceCall) -> None:
    """Handle ``tasks.add_task``."""
    hass = call.hass
    store = _store(hass)
    data = call.data
    fields: dict[str, Any] = {}
    title = data.get("title")
    list_entry = None
    if data.get("list"):
        list_entry = _resolve_list(store, data["list"])
    if data.get("text"):
        parsed = parse_quickadd(hass, data["text"], await async_users(hass, store), store.lists())
        title = parsed["title"]
        if list_entry is None and parsed["list_id"]:
            list_entry = store.list(parsed["list_id"])
        for key in ("owners", "tags", "priority", "due_date", "due_time"):
            if parsed[key]:
                fields[key] = parsed[key]
    if not title:
        raise HomeAssistantError("provide title or text")
    if list_entry is None:
        list_entry = _resolve_list(store, None)
    for key in ("due_date", "due_time", "priority", "icon", "notes"):
        if data.get(key):
            fields[key] = data[key]
    if data.get("owner"):
        users = await async_users(hass, store)
        wanted = data["owner"].lower()
        match = next(
            (user for user in users if user["name"].lower() == wanted), None
        ) or next(
            (user for user in users if user["name"].lower().startswith(wanted)), None
        )
        if match is None:
            raise HomeAssistantError(f"unknown owner: {data['owner']}")
        fields["owners"] = [match["id"]]
    if fields.get("due_date") and "reminders" not in fields:
        fields["reminders"] = list(store.settings().get("default_reminders", []))
    try:
        store.add_task(list_entry["id"], title, **fields)
    except ValueError as err:
        raise HomeAssistantError(str(err)) from err
    await commit(hass, store)


async def _async_complete_task(call: ServiceCall) -> None:
    """Handle ``tasks.complete_task``."""
    hass = call.hass
    store = _store(hass)
    task = _resolve_task(store, call.data["task"], call.data.get("list"))
    store.set_completed(task["id"], True, call.context.user_id)
    await commit(hass, store)


async def _async_snooze_task(call: ServiceCall) -> None:
    """Handle ``tasks.snooze_task``."""
    hass = call.hass
    store = _store(hass)
    task = _resolve_task(store, call.data["task"], None)
    from datetime import timedelta

    until = dt_util.utcnow() + timedelta(minutes=call.data["minutes"])
    try:
        store.snooze(task["id"], until.isoformat())
    except ValueError as err:
        raise HomeAssistantError(str(err)) from err
    await commit(hass, store)


async def _async_list_tasks(call: ServiceCall) -> dict[str, Any]:
    """Handle ``tasks.list_tasks`` (response service for Assist)."""
    hass = call.hass
    store = _store(hass)
    today = dt_util.now().date().isoformat()
    users = {user["id"]: user["name"] for user in await async_users(hass, store)}
    wanted_filter = call.data["filter"]
    list_name = call.data.get("list")
    result = []
    for task in store.tasks():
        if task["status"] != "open":
            continue
        if list_name:
            entry = store.list(task["list_id"])
            if entry is None or entry["name"].lower() != list_name.lower():
                continue
        due = task.get("due_date")
        if wanted_filter == "today" and due != today:
            continue
        if wanted_filter == "overdue" and (not due or due >= today):
            continue
        result.append(
            {
                "id": task["id"],
                "title": task["title"],
                "list": store.list(task["list_id"])["name"],
                "due_date": due,
                "due_time": task.get("due_time"),
                "priority": task.get("priority", "normal"),
                "owners": [users.get(uid, uid) for uid in task.get("owners", [])],
            }
        )
    result.sort(key=lambda item: (item["due_date"] or "9999", item["title"]))
    return {"tasks": result}


def async_register_services(hass: HomeAssistant) -> None:
    """Register all Tasks services."""
    hass.services.async_register(DOMAIN, SERVICE_ADD_TASK, _async_add_task, schema=ADD_TASK_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_COMPLETE_TASK, _async_complete_task, schema=COMPLETE_TASK_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_SNOOZE_TASK, _async_snooze_task, schema=SNOOZE_TASK_SCHEMA)
    hass.services.async_register(
        DOMAIN, SERVICE_LIST_TASKS, _async_list_tasks,
        schema=LIST_TASKS_SCHEMA, supports_response=SupportsResponse.ONLY,
    )


def async_unregister_services(hass: HomeAssistant) -> None:
    """Remove all Tasks services."""
    for service in (SERVICE_ADD_TASK, SERVICE_COMPLETE_TASK, SERVICE_SNOOZE_TASK, SERVICE_LIST_TASKS):
        hass.services.async_remove(DOMAIN, service)
