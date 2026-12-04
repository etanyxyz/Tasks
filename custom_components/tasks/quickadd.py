"""Quick-add natural language parsing for task titles.

Supported syntax (all optional, any order):
    "bins tomorrow 5pm @partner #home !high ~Errands"

- ``@name``   owner (matched against HA user names, case-insensitive)
- ``#tag``    tag
- ``!level``  priority: low / normal / high / urgent (or 1..4)
- ``~list``   target list (matched by name)
- date/time phrases ("tomorrow", "friday 9am", "in 2 hours", "next week")
  are parsed with ``parsedatetime`` and removed from the title.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

import parsedatetime as pdt
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import PRIORITIES

_OWNER_RE = re.compile(r"@([\w.-]+)")
_TAG_RE = re.compile(r"#([\w-]+)")
_PRIORITY_RE = re.compile(r"!(low|normal|high|urgent|[1-4])\b", re.IGNORECASE)
_LIST_RE = re.compile(r"~([\w &'-]+?)(?=\s+[@#!~]|\s*$)")
_PRIORITY_NUM = {"1": "low", "2": "normal", "3": "high", "4": "urgent"}

_calendar = pdt.Calendar()


def parse_quickadd(
    hass: HomeAssistant,
    text: str,
    users: list[dict[str, Any]],
    lists: list[dict[str, Any]],
) -> dict[str, Any]:
    """Parse a quick-add string into task fields + cleaned title.

    Returns ``{"title", "owners", "tags", "priority", "list_id",
    "due_date", "due_time"}`` (None values where nothing was recognised).
    """
    owners: list[str] = []
    tags: list[str] = []
    priority: str | None = None
    list_id: str | None = None

    for match in _OWNER_RE.finditer(text):
        user = _match_user(match.group(1), users)
        if user is not None and user["id"] not in owners:
            owners.append(user["id"])
    text = _OWNER_RE.sub(" ", text)

    tags = [match.group(1).lower() for match in _TAG_RE.finditer(text)]
    text = _TAG_RE.sub(" ", text)

    match = _PRIORITY_RE.search(text)
    if match:
        token = match.group(1).lower()
        priority = _PRIORITY_NUM.get(token, token)
        if priority not in PRIORITIES:
            priority = None
        text = _PRIORITY_RE.sub(" ", text)

    match = _LIST_RE.search(text)
    if match:
        wanted = " ".join(match.group(1).lower().split())
        for entry in lists:
            if " ".join(entry["name"].lower().split()) == wanted:
                list_id = entry["id"]
                break
        text = _LIST_RE.sub(" ", text)

    due_date, due_time, title = _parse_when(hass, text)
    return {
        "title": title,
        "owners": owners,
        "tags": tags,
        "priority": priority,
        "list_id": list_id,
        "due_date": due_date,
        "due_time": due_time,
    }


def _match_user(token: str, users: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Match an @token against user names (exact, then prefix)."""
    wanted = token.lower()
    for user in users:
        if user["name"].lower() == wanted:
            return user
    for user in users:
        if user["name"].lower().startswith(wanted):
            return user
    return None


def _parse_when(
    hass: HomeAssistant, text: str
) -> tuple[str | None, str | None, str]:
    """Extract a date/time phrase; return (due_date, due_time, clean_title)."""
    text = " ".join(text.split())
    if not text:
        return None, None, ""
    now = dt_util.now()
    result, flag = _calendar.parseDT(text, sourceTime=now)
    if not flag or result is None:
        return None, None, text
    # parsedatetime flags: 1 = date only, 2 = time only, 3 = date + time.
    tz = dt_util.get_time_zone(hass.config.time_zone)
    moment = result.replace(tzinfo=tz) if result.tzinfo is None else result
    if moment.date() < now.date():
        return None, None, text
    cleaned = _strip_phrase(text, moment, now)
    due_time = moment.strftime("%H:%M") if flag in (2, 3) else None
    return moment.date().isoformat(), due_time, cleaned


# Words that can be part of a date/time phrase.
_DATE_WORDS = {
    "today", "tomorrow", "tonight", "yesterday", "next", "last", "this",
    "week", "month", "year", "day", "days", "weeks", "months", "years",
    "hour", "hours", "minute", "minutes", "in", "at", "on", "am", "pm",
    "noon", "midnight", "morning", "afternoon", "evening",
    "mon", "tue", "wed", "thu", "fri", "sat", "sun",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec",
    "january", "february", "march", "april", "june", "july", "august",
    "september", "october", "november", "december",
    "st", "nd", "rd", "th", "st.", "nd.", "rd.", "th.",
}
_TIME_WORD_RE = re.compile(r"^\d{1,2}(:\d{2})?\s*(am|pm)?$")
_DATE_NUM_RE = re.compile(r"^\d+[/\-.]\d+")


def _is_dateish(word: str) -> bool:
    """Whether a word can belong to a date/time phrase."""
    bare = word.lower().strip(".,()")
    return (
        bare in _DATE_WORDS
        or bare.isdigit()
        or bool(_TIME_WORD_RE.match(bare))
        or bool(_DATE_NUM_RE.match(bare))
    )


def _strip_phrase(text: str, moment: datetime, now: datetime) -> str:
    """Remove the date/time phrase that produced ``moment`` from text.

    parsedatetime ignores unknown words, so the whole title can "parse" to
    the same time. Instead, find maximal runs of date-like words and remove
    the longest run that parses to the same moment.
    """
    words = text.split()
    runs: list[tuple[int, int]] = []
    start = None
    for index, word in enumerate(words):
        if _is_dateish(word):
            if start is None:
                start = index
        elif start is not None:
            runs.append((start, index))
            start = None
    if start is not None:
        runs.append((start, len(words)))
    target = moment.replace(tzinfo=None, microsecond=0)
    for run_start, run_end in sorted(runs, key=lambda run: run[0] - run[1]):
        phrase = " ".join(words[run_start:run_end])
        parsed, flag = _calendar.parseDT(phrase, sourceTime=now)
        if flag and parsed is not None and parsed.replace(microsecond=0) == target:
            remaining = words[:run_start] + words[run_end:]
            return " ".join(remaining).strip()
    return text
