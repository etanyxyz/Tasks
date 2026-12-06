/**
 * History, Stats and Settings view bodies.
 */
import { esc, initials, avatarColor, localDayKey, relativeTime } from "./panel-util.js?v=0.1.25";
import { REMINDER_LABELS, renderTaskRow } from "./panel-view.js?v=0.1.25";

/* ------------------------------------------------------------------ */
/* History                                                            */
/* ------------------------------------------------------------------ */

export function renderHistory(host) {
  let done = host._completedTasks;
  const q = (host._histSearch || "").trim().toLowerCase();
  if (q) {
    done = done.filter(
      (t) => t.title.toLowerCase().includes(q) || (t.notes || "").toLowerCase().includes(q)
    );
  }
  if (!done.length) {
    return `<div class="empty"><ha-icon icon="mdi:history"></ha-icon><div>No completed tasks yet</div></div>`;
  }
  const buckets = new Map();
  for (const t of done) {
    // completed_at is UTC ISO — bucket by the LOCAL day so groups match
    // the Today/Yesterday labels and the backend stats.
    const key = t.completed_at ? localDayKey(new Date(t.completed_at)) : "undated";
    if (!buckets.has(key)) buckets.set(key, []);
    buckets.get(key).push(t);
  }
  const days = [...buckets.entries()].sort((a, b) => b[0].localeCompare(a[0])).slice(0, 30);
  return days
    .map(([day, tasks]) => `
      <div class="group">
        <div class="group-head"><ha-icon icon="mdi:check-all"></ha-icon> ${esc(dayLabel(day))} <b>${tasks.length}</b></div>
        <div class="tasklist">
          ${tasks.map((t) => `
            <div class="task-row-flex">
              ${renderTaskRow(host, t, true)}
              <button class="icon-btn reopen-btn" data-action="reopen" data-task="${t.id}" title="Reopen">
                <ha-icon icon="mdi:undo-variant"></ha-icon></button>
            </div>`).join("")}
        </div>
      </div>`)
    .join("");
}

function dayLabel(day) {
  if (day === "undated") return "Undated";
  if (day === localDayKey(new Date())) return "Today";
  const d = new Date(`${day}T00:00:00`);
  const y = new Date(); y.setDate(y.getDate() - 1);
  if (localDayKey(d) === localDayKey(y)) return "Yesterday";
  return d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
}

/* ------------------------------------------------------------------ */
/* Stats                                                              */
/* ------------------------------------------------------------------ */

export function renderStats(host) {
  const s = host._stats;
  if (!s) return `<div class="empty"><ha-icon icon="mdi:chart-box-outline"></ha-icon><div>Loading…</div></div>`;
  const max = Math.max(1, ...s.weekly);
  const streak = computeStreak(host);
  const perUser = Object.entries(s.per_user || {})
    .filter(([id]) => id !== "__unassigned__")
    .map(([id, u]) => `
      <div class="stat-user">
        <span class="avatar" style="background:${avatarColor(id)}">${esc(initials(u.name))}</span>
        <div class="stat-user-body">
          <div class="stat-user-name">${esc(u.name)}</div>
          <div class="stat-user-sub">${u.last_7} done last 7 days · ${u.streak}🔥 streak</div>
        </div>
        <div class="stat-user-big">${u.total}</div>
      </div>`)
    .join("");

  return `
    <div class="stat-cards">
      <div class="stat-card"><div class="stat-num">${s.total_open}</div><div class="stat-label">open</div></div>
      <div class="stat-card ${s.overdue ? "stat-warn" : ""}"><div class="stat-num">${s.overdue}</div><div class="stat-label">overdue</div></div>
      <div class="stat-card"><div class="stat-num">${s.total_completed}</div><div class="stat-label">done all-time</div></div>
      <div class="stat-card"><div class="stat-num">${streak}🔥</div><div class="stat-label">day streak</div></div>
    </div>

    <div class="panel-card">
      <div class="panel-card-title"><ha-icon icon="mdi:chart-column"></ha-icon> Last 8 weeks</div>
      <div class="bars">
        ${s.weekly.map((v, i) => `
          <div class="bar-col" title="${s.week_labels[i]}: ${v} done">
            <div class="bar-val">${v || ""}</div>
            <div class="bar" style="height:${Math.round((v / max) * 92)}px"></div>
            <div class="bar-label">${esc(s.week_labels[i])}</div>
          </div>`).join("")}
      </div>
    </div>

    <div class="panel-card">
      <div class="panel-card-title"><ha-icon icon="mdi:account-group-outline"></ha-icon> By person</div>
      ${perUser || '<div class="hint">No users yet</div>'}
    </div>`;
}

function computeStreak(host) {
  const days = new Set(
    host._tasks
      .filter((t) => t.status === "completed" && t.completed_at)
      .map((t) => localDayKey(new Date(t.completed_at)))
  );
  let streak = 0;
  const cursor = new Date();
  // today doesn't break the streak if nothing done yet
  if (!days.has(localDayKey(cursor))) cursor.setDate(cursor.getDate() - 1);
  while (days.has(localDayKey(cursor))) {
    streak += 1;
    cursor.setDate(cursor.getDate() - 1);
  }
  return streak;
}

/* ------------------------------------------------------------------ */
/* Settings                                                           */
/* ------------------------------------------------------------------ */

