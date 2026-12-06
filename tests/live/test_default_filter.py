"""Live WS checks for the per-user default filter (run via harness.py)."""


async def main():
    # invalid filter rejected
    for bad in ("settings", "mine2", "today "):
        try:
            await ws.call("tasks/settings/update", default_filter=bad)
            raise AssertionError(f"default_filter {bad!r} accepted")
        except RuntimeError as err:
            assert "invalid_format" in str(err), err
    print("PASS  invalid filters rejected")

    # the misread 'default_view' payload from 0.1.25 is gone
    try:
        await ws.call("tasks/settings/update", default_view="lists")
        raise AssertionError("default_view still accepted")
    except RuntimeError:
        print("PASS  old default_view payload no longer accepted")

    # set valid + verify stored per user
    await ws.call("tasks/settings/update", default_filter="all")
    state = await ws.call("tasks/state")
    me = [u["id"] for u in state["users"] if u["name"] == "etany"]
    assert me, "no etany user found"
    assert state["settings"]["default_filters"].get(me[0]) == "all", state["settings"]["default_filters"]
    print("PASS  default_filters keyed by user id")

    # every filter id accepted, then restore to mine
    for f in ("mine", "all", "today", "upcoming", "overdue", "unassigned"):
        await ws.call("tasks/settings/update", default_filter=f)
    state = await ws.call("tasks/state")
    assert state["settings"]["default_filters"].get(me[0]) == "unassigned"
    await ws.call("tasks/settings/update", default_filter="mine")
    state = await ws.call("tasks/state")
    assert state["settings"]["default_filters"].get(me[0]) == "mine"
    print("PASS  all six filter ids accepted; restored to mine")