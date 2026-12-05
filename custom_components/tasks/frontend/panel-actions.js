/**
 * Action wiring: single delegated listener on the shadow root. Views render
 * data-action attributes; this module maps them to optimistic mutations.
 */
import { esc, initials, debounce } from "./panel-util.js?v=0.1.19";
import { newDraft, draftFromParse, renderSmartPreviewOnly } from "./panel-editor.js?v=0.1.19";
import { renderHistory } from "./panel-views2.js?v=0.1.19";
import { pushRecentIcon } from "./panel-icons.js?v=0.1.19";
import { attachDrag, attachGestures } from "./panel-dnd.js?v=0.1.19";

export function attachActions(host) {
  const root = host.shadowRoot;
  attachDrag(host, root);
  attachGestures(host, root);

  root.addEventListener("click", (ev) => {
    const el = ev.target.closest("[data-action]");
    if (!el) return;
    const action = el.dataset.action;
    ev.stopPropagation();
    run(host, action, el, ev);
  });

  root.addEventListener("input", (ev) => onInput(host, ev));
  root.addEventListener("change", (ev) => onChange(host, ev));
  root.addEventListener("keydown", (ev) => onKeydown(host, ev));
}

/* ------------------------------------------------------------------ */

async function run(host, action, el, ev) {
  switch (action) {
    case "nav":
      host._navigate(el.dataset.nav, null, { root: true });
      if (host._view === "stats") host._loadStats().then(() => host._render()).catch((e) => console.error("[tasks] stats", e));
      break;

    case "back":
      host._goBack();
      break;

    case "smart":
      host._smart = el.dataset.smart;
      host._render();
      break;

    case "toggle-done": {
      ev.stopPropagation();
      const task = host._taskById(el.dataset.task);
      if (!task) return;
      host._completeTask(task.id, task.status !== "completed");
      break;
    }

    case "open-task": {
      const t = Date.now();
      if (t - (host._lastDrag || 0) < 300 || t - (host._lastSwipe || 0) < 400 || t - (host._lastPress || 0) < 600) break;
      const task = host._taskById(el.dataset.task);
      if (!task) break;
      host._draft = newDraft(host, task);
      host._focusNew = true;
      host._render();
      break;
    }

    case "new-task":
      host._parsePreview = null;
      host._draft = newDraft(host, null, el.dataset.list || host._currentListId());
      host._focusNew = true;
      host._render();
      break;

    case "smart-apply":
      await applySmart(host);
      break;

    case "editor-close":
      host._draft = null;
      host._parsePreview = null;
      host._render();
      break;

    /* ----- task editor ----- */
    case "reminders-toggle":
      host._draft.showReminders = !host._draft.showReminders;
      host._render();
      break;

    case "draft-reminder": {
      const mins = Number(el.dataset.mins);
      const r = host._draft.reminders;
      host._draft.reminders = r.includes(mins) ? r.filter((x) => x !== mins) : [...r, mins].sort((a, b) => a - b);
      host._render();
      break;
    }
    case "draft-list":
      host._draft.list_id = el.dataset.list;
      host._render();
      break;

    case "draft-owner": {
      const id = el.dataset.owner;
      const o = host._draft.owners;
      host._draft.owners = o.includes(id) ? o.filter((x) => x !== id) : [...o, id];
      host._render();
      break;
    }

    case "draft-due-quick":
      host._draft.due_date = el.dataset.due;
      host._render();
      break;

    case "draft-clear-due":
      host._draft.due_date = null;
      host._draft.due_time = null;
      host._render();
      break;

    case "draft-weekday": {
      const d = Number(el.dataset.day);
      const rec = { ...(host._draft.recurrence || { type: "weekdays" }) };
      rec.type = "weekdays";
      const w = new Set(rec.weekdays || []);
      if (w.has(d)) w.delete(d);
      else w.add(d);
      rec.weekdays = [...w].sort();
      host._draft.recurrence = rec;
      host._render();
      break;
    }

    case "draft-priority":
      host._draft.priority = el.dataset.prio;
      host._render();
      break;

    case "icon-pick":
      host._draft.showIconPicker = !host._draft.showIconPicker;
      host._render();
      break;

    case "icon-choose":
      host._draft.icon = el.dataset.icon;
      host._draft.showIconPicker = false;
      pushRecentIcon(el.dataset.icon);
      host._render();
      break;

    case "draft-sub-toggle": {
      const subs = host._draft.subtasks;
      const s = subs[Number(el.dataset.index)];
      s.done = !s.done;
      host._render();
      // last step ticked → small celebration on the step list
      if (s.done && subs.length && subs.every((x) => x.done)) {
        if (navigator.vibrate) navigator.vibrate([10, 40, 12]);
        const rows = host.shadowRoot.querySelectorAll(".sub-row");
        const anchor = rows[Math.min(Number(el.dataset.index) + 1, rows.length - 1)];
        if (anchor) {
          anchor.classList.add("sub-celebrate");
          const burst = document.createElement("span");
          burst.className = "mini-burst";
          burst.innerHTML = "<i></i><i></i><i></i><i></i><i></i><i></i>";
          anchor.appendChild(burst);
          setTimeout(() => { anchor.classList.remove("sub-celebrate"); burst.remove(); }, 900);
        }
      }
      break;
    }

    case "draft-sub-del":
      host._draft.subtasks.splice(Number(el.dataset.index), 1);
      host._render();
      break;

    case "draft-sub-add":
      addStep(host, el);
      break;

    case "task-save":
      await saveTask(host);
      break;

    case "task-delete":
      if (host._draft.id) {
        const id = host._draft.id;
        host._draft = null;
        host._mutate(() => { host._tasks = host._tasks.filter((t) => t.id !== id); }, "tasks/delete", { ids: [id] });
      }
      break;

    /* ----- lists ----- */
    case "goto-list":
      host._navigate("list", el.dataset.list);
      break;

    case "add-list":
      host._draft = { mode: "list", id: null, name: "", icon: "mdi:format-list-checks", showIconPicker: false, error: null };
      host._render();
      break;

    case "list-save":
      await saveList(host);
      break;

    case "list-delete":
      if (host._draft.id) {
        const id = host._draft.id;
        host._draft = null;
        host._mutate(() => {
          host._lists = host._lists.filter((l) => l.id !== id);
          host._tasks = host._tasks.filter((t) => t.list_id !== id);
        }, "tasks/lists/delete", { list_id: id });
        if (host._openListId === id) { host._view = "lists"; host._openListId = null; }
      }
      break;

    case "edit-list":
      host._draft = { mode: "list", ...structuredClone(host._listById(el.dataset.list) || {}), showIconPicker: false, error: null };
      host._render();
      break;

    /* ----- history ----- */
    case "reopen": {
      const task = host._taskById(el.dataset.task);
      if (task) {
        host._mutate(() => { task.status = "open"; task.completed_at = null; }, "tasks/complete", { task_id: task.id, completed: false });
      }
      break;
    }

    /* ----- settings ----- */
    case "default-reminder": {
      const mins = Number(el.dataset.mins);
      const cur = new Set(host._settings.default_reminders || []);
      if (cur.has(mins)) cur.delete(mins);
      else cur.add(mins);
      const list = [...cur].sort((a, b) => a - b);
      host._mutate(() => { host._settings = { ...host._settings, default_reminders: list }; }, "tasks/settings/update", { default_reminders: list });
      break;
    }

    case "digest-toggle": {
      const enabled = el.checked;
      host._mutate(() => { host._settings = { ...host._settings, digest_enabled: enabled }; }, "tasks/settings/update", { digest_enabled: enabled });
      break;
    }

    case "refresh-devices":
      host._testResult = null;
      await host._refreshDevices();
      host._render();
      break;

    case "notify-test": {
      const dev = el.dataset.device;
      host._testResult = { dev, ok: false, err: "sending…" };
      host._render();
      try {
        await host._hass.callService("notify", dev.replace(/^notify\./, ""), {
          title: "Tasks: test notification",
          message: "Push reminders from Tasks are working ✔",
          data: { tag: "tasks-test" },
        });
        host._testResult = { dev, ok: true };
      } catch (err) {
        host._testResult = { dev, ok: false, err: String(err?.message || err) };
      }
      host._render();
      break;
    }
    /* ----- long-press action sheet ----- */
    case "sheet-close":
      host._actionSheet = null;
      host._render();
      break;

    case "sheet-owner": {
      const task = host._taskById(host._actionSheet);
      if (!task) break;
      const id = el.dataset.owner;
      const owners = task.owners.includes(id) ? task.owners.filter((o) => o !== id) : [...task.owners, id];
      host._mutate(() => { task.owners = owners; }, "tasks/update", { task_id: task.id, owners });
      break;
    }

    case "sheet-prio": {
      const task = host._taskById(host._actionSheet);
      if (!task) break;
      host._mutate(() => { task.priority = el.dataset.prio; }, "tasks/update", { task_id: task.id, priority: el.dataset.prio });
      break;
    }

    case "sheet-due": {
      const task = host._taskById(host._actionSheet);
      if (!task) break;
      const due = el.dataset.due === "clear" ? null : el.dataset.iso || null;
      host._mutate(() => { task.due_date = due; }, "tasks/update", { task_id: task.id, due_date: due });
      host._actionSheet = null;
      host._render();
      break;
    }

    case "sheet-done": {
      const task = host._taskById(host._actionSheet);
      if (!task) break;
      host._actionSheet = null;
      host._completeTask(task.id, task.status === "open");
      break;
    }

    case "sheet-delete": {
      const id = host._actionSheet;
      const task = host._taskById(id);
      if (!task) break;
      host._actionSheet = null;
      host._mutate(() => { host._tasks = host._tasks.filter((t) => t.id !== id); }, "tasks/delete", { ids: [id] });
      break;
    }

    case "snackbar-undo": {
      const snap = host._snackbar;
      host._snackbar = null;
      if (snap?.undo) snap.undo();
      host._render();
      break;
    }
    default:
      break;
  }
}

