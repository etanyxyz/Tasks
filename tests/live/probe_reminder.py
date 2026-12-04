"""Quick reminder probe: schedule a task ~1 min out and watch for the notification."""
import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


async def main():
    cfg = await ws.call("get_config")
    now_local = datetime.now(ZoneInfo(cfg["time_zone"]))
    today = now_local.strftime("%Y-%m-%d")
    st = await ws.call("tasks/state")
    for l in st["lists"]:
        if l["name"] == "Probe3":
            await ws.call("tasks/lists/delete", list_id=l["id"])
    lid = (await ws.call("tasks/lists/add", name="Probe3"))["list"]["id"]
    t = (await ws.call("tasks/add", list_id=lid, title="probe fire me",
                       due_date=today, due_time=(now_local + timedelta(minutes=1)).strftime("%H:%M"),
                       reminders=[0]))["task"]
    print("task:", t["id"], t["due_date"], t["due_time"], t["reminders"])
    await asyncio.sleep(75)
    notifs = await ws.call("persistent_notification/get")
    pn = [s.get("title") for s in notifs]
    print("notifications:", pn)
    await ws.call("tasks/lists/delete", list_id=lid)
