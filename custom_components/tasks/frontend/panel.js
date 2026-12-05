/**
 * TasksPanel — root custom element for the HA sidebar panel.
 * Vanilla JS, mixin-composed: data (WS + live subscription) and actions.
 */
import { dataMixin } from "./panel-data.js?v=0.1.13";
import { attachActions } from "./panel-actions.js?v=0.1.13";
import { esc } from "./panel-util.js?v=0.1.13";
import {
  renderTopbar, renderQuickAdd, renderChips, renderTaskSection,
  filterAndSortTasks, renderListsHome, renderListEditorForm, refreshCountdowns,
} from "./panel-view.js?v=0.1.13";
import { renderTaskEditor } from "./panel-editor.js?v=0.1.13";
import { renderHistory, renderStats, renderSettings } from "./panel-views2.js?v=0.1.13";

const BASE = class extends HTMLElement {
  /** HA panel_custom assigns hass/narrow/panel/route as element properties. */
  set hass(value) {
    const first = !this._connected;
    this._hass = value;
    if (first) {
      this._connected = true;
      this._view = "today";
      this._smart = "all";
      this._sort = "smart";
      this._draft = null;
      this._histSearch = "";
      this._filtersOpen = false;
      this._ownerFilter = null;
      this._tagFilter = null;
      this._openListId = null;
      this._devices = [];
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
      this._loadDevices();
      // keep due-countdown labels fresh without full re-renders
      this._tick = setInterval(() => refreshCountdowns(this), 30000);
    } catch (err) {
      console.error("[tasks] boot failed", err);
    }
  }

  async _loadDevices() {
    try {
      const states = await this._api("get_states");
      const byDevice = new Map();
      for (const s of states) {
        if (!s.entity_id.startsWith("notify.mobile_app_")) continue;
        const id = s.entity_id.replace("notify.", "");
        const name = (s.attributes?.friendly_name || id)
          .replace(/^mobile_app[_-]?/i, "")
          .replace(/[_-]/g, " ")
          .replace(/\b\w/g, (c) => c.toUpperCase());
        byDevice.set(s.entity_id, { id: s.entity_id, name });
      }
      this._devices = [...byDevice.values()];
      this._render();
    } catch {
      /* devices optional */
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
    }
    if (this._lists) this._render(); // data arrived before we were attached
  }

  disconnectedCallback() {
    this._stopSubscription?.();
    clearInterval(this._tick);
    this._connected = false;
  }

  /* ---------------- render ---------------- */

  _render() {
    if (!this.shadowRoot || !this._lists) return;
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
    if (this._draft) {
      const input = this.shadowRoot.querySelector('[data-role="title"]');
      if (input && !this._draft.id) input.focus();
    }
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
          ${renderQuickAdd(this)}
          ${renderListsHome(this)}`;
      case "list": {
        const list = this._listById(this._openListId);
        if (!list) { this._view = "lists"; return this._viewBody(); }
        const tasks = filterAndSortTasks(this, this._tasks.filter((t) => t.list_id === list.id));
        return `
          <div class="view-head">
            <button class="icon-btn" data-action="nav" data-nav="lists"><ha-icon icon="mdi:arrow-left"></ha-icon></button>
            <span class="view-title"><ha-icon icon="${esc(list.icon)}"></ha-icon> ${esc(list.name)}</span>
            <button class="icon-btn" data-action="edit-list" data-list="${list.id}"><ha-icon icon="mdi:pencil-outline"></ha-icon></button>
          </div>
          ${renderQuickAdd(this)}
          ${renderChips(this)}
          ${renderTaskSection(this, tasks, { listId: list.id })}`;
      }
      case "today": {
        const tasks = filterAndSortTasks(this, this._openTasks);
        return `
          ${renderQuickAdd(this)}
          ${renderChips(this)}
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