export function renderSettings(host) {
  const s = host._settings || {};
  const devices = host._devices || [];
  const defaultRem = s.default_reminders || [];
  const map = s.notify_devices || {};
  const hidden = new Set(s.hidden_users || []);
  const dv = (s.default_views || {})[host._userId] || "today";
  return `
    <div class="panel-card">
      <div class="panel-card-title"><ha-icon icon="mdi:bell-outline"></ha-icon> Default reminders</div>
      <div class="hint">Pre-selected on every new task with a due time.</div>
      <div class="chips wrap-chips">
        ${Object.entries(REMINDER_LABELS).map(([mins, label]) => `
          <button class="chip chip-sm ${defaultRem.includes(Number(mins)) ? "chip-active" : ""}"
            data-action="default-reminder" data-mins="${mins}">${label}</button>`).join("")}
      </div>
    </div>

    <div class="panel-card">
      <div class="panel-card-title"><ha-icon icon="mdi:cellphone-link"></ha-icon> Notification devices</div>
      ${devices.length === 0
        ? `<div class="hint">No Companion app devices found on this server yet. Install and open the
             Home Assistant Companion app once to pair it — reminders then reach phones automatically,
             even without mapping. <button class="btn tiny-btn" data-action="refresh-devices"><ha-icon
             icon="mdi:refresh"></ha-icon> Re-check</button></div>`
        : `<div class="hint">Push reminders go to the owner's device; unmapped devices still receive
             shared and unassigned tasks.</div>` + devices
            .map((dev) => `
              <div class="device-row">
                <ha-icon icon="mdi:cellphone"></ha-icon> ${esc(dev.name)}
                <select class="device-user" data-role="device-user" data-device="${esc(dev.id)}">
                  <option value="">— auto —</option>
                  ${(host._allUsers && host._allUsers.length ? host._allUsers : host._users).map((u) => `<option value="${u.id}" ${map[dev.id] === u.id ? "selected" : ""}>${esc(u.name)}${hidden.has(u.id) ? " (hidden)" : ""}</option>`).join("")}
                </select>
                <button class="icon-btn" data-action="notify-test" data-device="${esc(dev.id)}"
                  aria-label="Send test notification" title="Send test"><ha-icon icon="mdi:send"></ha-icon></button>
              </div>
              ${host._testResult?.dev === dev.id
                ? `<div class="hint ${host._testResult.ok ? "test-ok" : "test-fail"}">${
                    host._testResult.ok ? "Test sent — check the phone." : `Failed: ${esc(host._testResult.err || "unknown error")}`
                  }</div>`
                : ""}`)
            .join("")}
    </div>

    <div class="panel-card">
      <div class="panel-card-title"><ha-icon icon="mdi:account-group-outline"></ha-icon> People</div>
      <div class="hint">Toggle off accounts that are not real people (system/service logins). Hidden
        users are left out of owner pickers, quick-add matching, stats and digests — their existing
        tasks stay untouched.</div>
      ${(host._allUsers && host._allUsers.length ? host._allUsers : host._users).map((u) => {
        const hid = hidden.has(u.id);
        return `
        <div class="device-row">
          <span class="avatar avatar-xs" style="background:${avatarColor(u.id)}">${esc(initials(u.name))}</span>
          <span class="${hid ? "user-muted" : ""}">${esc(u.name)}${u.id === host._userId ? " (you)" : ""}</span>
          <span class="flex-spacer"></span>
          ${hid ? '<span class="hint user-muted">hidden</span>' : ""}
          <label class="switch">
            <input type="checkbox" data-action="user-visibility" data-user="${u.id}" ${hid ? "" : "checked"}
              aria-label="Show ${esc(u.name)} in Tasks" />
            <span class="slider"></span>
          </label>
        </div>`;
      }).join("")}
    </div>

    <div class="panel-card">
      <div class="panel-card-title"><ha-icon icon="mdi:eye-outline"></ha-icon> Default view</div>
      <div class="hint">The tab Tasks opens on for <b>you</b> — each user picks their own.</div>
      <div class="digest-row">
        <label class="pick">
          <select data-role="default-view" aria-label="Default view">
            ${[["today", "Today"], ["lists", "Lists"], ["history", "History"], ["stats", "Stats"]]
              .map(([v, l]) => `<option value="${v}" ${dv === v ? "selected" : ""}>${l}</option>`).join("")}
          </select>
          <ha-icon class="pick-arrow" icon="mdi:chevron-down"></ha-icon>
        </label>
      </div>
    </div>

    <div class="panel-card">
      <div class="panel-card-title"><ha-icon icon="mdi:calendar-clock-outline"></ha-icon> Daily digest</div>
      <div class="digest-row">
        <label class="switch">
          <input type="checkbox" data-role="digest-enabled" ${s.digest_enabled ? "checked" : ""} data-action="digest-toggle" />
          <span class="slider"></span>
        </label>
        <span class="hint">Each morning, send today’s tasks to every device owner.</span>
      </div>
      <div class="digest-row">
        <label>at</label>
        <input type="time" value="${esc(s.digest_time || "08:00")}" data-role="digest-time" />
      </div>
    </div>

    <div class="panel-card">
      <div class="panel-card-title"><ha-icon icon="mdi:information-outline"></ha-icon> About</div>
      <div class="hint">Tasks ${esc(host._version || "")} — shared household to-dos.<br/>
      Quick-add: <code>call mum at 4pm !high ~Errands</code></div>
    </div>`;
}