/* ------------------------------------------------------------------ */
/* input / change / keydown                                           */
/* ------------------------------------------------------------------ */

function onInput(host, ev) {
  const role = ev.target.dataset.role;
  const v = ev.target.value;
  if (role === "smart-input") {
    previewSmart(host, v);
    return;
  }
  if (role === "search") {
    host._histSearch = v;
    const area = host.shadowRoot.querySelector('[data-role="hist-area"]');
    if (area) area.innerHTML = renderHistory(host);
    return;
  }
  if (!host._draft) return;
  const d = host._draft;
  switch (role) {
    case "title": d.title = v; break;
    case "notes": d.notes = v; break;
    case "list-name": d.name = v; break;
    case "sub-input": d.subInput = v; break;
    case "sub-title": {
      const s = d.subtasks[Number(ev.target.dataset.index)];
      if (s) s.title = v;
      break;
    }
    /* ----- long-press action sheet ----- */
    case "sheet-close":
      host._actionSheet = null;
      host._render();
      break;

    case "sheet-owner": {
      const task = host._taskById(host._actionSheet);
      if (!task) break;
      const id = el.dataset.owner;
      const owners = task.owners.includes(id) ? task.owners.filter((o) => o !== id) : [...task.owners, id];
      host._mutate(() => { task.owners = owners; }, "tasks/update", { task_id: task.id, owners });
      break;
    }

    case "sheet-prio": {
      const task = host._taskById(host._actionSheet);
      if (!task) break;
      host._mutate(() => { task.priority = el.dataset.prio; }, "tasks/update", { task_id: task.id, priority: el.dataset.prio });
      break;
    }

    case "sheet-due": {
      const task = host._taskById(host._actionSheet);
      if (!task) break;
      const due = el.dataset.due === "clear" ? null : el.dataset.iso || null;
      host._mutate(() => { task.due_date = due; }, "tasks/update", { task_id: task.id, due_date: due });
      host._actionSheet = null;
      host._render();
      break;
    }

    case "sheet-done": {
      const task = host._taskById(host._actionSheet);
      if (!task) break;
      host._actionSheet = null;
      host._completeTask(task.id, task.status === "open");
      break;
    }

    case "sheet-delete": {
      const id = host._actionSheet;
      const task = host._taskById(id);
      if (!task) break;
      host._actionSheet = null;
      host._mutate(() => { host._tasks = host._tasks.filter((t) => t.id !== id); }, "tasks/delete", { ids: [id] });
      break;
    }

    case "snackbar-undo": {
      const snap = host._snackbar;
      host._snackbar = null;
      if (snap?.undo) snap.undo();
      host._render();
      break;
    }
    default:
      break;
  }
}

