/**
 * View builders: everything returns HTML strings; click handling lives in
 * panel-actions.js via data-action attributes. `host` is the panel element
 * (data mixin provides state).
 */
import { esc, dueLabel, timeLabel, isOverdue, isToday, initials, avatarColor, localDayKey, dueMoment, recLabel } from "./panel-util.js?v=0.1.23";
import { ALL_ICONS, recentIcons } from "./panel-icons.js?v=0.1.23";

export const VIEWS = { today: "Today", lists: "Lists", history: "History", stats: "Stats", settings: "Settings" };

const FILTER_OPTIONS = [
  ["mine", "Mine"],
  ["all", "All"],
  ["today", "Today"],
  ["upcoming", "Upcoming"],
  ["overdue", "Overdue"],
  ["unassigned", "Unassigned"],
];
export { FILTER_OPTIONS };

const SORT_OPTIONS = [
  ["smart", "Due date"], ["priority", "Priority"], ["alpha", "A–Z"],
  ["created", "Newest"], ["manual", "Manual"],
];
export { SORT_OPTIONS };

const REMINDER_LABELS = {
  0: "at due", 5: "5m", 15: "15m", 30: "30m", 60: "1h", 120: "2h",
  240: "4h", 720: "12h", 1440: "1d", 2880: "2d", 10080: "1w",
};
export { REMINDER_LABELS };

/* ------------------------------------------------------------------ */

export function renderTopbar(host) {
  const user = host._users.find((u) => u.id === host._userId);
  const open = host._openTasks.length;
  const date = new Date().toLocaleDateString(undefined, {
    weekday: "long", day: "numeric", month: "long",
  });
  return `
    <header class="topbar">
      <div class="topbar-left">
        <button class="icon-btn back-btn" data-action="back" aria-label="Back"><ha-icon icon="mdi:arrow-left"></ha-icon></button>
        <div>
          <div class="app-title"><ha-icon icon="mdi:format-list-checks"></ha-icon> Tasks</div>
          <div class="app-date">${esc(date)}</div>
        </div>
      </div>
      <div class="topbar-right">
        <span class="chip count-chip" title="${open} open">
          <ha-icon icon="mdi:clipboard-text-clock-outline"></ha-icon> ${open} open
        </span>
        <span class="avatar" style="background:${avatarColor(host._userId || "x")}">${esc(initials(user?.name))}</span>
      </div>
    </header>`;
}


/**
 * One compact bar: a view dropdown (default "Mine") + sort dropdown.
 * Replaces the old chip row + expandable filter panel.
 */
export function renderFilterBar(host) {
  const counts = {};
  for (const [id] of FILTER_OPTIONS) counts[id] = countSmart(host, id);
  return `
    <div class="filterbar">
      <label class="pick">
        <select data-role="smart-select" aria-label="Filter">
          ${FILTER_OPTIONS.map(([v, l]) =>
            `<option value="${v}" ${host._smart === v ? "selected" : ""}>${l}${counts[v] ? ` (${counts[v]})` : ""}</option>`).join("")}
        </select>
        <ha-icon class="pick-arrow" icon="mdi:chevron-down"></ha-icon>
      </label>
      <label class="pick pick-sort">
        <ha-icon class="pick-ico" icon="mdi:sort-variant"></ha-icon>
        <select data-role="sort" aria-label="Sort">
          ${SORT_OPTIONS.map(([v, l]) => `<option value="${v}" ${host._sort === v ? "selected" : ""}>${l}</option>`).join("")}
        </select>
      </label>
      ${host._sort === "manual"
        ? `<span class="pick-hint"><ha-icon icon="mdi:drag-vertical"></ha-icon> drag to order</span>` : ""}
    </div>`;
}

function countSmart(host, id) {
  const tasks = host._openTasks;
  switch (id) {
    case "all": return tasks.length;
    case "mine": return tasks.filter((t) => host._isMine(t)).length;
    case "today": return tasks.filter((t) => isToday(t) || isOverdue(t)).length;
    case "upcoming":
      return tasks.filter((t) => t.due_date && !isToday(t) && !isOverdue(t) && t.due_date > localDayKey(new Date())).length;
    case "overdue": return tasks.filter(isOverdue).length;
    case "unassigned": return tasks.filter((t) => !t.owners.length).length;
    default: return 0;
  }
}

/* ------------------------------------------------------------------ */
/* Task list                                                          */
/* ------------------------------------------------------------------ */

