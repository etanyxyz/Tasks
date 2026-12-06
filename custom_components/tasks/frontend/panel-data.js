/**
 * Data mixin: WebSocket plumbing, local state copy, live subscription.
 * The backend pushes the FULL state on every mutation; mutations are applied
 * optimistically first and reconciled by the push.
 */
export function dataMixin(Base) {
  return class extends Base {
    _initData() {
      if (this._dataInit) return;
      this._dataInit = true;
      this._lists = [];
      this._tasks = [];
      this._settings = {};
      this._users = [];
      this._allUsers = [];
      this._stats = null;
      this._subscribed = false;
      this._pending = 0; // in-flight mutations: ignore pushes until settled
      this._refreshQueued = false;
    }

    _conn() {
      return this._hass && this._hass.connection;
    }

    async _api(type, payload = {}) {
      return this._conn().sendMessagePromise({ type, ...payload });
    }

    /** Run a mutation with optimistic UI: apply locally, send, reconcile. */
    async _mutate(localPatch, command, payload) {
      this._initData();
      this._pending += 1;
      try {
        localPatch();
        this._render();
        await this._api(command, payload);
      } catch (err) {
        console.error("[tasks] mutation failed", command, err);
      } finally {
        this._pending -= 1;
        this._refresh();
      }
    }

    _refresh(retry = false) {
      // coalesce refreshes: pull full state once the queue settles
      if (this._refreshQueued || this._pending > 0) return;
      this._refreshQueued = true;
      setTimeout(async () => {
        this._refreshQueued = false;
        if (this._pending > 0) return;
        try {
          const state = await this._api("tasks/state");
          this._applyState(state);
        } catch (err) {
          console.error("[tasks] refresh failed", err);
          // one retry so a failed mutation still reconciles with the server
          if (!retry) setTimeout(() => this._refresh(true), 1000);
        }
      }, 120);
    }

    _applyState(state) {
      if (!state) return;
      this._lists = state.lists;
      this._tasks = state.tasks;
      this._settings = state.settings;
      this._users = state.users;
      this._allUsers = state.all_users || state.users || [];
      if (state.notify_devices) this._devices = state.notify_devices;
      if (state.version) this._version = state.version;
      this._render();
    }

    async _startSubscription() {
      this._initData();
      if (this._subscribed || !this._hass) return;
      this._subscribed = true;
      try {
        if (this._unsub) this._unsub();
        this._unsub = await this._conn().subscribeMessage(
          (msg) => {
            if (this._pending === 0) this._applyState(msg);
          },
          { type: "tasks/subscribe" }
        );
      } catch (err) {
        this._subscribed = false;
        console.error("[tasks] subscribe failed", err);
      }
    }

    _stopSubscription() {
      if (this._unsub) {
        this._unsub();
        this._unsub = null;
      }
      this._subscribed = false;
    }

    /** Complete/reopen a task with an undo snackbar (+ confetti when done). */
    _completeTask(taskId, completed) {
      const task = this._taskById(taskId);
      if (!task || (task.status === "completed") === !!completed) return;
      this._mutate(
        () => {
          task.status = completed ? "completed" : "open";
          task.completed_at = completed ? new Date().toISOString() : null;
        },
        "tasks/complete",
        { task_id: task.id, completed }
      );
      if (completed) {
        this._snackbar = {
          text: `Done — ${task.title}`,
          celebrate: true,
          undo: () => this._completeTask(taskId, false),
        };
        this._showSnackbar();
      } else {
        this._snackbar = null;
      }
      this._render();
    }

    _showSnackbar() {
      clearTimeout(this._snackTimer);
      this._snackTimer = setTimeout(() => { this._snackbar = null; this._render(); }, 4000);
    }

    async _loadStats() {
      this._stats = await this._api("tasks/stats");
    }

    async _refreshDevices() {
      try {
        const state = await this._api("tasks/state");
        this._devices = state.notify_devices || [];
      } catch { /* keep previous list */ }
    }

    // ---- lookups ----
    get _openTasks() {
      return this._tasks.filter((t) => t.status === "open");
    }
    get _completedTasks() {
      return this._tasks
        .filter((t) => t.status === "completed")
        .sort((a, b) => (b.completed_at || "").localeCompare(a.completed_at || ""));
    }
    _listById(id) {
      return this._lists.find((l) => l.id === id) || null;
    }
    _taskById(id) {
      return this._tasks.find((t) => t.id === id) || null;
    }
    _userById(id) {
      return this._users.find((u) => u.id === id) || null;
    }
    get _userId() {
      return this._hass?.user?.id || null;
    }

    /** Tasks the current user can see as "mine" (owns or unassigned). */
    _isMine(task) {
      const uid = this._userId;
      return !task.owners.length || (uid && task.owners.includes(uid));
    }
  };
}
