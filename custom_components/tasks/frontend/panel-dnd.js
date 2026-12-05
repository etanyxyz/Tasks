/**
 * Touch-capable drag & drop reordering via Pointer Events (works for
 * mouse + touch + pen). Grips render only when sort mode is "manual";
 * on drop we send one tasks/reorder per list, so even a flat global
 * view keeps each list's own order consistent.
 */
export function attachDrag(host, root) {
  root.addEventListener("pointerdown", (ev) => {
    const grip = ev.target.closest?.("[data-action=drag-handle]");
    if (!grip) return;
    ev.preventDefault();
    startDrag(host, grip, ev);
  });
}

function startDrag(host, grip, ev0) {
  const row = grip.closest(".task");
  const list = row?.parentElement;
  if (!row || !list) return;
  const startY = ev0.clientY;
  const offsetY = startY - row.getBoundingClientRect().top;
  let ty = 0;
  let moved = false;
  try { grip.setPointerCapture(ev0.pointerId); } catch { /* older engines */ }

  const onMove = (ev) => {
    if (!moved && Math.abs(ev.clientY - startY) < 5) return;
    moved = true;
    row.classList.add("dragging");
    const targetY = ev.clientY - offsetY;
    const sibs = [...list.querySelectorAll(".task:not(.dragging)")];
    let ref = null;
    for (const s of sibs) {
      const r = s.getBoundingClientRect();
      if (targetY < r.top + r.height / 2) { ref = s; break; }
    }
    if (ref !== row) list.insertBefore(row, ref);
    const r = row.getBoundingClientRect(); // includes previous transform
    ty = targetY - (r.top - ty);
    row.style.transform = `translateY(${ty}px)`;
    ev.preventDefault();
  };

  const onUp = () => {
    grip.removeEventListener("pointermove", onMove);
    grip.removeEventListener("pointerup", onUp);
    grip.removeEventListener("pointercancel", onUp);
    if (!moved) return;
    host._lastDrag = Date.now();
    row.classList.remove("dragging");
    row.style.transform = "";
    const ids = [...list.querySelectorAll(".task")].map((el) => el.dataset.task);
    const byList = new Map();
    for (const id of ids) {
      const t = host._taskById(id);
      if (!t || t.status !== "open") continue;
      byList.set(t.list_id, [...(byList.get(t.list_id) || []), id]);
    }
    for (const [listId, visible] of byList) {
      // Merge with hidden (filtered-out) tasks so their positions survive:
      // visible tasks take the sorted set of order slots they previously
      // occupied, in the new DOM order; hidden tasks keep their own slots.
      const all = host._tasks.filter((t) => t.list_id === listId && t.status === "open");
      const visibleSet = new Set(visible);
      const slots = visible
        .map((id) => host._taskById(id)?.order || 0)
        .sort((a, b) => a - b);
      const orderOf = new Map();
      visible.forEach((id, i) => orderOf.set(id, slots[i]));
      for (const t of all) {
        if (!visibleSet.has(t.id)) orderOf.set(t.id, t.order || 0);
      }
      const full = [...all]
        .sort((a, b) => (orderOf.get(a.id) || 0) - (orderOf.get(b.id) || 0))
        .map((t) => t.id);
      if (full.length < 2) continue;
      host._mutate(
        () => { full.forEach((id, i) => { const t = host._taskById(id); if (t) t.order = i; }); },
        "tasks/reorder",
        { list_id: listId, ids: full },
      );
    }
  };

  grip.addEventListener("pointermove", onMove);
  grip.addEventListener("pointerup", onUp);
  grip.addEventListener("pointercancel", onUp);
}

/**
 * Row gestures: swipe left to complete, long-press for the quick-action sheet.
 * Vertical panning stays native (rows set touch-action: pan-y), so scrolling
 * is unaffected.
 */
export function attachGestures(host, root) {
  root.addEventListener("pointerdown", (ev) => {
    if (ev.pointerType === "mouse") return; // gestures are touch/pen only
    const row = ev.target.closest?.(".task");
    if (!row) return;
    // let buttons, ticks and drag handles inside the row keep their own meaning
    if (ev.target !== row && ev.target.closest("button, .drag-handle")) return;
    const startX = ev.clientX;
    const startY = ev.clientY;
    let mode = "pending"; // pending -> swipe | press
    let dx = 0;
    let done = false;

    const timer = setTimeout(() => {
      if (mode === "pending") {
        mode = "pressed";
        host._lastPress = Date.now(); // suppress the click that follows
        if (navigator.vibrate) navigator.vibrate(8);
        openActionSheet(host, row.dataset.task);
      }
    }, 480);

    const onMove = (ev2) => {
      dx = ev2.clientX - startX;
      const dy = ev2.clientY - startY;
      if (mode === "pending") {
        if (Math.abs(dy) > 10 && Math.abs(dy) > Math.abs(dx)) { mode = "scroll"; clear(); }
        else if (dx < -10) { mode = "swipe"; clear(); }
        else return;
      }
      if (mode !== "swipe") return;
      ev2.preventDefault();
      const shift = Math.max(dx, -110);
      row.style.transform = `translateX(${shift}px)`;
      row.classList.toggle("swipe-arm", shift < -64);
    };

    const onUp = () => {
      clear();
      if (mode !== "swipe") return;
      row.style.transform = "";
      row.classList.remove("swipe-arm");
      if (dx < -70 && !done) {
        done = true;
        host._lastSwipe = Date.now();
        host._completeTask(row.dataset.task, true);
      }
    };

    const clear = () => { clearTimeout(timer); };

    row.addEventListener("pointermove", onMove);
    row.addEventListener("pointerup", onUp);
    row.addEventListener("pointercancel", onUp);
    try { row.setPointerCapture(ev.pointerId); } catch { /* older engines */ }
  });
}

function openActionSheet(host, taskId) {
  host._actionSheet = taskId;
  host._render();
}