export function filterAndSortTasks(host, tasks) {
  let list = tasks;
  switch (host._smart) {
    case "mine": list = list.filter((t) => host._isMine(t)); break;
    case "today": list = list.filter((t) => isToday(t) || isOverdue(t)); break;
    case "upcoming": list = list.filter((t) => t.due_date && !isToday(t) && !isOverdue(t)); break;
    case "overdue": list = list.filter(isOverdue); break;
    case "unassigned": list = list.filter((t) => !t.owners.length); break;
    default: break;
  }
  const prioRank = { urgent: 0, high: 1, normal: 2, low: 3 };
  const bySmart = (a, b) => {
    const ma = dueMoment(a), mb = dueMoment(b);
    if (!ma && mb) return 1;
    if (ma && !mb) return -1;
    if (ma && mb) return ma - mb;
    return (a.order || 0) - (b.order || 0);
  };
  const sorters = {
    smart: bySmart,
    priority: (a, b) => prioRank[a.priority] - prioRank[b.priority] || bySmart(a, b),
    alpha: (a, b) => a.title.localeCompare(b.title),
    created: (a, b) => (b.created_at || "").localeCompare(a.created_at || ""),
    manual: (a, b) => (a.order || 0) - (b.order || 0),
  };
  return [...list].sort(sorters[host._sort] || sorters.smart);
}

export function renderTaskSection(host, tasks, { showList = false, listId = null } = {}) {
  if (!tasks.length) {
    return `<div class="empty">
      <ha-icon icon="mdi:check-circle-outline"></ha-icon>
      <div>Nothing here — enjoy the calm ✨</div>
    </div>`;
  }
  if (host._sort === "smart") return renderGrouped(host, tasks, showList);
  return `<div class="tasklist" ${listId ? `data-list-id="${listId}"` : ""}>
    ${tasks.map((t) => renderTaskRow(host, t, showList)).join("")}</div>`;
}

function renderGrouped(host, tasks, showList) {
  const today = localDayKey(new Date());
  const groups = [
    ["Overdue", "overdue", (t) => isOverdue(t)],
    ["Today", "today", (t) => !isOverdue(t) && t.due_date === today],
    ["Tomorrow", "tomorrow", (t) => { const d = new Date(); d.setDate(d.getDate() + 1); return t.due_date === localDayKey(d) && !isOverdue(t); }],
    ["Later", "later", (t) => t.due_date && !isOverdue(t) && t.due_date !== today && t.due_date !== (() => { const d = new Date(); d.setDate(d.getDate() + 1); return localDayKey(d); })()],
    ["No due date", "nodate", (t) => !t.due_date],
  ];
  const placed = new Set();
  let html = "";
  for (const [label, key, pred] of groups) {
    const bucket = tasks.filter((t) => pred(t) && !placed.has(t.id));
    bucket.forEach((t) => placed.add(t.id));
    if (!bucket.length) continue;
    html += `
      <div class="group ${key ? "group-" + key : ""}">
        <div class="group-head"><ha-icon icon="mdi:${key === "overdue" ? "alert-circle-outline" : key === "today" ? "calendar-today" : key === "tomorrow" ? "calendar-arrow-right" : key === "later" ? "calendar-multiple" : "calendar-blank-outline"}"></ha-icon>
          ${label} <b>${bucket.length}</b></div>
        <div class="tasklist">${bucket.map((t) => renderTaskRow(host, t, showList)).join("")}</div>
      </div>`;
  }
  return html;
}

export function renderTaskRow(host, task, showList) {
  const done = task.status === "completed";
  const due = !done ? dueLabel(task) : { text: "", tone: "none" };
  const time = !done && task.due_time ? timeLabel(task) : "";
  const users = (task.owners || []).map((id) => {
    const u = host._userById(id);
    return `<span class="avatar avatar-xs" style="background:${avatarColor(id)}" title="${esc(u?.name || "User")}">${esc(initials(u?.name))}</span>`;
  }).join("");
  const subDone = (task.subtasks || []).filter((s) => s.done).length;
  const subTotal = (task.subtasks || []).length;
  const list = host._listById(task.list_id);
  return `
    <div class="task prio-${esc(task.priority || "normal")} ${done ? "task-done" : ""}"
         data-action="open-task" data-task="${task.id}">
      <button class="tick ${done ? "tick-on" : ""}" data-action="toggle-done" data-task="${task.id}"
        aria-label="${done ? "Mark not done" : "Mark done"}">
        <ha-icon icon="${done ? "mdi:check" : "mdi:circle-outline"}"></ha-icon>
      </button>
      ${task.icon && task.icon !== "mdi:checkbox-blank-circle-outline"
        ? `<ha-icon class="task-icon" icon="${esc(task.icon)}"></ha-icon>` : ""}
      <div class="task-main">
        <div class="task-title">${esc(task.title)}${task.recurrence ? ' <ha-icon class="rec" icon="mdi:repeat"></ha-icon>' : ""}</div>
        <div class="task-meta">
          ${showList && list ? `<span class="mini list-mini"><ha-icon icon="${esc(list.icon)}"></ha-icon> ${esc(list.name)}</span>` : ""}
          ${due.text ? `<span class="mini due due-${due.tone}"><ha-icon icon="mdi:clock-outline"></ha-icon> ${esc(due.text)}${time ? ` · ${esc(time)}` : ""}</span>` : ""}
          ${subTotal ? `<span class="mini sub"><ha-icon icon="mdi:format-list-checks"></ha-icon> ${subDone}/${subTotal}</span>` : ""}
          ${done && task.completed_at ? `<span class="mini done-at">${esc(relDone(task))}</span>` : ""}
        </div>
      </div>
      <div class="task-right">${users}</div>
      ${host._sort === "manual" && !done
        ? `<button class="grip" data-action="drag-handle" data-task="${task.id}" aria-label="Drag to reorder">
             <ha-icon icon="mdi:drag-vertical"></ha-icon></button>` : ""}
    </div>`;
}

