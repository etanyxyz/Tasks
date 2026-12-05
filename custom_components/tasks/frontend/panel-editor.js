/**
 * Task editor sheet builder (also used for the list editor via panel-view).
 * Draft fields mirror the backend task shape; strings are local wall-clock.
 */
import { esc, initials, avatarColor, addDays, localDayKey, recLabel } from "./panel-util.js?v=0.1.22";
import { REMINDER_LABELS, renderIconGrid } from "./panel-view.js?v=0.1.22";

/** Chips showing what the smart text parsed; tap the bar to apply. */
export function renderSmartPreviewOnly(host, p) {
  return renderSmartPreview(host, p);
}

function renderSmartPreview(host, p) {
  const bits = [];
  if (p.due_date) {
    const today = localDayKey(new Date());
    const tmr = new Date(); tmr.setDate(tmr.getDate() + 1);
    const label = p.due_date === today ? "today" : p.due_date === localDayKey(tmr) ? "tomorrow" : p.due_date;
    bits.push(`<span class="mini due"><ha-icon icon="mdi:calendar"></ha-icon> ${esc(label)}${p.due_time ? ` ${esc(p.due_time)}` : ""}</span>`);
  }
  for (const owner of p.owners || []) {
    const u = host._users.find((x) => x.id === owner);
    bits.push(`<span class="mini owner"><span class="avatar avatar-xs" style="background:${avatarColor(owner)}">${esc(initials(u?.name || owner))}</span> ${esc(u?.name || "User")}</span>`);
  }
  if (p.priority && p.priority !== "normal") bits.push(`<span class="mini prio prio-${esc(p.priority)}">${esc(p.priority)}</span>`);
  if (p.recurrence) bits.push(`<span class="mini rec"><ha-icon icon="mdi:repeat"></ha-icon> ${esc(recLabel(p.recurrence))}</span>`);
  if (p.list_id) {
    const l = host._lists.find((x) => x.id === p.list_id);
    if (l) bits.push(`<span class="mini list-mini"><ha-icon icon="${esc(l.icon)}"></ha-icon> ${esc(l.name)}</span>`);
  }
  if (!bits.length) return "";
  return `<div class="smart-preview" data-action="smart-apply">${bits.join("")}<span class="sp-apply">tap to apply</span></div>`;
}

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
      subtasks: (taskOrList.subtasks || []).map((s) => ({ ...s })),
      subInput: "", showReminders: false, showIconPicker: false, smartPreview: null, error: null,
    };
  }
  return {
    mode: "task", id: null, list_id: listId || host._lists[0]?.id || null,
    title: "", notes: "", icon: "mdi:checkbox-blank-circle-outline", owners: [],
    due_date: null, due_time: null,
    reminders: [...(host._settings?.default_reminders || [])],
    recurrence: null, priority: "normal", subtasks: [],
    subInput: "", showReminders: false, showIconPicker: false, smartPreview: null, error: null,
  };
}

/** Merge quick-add parse results into a fresh draft. */
export function draftFromParse(draft, parsed) {
  draft.title = parsed.title || draft.title;
  if (parsed.due_date) { draft.due_date = parsed.due_date; draft.due_time = parsed.due_time; }
  if (parsed.owners?.length) draft.owners = parsed.owners;
  if (parsed.priority) draft.priority = parsed.priority;
  if (parsed.list_id) draft.list_id = parsed.list_id;
  if (parsed.recurrence) draft.recurrence = parsed.recurrence;
  return draft;
}

