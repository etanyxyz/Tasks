/**
 * Task editor sheet builder (also used for the list editor via panel-view).
 * Draft fields mirror the backend task shape; strings are local wall-clock.
 */
import { esc, initials, avatarColor, addDays, localDayKey } from "./panel-util.js?v=0.1.13";
import { REMINDER_LABELS, renderIconGrid } from "./panel-view.js?v=0.1.13";

const PRIORITY_OPTS = [
  ["low", "Low"], ["normal", "Normal"], ["high", "High"], ["urgent", "Urgent"],
];
const RECURRENCE_OPTS = [
  ["", "Does not repeat"], ["daily", "Every day"], ["weekly", "Every week"],
  ["weekdays", "On weekdays…"], ["monthly", "Every month"], ["interval", "Every N days"],
];
const DAY_LETTERS = ["M", "T", "W", "T", "F", "S", "S"];

export function newDraft(host, taskOrList = null, listId = null) {
  if (taskOrList) {
    return {
      mode: "task", id: taskOrList.id,
      list_id: taskOrList.list_id, title: taskOrList.title,
      notes: taskOrList.notes || "", icon: taskOrList.icon || "mdi:checkbox-blank-circle-outline",
      owners: [...(taskOrList.owners || [])], due_date: taskOrList.due_date || null,
      due_time: taskOrList.due_time || null, reminders: [...(taskOrList.reminders || [])],
      recurrence: taskOrList.recurrence || null, priority: taskOrList.priority || "normal",
      tags: [...(taskOrList.tags || [])], subtasks: (taskOrList.subtasks || []).map((s) => ({ ...s })),
      tagInput: "", subInput: "", showIconPicker: false, iconQuery: "",
      iconResults: [], error: null,
    };
  }
  return {
    mode: "task", id: null, list_id: listId || host._lists[0]?.id || null,
    title: "", notes: "", icon: "mdi:checkbox-blank-circle-outline", owners: [],
    due_date: null, due_time: null,
    reminders: [...(host._settings?.default_reminders || [])],
    recurrence: null, priority: "normal", tags: [], subtasks: [],
    tagInput: "", subInput: "", showIconPicker: false, iconQuery: "",
    iconResults: [], error: null,
  };
}

/** Merge quick-add parse results into a fresh draft. */
export function draftFromParse(draft, parsed) {
  draft.title = parsed.title || draft.title;
  if (parsed.due_date) { draft.due_date = parsed.due_date; draft.due_time = parsed.due_time; }
  if (parsed.owners?.length) draft.owners = parsed.owners;
  if (parsed.tags?.length) draft.tags = parsed.tags;
  if (parsed.priority) draft.priority = parsed.priority;
  if (parsed.list_id) draft.list_id = parsed.list_id;
  if (parsed.recurrence) draft.recurrence = parsed.recurrence;
  return draft;
}

