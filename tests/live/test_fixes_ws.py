"""Live WS regression checks for the v0.1.23 bug fixes (run via harness.py).

Covers: version in state (#12), due validation (#3), digest_time validation
(#11), quick-add ~list mid-sentence (#4), overdue recurrence catch-up (#5)
and undo removing the spawned clone (#6).
"""
from datetime import timedelta

from homeassistant.util import dt as dt_util


async def main():
    state = await ws.call("tasks/state")
    assert state.get("version"), "state must expose the integration version"
    print("version in state:", state["version"])

    # invalid due values must return invalid_format, not crash the backend
    for payload in (
        {"title": "BUGCHECK bad time", "due_date": "2026-12-05", "due_time": "25:00"},
        {"title": "BUGCHECK bad date", "due_date": "banana"},
    ):
        try:
            await ws.call("tasks/add", **payload)
            raise AssertionError(f"WS accepted invalid due: {payload}")
        except RuntimeError as err:
            assert "invalid_format" in str(err), err
    print("due validation: OK")

    try:
        await ws.call("tasks/settings/update", digest_time="99:99")
        raise AssertionError("digest_time 99:99 accepted")
    except RuntimeError:
        pass
    print("digest_time validation: OK")

    # quick-add: ~list mid-sentence keeps list AND date/time
    lname = state["lists"][0]["name"]
    parsed = await ws.call("tasks/parse", text=f"bins ~{lname} tomorrow 5pm")
    assert parsed["list_id"] == state["lists"][0]["id"], parsed
    assert parsed["due_date"] and parsed["due_time"] == "17:00", parsed
    print("quick-add ~list mid-sentence: OK")

    # overdue recurring task: completion catches up; undo removes the clone
    lid = state["lists"][0]["id"]
    past = (dt_util.now() - timedelta(days=4)).date().isoformat()
    added = await ws.call(
        "tasks/add", list_id=lid, title="BUGCHECK recurring",
        due_date=past, recurrence={"type": "daily"},
    )
    tid = added["task"]["id"]
    try:
        done = await ws.call("tasks/complete", task_id=tid, completed=True)
        spawned = done["spawned"]
        assert spawned and spawned["due_date"] > dt_util.now().date().isoformat(), spawned
        print("overdue recurrence catches up:", spawned["due_date"])
        await ws.call("tasks/complete", task_id=tid, completed=False)
        state2 = await ws.call("tasks/state")
        assert not any(t["id"] == spawned["id"] for t in state2["tasks"]), "clone survived undo"
        open_same = [t["id"] for t in state2["tasks"]
                     if t["status"] == "open" and t["title"] == "BUGCHECK recurring"]
        assert open_same == [tid], open_same
        print("undo removes spawned clone: OK")
    finally:
        await ws.call("tasks/delete", ids=[tid])
    print("ALL LIVE FIX CHECKS PASSED")