function onChange(host, ev) {
  const role = ev.target.dataset.role;
  const v = ev.target.value;
  if (role === "device-user") { applyDeviceMap(host, ev); return; }
  if (role === "digest-time") {
    host._mutate(() => { host._settings = { ...host._settings, digest_time: v }; }, "tasks/settings/update", { digest_time: v });
    return;
  }
  if (role === "sort") {
    host._sort = v;
    host._render();
    return;
  }
  if (role === "smart-select") {
    host._smart = v;
    host._render();
    return;
  }
  const d = host._draft;
  if (!d) return;
  switch (role) {
    case "draft-list-select": d.list_id = v; break;
    case "due-date": d.due_date = v || null; host._render(); break;
    case "due-time": d.due_time = v || null; break;
    case "recurrence":
      d.recurrence = v ? { type: v, interval: v === "interval" ? 2 : undefined, weekdays: v === "weekdays" ? [0, 4] : undefined } : null;
      host._render();
      break;
    case "interval":
      d.recurrence = { ...(d.recurrence || {}), type: "interval", interval: Number(v) || 1 };
      break;
    /* ----- long-press action sheet ----- */
    case "sheet-close":
      host._actionSheet = null;
      host._render();
      break;

    case "sheet-owner": {
      const task = host._taskById(host._actionSheet);
      if (!task) break;
      const id = el.dataset.owner;
      const owners = task.owners.includes(id) ? task.owners.filter((o) => o !== id) : [...task.owners, id];
      host._mutate(() => { task.owners = owners; }, "tasks/update", { task_id: task.id, owners });
      break;
    }

    case "sheet-prio": {
      const task = host._taskById(host._actionSheet);
      if (!task) break;
      host._mutate(() => { task.priority = el.dataset.prio; }, "tasks/update", { task_id: task.id, priority: el.dataset.prio });
      break;
    }

    case "sheet-due": {
      const task = host._taskById(host._actionSheet);
      if (!task) break;
      const due = el.dataset.due === "clear" ? null : el.dataset.iso || null;
      host._mutate(() => { task.due_date = due; }, "tasks/update", { task_id: task.id, due_date: due });
      host._actionSheet = null;
      host._render();
      break;
    }

    case "sheet-done": {
      const task = host._taskById(host._actionSheet);
      if (!task) break;
      host._actionSheet = null;
      host._completeTask(task.id, task.status === "open");
      break;
    }

    case "sheet-delete": {
      const id = host._actionSheet;
      const task = host._taskById(id);
      if (!task) break;
      host._actionSheet = null;
      host._mutate(() => { host._tasks = host._tasks.filter((t) => t.id !== id); }, "tasks/delete", { ids: [id] });
      break;
    }

    case "snackbar-undo": {
      const snap = host._snackbar;
      host._snackbar = null;
      if (snap?.undo) snap.undo();
      host._render();
      break;
    }
    default:
      break;
  }
}

