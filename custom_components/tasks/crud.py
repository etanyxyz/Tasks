"""Mutating CRUD helpers for the Tasks store (mixed into TasksStore).

Every helper mutates the in-memory payload only and raises ``ValueError``
for unknown ids / invalid input. The caller persists via ``async_save`` and
fires the update signal (``ws_common.commit``).
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.util import dt as dt_util

from .models import (
    new_id,
    next_occurrence,
    normalise_icon,
    normalise_priority,
    normalise_recurrence,
    now_iso,
    parse_due,
    validate_due_date,
    validate_due_time,
)

# Task fields accepted on add/update (besides title/list_id).
TASK_FIELDS = (
    "notes",
    "icon",
    "owners",
    "due_date",
    "due_time",
    "reminders",
    "recurrence",
    "priority",
    "tags",
    "subtasks",
)


class Crud:
    """CRUD operations over the store payload."""

    # ------------------------------------------------------------------
    # Lists
    # ------------------------------------------------------------------

    def add_list(self, name: str, icon: str = "mdi:format-list-checks") -> dict[str, Any]:
        """Create a list."""
        name = name.strip()
        if not name:
            raise ValueError("list name must not be empty")
        if self.list_by_name(name) is not None:
            raise ValueError(f"a list named '{name}' already exists")
        entry = {
            "id": new_id(),
            "name": name,
            "icon": normalise_icon(icon, "mdi:format-list-checks"),
            "order": len(self.data["lists"]),
            "created_at": now_iso(),
        }
        self.data["lists"].append(entry)
        return entry

    def update_list(
        self, list_id: str, name: str | None = None, icon: str | None = None
    ) -> dict[str, Any]:
        """Rename / re-icon a list."""
        entry = self._find_list(list_id)
        if name is not None:
            name = name.strip()
            if not name:
                raise ValueError("list name must not be empty")
            other = self.list_by_name(name)
            if other is not None and other["id"] != list_id:
                raise ValueError(f"a list named '{name}' already exists")
            entry["name"] = name
        if icon is not None:
            entry["icon"] = normalise_icon(icon)
        return entry

    def delete_list(self, list_id: str) -> None:
        """Delete a list and all of its tasks."""
        entry = self._find_list(list_id)
        self.data["lists"].remove(entry)
        self.data["tasks"] = [
            task for task in self.data["tasks"] if task["list_id"] != list_id
        ]

    def reorder_lists(self, ids: list[str]) -> None:
        """Set the display order of lists."""
        for order, list_id in enumerate(ids):
            entry = self._find_list(list_id)
            entry["order"] = order

    # ------------------------------------------------------------------
    # Tasks
    # ------------------------------------------------------------------

    def add_task(self, list_id: str, title: str, **fields: Any) -> dict[str, Any]:
        """Create a task in a list."""
        self._find_list(list_id)
        title = title.strip()
        if not title:
            raise ValueError("task title must not be empty")
        entry: dict[str, Any] = {
            "id": new_id(),
            "list_id": list_id,
            "title": title,
            "status": "open",
            "order": self._next_order(list_id),
            "created_at": now_iso(),
            "created_by": fields.pop("created_by", None),
            "completed_at": None,
            "completed_by": None,
            "snoozed_until": None,
        }
        self._apply_fields(entry, fields)
        self.data["tasks"].append(entry)
        return entry

    def update_task(self, task_id: str, **fields: Any) -> dict[str, Any]:
        """Update task fields (only provided keys are touched)."""
        entry = self._find_task(task_id)
        if "title" in fields:
            title = (fields.pop("title") or "").strip()
            if not title:
                raise ValueError("task title must not be empty")
            entry["title"] = title
        if "list_id" in fields:
            list_id = fields.pop("list_id")
            self._find_list(list_id)
            if list_id != entry["list_id"]:
                entry["list_id"] = list_id
                entry["order"] = self._next_order(list_id)
        self._apply_fields(entry, fields)
        return entry

    def delete_tasks(self, ids: list[str]) -> None:
        """Delete tasks by id (unknown ids are ignored)."""
        wanted = set(ids)
        self.data["tasks"] = [
            task for task in self.data["tasks"] if task["id"] not in wanted
        ]

    def set_completed(
        self, task_id: str, completed: bool, user_id: str | None
    ) -> tuple[dict[str, Any], dict[str, Any] | None]:
        """Complete / reopen a task.

        Completing a recurring task spawns the next occurrence. Returns
        ``(task, spawned_task_or_None)``.
        """
        entry = self._find_task(task_id)
        spawned = None
        if completed:
            if entry["status"] != "completed":
                entry["status"] = "completed"
                entry["completed_at"] = now_iso()
                entry["completed_by"] = user_id
                entry["snoozed_until"] = None
                rule = entry.get("recurrence")
                if rule:
                    spawned = self._spawn_next(entry, rule, user_id)
                    entry["spawned_id"] = spawned["id"]
        elif entry["status"] == "completed":
            entry["status"] = "open"
            entry["completed_at"] = None
            entry["completed_by"] = None
            # Undoing a completion also removes the auto-spawned next
            # occurrence, so no duplicate open task is left behind.
            spawned_id = entry.pop("spawned_id", None)
            if spawned_id:
                spawned_task = self.task(spawned_id)
                if spawned_task is not None and spawned_task["status"] == "open":
                    self.data["tasks"].remove(spawned_task)
        return entry, spawned

    def _spawn_next(
        self, task: dict[str, Any], rule: dict[str, Any], user_id: str | None
    ) -> dict[str, Any]:
        """Create the next occurrence of a recurring task.

        The due date advances by the rule until it lies in the future, so
        completing a long-overdue task catches up instead of spawning another
        past-due occurrence.
        """
        base = parse_due(task, self._hass) or dt_util.now()
        now = dt_util.now()
        nxt = next_occurrence(rule, base, self._hass)
        for _ in range(1000):  # safety cap (~2.7 years of daily steps)
            if nxt > now:
                break
            nxt = next_occurrence(rule, nxt, self._hass)
        clone = dict(task)
        clone.update(
            {
                "id": new_id(),
                "status": "open",
                "created_at": now_iso(),
                "created_by": user_id,
                "completed_at": None,
                "completed_by": None,
                "snoozed_until": None,
                "spawned_id": None,
                "due_date": nxt.date().isoformat(),
                "due_time": task.get("due_time"),
                "subtasks": [
                    {**sub, "done": False} for sub in task.get("subtasks", [])
                ],
            }
        )
        self.data["tasks"].append(clone)
        return clone

    def reorder_tasks(self, list_id: str, ids: list[str]) -> None:
        """Set the manual order of (open) tasks within a list."""
        self._find_list(list_id)
        for order, task_id in enumerate(ids):
            entry = self._find_task(task_id)
            if entry["list_id"] == list_id:
                entry["order"] = order

    def snooze(self, task_id: str, until_iso: str) -> dict[str, Any]:
        """Snooze a task's reminders until an instant (UTC ISO string)."""
        entry = self._find_task(task_id)
        until = dt_util.parse_datetime(until_iso)
        if until is None:
            raise ValueError(f"invalid snooze time: {until_iso}")
        if dt_util.as_utc(until) <= dt_util.utcnow():
            raise ValueError("snooze time must be in the future")
        entry["snoozed_until"] = dt_util.as_utc(until).isoformat()
        return entry

    def prune_history(self, days: int) -> int:
        """Remove completed tasks older than ``days`` (0 = keep all)."""
        if days <= 0:
            return 0
        cutoff = dt_util.utcnow() - timedelta(days=days)
        before = len(self.data["tasks"])
        self.data["tasks"] = [
            task
            for task in self.data["tasks"]
            if task["status"] != "completed"
            or not task.get("completed_at")
            or (dt_util.parse_datetime(task["completed_at"]) or cutoff) >= cutoff
        ]
        return before - len(self.data["tasks"])

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------

    def update_settings(self, values: dict[str, Any]) -> dict[str, Any]:
        """Update settings (the WebSocket layer validates the keys)."""
        self.data["settings"].update(values)
        return self.data["settings"]

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _find_list(self, list_id: str) -> dict[str, Any]:
        entry = self.list(list_id)
        if entry is None:
            raise ValueError(f"unknown list: {list_id}")
        return entry

    def _find_task(self, task_id: str) -> dict[str, Any]:
        entry = self.task(task_id)
        if entry is None:
            raise ValueError(f"unknown task: {task_id}")
        return entry

    def _next_order(self, list_id: str) -> int:
        orders = [
            task.get("order", 0)
            for task in self.data["tasks"]
            if task["list_id"] == list_id and task["status"] == "open"
        ]
        return max(orders, default=-1) + 1

    def _apply_fields(self, entry: dict[str, Any], fields: dict[str, Any]) -> None:
        """Normalise and apply the accepted task fields."""
        for key in TASK_FIELDS:
            if key not in fields:
                continue
            value = fields[key]
            if key == "notes":
                entry["notes"] = str(value or "")
            elif key == "icon":
                entry["icon"] = normalise_icon(value)
            elif key == "owners":
                entry["owners"] = [str(owner) for owner in (value or [])]
            elif key == "due_date":
                entry["due_date"] = validate_due_date(value)
            elif key == "due_time":
                entry["due_time"] = validate_due_time(value)
            elif key == "reminders":
                entry["reminders"] = sorted(
                    {int(minutes) for minutes in (value or []) if int(minutes) >= 0}
                )
            elif key == "recurrence":
                entry["recurrence"] = normalise_recurrence(value)
            elif key == "priority":
                entry["priority"] = normalise_priority(value)
            elif key == "tags":
                entry["tags"] = [
                    str(tag).strip().lstrip("#") for tag in (value or []) if str(tag).strip()
                ]
            elif key == "subtasks":
                entry["subtasks"] = [
                    {
                        "id": sub.get("id") or new_id(),
                        "title": str(sub.get("title", "")).strip(),
                        "done": bool(sub.get("done")),
                    }
                    for sub in (value or [])
                    if str(sub.get("title", "")).strip()
                ]
        entry.setdefault("notes", "")
        entry.setdefault("icon", "mdi:checkbox-blank-circle-outline")
        entry.setdefault("owners", [])
        entry.setdefault("due_date", None)
        entry.setdefault("due_time", None)
        entry.setdefault("reminders", [])
        entry.setdefault("recurrence", None)
        entry.setdefault("priority", "normal")
        entry.setdefault("tags", [])
        entry.setdefault("subtasks", [])
