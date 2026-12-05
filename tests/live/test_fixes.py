"""Assert the bug fixes (v0.1.23) — run inside ha-test container."""
import asyncio
import sys
from datetime import timedelta
from types import SimpleNamespace

sys.path.insert(0, "/config")
from homeassistant.util import dt as dt_util

# HA sets the default tz at startup; mirror that for standalone tests
dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Amsterdam"))


class Cfg:
    time_zone = "Europe/Amsterdam"


class Hass:
    config = Cfg()


hass = Hass()
from custom_components.tasks import crud, models, quickadd, reminders as reminders_mod
from custom_components.tasks.reminders import ReminderManager, reminder_times, _format_due

# device discovery needs a real entity registry; stub it for the digest test
reminders_mod.async_notify_devices = lambda hass: []

PASS = []
FAIL = []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"  {'PASS' if cond else 'FAIL'}  {name}  {detail}")


class Store(crud.Crud):
    def __init__(self):
        self._hass = hass
        self.data = {
            "lists": [{"id": "l1", "name": "Home", "icon": "mdi:home", "order": 0}],
            "tasks": [],
            "settings": {},
        }

    def lists(self):
        return self.data["lists"]

    def list(self, lid):
        return next((e for e in self.data["lists"] if e["id"] == lid), None)

    def list_by_name(self, name):
        return next((e for e in self.data["lists"] if e["name"].lower() == name.lower()), None)

    def tasks(self):
        return self.data["tasks"]

    def task(self, tid):
        return next((e for e in self.data["tasks"] if e["id"] == tid), None)

    def settings(self):
        return self.data["settings"]


print("=== H3: due validation + defensive parsing ===")
for bad in ("25:00", "12:60", "99:99"):
    t = {"due_date": "2026-12-05", "due_time": bad}
    try:
        m = models.parse_due(t, hass)
        check(f"parse_due clamps {bad}", m is not None, str(m))
    except Exception as e:
        check(f"parse_due clamps {bad}", False, str(e))
s = Store()
for fields in ({"due_time": "25:00"}, {"due_date": "banana"}, {"due_date": "2026-02-30"}, {"due_time": "9:00"}):
    try:
        s.add_task("l1", "x", **fields)
        check(f"add_task rejects {fields}", False, "accepted!")
    except ValueError:
        check(f"add_task rejects {fields}", True)
t = s.add_task("l1", "ok", due_date="2026-12-05", due_time="17:30")
check("valid due accepted", t["due_date"] == "2026-12-05" and t["due_time"] == "17:30")

print("=== H4: quick-add ~list ===")
users = [{"id": "u1", "name": "Partner"}]
lists = [{"id": "l1", "name": "Home"}, {"id": "l2", "name": "Errands"}, {"id": "l3", "name": "My List"}]
r = quickadd.parse_quickadd(hass, "bins ~Home tomorrow 5pm", users, lists)
check("~Home mid-sentence: list", r["list_id"] == "l1", str(r["list_id"]))
check("~Home mid-sentence: due kept", r["due_date"] is not None and r["due_time"] == "17:00", f"{r['due_date']} {r['due_time']}")
check("~Home mid-sentence: title", r["title"] == "bins", r["title"])
r = quickadd.parse_quickadd(hass, "mow lawn ~Home every monday", users, lists)
check("~Home + recurrence kept", r["recurrence"] == {"type": "weekdays", "weekdays": [0]} and r["list_id"] == "l1", str(r))
r = quickadd.parse_quickadd(hass, "shop ~My List tomorrow", users, lists)
check("multi-word list name", r["list_id"] == "l3" and r["due_date"] is not None, str(r))
r = quickadd.parse_quickadd(hass, "bins ~NoSuchList tomorrow", users, lists)
check("unknown ~token strips only itself", r["list_id"] is None and r["due_date"] is not None and "~NoSuchList" not in r["title"], str(r))
r = quickadd.parse_quickadd(hass, "bins tomorrow 5pm ~Home", users, lists)
check("token-last still works", r["list_id"] == "l1" and r["due_time"] == "17:00", str(r))

print("=== L3: emails survive ===")
r = quickadd.parse_quickadd(hass, "email a@b.com about invoice", users, lists)
check("email preserved", "a@b.com" in r["title"], r["title"])
r = quickadd.parse_quickadd(hass, "bins @partner tomorrow", users, lists)
check("matched @owner still works", r["owners"] == ["u1"] and "@partner" not in r["title"], str(r))

