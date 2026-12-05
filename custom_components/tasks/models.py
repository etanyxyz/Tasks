"""Small model helpers for the Tasks integration.

The store payload is plain JSON dicts (lists, tasks, settings); this module
provides id/time helpers and field normalisation shared by crud.py, the
WebSocket layer and the reminder scheduler.
"""
from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import DATE_ONLY_ANCHOR, DEFAULT_PRIORITY, PRIORITIES, RECURRENCE_TYPES

# An icon id is "scheme:name" — name is lowercase alphanumerics with single
# hyphens. Anything else (e.g. "mdi:x,keywords" leaked by an old picker bug)
# is invalid and gets replaced by the fallback.
_ICON_RE = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*:[a-z0-9]+(-[a-z0-9]+)*$")


def normalise_icon(value: Any, fallback: str = "mdi:checkbox-blank-circle-outline") -> str:
    """Return a valid icon id, or the fallback for malformed input."""
    icon = str(value or "").strip().lower()
    return icon if _ICON_RE.match(icon) else fallback


def new_id() -> str:
    """Return a short unique id."""
    return uuid.uuid4().hex[:12]


def now_iso() -> str:
    """Current UTC time as an ISO string."""
    return dt_util.utcnow().isoformat()


def parse_due(task: dict[str, Any], hass: HomeAssistant) -> datetime | None:
    """Return the task's due moment as an aware local datetime.

    ``due_date`` is a local ``YYYY-MM-DD`` string; ``due_time`` an optional
    local ``HH:MM``. Date-only tasks anchor at DATE_ONLY_ANCHOR (09:00).
    Out-of-range stored values are clamped so legacy/corrupt data can never
    crash reminder scheduling or todo refreshes.
    """
    due_date = task.get("due_date")
    if not due_date:
        return None
    try:
        day = date.fromisoformat(due_date)
    except (TypeError, ValueError):
        return None
    time_str = task.get("due_time") or DATE_ONLY_ANCHOR
    try:
        hour, minute = (int(part) for part in time_str.split(":")[:2])
    except (ValueError, AttributeError):
        hour, minute = 9, 0
    hour = max(0, min(23, hour))
    minute = max(0, min(59, minute))
    tz = dt_util.get_time_zone(hass.config.time_zone)
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz)


def validate_due_date(value: Any) -> str | None:
    """Validate a due date input; return ISO string or None, raise on garbage."""
    if value in (None, ""):
        return None
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError(f"invalid due_date: {value!r} (expected YYYY-MM-DD)")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"invalid due_date: {value!r} (not a real date)") from None
    return value


def validate_due_time(value: Any) -> str | None:
    """Validate a due time input; return HH:MM or None, raise on garbage."""
    if value in (None, ""):
        return None
    if not isinstance(value, str) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value):
        raise ValueError(f"invalid due_time: {value!r} (expected HH:MM, 24-hour)")
    return value


def normalise_priority(value: Any) -> str:
    """Return a valid priority string."""
    return value if value in PRIORITIES else DEFAULT_PRIORITY


def normalise_recurrence(value: Any) -> dict[str, Any] | None:
    """Validate/normalise a recurrence rule dict, or None."""
    if not isinstance(value, dict):
        return None
    rtype = value.get("type")
    if rtype not in RECURRENCE_TYPES:
        return None
    rule: dict[str, Any] = {"type": rtype}
    if rtype in ("interval", "weekly", "monthly"):
        try:
            rule["interval"] = max(1, int(value.get("interval", 1)))
        except (TypeError, ValueError):
            rule["interval"] = 1
    if rtype == "interval" and rule["interval"] == 1:
        rule["type"] = "daily"  # every 1 day == daily
    if rtype == "weekdays":
        days = value.get("weekdays") or []
        rule["weekdays"] = sorted(
            {
                int(d)
                for d in days
                if isinstance(d, (int, float)) and not isinstance(d, bool) and 0 <= int(d) <= 6
            }
        )
        if not rule["weekdays"]:
            return None
    return rule


def next_occurrence(
    rule: dict[str, Any], base: datetime, hass: HomeAssistant
) -> datetime:
    """Return the next due moment after ``base`` for a recurrence rule."""
    rtype = rule["type"]
    if rtype == "daily":
        return base + timedelta(days=1)
    if rtype == "interval":
        return base + timedelta(days=rule.get("interval", 1))
    if rtype == "weekly":
        return base + timedelta(weeks=int(rule.get("interval", 1) or 1))
    if rtype == "monthly":
        step = int(rule.get("interval", 1) or 1)
        month = base.month + step
        year = base.year + (month - 1) // 12
        month = (month - 1) % 12 + 1
        day = min(base.day, _days_in_month(year, month))
        return base.replace(year=year, month=month, day=day)
    # weekdays: next listed weekday strictly after base
    days = rule.get("weekdays") or [base.weekday()]
    for offset in range(1, 8):
        candidate = base + timedelta(days=offset)
        if candidate.weekday() in days:
            return candidate
    return base + timedelta(days=1)


def _days_in_month(year: int, month: int) -> int:
    """Return the number of days in a month."""
    if month == 12:
        return 31
    return (date(year, month + 1, 1) - date(year, month, 1)).days


def local_day(hass: HomeAssistant, moment: datetime | None = None) -> date:
    """Return the local calendar day of a moment (default: now)."""
    return dt_util.as_local(moment or dt_util.utcnow()).date()
