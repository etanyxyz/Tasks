"""Digest-only probe: arm the digest ~1 min out and wait for the notification."""
import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ETANY_ID = "38112af85292416e8392d3024e75ba8f"


async def main():
    cfg = await ws.call("get_config")
    now_local = datetime.now(ZoneInfo(cfg["time_zone"]))
    digest_at = (now_local + timedelta(minutes=1)).strftime("%H:%M")
    st = await ws.call("tasks/state")
    lid = st["lists"][0]["id"]
    today = now_local.strftime("%Y-%m-%d")
    await ws.call("tasks/add", list_id=lid, title="digest probe item", due_date=today)
    r = await ws.call("tasks/settings/update", digest_enabled=True, digest_time=digest_at,
                      notify_devices={ETANY_ID: "notify.nonexistent_device"})
    print("now:", now_local.strftime("%H:%M:%S"), "digest at:", digest_at,
          "->", r["settings"]["digest_enabled"], r["settings"]["digest_time"])
    await asyncio.sleep(95)
    notifs = await ws.call("persistent_notification/get")
    print("titles:", [n.get("title") for n in notifs])
    await ws.call("tasks/settings/update", digest_enabled=False, notify_devices={})
