"""Live verification of the hidden-users feature (v0.1.24).

Creates a throwaway 'service bot' HA user, hides it via settings, checks every
consumer (state, quick-add, stats, todos), then deletes it again.
"""
import asyncio
import sys

sys.path.insert(0, "/config/tests_tasks")
from harness import login, WSClient, BASE
import aiohttp


async def main():
    async with aiohttp.ClientSession() as session:
        token = await login(session)
        headers = {"Authorization": f"Bearer {token}"}
        ws = await WSClient(session, token).connect()

        # create a non-system user to act as the service account
        created = await ws.call("config/auth/create", name="Bugcheck Bot")
        bot_id = created["user"]["id"]
        print("created user:", bot_id)

        try:
            state = await ws.call("tasks/state")
            assert any(u["id"] == bot_id for u in state["users"]), "bot should start visible"
            print("PASS  bot visible by default")

            # hide it
            await ws.call("tasks/settings/update", hidden_users=[bot_id])
            state = await ws.call("tasks/state")
            assert not any(u["id"] == bot_id for u in state["users"]), "bot still in users"
            assert any(u["id"] == bot_id for u in state["all_users"]), "bot missing from all_users"
            assert bot_id in state["settings"]["hidden_users"]
            print("PASS  state.users filtered, all_users complete")

            # quick-add must not match the hidden user
            parsed = await ws.call("tasks/parse", text="fix thing @bugcheck tomorrow")
            assert parsed["owners"] == [], parsed
            parsed = await ws.call("tasks/parse", text="fix thing @partner tomorrow")
            assert len(parsed["owners"]) == 1, parsed
            print("PASS  quick-add ignores hidden user, keeps visible user")

            # services owner resolution must reject the hidden user
            async with session.post(
                f"{BASE}/api/services/tasks/add_task",
                json={"title": "BUGCHECK bot task", "owner": "Bugcheck Bot"},
                headers={**headers, "Content-Type": "application/json"},
            ) as resp:
                assert resp.status >= 400 and "unknown owner" in await resp.text()
                print("PASS  tasks.add_task refuses hidden owner")

            # stats: hidden users must not appear as per-user rows
            stats = await ws.call("tasks/stats")
            assert bot_id not in stats["per_user"], stats["per_user"].keys()
            visible = {u["id"] for u in state["users"]}
            assert set(stats["per_user"]) - {"__unassigned__"} == visible, stats["per_user"].keys()
            print("PASS  stats per_user excludes hidden user")

            # un-hide -> back everywhere
            await ws.call("tasks/settings/update", hidden_users=[])
            state = await ws.call("tasks/state")
            assert any(u["id"] == bot_id for u in state["users"])
            print("PASS  un-hide restores user")
        finally:
            await ws.call("config/auth/delete", user_id=bot_id)
            await ws.close()
            print("cleanup: bot user deleted")


asyncio.run(main())