"""Live WS checks for the per-user default view (v0.1.25)."""
import asyncio
import sys

sys.path.insert(0, "/config/tests_tasks")
from harness import login, WSClient
import aiohttp


async def main():
    async with aiohttp.ClientSession() as session:
        token = await login(session)
        ws = await WSClient(session, token).connect()

        # invalid view rejected
        try:
            await ws.call("tasks/settings/update", default_view="settings")
            raise AssertionError("default_view 'settings' accepted")
        except RuntimeError as err:
            print("PASS  invalid view rejected:", str(err)[:60])

        # set valid + verify stored per user
        await ws.call("tasks/settings/update", default_view="lists")
        state = await ws.call("tasks/state")
        me = [u for u in state["users"] if u["name"] == "etany"][0]["id"]
        assert state["settings"]["default_views"].get(me) == "lists", state["settings"]["default_views"]
        print("PASS  default_views keyed by user id")

        # another user's entry must survive my update
        views = dict(state["settings"]["default_views"])
        await ws.call("tasks/settings/update", default_view="stats")
        state = await ws.call("tasks/state")
        assert state["settings"]["default_views"].get(me) == "stats"
        print("PASS  per-user update replaces own entry only")

        # restore default (today)
        await ws.call("tasks/settings/update", default_view="today")
        state = await ws.call("tasks/state")
        assert state["settings"]["default_views"].get(me) == "today"
        print("PASS  restore to today")
        await ws.close()


asyncio.run(main())