export function renderTaskEditor(host, draft) {
  const today = localDayKey(new Date());
  const rec = draft.recurrence || {};
  const list = host._listById(draft.list_id);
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
      ${!draft.id ? `
      <div class="smart-row">
        <ha-icon class="smart-ico" icon="mdi:wand-magic"></ha-icon>
        <input data-role="smart-input" type="text" enterkeyhint="done"
          placeholder="Fill fields from text…  e.g. bins tomorrow 5pm ~Shopping !high" />
        <button class="icon-btn" data-action="smart-apply" aria-label="Fill from text"><ha-icon icon="mdi:arrow-right"></ha-icon></button>
      </div>
      <div data-role="smart-preview-slot">${draft.smartPreview ? renderSmartPreview(host, draft.smartPreview) : ""}</div>` : ""}

      <div class="field-row">
        <div class="field grow"><label>List</label>
          <label class="pick pick-block">
            <select data-role="draft-list-select">
              ${host._lists.map((l) => `<option value="${l.id}" ${draft.list_id === l.id ? "selected" : ""}>${esc(l.name)}</option>`).join("")}
            </select>
            <ha-icon class="pick-arrow" icon="mdi:chevron-down"></ha-icon>
          </label>
        </div>
        <div class="field icon-field"><label>Icon</label>
          <button class="icon-btn big" data-action="icon-pick" aria-label="Choose icon">
            <ha-icon icon="${esc(draft.icon)}"></ha-icon></button>
        </div>
      </div>
      ${draft.showIconPicker ? `
        <div class="field icon-picker-field">${renderIconGrid(host, draft)}</div>` : ""}

      <div class="field chips-row owner-row"><label>Owner</label>
        ${host._users.map((u) => `
          <button class="chip chip-sm ${draft.owners.includes(u.id) ? "chip-active" : ""}"
            data-action="draft-owner" data-owner="${u.id}">
            <span class="avatar avatar-xs" style="background:${avatarColor(u.id)}">${esc(initials(u.name))}</span>
            ${esc(u.name)}</button>`).join("")}
        <span class="hint" ${draft.owners.length ? 'style="display:none"' : ""}>nobody → shared</span>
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
      <div class="field reminders-field ${draft.showReminders ? "open" : ""}"><label>Reminders</label>
        <button class="drop-btn" data-action="reminders-toggle">
          <ha-icon icon="mdi:bell-outline"></ha-icon>
          <span class="drop-label">${draft.reminders.length
            ? esc(draft.reminders.map((m) => REMINDER_LABELS[m]).join(", "))
            : "None"}</span>
          <ha-icon class="pick-arrow" icon="mdi:chevron-${draft.showReminders ? "up" : "down"}"></ha-icon>
        </button>
        <div class="drop-list">
          ${Object.entries(REMINDER_LABELS).map(([mins, label]) => `
            <button class="drop-opt ${draft.reminders.includes(Number(mins)) ? "drop-on" : ""}"
              data-action="draft-reminder" data-mins="${mins}">
              <ha-icon icon="${draft.reminders.includes(Number(mins)) ? "mdi:checkbox-marked" : "mdi:checkbox-blank-outline"}"></ha-icon>
              ${label === "at due" ? "At due time" : `${label} before`}</button>`).join("")}
        </div>
      </div>` : ""}

      <div class="field"><label>Repeat</label>
        <label class="pick pick-block">
          <select data-role="recurrence">
            ${RECURRENCE_OPTS.map(([v, l]) => `<option value="${v}" ${((rec.type || "") === v) ? "selected" : ""}>${l}</option>`).join("")}
          </select>
          <ha-icon class="pick-arrow" icon="mdi:chevron-down"></ha-icon>
        </label>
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

      <div class="field"><label>Steps</label>
        ${draft.subtasks.map((s, i) => `
          <div class="sub-row">
            <button class="tick tick-xs ${s.done ? "tick-on" : ""}" data-action="draft-sub-toggle" data-index="${i}">
              <ha-icon icon="${s.done ? "mdi:check" : "mdi:circle-outline"}"></ha-icon></button>
            <input class="sub-title ${s.done ? "strike" : ""}" data-role="sub-title" data-index="${i}" value="${esc(s.title)}" />
            <button class="icon-btn tiny" data-action="draft-sub-del" data-index="${i}"><ha-icon icon="mdi:close"></ha-icon></button>
          </div>`).join("")}
        <div class="sub-row">
          <input class="sub-title" data-role="sub-input" type="text" enterkeyhint="done"
            placeholder="Add a step, press ↵ (as many as you like)" value="${esc(draft.subInput)}" />
          <button class="icon-btn tiny" data-action="draft-sub-add" aria-label="Add step"><ha-icon icon="mdi:plus"></ha-icon></button>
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
