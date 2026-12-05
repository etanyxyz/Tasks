"""Quick-add natural language parsing for task titles.

Supported syntax (all optional, any order):
    "bins tomorrow 5pm @partner #home !high ~Errands"

- ``@name``   owner (matched against HA user names, case-insensitive)
- ``#tag``    tag
- ``!level``  priority: low / normal / high / urgent (or 1..4)
- ``~list``   target list (matched by name)
- recurrence: "every day", "weekly", "every mon and fri", "every 3 days", …
- date/time phrases ("tomorrow", "friday 9am", "in 2 hours", "next week")
  are parsed with ``parsedatetime`` and removed from the title.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

import parsedatetime as pdt
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import PRIORITIES

_OWNER_RE = re.compile(r"@([\w.-]+)")
_TAG_RE = re.compile(r"#([\w-]+)")
_PRIORITY_RE = re.compile(r"!(low|normal|high|urgent|[1-4])\b", re.IGNORECASE)
_PRIORITY_NUM = {"1": "low", "2": "normal", "3": "high", "4": "urgent"}

_DAY_PREFIX = {
    "mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6,
}
_D = (r"(?:mondays|monday|mon|tuesdays|tuesday|tues|tue|wednesdays|wednesday|wed"
      r"|thursdays|thursday|thurs|thur|thu|fridays|friday|fri"
      r"|saturdays|saturday|sat|sundays|sunday|sun)\b")
_D_SEP = r"(?:\s*(?:,|and|&|/)?\s+)"
# "every mon[day] [and|,] fri…" — one or more weekday words after every/each.
_REC_DAYS_RE = re.compile(
    rf"\b(?:every|each)\s+({_D}(?:{_D_SEP}{_D})*)",
    re.IGNORECASE,
)
_REC_N_DAYS_RE = re.compile(r"\bevery\s+(\d{1,2})\s+(days?|weeks?|months?)\b", re.IGNORECASE)
_REC_WEEKDAYS_RE = re.compile(r"\b(?:every\s+|each\s+|on\s+)?weekdays?\b", re.IGNORECASE)
_REC_SIMPLE_RE = re.compile(
    r"\b(daily|every\s+day|each\s+day|weekly|every\s+week|each\s+week"
    r"|monthly|every\s+month|each\s+month)\b",
    re.IGNORECASE,
)

_calendar = pdt.Calendar()


def parse_quickadd(
    hass: HomeAssistant,
    text: str,
    users: list[dict[str, Any]],
    lists: list[dict[str, Any]],
) -> dict[str, Any]:
    """Parse a quick-add string into task fields + cleaned title.

    Returns ``{"title", "owners", "priority", "list_id", "recurrence",
    "due_date", "due_time"}`` (None values where nothing was recognised).
    ``tags`` is still returned (always empty) for API compatibility; the
    ``#tag`` feature was removed from the UI.
    """
    owners: list[str] = []
    priority: str | None = None
    list_id: str | None = None

    # Strip only @tokens that actually matched a user, so email-like text
    # ("a@b.com") survives when no such user exists.
    spans: list[tuple[int, int]] = []
    for match in _OWNER_RE.finditer(text):
        user = _match_user(match.group(1), users)
        if user is not None:
            if user["id"] not in owners:
                owners.append(user["id"])
            spans.append(match.span())
    for start, end in reversed(spans):
        text = text[:start] + " " + text[end:]

    # legacy "#tag" tokens are stripped from the title but not stored
    text = _TAG_RE.sub(" ", text)

    match = _PRIORITY_RE.search(text)
    if match:
        token = match.group(1).lower()
        priority = _PRIORITY_NUM.get(token, token)
        if priority not in PRIORITIES:
            priority = None
        text = _PRIORITY_RE.sub(" ", text)

    list_id, text = _extract_list(text, lists)

    recurrence, text = _parse_recurrence(text)
    due_date, due_time, title = _parse_when(hass, text)
    if recurrence and recurrence.get("type") == "weekdays":
        # the weekday name was consumed by the recurrence grammar; anchor
        # the first occurrence to the next matching day (even if a bare
        # time made parsedatetime default the date to today)
        due_date = _next_weekday(recurrence["weekdays"])
    return {
        "title": title,
        "owners": owners,
        "tags": [],
        "priority": priority,
        "list_id": list_id,
        "recurrence": recurrence,
        "due_date": due_date,
        "due_time": due_time,
    }


def _extract_list(text: str, lists: list[dict[str, Any]]) -> tuple[str | None, str]:
    """Resolve a ``~list`` token and remove it from the text.

    Known list names are matched explicitly after ``~`` (longest name wins,
    flexible whitespace, case-insensitive). An unknown ``~word`` strips only
    that single token — never the date/recurrence phrases that follow it.
    """
    list_id: str | None = None
    pieces: list[str] = []
    pos = 0
    for marker in re.finditer(r"~", text):
        if marker.start() < pos:
            continue
        rest = text[marker.end():]
        best_end = 0
        best_id: str | None = None
        for entry in lists:
            name = entry.get("name") or ""
            if not name.strip():
                continue
            pattern = r"\s+".join(re.escape(word) for word in name.split())
            match = re.match(pattern + r"(?=\s|$|[.,!?;:])", rest, re.IGNORECASE)
            if match and match.end() > best_end:
                best_end = match.end()
                best_id = entry["id"]
        pieces.append(text[pos:marker.start()])
        if best_id is not None:
            if list_id is None:
                list_id = best_id
            pos = marker.end() + best_end
        else:
            token = re.match(r"[\w&'-]+", rest)
            pos = marker.end() + (token.end() if token else 0)
        pieces.append(" ")
    pieces.append(text[pos:])
    return list_id, " ".join("".join(pieces).split())


def _parse_recurrence(text: str) -> tuple[dict[str, Any] | None, str]:
    """Extract a recurrence phrase; return (rule, remaining_text)."""
    match = _REC_DAYS_RE.search(text)
    if match:
        days = sorted({
            _DAY_PREFIX[word.group(0)[:3].lower()]
            for word in re.finditer(_D, match.group(1), re.IGNORECASE)
            if word.group(0)[:3].lower() in _DAY_PREFIX
        })
        if days:
            return {"type": "weekdays", "weekdays": days}, _REC_DAYS_RE.sub(" ", text, count=1)
    match = _REC_N_DAYS_RE.search(text)
    if match:
        n = max(1, int(match.group(1)))
        unit = match.group(2).lower()[0]  # d|w|m
        rule = ({"type": "interval", "interval": n} if unit == "d"
                else {"type": "weekly", "interval": n} if unit == "w"
                else {"type": "monthly", "interval": n})
        return rule, _REC_N_DAYS_RE.sub(" ", text, count=1)
    match = _REC_WEEKDAYS_RE.search(text)
    if match:
        return {"type": "weekdays", "weekdays": [0, 1, 2, 3, 4]}, _REC_WEEKDAYS_RE.sub(" ", text, count=1)
    match = _REC_SIMPLE_RE.search(text)
    if match:
        token = " ".join(match.group(1).lower().split())
        if "dail" in token or "day" in token:
            rtype = "daily"
        elif "week" in token:
            rtype = "weekly"
        else:
            rtype = "monthly"
        return {"type": rtype}, _REC_SIMPLE_RE.sub(" ", text, count=1)
    return None, text


def _next_weekday(days: list[int]) -> str:
    """ISO date of the next matching weekday (today counts)."""
    today = dt_util.now().date()
    for offset in range(8):
        candidate = today + timedelta(days=offset)
        if candidate.weekday() in days:
            return candidate.isoformat()
    return today.isoformat()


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