export function renderTaskEditor(host, draft) {
  const today = localDayKey(new Date());
  const rec = draft.recurrence || {};
  return `
    <div class="sheet-head">
      <span>${draft.id ? "Edit task" : "New task"}</span>
      <button class="icon-btn" data-action="editor-close"><ha-icon icon="mdi:close"></ha-icon></button>
    </div>
    <div class="sheet-body">
      <div class="field">
        <input class="title-input" data-role="title" type="text" value="${esc(draft.title)}"
          placeholder="What needs doing?" />
      </div>

      <div class="field chips-row"><label>List</label>
        ${host._lists.map((l) => `
          <button class="chip chip-sm ${draft.list_id === l.id ? "chip-active" : ""}"
            data-action="draft-list" data-list="${l.id}">
            <ha-icon icon="${esc(l.icon)}"></ha-icon> ${esc(l.name)}</button>`).join("")}
      </div>

      <div class="field chips-row"><label>Owner</label>
        ${host._users.map((u) => `
          <button class="chip chip-sm ${draft.owners.includes(u.id) ? "chip-active" : ""}"
            data-action="draft-owner" data-owner="${u.id}">
            <span class="avatar avatar-xs" style="background:${avatarColor(u.id)}">${esc(initials(u.name))}</span>
            ${esc(u.name)}</button>`).join("")}
        ${draft.owners.length ? "" : '<span class="hint">nobody → shared</span>'}
      </div>

      <div class="field-row">
        <div class="field grow"><label>Due date</label>
          <div class="inline-row">
            <input type="date" data-role="due-date" value="${esc(draft.due_date || "")}" />
            <input type="time" data-role="due-time" value="${esc(draft.due_time || "")}" />
            ${draft.due_date ? `<button class="icon-btn" data-action="draft-clear-due" aria-label="Clear"><ha-icon icon="mdi:close-circle-outline"></ha-icon></button>` : ""}
          </div>
          <div class="inline-row quick-date">
            ${[["Today", today], ["Tomorrow", addDays(today, 1)], ["+1 week", addDays(today, 7)]]
              .map(([l, v]) => `<button class="chip chip-sm ${draft.due_date === v ? "chip-active" : ""}" data-action="draft-due-quick" data-due="${v}">${l}</button>`).join("")}
          </div>
        </div>
      </div>

      ${draft.due_date ? `
      <div class="field chips-row"><label>Reminders</label>
        ${Object.entries(REMINDER_LABELS).map(([mins, label]) => `
          <button class="chip chip-sm ${draft.reminders.includes(Number(mins)) ? "chip-active" : ""}"
            data-action="draft-reminder" data-mins="${mins}">${label === "at due" ? "⏰ at due" : `🔔 ${label} before`}</button>`).join("")}
      </div>` : ""}

      <div class="field"><label>Repeat</label>
        <select data-role="recurrence">
          ${RECURRENCE_OPTS.map(([v, l]) => `<option value="${v}" ${((rec.type || "") === v) ? "selected" : ""}>${l}</option>`).join("")}
        </select>
        ${rec.type === "weekdays" ? `
          <div class="inline-row day-row">
            ${DAY_LETTERS.map((d, i) => `
              <button class="day-dot ${((rec.weekdays || []).includes(i)) ? "day-on" : ""}"
                data-action="draft-weekday" data-day="${i}">${d}</button>`).join("")}
          </div>` : ""}
        ${rec.type === "interval" ? `
          <div class="inline-row"><label class="hint">Every</label>
            <input class="interval-input" type="number" min="1" max="365" data-role="interval"
              value="${rec.interval || 2}" /> <span class="hint">days</span></div>` : ""}
      </div>

      <div class="field chips-row"><label>Priority</label>
        ${PRIORITY_OPTS.map(([v, l]) => `
          <button class="chip chip-sm prio-opt prio-${v} ${draft.priority === v ? "chip-active" : ""}"
            data-action="draft-priority" data-prio="${v}">${l}</button>`).join("")}
      </div>

      <div class="field"><label>Icon</label>
        <div class="icon-pick-row">
          <button class="icon-btn big" data-action="icon-pick"><ha-icon icon="${esc(draft.icon)}"></ha-icon></button>
          <input data-role="icon-query" type="text" placeholder="Search icons…" value="${esc(draft.iconQuery || "")}" />
        </div>
        ${draft.showIconPicker ? renderIconGrid(host, draft) : ""}
      </div>

      <div class="field"><label>Tags</label>
        <div class="tag-row">
          ${draft.tags.map((t, i) => `<span class="tag-pill">#${esc(t)}
            <button data-action="draft-untag" data-index="${i}"><ha-icon icon="mdi:close"></ha-icon></button></span>`).join("")}
          <input class="tag-input" data-role="tag-input" type="text" placeholder="add tag ↵" value="${esc(draft.tagInput)}" />
        </div>
      </div>

      <div class="field"><label>Steps</label>
        ${draft.subtasks.map((s, i) => `
          <div class="sub-row">
            <button class="tick tick-xs ${s.done ? "tick-on" : ""}" data-action="draft-sub-toggle" data-index="${i}">
              <ha-icon icon="${s.done ? "mdi:check" : "mdi:circle-outline"}"></ha-icon></button>
            <input class="sub-title ${s.done ? "strike" : ""}" data-role="sub-title" data-index="${i}" value="${esc(s.title)}" />
            <button class="icon-btn tiny" data-action="draft-sub-del" data-index="${i}"><ha-icon icon="mdi:close"></ha-icon></button>
          </div>`).join("")}
        <div class="sub-row">
          <ha-icon class="sub-plus-icon" icon="mdi:plus-circle-outline"></ha-icon>
          <input class="tag-input" data-role="sub-input" type="text" placeholder="Add a step ↵" value="${esc(draft.subInput)}" />
        </div>
      </div>

      <div class="field"><label>Notes</label>
        <textarea data-role="notes" rows="2" placeholder="Details, links…">${esc(draft.notes)}</textarea>
      </div>

      ${draft.error ? `<div class="form-error">${esc(draft.error)}</div>` : ""}
    </div>
    <div class="sheet-foot">
      ${draft.id ? `<button class="btn danger" data-action="task-delete"><ha-icon icon="mdi:trash-can-outline"></ha-icon></button>` : ""}
      <span class="flex-spacer"></span>
      <button class="btn" data-action="editor-close">Cancel</button>
      <button class="btn primary" data-action="task-save"><ha-icon icon="mdi:check"></ha-icon> ${draft.id ? "Update" : "Add"}</button>
    </div>`;
}