print("=== M1: overdue recurrence catches up ===")
s2 = Store()
past = (dt_util.now() - timedelta(days=5)).date().isoformat()
t2 = s2.add_task("l1", "Bins", due_date=past, recurrence={"type": "daily"})
_, spawned = s2.set_completed(t2["id"], True, "u1")
today = dt_util.now().date().isoformat()
check("spawned due in future", spawned["due_date"] > today, f"{spawned['due_date']} > {today}")
check("spawned due == tomorrow", spawned["due_date"] == (dt_util.now() + timedelta(days=1)).date().isoformat(), spawned["due_date"])

print("=== M2: undo removes spawned clone ===")
s3 = Store()
t3 = s3.add_task("l1", "Water plants", due_date=today, recurrence={"type": "daily"})
_, spawned3 = s3.set_completed(t3["id"], True, "u1")
check("spawned_id recorded", t3.get("spawned_id") == spawned3["id"])
check("clone has no spawned_id", spawned3.get("spawned_id") is None)
s3.set_completed(t3["id"], False, "u1")
open_tasks = [x for x in s3.tasks() if x["status"] == "open"]
check("undo leaves exactly 1 open", len(open_tasks) == 1 and open_tasks[0]["id"] == t3["id"], str(len(open_tasks)))
check("spawned_id cleared", t3.get("spawned_id") is None)
# re-complete spawns again
_, spawned3b = s3.set_completed(t3["id"], True, "u1")
check("re-complete spawns fresh", spawned3b is not None and spawned3b["id"] != spawned3["id"])
# undo must NOT delete a clone the user already completed
s3.set_completed(spawned3b["id"], True, "u1")
s3.set_completed(t3["id"], False, "u1")
check("completed clone survives undo", s3.task(spawned3b["id"]) is not None)

print("=== L8/L9: normalisation robustness ===")
check("bool weekdays rejected", models.normalise_recurrence({"type": "weekdays", "weekdays": [True, False]}) is None)
check("int weekdays still ok", models.normalise_recurrence({"type": "weekdays", "weekdays": [0, 4]}) == {"type": "weekdays", "weekdays": [0, 4]})
times = reminder_times({"due_date": "2026-12-05", "reminders": ["abc", 30, None]}, hass)
check("bad offsets skipped", len(times) == 1, str(times))

print("=== M6: date-only reminder label ===")
due = models.parse_due({"due_date": dt_util.now().date().isoformat()}, hass)
check("date-only says today", _format_due(due, False) == "today", _format_due(due, False))
due_t = models.parse_due({"due_date": dt_util.now().date().isoformat(), "due_time": "17:00"}, hass)
check("timed says HH:MM", _format_due(due_t, True) == "17:00", _format_due(due_t, True))

print("=== H1: digest runs without NameError (mapped + fallback paths) ===")


class FakeServices:
    def __init__(self):
        self.calls = []

    async def async_call(self, domain, service, payload, blocking=False):
        self.calls.append((domain, service, payload))


class FakeAuth:
    async def async_get_users(self):
        return [SimpleNamespace(id="u1", name="Etany", is_active=True, system_generated=False)]


fh = SimpleNamespace(
    config=Cfg(),
    data={"entity_registry": SimpleNamespace(entities={})},
    services=FakeServices(),
    auth=FakeAuth(),
)
ds = Store()
ds.data["settings"] = {"notify_devices": {"notify.mobile_app_phone": "u1"}, "digest_time": "08:00"}
ds.add_task("l1", "Due today task", due_date=dt_util.now().date().isoformat(), owners=["u1"])
# legacy/corrupt stored date (validation now blocks creation) must not abort digest
ds.data["tasks"].append({
    "id": "legacybad", "list_id": "l1", "title": "Bad date task", "status": "open",
    "due_date": "banana", "owners": [], "order": 99,
})
mgr = ReminderManager(fh, ds)
asyncio.run(mgr._async_digest())
check("mapped digest sent", any(c[0] == "notify" for c in fh.services.calls), str(fh.services.calls))
# fallback path: no mapping, no devices -> persistent notification
ds.data["settings"]["notify_devices"] = {}
fh.services.calls.clear()
asyncio.run(mgr._async_digest())
check("fallback digest persistent", any(c[0] == "persistent_notification" for c in fh.services.calls), str(fh.services.calls))

print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)