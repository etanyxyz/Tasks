# Tasks — shared to-dos for your household

A multi-user to-do list for Home Assistant, built for two (or more) people who
share a home and hate sharing a shopping list that never syncs.

Every task has an owner, a due date, reminders that reach your phone, and a
place in one clean, mobile-first sidebar panel. Both partners see changes the
instant they happen — no refresh, no "wait, I already did that".

| Today, on your phone | The task editor | Your week |
|---|---|---|
| ![Today](docs/screenshots/today-mobile.png) | ![Editor](docs/screenshots/editor.png) | ![Stats](docs/screenshots/stats.png) |

## Features

- **Live sync** — every device updates the moment anything changes (WebSocket
  subscription, optimistic UI).
- **Multiple lists** — Household, Shopping, Work… each with its own icon and a
  matching `todo.*` entity for the HA To-do UI and Assist.
- **Owners are real HA users** — assign a task to your partner with `@name`;
  avatars show who is responsible.
- **Reminders on your phone** — push notifications via the Companion app with
  action buttons: ✅ Done, 💤 Snooze 1h, 🌅 Tomorrow. No app? Falls back to HA
  persistent notifications.
- **Quick-add that understands English** — type
  `bins tomorrow 5pm @partner #home !high ~Errands` and get a parsed preview
  before you press enter.
- **Recurring tasks** — daily, weekly, monthly, every N days, or "every mon
  and fri"; completing one quietly spawns the next.
- **Smart views** — All / Mine / Today / Upcoming / Overdue / Shared, with
  owner & tag filters, search, and five sort modes.
- **Touch drag & drop** — manual ordering with a thumb, on a phone.
- **Subtasks, priorities, tags, icons** (any MDI icon), notes.
- **Daily digest** — one morning summary of what's due, per person.
- **History & stats** — completion log with reopen, per-person streaks,
  weekly chart.
- **Local-first** — everything lives in one JSON file in your HA config.
  No cloud, no accounts, no telemetry.

## Quick-add syntax

| Token | Meaning | Example |
|---|---|---|
| `tomorrow`, `friday 9am`, `in 2 hours` | due date/time | `call dentist tue 3pm` |
| `@name` | owner (HA user, prefix match) | `mop floors @partner` |
| `#tag` | tag | `warranty claim #home` |
| `!low/normal/high/urgent` or `!1..4` | priority | `pay rent !urgent` |
| `~list` | target list | `drill bits ~Shopping` |
| `every day / weekly / monthly` | recurrence | `standup daily 9am` |
| `every mon and fri` | weekday recurrence | `bins every monday 8pm` |
| `every 3 days` | interval recurrence | `water every 2 days` |

All tokens are optional and order-free; the rest of the line becomes the title.

## Installation

### HACS (recommended)

1. Install [HACS](https://hacs.xyz/) if you haven't already.
2. HACS → Integrations → ⋮ → **Custom repositories** → add
   `https://github.com/etanyxyz/Tasks` with category **Integration**.
3. Find **Tasks** in the list → Install → restart Home Assistant.
4. Settings → Devices & Services → Add Integration → **Tasks**.

*(Once the repo is in the default HACS store this step collapses to "search for
Tasks".)*

### Manual

Copy `custom_components/tasks` into your HA `config/custom_components/`,
restart, then add the **Tasks** integration. The only dependency
(`parsedatetime`) is installed automatically.

## Reminders & the Companion app

1. Install the [Home Assistant Companion app](https://www.home-assistant.io/integrations/mobile_app/)
   and register it.
2. Tasks → **Settings** → map each device to a person.
3. Pick reminders on any task ("at due", "1h before", …). Pushes arrive with
   **Done / Snooze 1h / Tomorrow** buttons that act on the task directly.

Tasks with no owner notify every mapped device. Unmapped users get HA
persistent notifications instead.

## Automations & Assist

The integration exposes services you can call from automations or voice:

```yaml
action: tasks.add_task
data:
  list: Household
  text: "take out bins every monday 8pm @partner"   # quick-add syntax
```

`tasks.complete_task`, `tasks.snooze_task` and `tasks.list_tasks` round it out,
and every list appears as a native `todo.*` entity — so Assist's built-in
"add to todo list" works too.

## Settings

| Option | What it does |
|---|---|
| Default reminders | Pre-selected reminder offsets for new tasks |
| Notification devices | Maps Companion devices → HA users |
| Daily digest | One morning summary per person (opt-in, time configurable) |
| History retention | Days of completion history to keep (0 = forever) |

## Privacy

All data stays in `config/.storage/tasks.json` on your Home Assistant instance.
The panel talks only to your HA server. No analytics, no external calls.

## Development

```
custom_components/tasks/        # integration (Python)
  frontend/                     # the panel (vanilla JS, no build step)
tests/live/                     # live smoke suites run against a test HA
```

`tests/live/deploy.sh` pushes the component to a test instance;
`test_m1.py`–`test_m3.py` exercise the API, panel and reminder timers end to
end.

## License

MIT — see [LICENSE](LICENSE).