function onKeydown(host, ev) {
  const role = ev.target.dataset.role;
  if (ev.key === "Escape") {
    if (host._actionSheet) { host._actionSheet = null; host._render(); return; }
    if (host._draft) { host._draft = null; host._render(); }
    return;
  }
  if (ev.key !== "Enter") return;

  if (role === "smart-input") { ev.preventDefault(); applySmart(host); return; }
  if (!host._draft) return;
  if (role === "title") { ev.preventDefault(); saveTask(host); return; }
  if (role === "sub-input") { ev.preventDefault(); addStep(host); return; }
  if (role === "sub-title") {
    ev.preventDefault();
    saveTask(host);
  }
}

async function applySmart(host) {
  const d = host._draft;
  if (!d) return;
  const input = host.shadowRoot.querySelector('[data-role="smart-input"]');
  const text = (input?.value || "").trim();
  if (!text) return;
  try {
    const parsed = d.smartPreview
      && (d.smartPreviewText || text) === text
      ? d.smartPreview
      : await host._api("tasks/parse", { text, list_id: d.list_id || undefined });
    draftFromParse(d, parsed);
    d.smartPreview = null;
    d.smartPreviewText = null;
    host._render();
  } catch (err) {
    console.error("[tasks] smart apply failed", err);
  }
}

