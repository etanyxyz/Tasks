"""M3 live test: reminder timers, persistent fallback, snooze, push actions, digest."""
import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ETANY_ID = "38112af85292416e8392d3024e75ba8f"


async def _ha_local():
    """Current time in HA's configured timezone (container clock is UTC)."""
    cfg = await ws.call("get_config")
    return datetime.now(ZoneInfo(cfg["time_zone"]))


async def _notifications(ws):
    # HA 2024.10+: persistent notifications are NOT state-machine entities;
    # read them via the dedicated WS command.
    return await ws.call("persistent_notification/get")


def _find_notif(notifs, needle):
    for s in notifs:
        blob = f"{s.get('title', '')} {s.get('message', '')}"
        if needle in blob:
            return s
    return None


async def _clear(ws, ids):
    for nid in ids:
        await ws.call("call_service", domain="persistent_notification", service="dismiss",
                      service_data={"notification_id": nid})


async def main():
    now_local = await _ha_local()  # HA-configured timezone, not container UTC
    today = now_local.strftime("%Y-%m-%d")

    existing = (await ws.call("tasks/state"))["lists"]
    for l in existing:
        if l["name"] == "M3 Reminders":
            await ws.call("tasks/lists/delete", list_id=l["id"])
    # clean slate for notifications so stale ones can't false-positive
    await _clear(ws, [s["notification_id"] for s in await _notifications(ws)])
    lid = (await ws.call("tasks/lists/add", name="M3 Reminders"))["list"]["id"]

    # 1. at-due reminder fires within ~60s
    t1 = (await ws.call("tasks/add", list_id=lid, title="m3 due now soon",
                        due_date=today, due_time=(now_local + timedelta(minutes=1)).strftime("%H:%M"),
                        reminders=[0]))["task"]
    # 2. offset reminder: due in 61 min, remind 60 min before -> also ~1 min
    t2 = (await ws.call("tasks/add", list_id=lid, title="m3 offset soon",
                        due_date=today, due_time=(now_local + timedelta(minutes=61)).strftime("%H:%M"),
                        reminders=[60]))["task"]
    # 3. snoozed task: due in 1 min but snoozed 30 min ahead -> must NOT fire
    t3 = (await ws.call("tasks/add", list_id=lid, title="m3 snoozed",
                        due_date=today, due_time=(now_local + timedelta(minutes=1)).strftime("%H:%M"),
                        reminders=[0]))["task"]
    await ws.call("tasks/snooze", task_id=t3["id"], minutes=30)

    print("waiting 80s for timers...")
    await asyncio.sleep(40)
    await ws.call("get_config")
    await asyncio.sleep(40)

    notifs = await _notifications(ws)
    titles = [s.get("title", "") for s in notifs]
    print("notifications:", titles)

    n1 = _find_notif(notifs, "m3 due now soon")
    n2 = _find_notif(notifs, "m3 offset soon")
    n3 = _find_notif(notifs, "m3 snoozed")
    assert n1, "at-due reminder did not fire"
    assert n2, "offset reminder did not fire"
    assert not n3, "snoozed task fired anyway"
    print("PASS: at-due + offset fired, snoozed stayed quiet")

    # 4. Done action from a push notification completes the task
    await ws.call("fire_event", event_type="mobile_app_notification_action",
                  event_data={"action": f"TASKS_DONE_{t1['id']}"})
    await asyncio.sleep(1)
    state = await ws.call("tasks/state")
    done = next(t for t in state["tasks"] if t["id"] == t1["id"])
    assert done["status"] == "completed", f"done action failed: {done['status']}"
    print("PASS: notification Done action completed the task")

    # 5. Snooze action reschedules
    await ws.call("fire_event", event_type="mobile_app_notification_action",
                  event_data={"action": f"TASKS_SNOOZE1H_{t2['id']}"})
    await asyncio.sleep(1)
    state = await ws.call("tasks/state")
    t2n = next(t for t in state["tasks"] if t["id"] == t2["id"])
    assert t2n["snoozed_until"], "snooze action did not set snoozed_until"
    print("PASS: notification Snooze action set snoozed_until:", t2n["snoozed_until"])

    # 6. daily digest fires ~1 min from now (fake notify service -> persistent fallback)
    digest_at = ((await _ha_local()) + timedelta(minutes=1)).strftime("%H:%M")
    await ws.call("tasks/settings/update", digest_enabled=True, digest_time=digest_at,
                  notify_devices={"notify.nonexistent_device": ETANY_ID})
    await asyncio.sleep(2)
    print("waiting 70s for digest...")
    await asyncio.sleep(40)
    await ws.call("get_config")  # keep the WS warm across long sleeps
    await asyncio.sleep(35)
    notifs = await _notifications(ws)
    digest = next((s for s in notifs if "due today" in str(s.get("title", ""))), None)
    assert digest, f"digest missing — titles: {[s.get('title') for s in notifs]}"
    print("PASS: digest notification:", digest.get("title"))

    # cleanup
    await ws.call("tasks/settings/update", digest_enabled=False, notify_devices={})
    await _clear(ws, [s.get("notification_id") or s.get("entity_id", "").split(".", 1)[-1]
                      for s in await _notifications(ws) if s.get("notification_id") or s.get("entity_id")])
    await ws.call("tasks/lists/delete", list_id=lid)
    print("M3 TEST DONE")
