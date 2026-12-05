/**
 * TasksPanel — root custom element for the HA sidebar panel.
 * Vanilla JS, mixin-composed: data (WS + live subscription) and actions.
 */
import { dataMixin } from "./panel-data.js?v=0.1.16";
import { attachActions } from "./panel-actions.js?v=0.1.16";
import { esc } from "./panel-util.js?v=0.1.16";
import {
  renderTopbar, renderFilterBar, renderTaskSection,
  filterAndSortTasks, renderListsHome, renderListEditorForm, refreshCountdowns,
} from "./panel-view.js?v=0.1.16";
import { renderTaskEditor } from "./panel-editor.js?v=0.1.16";
import { renderHistory, renderStats, renderSettings } from "./panel-views2.js?v=0.1.16";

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
      this._applyState(state);
      await this._startSubscription();
      this._devices = state.notify_devices || [];
      // keep due-countdown labels fresh without full re-renders
      this._tick = setInterval(() => refreshCountdowns(this), 30000);
    } catch (err) {
      console.error("[tasks] boot failed", err);
    }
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
    // .app is the scroll container and gets replaced wholesale — keep the
    // user's scroll position across re-renders (live-sync pushes, ticks),
    // otherwise mobile appears to "snap back" and scrolling feels broken.
    const keepTop = this._suppressScrollRestore ? 0 : (this.shadowRoot.querySelector(".app")?.scrollTop || 0);
    this._suppressScrollRestore = false;
    const body = this._viewBody();
    const sheet = this._draft ? this._sheet() : "";
    this.shadowRoot.innerHTML = `
      <link rel="stylesheet" href="${window.tasksPanelCssUrl || "/tasks-assets/panel.css"}" />
      <div class="app ${this._draft ? "sheet-open" : ""}">
        ${renderTopbar(this)}
        <main class="main">${body}</main>
        ${this._fab()}
        <nav class="bottomnav">${this._navItems()}</nav>
        ${sheet}
      </div>`;
    this._fitHeight();
    if (keepTop) {
      const app = this.shadowRoot.querySelector(".app");
      if (app) app.scrollTop = keepTop;
    }
    if (this._draft) {
      const input = this.shadowRoot.querySelector('[data-role="title"]');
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
    } else return;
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
            <button class="icon-btn" data-action="back" aria-label="Back"><ha-icon icon="mdi:arrow-left"></ha-icon></button>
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

  _sheet() {
    const form =
      this._draft.mode === "list" ? renderListEditorForm(this, this._draft) : renderTaskEditor(this, this._draft);
    return `
      <div class="sheet-backdrop" data-action="editor-close"></div>
      <div class="sheet">${form}</div>`;
  }
};

function renderTopbarView(title) {
  return `<div class="view-head"><span class="view-title">${title}</span></div>`;
}

const TasksPanel = dataMixin(BASE);
window.customElements.define("tasks-panel", TasksPanel);

export { TasksPanel };