const previewSmart = debounce(async (host, text) => {
  const d = host._draft;
  if (!d) return;
  if (text.trim().length < 3) { d.smartPreview = null; clearSmartSlot(host); return; }
  try {
    const parsed = await host._api("tasks/parse", { text, list_id: d.list_id || undefined });
    const live = host.shadowRoot.querySelector('[data-role="smart-input"]');
    if (!live || live.value !== text) return; // stale
    d.smartPreview = parsed;
    d.smartPreviewText = text;
    const slot = host.shadowRoot.querySelector('[data-role="smart-preview-slot"]');
    if (slot) slot.innerHTML = renderSmartPreviewOnly(host, parsed);
  } catch { /* preview is best-effort */ }
}, 350);

function clearSmartSlot(host) {
  const slot = host.shadowRoot.querySelector('[data-role="smart-preview-slot"]');
  if (slot) slot.innerHTML = "";
}

function addStep(host, el) {
  const d = host._draft;
  const input = host.shadowRoot.querySelector('[data-role="sub-input"]');
  const title = ((input && input.value) || d.subInput || "").trim();
  if (!title) return;
  d.subtasks = [...d.subtasks, { title, done: false }];
  d.subInput = "";
  host._render();
  focusRole(host, "sub-input");
}

/* ------------------------------------------------------------------ */
/* flows                                                              */
/* ------------------------------------------------------------------ */

async function saveTask(host) {
  const d = host._draft;
  if (!d) return;
  if (!d.title.trim()) { d.error = "Give the task a title"; host._render(); return; }
  if (!d.list_id) { d.error = "Pick a list"; host._render(); return; }
  const fields = {
    title: d.title.trim(), notes: d.notes, icon: d.icon, owners: d.owners,
    due_date: d.due_date, due_time: d.due_time || null, reminders: d.reminders,
    recurrence: d.recurrence, priority: d.priority, subtasks: d.subtasks,
  };
  // strip empty strings → backend treats "" as invalid ISO
  if (!fields.due_date) fields.due_date = null;
  if (!fields.due_time) fields.due_time = null;

  const applyLocal = () => {
    if (d.id) {
      const t = host._taskById(d.id);
      if (t) Object.assign(t, fields);
    } else {
      host._tasks = [...host._tasks, { id: `tmp-${Date.now()}`, list_id: d.list_id, status: "open", ...fields }];
    }
  };
  host._draft = null;
  try {
    if (d.id) {
      host._mutate(applyLocal, "tasks/update", { task_id: d.id, ...fields });
    } else {
      host._mutate(applyLocal, "tasks/add", { list_id: d.list_id, ...fields });
    }
  } catch (err) {
    console.error(err);
  }
}

async function saveList(host) {
  const d = host._draft;
  if (!d || !d.name.trim()) { if (d) { d.error = "Name the list"; host._render(); } return; }
  const applyLocal = () => {
    if (d.id) {
      const l = host._listById(d.id);
      if (l) Object.assign(l, { name: d.name.trim(), icon: d.icon });
    } else {
      host._lists = [...host._lists, { id: `tmp-${Date.now()}`, name: d.name.trim(), icon: d.icon }];
    }
  };
  host._draft = null;
  if (d.id) {
    host._mutate(applyLocal, "tasks/lists/update", { list_id: d.id, name: d.name.trim(), icon: d.icon });
  } else {
    host._mutate(applyLocal, "tasks/lists/add", { name: d.name.trim(), icon: d.icon });
  }
}

async function applyDeviceMap(host, ev) {
  const device = ev.target.dataset.device;
  const userId = ev.target.value || null;
  const map = { ...(host._settings.notify_devices || {}) };
  if (userId) map[device] = userId;
  else delete map[device];
  host._mutate(() => { host._settings = { ...host._settings, notify_devices: map }; }, "tasks/settings/update", { notify_devices: map });
}

/* ------------------------------------------------------------------ */
/* surgical DOM updates (avoid re-render that kills focus)            */
/* ------------------------------------------------------------------ */

function focusRole(host, role) {
  requestAnimationFrame(() => {
    const el = host.shadowRoot.querySelector(`[data-role="${role}"]`);
    if (el) el.focus();
  });
}

