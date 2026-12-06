"""Constants for the Tasks integration."""
from __future__ import annotations

from typing import Any

DOMAIN = "tasks"
VERSION = "0.1.26"

# Frontend panel: webcomponent name, sidebar URL and cache-busted module URL.
# Assets are served from frontend/ under /tasks-assets/.
PANEL_URL_PATH = "tasks"
PANEL_WEBCOMPONENT = "tasks-panel"
PANEL_STATIC_URL = "/tasks-assets"
PANEL_MODULE_URL = f"tasks-assets/tasks-panel.js?v={VERSION}"

# Dispatcher signal fired after any mutation (store commit).
SIGNAL_UPDATED = f"{DOMAIN}_updated"

# Storage
STORAGE_KEY = "tasks.json"
STORAGE_VERSION = 1

# Task priorities, low -> urgent.
PRIORITIES = ["low", "normal", "high", "urgent"]
DEFAULT_PRIORITY = "normal"

# Reminder offset choices (minutes before due; 0 = at due time).
REMINDER_CHOICES = [0, 5, 15, 30, 60, 120, 240, 720, 1440, 2880, 10080]

# Date-only tasks anchor their reminders at this local time.
DATE_ONLY_ANCHOR = "09:00"

# Recurrence types.
RECURRENCE_TYPES = ["daily", "weekly", "weekdays", "monthly", "interval"]

# Notification action prefixes (mobile_app actionable notifications).
ACTION_DONE = "TASKS_DONE_"
ACTION_SNOOZE_1H = "TASKS_SNOOZE1H_"
ACTION_SNOOZE_TOMORROW = "TASKS_SNOOZETOM_"

# Smart filter options a user can pick as their personal default
# (Settings → Default filter). Matches FILTER_OPTIONS in the panel.
FILTER_IDS = ["mine", "all", "today", "upcoming", "overdue", "unassigned"]

# Lists seeded on first run.
DEFAULT_LISTS: list[tuple[str, str]] = [
    ("Home", "mdi:home-outline"),
    ("Errands", "mdi:cart-outline"),
]

DEFAULT_SETTINGS: dict[str, Any] = {
    # Default reminder offsets (minutes) applied to new tasks with a due date.
    "default_reminders": [30],
    # notify entity_id -> user_id (absent entry = auto/unmapped).
    "notify_devices": {},
    # HA user ids hidden across the app (system/service accounts). Their
    # existing tasks stay intact; they just no longer appear in pickers,
    # quick-add matching, per-person stats or digests.
    "hidden_users": [],
    # user_id -> smart filter selected when the Tasks tab opens ("mine" |
    # "all" | "today" | "upcoming" | "overdue" | "unassigned").
    # Per-user preference; absent entry falls back to "mine".
    "default_filters": {},
    "digest_enabled": False,
    "digest_time": "08:00",
    # 0 = keep completed history forever.
    "history_retention_days": 0,
}


def default_data() -> dict[str, Any]:
    """Return a fresh default store payload."""
    return {
        "version": STORAGE_VERSION,
        "lists": [],
        "tasks": [],
        "settings": dict(DEFAULT_SETTINGS),
    }
