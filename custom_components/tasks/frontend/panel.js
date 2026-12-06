/**
 * TasksPanel — root custom element for the HA sidebar panel.
 * Vanilla JS, mixin-composed: data (WS + live subscription) and actions.
 */
import { dataMixin } from "./panel-data.js?v=0.1.26";
import { attachActions } from "./panel-actions.js?v=0.1.26";
import { esc } from "./panel-util.js?v=0.1.26";
import {
  renderTopbar, renderFilterBar, renderTaskSection,
  filterAndSortTasks, renderListsHome, renderListEditorForm, refreshCountdowns,
} from "./panel-view.js?v=0.1.26";
import { renderTaskEditor, newDraft } from "./panel-editor.js?v=0.1.26";
import { renderHistory, renderStats, renderSettings } from "./panel-views2.js?v=0.1.26";
import { addDays, localDayKey } from "./panel-util.js?v=0.1.26";

const BASE = class extends HTMLElement {
  /** HA panel_custom assigns hass/narrow/panel/route as element properties. */
  set hass(value) {
    const first = !this._connected;
    this._hass = value;
    if (first) {
      this._connected = true;
      this._view = "today";
      this._smart = "mine";
      this._sort = "smart";
      this._draft = null;
      this._histSearch = "";
      this._openListId = null;
      this._devices = [];
      this._history = [];
      this._actionSheet = null;
      this._snackbar = null;
      this._initData();
      this._boot();
    }
    // later hass pushes are ignored: live data arrives via tasks/subscribe
  }
  get hass() {
    return this._hass;
  }

  set narrow(value) {
    this._narrow = value;
    this._render?.();
  }

  async _boot() {
    try {
      const state = await this._api("tasks/state");
      // per-user default smart filter (Settings → Default filter); applied
      // once at boot, never on live pushes, so in-session switching is free
      const df = (state.settings?.default_filters || {})[this._userId];
      if (df) this._smart = df;
      this._applyState(state);
      await this._startSubscription();
      this._devices = state.notify_devices || [];
      this._openDeepLink();
      // keep due-countdown labels fresh without full re-renders
      this._tick = setInterval(() => refreshCountdowns(this), 30000);
    } catch (err) {
      console.error("[tasks] boot failed", err);
      this._renderBootError(err);
    }
  }

  /** Open the task referenced by a notification deep-link (/tasks?task=uid). */
  _openDeepLink() {
    const uid = new URLSearchParams(window.location.search).get("task");
    if (!uid) return;
    history.replaceState(null, "", window.location.pathname);
    const task = this._taskById(uid);
    if (task) {
      this._draft = newDraft(this, task);
      this._render();
    }
  }

  _renderBootError(err) {
    if (!this.shadowRoot) return;
    this.shadowRoot.innerHTML = `
      <link rel="stylesheet" href="${window.tasksPanelCssUrl || "/tasks-assets/panel.css"}" />
      <div class="app">
        <div class="empty">
          <ha-icon icon="mdi:alert-circle-outline"></ha-icon>
          <div>Tasks could not load: ${esc(err?.message || err)}</div>
          <button class="btn primary" data-action="boot-retry">Retry</button>
        </div>
      </div>`;
  }

  _currentListId() {
    return this._view === "list" ? this._openListId : null;
  }

  connectedCallback() {
    // HA's scoped element registry may assign `hass` as an own data property
    // before/without going through our prototype accessor — adopt it.
    for (const prop of ["hass", "narrow"]) {
      const own = Object.getOwnPropertyDescriptor(this, prop);
      if (own && !own.get && own.value !== undefined) {
        delete this[prop];
        this[prop] = own.value;
      }
    }
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      const style = document.createElement("link");
      style.rel = "stylesheet";
      style.href = window.tasksPanelCssUrl || "/tasks-assets/panel.css";
      this.shadowRoot.appendChild(style);
      const spinner = document.createElement("div");
      spinner.className = "boot";
      spinner.textContent = "Loading Tasks…";
      this.shadowRoot.appendChild(spinner);
      // delegated listeners live on the shadowRoot → survive innerHTML re-renders
      attachActions(this);
      this._onResize = () => this._fitHeight();
      window.addEventListener("resize", this._onResize);
    }
    if (this._lists) this._render(); // data arrived before we were attached
  }

  disconnectedCallback() {
    this._stopSubscription?.();
    clearInterval(this._tick);
    window.removeEventListener("resize", this._onResize);
    this._connected = false;
  }

  /**
   * Make .app the single scroll container. HA's web shell lets the document
   * scroll (panel host height = content), but the Companion WebView clips —
   * there height:100% resolves to the content height and touch scrolling
   * dies. Pinning the measured px height makes .app scroll in both shells.
   */
  _fitHeight() {
    const app = this.shadowRoot?.querySelector(".app");
    if (!app) return;
    app.style.height = "";
    const rectTop = app.getBoundingClientRect().top + (window.scrollY || 0);
    const h = Math.max(320, Math.floor(window.innerHeight - rectTop));
    app.style.height = `${h}px`;
  }

  /* ---------------- render ---------------- */

  _render() {
    if (!this.shadowRoot || !this._lists) return;
    // .main is the scroll container and gets replaced wholesale — keep the
    // user's scroll position across re-renders (live-sync pushes, ticks),
    // otherwise mobile appears to "snap back" and scrolling feels broken.
    const keepTop = this._suppressScrollRestore ? 0 : (this.shadowRoot.querySelector(".main")?.scrollTop || 0);
    // The editor/list sheet scrolls independently (.sheet-body is the
    // overflow container). Without this, every form change — adding a step,
    // toggling priority, picking an icon — rebuilt the sheet and threw the
    // user back to the top of the form.
    const keepSheet = this.shadowRoot.querySelector(".sheet-body")?.scrollTop || 0;
    this._suppressScrollRestore = false;
    const body = this._viewBody();
    const sheet = this._draft ? this._sheet() : "";
    const actions = this._actionSheet ? this._actionSheetHtml() : "";
    this.shadowRoot.innerHTML = `
      <link rel="stylesheet" href="${window.tasksPanelCssUrl || "/tasks-assets/panel.css"}" />
      <div class="app ${this._draft ? "sheet-open" : ""}">
        ${renderTopbar(this)}
        <main class="main">${body}</main>
        ${this._fab()}
        <nav class="bottomnav">${this._navItems()}</nav>
        ${sheet}
        ${actions}
        ${this._snackbar ? `<div class="snackbar ${this._snackbar.celebrate ? "snack-pop" : ""}">${this._snackbar.celebrate ? '<span class="snack-burst"><i></i><i></i><i></i><i></i><i></i><i></i></span>' : ""}${esc(this._snackbar.text)}<button data-action="snackbar-undo">Undo</button></div>` : ""}
      </div>`;
    this._fitHeight();
    if (keepTop) {
      const main = this.shadowRoot.querySelector(".main");
      if (main) main.scrollTop = keepTop;
    }
    if (keepSheet) {
      const sb = this.shadowRoot.querySelector(".sheet-body");
      if (sb) sb.scrollTop = keepSheet;
    }
    // focus the title only when a sheet first opens — never on re-renders
    // (that kept popping the mobile keyboard while adding steps etc.)
    if (this._draft && this._focusNew) {
      this._focusNew = false;
      const input = this.shadowRoot.querySelector('[data-role="title"], [data-role="list-name"]');
      if (input && !this._draft.id) input.focus();
    }
  }

  /** View transition with back-history bookkeeping. */
  _navigate(view, listId = null, { push = true, root = false } = {}) {
    if (root) this._history = [];
    else if (push && this._view !== view) {
      this._history.push({ view: this._view, list: this._openListId });
      if (this._history.length > 12) this._history.shift();
    }
    this._view = view;
    if (listId !== null || view !== "list") this._openListId = listId;
    this._suppressScrollRestore = true;
    this._render();
  }

  _goBack() {
    const prev = this._history.pop();
    if (prev) {
      this._view = prev.view;
      this._openListId = prev.list;
    } else if (this._view === "list") {
      this._view = "lists";
      this._openListId = null;
    } else {
      // nowhere left to go inside Tasks — leave the panel like HA's own back
      // button does; falls back to the default dashboard when history is empty.
      if (window.history.length > 1) window.history.back();
      else window.dispatchEvent(new CustomEvent("location-changed", { detail: { path: "/" } }));
      return;
    }
    this._suppressScrollRestore = true;
    this._render();
  }

  /** Re-render only the task area (search typing). */
  _renderTaskArea() {
    const main = this.shadowRoot?.querySelector(".main");
    if (main) main.innerHTML = this._viewBody();
  }

  _navItems() {
    const items = [
      ["today", "mdi:calendar-today", "Today"],
      ["lists", "mdi:format-list-bulleted-square", "Lists"],
      ["history", "mdi:history", "History"],
      ["stats", "mdi:chart-box-outline", "Stats"],
      ["settings", "mdi:cog-outline", "Settings"],
    ];
    return items
      .map(
        ([id, icon, label]) =>
          `<button class="nav-item ${this._view === id ? "nav-on" : ""}" data-action="nav" data-nav="${id}">
            <ha-icon icon="${icon}"></ha-icon><span>${label}</span></button>`
      )
      .join("");
  }

  _fab() {
    if (this._view === "settings" || this._view === "stats") return "";
    return `<button class="fab" data-action="new-task" aria-label="New task">
      <ha-icon icon="mdi:plus"></ha-icon></button>`;
  }

  _viewBody() {
    switch (this._view) {
      case "lists":
        return `
          ${renderTopbarView("Lists")}
          ${renderListsHome(this)}`;
      case "list": {
        const list = this._listById(this._openListId);
        if (!list) { this._view = "lists"; return this._viewBody(); }
        const tasks = filterAndSortTasks(this, this._tasks.filter((t) => t.list_id === list.id));
        return `
          <div class="view-head">
            <span class="view-title"><ha-icon icon="${esc(list.icon)}"></ha-icon> ${esc(list.name)}</span>
            <button class="icon-btn" data-action="edit-list" data-list="${list.id}"><ha-icon icon="mdi:pencil-outline"></ha-icon></button>
          </div>
          ${renderFilterBar(this)}
          ${renderTaskSection(this, tasks, { listId: list.id })}`;
      }
      case "today": {
        const tasks = filterAndSortTasks(this, this._openTasks);
        return `
          ${renderFilterBar(this)}
          ${renderTaskSection(this, tasks)}`;
      }
      case "history":
        return `
          <div class="search-row">
            <input type="search" placeholder="Search history…" data-role="search" value="${esc(this._histSearch || "")}" />
          </div>
          <div data-role="hist-area">${renderHistory(this)}</div>`;
      case "stats":
        return renderStats(this);
      case "settings":
        return renderSettings(this);
      default:
        return "";
    }
  }

  /** Compact long-press action sheet for one task. */
  _actionSheetHtml() {
    const task = this._taskById(this._actionSheet);
    if (!task) return "";
    const today = localDayKey(new Date());
    const dueOpts = [["today", "Today"], ["tomorrow", "Tomorrow"], ["week", "+1 week"], ["clear", task.due_date ? "Clear due" : "No due"]];
    const isoFor = { today, tomorrow: addDays(today, 1), week: addDays(today, 7), clear: "" };
    return `
      <div class="sheet-backdrop" data-action="sheet-close"></div>
      <div class="sheet sheet-actions">
        <div class="sa-title"><ha-icon icon="${esc(task.icon || "mdi:checkbox-blank-circle-outline")}"></ha-icon> ${esc(task.title)}</div>
        <div class="sa-row"><label>Owner</label>
          ${this._users.map((u) => `<button class="chip chip-sm ${task.owners.includes(u.id) ? "chip-active" : ""}"
            data-action="sheet-owner" data-owner="${u.id}">${esc(u.name)}</button>`).join("")}
        </div>
        <div class="sa-row"><label>Priority</label>
          ${[["low", "Low"], ["normal", "Normal"], ["high", "High"], ["urgent", "Urgent"]].map(([v, l]) =>
            `<button class="chip chip-sm prio-opt prio-${v} ${task.priority === v ? "chip-active" : ""}"
              data-action="sheet-prio" data-prio="${v}">${l}</button>`).join("")}
        </div>
        <div class="sa-row"><label>Due</label>
          ${dueOpts.map(([v, l]) => `<button class="chip chip-sm" data-action="sheet-due" data-due="${v}" data-iso="${isoFor[v]}">${l}</button>`).join("")}
        </div>
        <div class="sa-foot">
          <button class="btn danger" data-action="sheet-delete" aria-label="Delete task"><ha-icon icon="mdi:trash-can-outline"></ha-icon></button>
          <span class="flex-spacer"></span>
          ${task.status === "open"
            ? `<button class="btn primary" data-action="sheet-done"><ha-icon icon="mdi:check"></ha-icon> Done</button>`
            : `<button class="btn" data-action="sheet-done"><ha-icon icon="mdi:arrow-u-left-top"></ha-icon> Reopen</button>`}
        </div>
      </div>`;
  }

  _sheet() {
    const form =
      this._draft.mode === "list" ? renderListEditorForm(this, this._draft) : renderTaskEditor(this, this._draft);
    return `
      <div class="sheet-backdrop" data-action="editor-close"></div>
      <div class="sheet">${form}</div>`;
  }

  /**
   * Re-render ONLY the open editor sheet, preserving its scroll position.
   * Used for draft changes that alter the sheet's structure (adding a step,
   * opening the icon grid, revealing the reminders field). Avoids rebuilding
   * the whole app — which flickered the sheet and threw away scroll/focus.
   */
  _renderSheet() {
    const sheet = this.shadowRoot.querySelector(".sheet");
    if (!sheet || !this._draft) return this._render();
    const top = sheet.querySelector(".sheet-body")?.scrollTop || 0;
    const form =
      this._draft.mode === "list"
        ? renderListEditorForm(this, this._draft)
        : renderTaskEditor(this, this._draft);
    sheet.innerHTML = form;
    const body = sheet.querySelector(".sheet-body");
    if (body) body.scrollTop = top;
  }
};

function renderTopbarView(title) {
  return `<div class="view-head"><span class="view-title">${title}</span></div>`;
}

const TasksPanel = dataMixin(BASE);
// Guard against re-imports (cache-busted module URL after an update):
// defining the same name twice throws and kills the panel.
if (!window.customElements.get("tasks-panel")) {
  window.customElements.define("tasks-panel", TasksPanel);
}

export { TasksPanel };
