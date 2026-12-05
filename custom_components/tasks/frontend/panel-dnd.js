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
      if (!t) continue;
      byList.set(t.list_id, [...(byList.get(t.list_id) || []), id]);
    }
    for (const [listId, sub] of byList) {
      if (sub.length < 2) continue;
      host._mutate(
        () => { sub.forEach((id, i) => { const t = host._taskById(id); if (t) t.order = i; }); },
        "tasks/reorder",
        { list_id: listId, ids: sub },
      );
    }
  };

  grip.addEventListener("pointermove", onMove);
  grip.addEventListener("pointerup", onUp);
  grip.addEventListener("pointercancel", onUp);
}
