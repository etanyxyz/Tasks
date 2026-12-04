"""Reminder scheduling and notifications for the Tasks integration.

- Every open task with a due date gets point-in-time trackers for its
  reminder offsets (minutes before due) and optional at-due alert.
- Snoozed tasks fire a single reminder at ``snoozed_until`` instead.
- Reminders are pushed to each owner's configured companion-app notify
  service with Done / Snooze action buttons; owners without a device (and
  unassigned tasks when nobody is mapped) fall back to persistent
  notifications so nothing is silently lost.
- An optional daily digest summarises each owner's tasks due today.

All timers are rebuilt from stored data on every commit and on startup, so
restarts never lose or duplicate reminders (past times are simply skipped).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_track_point_in_time, async_track_time_change
from homeassistant.util import dt as dt_util

from .const import (
    ACTION_DONE,
    ACTION_SNOOZE_1H,
    ACTION_SNOOZE_TOMORROW,
    DOMAIN,
    SIGNAL_UPDATED,
)
from .models import parse_due
from .store import TasksStore

_LOGGER = logging.getLogger(__name__)


def reminder_times(task: dict[str, Any], hass: HomeAssistant) -> list[datetime]:
    """Return the reminder instants for an open task (may be past)."""
    snoozed = task.get("snoozed_until")
    if snoozed:
        moment = dt_util.parse_datetime(snoozed)
        if moment is not None:
            return [dt_util.as_utc(moment)]
    due = parse_due(task, hass)
    if due is None:
        return []
    times = [due - timedelta(minutes=int(offset)) for offset in task.get("reminders", [])]
    return sorted(set(times))


class ReminderManager:
    """Owns all reminder timers, notification dispatch and digest."""

    def __init__(self, hass: HomeAssistant, store: TasksStore) -> None:
        """Create the manager."""
        self._hass = hass
        self._store = store
        self._unsubs: dict[str, list[Any]] = {}
        self._digest_unsub: Any = None
        self._listeners: list[Any] = []

    async def async_start(self) -> None:
        """Start listening for store updates and notification actions."""
        self._listeners.append(
            async_dispatcher_connect(self._hass, SIGNAL_UPDATED, self._on_updated)
        )
        self._listeners.append(
            self._hass.bus.async_listen(
                "mobile_app_notification_action", self._on_notification_action
            )
        )
        self.reschedule_all()

    @callback
    def async_stop(self) -> None:
        """Cancel every timer and listener."""
        for unsub in self._listeners:
            unsub()
        self._listeners.clear()
        for unsubs in self._unsubs.values():
            for unsub in unsubs:
                unsub()
        self._unsubs.clear()
        if self._digest_unsub is not None:
            self._digest_unsub()
            self._digest_unsub = None

    @callback
    def _on_updated(self) -> None:
        """Rebuild timers after any store mutation."""
        self.reschedule_all()

    @callback
    def reschedule_all(self) -> None:
        """(Re)create point-in-time trackers for all future reminders."""
        now = dt_util.utcnow()
        for unsubs in self._unsubs.values():
            for unsub in unsubs:
                unsub()
        self._unsubs.clear()
        for task in self._store.tasks():
            if task["status"] != "open":
                continue
            for when in reminder_times(task, self._hass):
                if when <= now:
                    continue
                task_id = task["id"]
                unsub = async_track_point_in_time(
                    self._hass, self._make_fire(task_id, when), when
                )
                self._unsubs.setdefault(task_id, []).append(unsub)
        self._setup_digest()

    def _make_fire(self, task_id: str, when: datetime):
        """Build the callback for one reminder instant."""

        @callback
        def _fire(_now: datetime) -> None:
            self._hass.async_create_task(
                self._async_fire(task_id, when), f"{DOMAIN} reminder {task_id}"
            )

        return _fire

    async def _async_fire(self, task_id: str, when: datetime) -> None:
        """Send the reminder notification for a task, if still relevant."""
        task = self._store.task(task_id)
        if task is None or task["status"] != "open":
            return
        # Skip if the task changed since this timer was created (a newer
        # timer set covers it) or the snooze was cleared/extended.
        if when not in reminder_times(task, self._hass):
            return
        due = parse_due(task, self._hass)
        snoozed = task.get("snoozed_until")
        if snoozed:
            message = f"Snoozed reminder: {task['title']}"
        elif due is not None:
            if when >= due:
                message = f"{task['title']} is due now"
            else:
                message = f"{task['title']} — due {_format_due(due)}"
        else:
            message = task["title"]
        await self._async_notify_task(task, "⏰ Task reminder", message, actions=True)

    # ------------------------------------------------------------------
    # Notification dispatch
    # ------------------------------------------------------------------

    def _target_users(self, task: dict[str, Any]) -> list[str]:
        """Users to notify: the owners, or everyone mapped when unassigned."""
        devices: dict[str, str] = self._store.settings().get("notify_devices", {})
        owners = task.get("owners") or []
        if owners:
            return owners
        return list(devices.keys())

    async def _async_notify_task(
        self, task: dict[str, Any], title: str, message: str, actions: bool
    ) -> None:
        """Notify every target user via their device, or persistent fallback."""
        devices: dict[str, str] = self._store.settings().get("notify_devices", {})
        targets = self._target_users(task)
        if not targets:
            await self._async_persistent(title, message, task["id"])
            return
        for user_id in targets:
            service = devices.get(user_id) or ""
            if service.startswith("notify."):
                try:
                    await self._hass.services.async_call(
                        "notify",
                        service.removeprefix("notify."),
                        self._notify_payload(task, title, message, actions),
                        blocking=True,
                    )
                    continue
                except Exception as err:  # noqa: BLE001 - notify must not break reminders
                    _LOGGER.warning("Tasks notify via %s failed: %s", service, err)
            await self._async_persistent(title, message, task["id"])

    def _notify_payload(
        self, task: dict[str, Any], title: str, message: str, actions: bool
    ) -> dict[str, Any]:
        """Build a mobile_app notify payload with action buttons."""
        uid = task["id"]
        data: dict[str, Any] = {
            "tag": f"tasks-{uid}",
            "url": f"/{DOMAIN}?task={uid}",
            "clickAction": f"/{DOMAIN}?task={uid}",
            "persistent": False,
        }
        if actions:
            data["actions"] = [
                {"action": f"{ACTION_DONE}{uid}", "title": "✅ Done"},
                {"action": f"{ACTION_SNOOZE_1H}{uid}", "title": "💤 Snooze 1h"},
                {"action": f"{ACTION_SNOOZE_TOMORROW}{uid}", "title": "🌅 Tomorrow"},
            ]
        return {"title": title, "message": message, "data": data}

    async def _async_persistent(self, title: str, message: str, uid: str) -> None:
        """Fallback: an in-HA persistent notification."""
        try:
            await self._hass.services.async_call(
                "persistent_notification",
                "create",
                {
                    "title": title,
                    "message": message,
                    "notification_id": f"{DOMAIN}_{uid}",
                },
                blocking=True,
            )
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Tasks persistent notification failed: %s", err)

    # ------------------------------------------------------------------
    # Notification actions (Done / Snooze from the push notification)
    # ------------------------------------------------------------------

    async def _on_notification_action(self, event: Event) -> None:
        """Handle Done / Snooze buttons pressed on a reminder notification."""
        action = str(event.data.get("action", ""))
        from .ws_common import commit  # local import avoids a cycle

        if action.startswith(ACTION_DONE):
            uid = action.removeprefix(ACTION_DONE)
            try:
                self._store.set_completed(uid, True, None)
            except ValueError:
                return
            await commit(self._hass, self._store)
        elif action.startswith(ACTION_SNOOZE_1H):
            uid = action.removeprefix(ACTION_SNOOZE_1H)
            await self._snooze(uid, dt_util.utcnow() + timedelta(hours=1))
        elif action.startswith(ACTION_SNOOZE_TOMORROW):
            uid = action.removeprefix(ACTION_SNOOZE_TOMORROW)
            tomorrow = dt_util.start_of_local_day() + timedelta(days=1)
            hour, minute = self._digest_hm()
            tz = dt_util.get_time_zone(self._hass.config.time_zone)
            await self._snooze(
                uid, tomorrow.replace(hour=hour, minute=minute, tzinfo=tz)
            )

    async def _snooze(self, uid: str, until: datetime) -> None:
        """Snooze a task and persist."""
        from .ws_common import commit

        try:
            self._store.snooze(uid, until.isoformat())
        except ValueError:
            return
        await commit(self._hass, self._store)

    # ------------------------------------------------------------------
    # Daily digest
    # ------------------------------------------------------------------

    def _digest_hm(self) -> tuple[int, int]:
        """Parse the configured digest time (HH:MM)."""
        raw = str(self._store.settings().get("digest_time", "08:00"))
        try:
            hour, minute = (int(part) for part in raw.split(":")[:2])
            return max(0, min(23, hour)), max(0, min(59, minute))
        except ValueError:
            return 8, 0

    @callback
    def _setup_digest(self) -> None:
        """(Re)arm the daily digest timer."""
        if self._digest_unsub is not None:
            self._digest_unsub()
            self._digest_unsub = None
        settings = self._store.settings()
        if not settings.get("digest_enabled"):
            return
        hour, minute = self._digest_hm()
        self._digest_unsub = async_track_time_change(
            self._hass, self._fire_digest, hour=hour, minute=minute, second=0
        )

    @callback
    def _fire_digest(self, _now: datetime) -> None:
        """Send the daily digest."""
        self._hass.async_create_task(self._async_digest(), f"{DOMAIN} digest")

    async def _async_digest(self) -> None:
        """Per-owner summary of open tasks due today (or overdue)."""
        today = dt_util.now().date()
        devices: dict[str, str] = self._store.settings().get("notify_devices", {})
        users = {user.id: user.name for user in await self._hass.auth.async_get_users()}
        for user_id in devices:
            mine = [
                task
                for task in self._store.tasks()
                if task["status"] == "open"
                and (not task.get("owners") or user_id in task["owners"])
                and task.get("due_date")
                and datetime.fromisoformat(task["due_date"]).date() <= today
            ]
            if not mine:
                continue
            mine.sort(key=lambda task: task["due_date"])
            lines = [f"• {task['title']}" for task in mine[:10]]
            message = "\n".join(lines)
            if len(mine) > 10:
                message += f"\n…and {len(mine) - 10} more"
            title = f"📋 {len(mine)} task(s) due today"
            service = devices.get(user_id) or ""
            if service.startswith("notify."):
                try:
                    await self._hass.services.async_call(
                        "notify",
                        service.removeprefix("notify."),
                        {"title": title, "message": message,
                         "data": {"tag": f"{DOMAIN}-digest", "url": f"/{DOMAIN}"}},
                        blocking=True,
                    )
                    continue
                except Exception as err:  # noqa: BLE001
                    _LOGGER.warning("Tasks digest via %s failed: %s", service, err)
            await self._async_persistent(title, message, f"digest-{user_id}")
        _LOGGER.debug("Tasks daily digest sent (%d user(s))", len(devices))


def _format_due(due: datetime) -> str:
    """Human-friendly due label for notification text."""
    local = dt_util.as_local(due)
    now = dt_util.now()
    if local.date() == now.date():
        return local.strftime("%H:%M") if due.time() else "today"
    if local.date() == (now + timedelta(days=1)).date():
        return "tomorrow"
    return local.strftime("%a %d %b")
