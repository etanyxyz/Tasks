/**
 * Shared helpers: dates, countdowns, escaping, avatars.
 * All times arrive from the backend as ISO strings; due_date/due_time are
 * local wall-clock strings ("YYYY-MM-DD", "HH:MM") and instants (created/
 * completed/snooze) are UTC ISO.
 */

export const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));

export const nowDate = () => new Date();

export function dueMoment(task) {
  if (!task.due_date) return null;
  const [y, m, d] = task.due_date.split("-").map(Number);
  if (task.due_time) {
    const [hh, mm] = task.due_time.split(":").map(Number);
    return new Date(y, m - 1, d, hh, mm, 0, 0);
  }
  return new Date(y, m - 1, d, 9, 0, 0, 0); // date-only anchor: 09:00
}

export const localDayKey = (d) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

export function isToday(task) {
  return task.due_date && task.due_date === localDayKey(new Date());
}

export function isOverdue(task) {
  if (task.status !== "open" || !task.due_date) return false;
  // Timed tasks: overdue once the moment passes. Date-only tasks: overdue
  // only when the whole day has passed (matches backend stats/services).
  if (task.due_time) return dueMoment(task) < new Date();
  return task.due_date < localDayKey(new Date());
}

/** "3h 20m", "in 2d", "2h late" … returns {text, tone}. */
export function dueLabel(task, t = new Date()) {
  const m = dueMoment(task);
  if (!m) return { text: "", tone: "none" };
  const todayKey = localDayKey(t);
  if (!task.due_time) {
    // date-only: day-granularity labels, no 09:00-anchor countdown
    if (task.due_date < todayKey) {
      const days = Math.round((Date.parse(todayKey) - Date.parse(task.due_date)) / 864e5);
      return { text: `${days}d late`, tone: "overdue" };
    }
    if (task.due_date === todayKey) return { text: "today", tone: "soon" };
  } else {
    const diff = m - t;
    const abs = Math.abs(diff);
    const min = Math.round(abs / 60000);
    let span;
    if (min < 60) span = `${min}m`;
    else if (min < 24 * 60) {
      const h = Math.floor(min / 60);
      const mm = min % 60;
      span = mm ? `${h}h ${mm}m` : `${h}h`;
    } else span = `${Math.floor(min / (24 * 60))}d`;
    if (diff < 0) return { text: `${span} late`, tone: "overdue" };
    if (isToday(task)) return { text: `in ${span}`, tone: "soon" };
  }
  const [y, mo, d] = task.due_date.split("-").map(Number);
  const day = new Date(y, mo - 1, d);
  const tomorrow = new Date(t);
  tomorrow.setDate(tomorrow.getDate() + 1);
  const dateText =
    localDayKey(day) === localDayKey(tomorrow)
      ? "Tomorrow"
      : day.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
  return { text: `${dateText}`, tone: "later" };
}

export function timeLabel(task) {
  return task.due_time ? task.due_time : "";
}

const AVATAR_COLORS = [
  "#6750a4", "#0b8043", "#d81b60", "#0277bd", "#ef6c00",
  "#5e35b1", "#00838f", "#c62828", "#558b2f", "#4527a0",
];

export function avatarColor(userId) {
  let hash = 0;
  for (const ch of String(userId)) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  return AVATAR_COLORS[hash % AVATAR_COLORS.length];
}

export const initials = (name) =>
  (name || "?")
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0].toUpperCase())
    .join("");

export function relativeTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  const min = Math.round((Date.now() - d) / 60000);
  if (min < 1) return "just now";
  if (min < 60) return `${min}m ago`;
  const h = Math.round(min / 60);
  if (h < 24) return `${h}h ago`;
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

export const debounce = (fn, ms) => {
  let timer = null;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), ms);
  };
};

export function addDays(isoDate, n) {
  const d = new Date(`${isoDate}T00:00:00`);
  d.setDate(d.getDate() + n);
  return localDayKey(d);
}

/* Recurrence rule → short human label (quick-add preview + editor). */
const REC_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
export function recLabel(r) {
  if (!r) return "";
  switch (r.type) {
    case "daily": return "daily";
    case "weekly": return r.interval > 1 ? `every ${r.interval} weeks` : "weekly";
    case "monthly": return r.interval > 1 ? `every ${r.interval} months` : "monthly";
    case "interval": return r.interval > 1 ? `every ${r.interval} days` : "daily";
    case "weekdays": {
      const days = (r.weekdays || []).map((d) => REC_DAYS[d]).filter(Boolean);
      return days.length ? days.join(", ") : "weekdays";
    }
    default: return r.type || "";
  }
}
