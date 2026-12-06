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
- **Smart views** — Mine / All / Today / Upcoming / Overdue / Unassigned in one
  dropdown, five sort modes, history search.
- **Touch drag & drop** — manual ordering with a thumb, on a phone.
- **Steps, priorities, icons** (any MDI icon), notes.
- **Daily digest** — one morning summary of what's due, per person.
- **History & stats** — completion log with reopen, per-person streaks,
  weekly chart.
- **Local-first** — everything lives in one JSON file in your HA config.
  No cloud, no accounts, no telemetry.

## Quick-add syntax

The *New task* sheet has a **smart-fill** line: type a sentence, hit ↵, and the
fields below populate themselves.

| Token | Meaning | Example |
|---|---|---|
| `tomorrow`, `friday 9am`, `in 2 hours` | due date/time | `call dentist tue 3pm` |
| `@name` | owner (HA user, prefix match) | `mop floors @partner` |
| `!low/normal/high/urgent` or `!1..4` | priority | `pay rent !urgent` |
| `~list` | target list | `drill bits ~Shopping` |
| `every day / weekly / monthly` | recurrence | `standup daily 9am` |
| `every mon and fri` | weekday recurrence | `bins every monday 8pm` |
| `every 3 days` | interval recurrence | `water every 2 days` |

All tokens are optional and order-free; the rest of the line becomes the title.

## Installation

### Marketplace (recommended)

Home Assistant 2026.11+ ships the **Marketplace** built in:

1. Settings → **Marketplace** → connect your GitHub account (one-time device code).
2. **Add repository from link** → paste `https://github.com/etanyxyz/Tasks`.
3. Open **Tasks** in the list → **Download** → the integration setup flow starts
   straight away — no restart needed for the first install.
4. (Sidebar) **Tasks** appears once the entry is added.

Older Home Assistant (≤2026.10): use [HACS](https://hacs.xyz/) → Integrations →
⋮ → **Custom repositories** → add the same URL with category **Integration**.

### Manual

Copy `custom_components/tasks` into your HA `config/custom_components/`,
restart, then add the **Tasks** integration. The only dependency
(`parsedatetime`) is installed automatically.

## Reminders & the Companion app

1. Install the [Home Assistant Companion app](https://www.home-assistant.io/integrations/mobile_app/)
   and register it.
2. Done — Tasks finds every paired Companion device automatically and pushes
   reminders to the owner's phone (unassigned tasks go to all devices).
   In **Settings** you can optionally map a device to a specific user and
   fire a **test notification** with the send button.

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
| People | Hide system/service accounts from pickers, quick-add, stats and digests |
| Default filter | Which smart filter the Tasks tab starts with — stored per user |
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
