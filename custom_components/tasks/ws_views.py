"""WebSocket commands: state, live subscription, stats, settings."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util

from .const import DOMAIN, FILTER_IDS, REMINDER_CHOICES, SIGNAL_UPDATED
from .ws_common import async_users, build_state, commit, get_store, hidden_users, send_state


@websocket_api.websocket_command({vol.Required("type"): "tasks/state"})
@websocket_api.async_response
async def ws_state(hass: HomeAssistant, connection, msg) -> None:
    """One-shot full state."""
    store = get_store(hass)
    connection.send_result(msg["id"], await build_state(hass, store))


@websocket_api.websocket_command({vol.Required("type"): "tasks/subscribe"})
@websocket_api.async_response
async def ws_subscribe(hass: HomeAssistant, connection, msg) -> None:
    """Subscribe to live state pushes (every connected client stays in sync)."""
    store = get_store(hass)

    async def _push() -> None:
        send_state(connection, msg["id"], await build_state(hass, store))

    @callback
    def _on_signal() -> None:
        hass.async_create_task(_push(), f"{DOMAIN} state push")

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(
        hass, SIGNAL_UPDATED, _on_signal
    )
    connection.send_result(msg["id"])
    await _push()


@websocket_api.websocket_command({vol.Required("type"): "tasks/stats"})
@websocket_api.async_response
async def ws_stats(hass: HomeAssistant, connection, msg) -> None:
    """Completion stats: per-owner totals, streaks and an 8-week chart."""
    store = get_store(hass)
    connection.send_result(msg["id"], await build_stats(hass, store))


async def build_stats(hass: HomeAssistant, store) -> dict[str, Any]:
    """Compute stats from completed tasks.

    Users hidden in Settings → People are left out of the per-person rows
    (and the zero-seeded list); their completions still count toward the
    household totals and the weekly chart.
    """
    users = {user["id"]: user["name"] for user in await async_users(hass, store)}
    hidden = hidden_users(store)
    today = dt_util.now().date()
    per_user: dict[str, Any] = {
        uid: {"name": name, "total": 0, "last_7": 0, "last_30": 0,
              "streak": 0, "days": {}}
        for uid, name in users.items()
    }
    per_user["__unassigned__"] = {
        "name": "Unassigned", "total": 0, "last_7": 0, "last_30": 0,
        "streak": 0, "days": {},
    }
    weekly = [0] * 8
    week_start = today - timedelta(days=today.weekday())
    total_completed = 0
    for task in store.tasks():
        if task["status"] != "completed" or not task.get("completed_at"):
            continue
        moment = dt_util.parse_datetime(task["completed_at"])
        if moment is None:
            continue
        day = dt_util.as_local(moment).date()
        total_completed += 1
        age = (today - day).days
        week_index = (week_start - (day - timedelta(days=day.weekday()))).days // 7
        if 0 <= week_index < 8:
            weekly[7 - week_index] += 1
        uid = task.get("completed_by") or "__unassigned__"
        if uid in hidden:
            continue
        entry = per_user.setdefault(
            uid, {"name": users.get(uid, "Former user"), "total": 0, "last_7": 0,
                  "last_30": 0, "streak": 0, "days": {}}
        )
        entry["total"] += 1
        if age < 7:
            entry["last_7"] += 1
        if age < 30:
            entry["last_30"] += 1
        entry["days"][day.isoformat()] = entry["days"].get(day.isoformat(), 0) + 1
    for entry in per_user.values():
        entry["streak"] = _streak(entry["days"], today)
        entry["days"] = dict(sorted(entry["days"].items())[-60:])
    open_tasks = [task for task in store.tasks() if task["status"] == "open"]
    overdue = sum(
        1 for task in open_tasks
        if task.get("due_date") and task["due_date"] < today.isoformat()
    )
    return {
        "per_user": per_user,
        "weekly": weekly,
        "week_labels": [
            (week_start - timedelta(weeks=7 - index)).strftime("%d %b")
            for index in range(8)
        ],
        "total_completed": total_completed,
        "total_open": len(open_tasks),
        "overdue": overdue,
    }


def _streak(days: dict[str, int], today) -> int:
    """Consecutive days with >=1 completion, ending today or yesterday."""
    streak = 0
    day = today
    if day.isoformat() not in days:
        day = today - timedelta(days=1)
    while day.isoformat() in days:
        streak += 1
        day -= timedelta(days=1)
    return streak


@websocket_api.websocket_command(
    {
        vol.Required("type"): "tasks/settings/update",
        vol.Optional("default_reminders"): [vol.In(REMINDER_CHOICES)],
        vol.Optional("notify_devices"): {cv.string: cv.string},
        vol.Optional("hidden_users"): [cv.string],
        vol.Optional("default_filter"): vol.In(FILTER_IDS),
        vol.Optional("digest_enabled"): bool,
        vol.Optional("digest_time"): vol.Match(r"^([01]\d|2[0-3]):[0-5]\d$"),
        vol.Optional("history_retention_days"): vol.All(vol.Coerce(int), vol.Range(min=0)),
    }
)
@websocket_api.async_response
async def ws_settings_update(hass: HomeAssistant, connection, msg) -> None:
    """Update settings; prunes history when retention changes.

    ``default_filter`` is stored per calling user (Settings → Default
    filter), so each account opens the Tasks tab on its own filter.
    """
    store = get_store(hass)
    values = {
        key: msg[key]
        for key in (
            "default_reminders", "notify_devices", "hidden_users", "digest_enabled",
            "digest_time", "history_retention_days",
        )
        if key in msg
    }
    if "default_filter" in msg:
        user_id = connection.user.id if connection.user else None
        if user_id:
            filters = dict(store.settings().get("default_filters", {}))
            filters[user_id] = msg["default_filter"]
            values["default_filters"] = filters
    store.update_settings(values)
    store.prune_history(int(store.settings().get("history_retention_days", 0)))
    await commit(hass, store)
    connection.send_result(msg["id"], {"settings": store.settings()})


@websocket_api.websocket_command({vol.Required("type"): "tasks/notify_services"})
@websocket_api.async_response
async def ws_notify_services(hass: HomeAssistant, connection, msg) -> None:
    """List available notify services for the device-mapping settings UI."""
    services = hass.services.async_services().get("notify", {})
    connection.send_result(
        msg["id"],
        {"services": sorted(f"notify.{name}" for name in services)},
    )


def register(hass: HomeAssistant) -> None:
    """Register the view/settings commands."""
    for command in (
        ws_state, ws_subscribe, ws_stats, ws_settings_update, ws_notify_services
    ):
        websocket_api.async_register_command(hass, command)