/**
 * Update only the due-countdown labels in place (called on a timer) so the
 * relative text ticks without a full re-render that would lose scroll/focus.
 */
export function refreshCountdowns(host) {
  const root = host.shadowRoot;
  if (!root) return;
  for (const el of root.querySelectorAll(".task .due")) {
    const task = host._taskById(el.closest(".task")?.dataset.task);
    if (!task || task.status !== "open" || !task.due_date) continue;
    const due = dueLabel(task);
    const time = task.due_time ? timeLabel(task) : "";
    el.className = `mini due due-${due.tone}`;
    el.innerHTML = `<ha-icon icon="mdi:clock-outline"></ha-icon> ${esc(due.text)}${time ? ` · ${esc(time)}` : ""}`;
  }
}

function relDone(task) {
  const d = new Date(task.completed_at);
  const today = localDayKey(new Date());
  if (localDayKey(d) === today) {
    const diff = Date.now() - d.getTime();
    const min = Math.round(diff / 60000);
    if (min < 60) return min <= 1 ? "now" : `${min}m ago`;
    return d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  }
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

/* ------------------------------------------------------------------ */
/* Lists home                                                          */
/* ------------------------------------------------------------------ */

export function renderListsHome(host) {
  const cards = host._lists.map((list) => {
    const tasks = host._tasks.filter((t) => t.list_id === list.id);
    const open = tasks.filter((t) => t.status === "open");
    const overdue = open.filter(isOverdue).length;
    const dueToday = open.filter(isToday).length;
    return `
      <div class="list-card" data-action="goto-list" data-list="${list.id}">
        <div class="list-card-icon"><ha-icon icon="${esc(list.icon || "mdi:format-list-checks")}"></ha-icon></div>
        <div class="list-card-body">
          <div class="list-card-name">${esc(list.name)}</div>
          <div class="list-card-meta">
            ${overdue ? `<span class="badge badge-overdue">${overdue} overdue</span>` : ""}
            ${dueToday ? `<span class="badge badge-today">${dueToday} today</span>` : ""}
            <span class="badge">${open.length} open</span>
          </div>
        </div>
        <ha-icon class="list-card-arrow" icon="mdi:chevron-right"></ha-icon>
      </div>`;
  }).join("");
  return `
    <div class="lists-grid">
      ${cards}
      <button class="list-card list-add" data-action="add-list">
        <ha-icon icon="mdi:plus"></ha-icon> New list
      </button>
    </div>`;
}

export function renderListEditorForm(host, draft) {
  return `
    <div class="sheet-head">
      <span>${draft.id ? "Edit list" : "New list"}</span>
      <button class="icon-btn" data-action="editor-close"><ha-icon icon="mdi:close"></ha-icon></button>
    </div>
    <div class="sheet-body">
      <div class="field"><label>Name</label>
        <input data-role="list-name" type="text" value="${esc(draft.name || "")}" placeholder="Home, Errands…" /></div>
      <div class="field"><label>Icon</label>
        <button class="icon-btn big" data-action="icon-pick" aria-label="Choose icon"><ha-icon icon="${esc(draft.icon || "mdi:format-list-checks")}"></ha-icon></button>
        ${draft.showIconPicker ? renderIconGrid(host, draft) : ""}
      </div>
      ${draft.error ? `<div class="form-error">${esc(draft.error)}</div>` : ""}
    </div>
    <div class="sheet-foot">
      ${draft.id ? `<button class="btn danger" data-action="list-delete"><ha-icon icon="mdi:trash-can-outline"></ha-icon> Delete</button>` : ""}
      <span class="flex-spacer"></span>
      <button class="btn" data-action="editor-close">Cancel</button>
      <button class="btn primary" data-action="list-save">Save</button>
    </div>`;
}

export function renderIconGrid(host, draft) {
  const cell = (icon) => `<button class="icon-cell ${draft.icon === icon ? "icon-cell-on" : ""}"
      data-action="icon-choose" data-icon="${icon}"><ha-icon icon="${icon}"></ha-icon></button>`;
  const recents = recentIcons();
  return `<div class="icon-grid icon-scroll" data-role="icon-grid">
    ${recents.length ? `<div class="icon-sec">Recently used</div>${recents.map(cell).join("")}<div class="icon-sec">All icons</div>` : ""}
    ${ALL_ICONS.map(cell).join("")}
  </div>`;
}
