/**
 * Action wiring: single delegated listener on the shadow root. Views render
 * data-action attributes; this module maps them to optimistic mutations.
 */
import { esc, debounce, initials } from "./panel-util.js?v=0.1.13";
import { newDraft, draftFromParse } from "./panel-editor.js?v=0.1.13";
import { renderParsePreviewOnly } from "./panel-view.js?v=0.1.13";
import { renderHistory } from "./panel-views2.js?v=0.1.13";
import { searchIcons } from "./panel-icons.js?v=0.1.13";
import { attachDrag } from "./panel-dnd.js?v=0.1.13";

export function attachActions(host) {
  const root = host.shadowRoot;
  attachDrag(host, root);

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
      host._view = el.dataset.nav;
      host._smart = host._smart || "all";
      if (host._view === "stats") host._loadStats().then(() => host._render()).catch((e) => console.error("[tasks] stats", e));
      host._render();
      break;

    case "smart":
      host._smart = el.dataset.smart;
      host._render();
      break;

    case "toggle-filters":
      host._filtersOpen = !host._filtersOpen;
      host._render();
      break;

    case "owner-filter":
      host._ownerFilter = host._ownerFilter === el.dataset.owner ? null : el.dataset.owner || null;
      host._render();
      break;

    case "tag-filter":
      host._tagFilter = host._tagFilter === el.dataset.tag ? null : el.dataset.tag || null;
      host._render();
      break;

    case "quick-add":
      await submitQuickAdd(host);
      break;

    case "toggle-done": {
      ev.stopPropagation();
      const task = host._taskById(el.dataset.task);
      if (!task) return;
      const now = task.status !== "completed";
      host._mutate(
        () => {
          task.status = now ? "completed" : "open";
          task.completed_at = now ? new Date().toISOString() : null;
        },
        "tasks/complete",
        { task_id: task.id, completed: now }
      );
      break;
    }

    case "open-task":
      if (Date.now() - (host._lastDrag || 0) < 300) break; // drag-release, not a tap
      host._draft = newDraft(host, host._taskById(el.dataset.task));
      host._render();
      break;

    case "new-task":
      host._draft = newDraft(host, null, el.dataset.list || host._currentListId());
      host._render();
      break;

    case "editor-close":
      host._draft = null;
      host._render();
      break;

    /* ----- task editor ----- */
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

    case "draft-reminder": {
      const mins = Number(el.dataset.mins);
      const r = host._draft.reminders;
      host._draft.reminders = r.includes(mins) ? r.filter((x) => x !== mins) : [...r, mins].sort((a, b) => a - b);
      host._render();
      break;
    }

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
      if (host._draft.showIconPicker && !host._draft.iconResults.length) {
        host._draft.iconResults = searchIcons("");
      }
      host._render();
      focusRole(host, "icon-query");
      break;

    case "icon-choose":
      host._draft.icon = el.dataset.icon;
      host._draft.showIconPicker = false;
      host._render();
      break;

    case "draft-untag":
      host._draft.tags.splice(Number(el.dataset.index), 1);
      host._render();
      break;

    case "draft-sub-toggle": {
      const s = host._draft.subtasks[Number(el.dataset.index)];
      s.done = !s.done;
      host._render();
      break;
    }

    case "draft-sub-del":
      host._draft.subtasks.splice(Number(el.dataset.index), 1);
      host._render();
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
      host._view = "list";
      host._openListId = el.dataset.list;
      host._render();
      break;

    case "add-list":
      host._draft = { mode: "list", id: null, name: "", icon: "mdi:format-list-checks", showIconPicker: false, iconQuery: "", iconResults: [], error: null };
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
      host._draft = { mode: "list", ...structuredClone(host._listById(el.dataset.list) || {}), showIconPicker: false, iconQuery: "", iconResults: [], error: null };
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
  if (role === "qa-input") {
    host._qaText = v;
    previewParse(host, v);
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
    case "icon-query":
      d.iconQuery = v;
      d.iconResults = searchIcons(v);
      updateIconGrid(host, d);
      break;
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
  const d = host._draft;
  if (!d) return;
  switch (role) {
    case "due-date": d.due_date = v || null; host._render(); break;
    case "due-time": d.due_time = v || null; break;
    case "recurrence":
      d.recurrence = v ? { type: v, interval: v === "interval" ? 2 : undefined, weekdays: v === "weekdays" ? [0, 4] : undefined } : null;
      host._render();
      break;
    case "interval":
      d.recurrence = { ...(d.recurrence || {}), type: "interval", interval: Number(v) || 1 };
      break;
    default:
      break;
  }
}

function onKeydown(host, ev) {
  const role = ev.target.dataset.role;
  if (ev.key === "Escape") {
    if (host._draft) { host._draft = null; host._render(); }
    return;
  }
  if (ev.key !== "Enter") return;

  if (role === "qa-input") { ev.preventDefault(); submitQuickAdd(host); return; }
  if (!host._draft) return;
  const d = host._draft;
  if (role === "title") { ev.preventDefault(); saveTask(host); return; }
  if (role === "tag-input") {
    ev.preventDefault();
    const tag = ev.target.value.trim().toLowerCase().replace(/^#/, "");
    if (tag && !d.tags.includes(tag)) { d.tags = [...d.tags, tag]; d.tagInput = ""; host._render(); focusRole(host, "tag-input"); }
    return;
  }
  if (role === "sub-input") {
    ev.preventDefault();
    const title = ev.target.value.trim();
    if (title) { d.subtasks = [...d.subtasks, { title, done: false }]; d.subInput = ""; host._render(); focusRole(host, "sub-input"); }
    return;
  }
  if (role === "sub-title") {
    ev.preventDefault();
    saveTask(host);
  }
}

/* ------------------------------------------------------------------ */
/* flows                                                              */
/* ------------------------------------------------------------------ */

const previewParse = debounce(async (host, text) => {
  if (text.trim().length < 3) { clearPreview(host); return; }
  try {
    const parsed = await host._api("tasks/parse", { text, list_id: host._currentListId() || undefined });
    const input = host.shadowRoot.querySelector('[data-role="qa-input"]');
    if (!input || input.value !== text) return; // stale
    host._parsePreview = parsed;
    const slot = host.shadowRoot.querySelector('[data-role="qa-preview-slot"]');
    if (slot) slot.innerHTML = renderParsePreviewOnly(host, parsed);
  } catch {
    /* preview is best-effort */
  }
}, 350);

function clearPreview(host) {
  host._parsePreview = null;
  const slot = host.shadowRoot.querySelector('[data-role="qa-preview-slot"]');
  if (slot) slot.innerHTML = "";
}

async function submitQuickAdd(host) {
  const input = host.shadowRoot.querySelector('[data-role="qa-input"]');
  const text = (input?.value || "").trim();
  if (!text) return;
  if (input) input.value = "";
  host._qaText = "";
  clearPreview(host);
  try {
    const parsed = await host._api("tasks/parse", { text, list_id: host._currentListId() || undefined });
    const listId = parsed.list_id || host._currentListId() || host._lists[0]?.id;
    if (!listId) return;
    const tempId = `tmp-${Date.now()}`;
    host._mutate(
      () => {
        host._tasks = [...host._tasks, {
          id: tempId, list_id: listId, title: parsed.title || text, status: "open",
          due_date: parsed.due_date || null, due_time: parsed.due_time || null,
          priority: parsed.priority || "normal", owners: parsed.owners || [],
          tags: parsed.tags || [], reminders: host._settings?.default_reminders || [],
          subtasks: [], icon: "mdi:checkbox-blank-circle-outline", notes: "", recurrence: parsed.recurrence || null, order: 0,
        }];
      },
      "tasks/add",
      {
        list_id: listId, title: parsed.title || text, due_date: parsed.due_date, due_time: parsed.due_time,
        priority: parsed.priority, owners: parsed.owners, tags: parsed.tags,
        recurrence: parsed.recurrence,
        reminders: (host._settings?.default_reminders || []).length ? host._settings.default_reminders : undefined,
      }
    );
  } catch (err) {
    console.error("[tasks] quick add failed", err);
  }
}

async function saveTask(host) {
  const d = host._draft;
  if (!d) return;
  if (!d.title.trim()) { d.error = "Give the task a title"; host._render(); return; }
  if (!d.list_id) { d.error = "Pick a list"; host._render(); return; }
  const fields = {
    title: d.title.trim(), notes: d.notes, icon: d.icon, owners: d.owners,
    due_date: d.due_date, due_time: d.due_time || null, reminders: d.reminders,
    recurrence: d.recurrence, priority: d.priority, tags: d.tags, subtasks: d.subtasks,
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

function updateIconGrid(host, d) {
  const grid = host.shadowRoot.querySelector('[data-role="icon-grid"]');
  if (!grid) return;
  grid.innerHTML = d.iconResults
    .map((icon) => `<button class="icon-cell ${d.icon === icon ? "icon-cell-on" : ""}" data-action="icon-choose" data-icon="${icon}"><ha-icon icon="${icon}"></ha-icon></button>`)
    .join("");
}
