"""M1 smoke test: lists, tasks, completion, recurrence, subtasks, stats, subscribe."""

async def main():
    state = await ws.call("tasks/state")
    print("lists:", [l["name"] for l in state["lists"]])
    print("users:", state["users"])
    print("notify_devices:", state.get("notify_devices"))
    assert len(state["lists"]) >= 1
    # Companion devices come from the entity registry (platform mobile_app),
    # not the entity_id prefix: renamed devices must still be detected.
    assert isinstance(state.get("notify_devices"), list)
    assert "notify.notifier" not in [d["id"] for d in state["notify_devices"]]  # demo platform excluded
    assert "notify.sm_a525f" in [d["id"] for d in state["notify_devices"]]  # renamed device detected

    home = state["lists"][0]

    # cleanup leftovers from previous runs
    for lst in state["lists"]:
        if lst["name"] in ("Test List", "Probe"):
            await ws.call("tasks/lists/delete", list_id=lst["id"])

    # subscribe for live pushes
    sub_id, events = await ws.subscribe("tasks/subscribe")
    await ws.drain(0.3)
    assert events, "no initial state push"

    # add list
    res = await ws.call("tasks/lists/add", name="Test List", icon="mdi:flask")
    test_list = res["list"]

    # add task with fields
    res = await ws.call(
        "tasks/add", list_id=test_list["id"], title="Test task",
        icon="mdi:broom", owners=[state["users"][0]["id"]],
        due_date="2026-12-10", due_time="17:00", reminders=[30, 1440],
        priority="high", tags=["chores"],
        subtasks=[{"title": "step 1"}, {"title": "step 2"}],
        notes="hello",
    )
    task = res["task"]
    assert task["reminders"] == [30, 1440]
    assert len(task["subtasks"]) == 2

    # quick-add parse
    parsed = await ws.call("tasks/parse", text="bins tomorrow 5pm #home !high")
    print("parsed:", parsed)
    assert parsed["due_date"], "quick-add date not parsed"
    assert parsed["due_time"] == "17:00", parsed
    assert parsed["priority"] == "high"
    assert parsed["tags"] == [], parsed  # tags feature removed; token stripped only
    assert "bins" == parsed["title"], parsed["title"]
    assert "#" not in parsed["title"], parsed["title"]

    # quick-add create
    res = await ws.call("tasks/add", text="water plants tomorrow 9am")
    qa_task = res["task"]
    assert qa_task["due_time"] == "09:00", qa_task

    # update
    await ws.call("tasks/update", task_id=task["id"], priority="urgent", due_time=None)
    # complete -> check history fields
    res = await ws.call("tasks/complete", task_id=task["id"], completed=True)
    assert res["task"]["status"] == "completed"
    assert res["task"]["completed_by"]
    # reopen
    res = await ws.call("tasks/complete", task_id=task["id"], completed=False)
    assert res["task"]["status"] == "open"

    # recurrence: daily task completes -> spawns next
    res = await ws.call(
        "tasks/add", list_id=test_list["id"], title="Daily chore",
        due_date="2026-12-04", due_time="08:00",
        recurrence={"type": "daily"},
    )
    rec = res["task"]
    res = await ws.call("tasks/complete", task_id=rec["id"], completed=True)
    spawned = res["spawned"]
    assert spawned and spawned["due_date"] == "2026-12-05", spawned
    assert spawned["status"] == "open"

    # reorder
    await ws.call("tasks/reorder", list_id=test_list["id"], ids=[qa_task["id"], task["id"]])

    # snooze
    res = await ws.call("tasks/snooze", task_id=task["id"], minutes=60)
    assert res["task"]["snoozed_until"]

    # stats ("Test task" was reopened, so only the recurring task counts)
    stats = await ws.call("tasks/stats")
    print("stats:", {k: v for k, v in stats.items() if k != "per_user"})
    assert stats["total_completed"] >= 1

    # live push arrived for mutations
    await ws.drain(0.5)
    assert len(events) >= 5, f"expected live pushes, got {len(events)}"
    latest = events[-1]
    assert any(t["id"] == spawned["id"] for t in latest["tasks"])

    # todo entities exist
    states = await ws.call("get_states")
    todos = [s["entity_id"] for s in states if s["entity_id"].startswith("todo.")]
    print("todo entities:", todos)
    assert any("test_list" in e for e in todos)

    # services
    await ws.call("call_service", domain="tasks", service="add_task",
                  service_data={"text": "service task tomorrow", "list": "Test List"})
    resp = await ws.call("call_service", domain="tasks", service="list_tasks",
                         service_data={"filter": "all"}, return_response=True)
    print("service list_tasks:", resp)

    # cleanup test list
    await ws.call("tasks/lists/delete", list_id=test_list["id"])
    state = await ws.call("tasks/state")
    assert all(l["id"] != test_list["id"] for l in state["lists"])
    print("M1 SMOKE TEST: ALL PASS")
