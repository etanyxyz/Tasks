"""To-do platform: each Tasks list is also a native ``todo.*`` entity.

This gives free compatibility with HA's built-in To-do card, automations
and Assist. The custom panel remains the primary UI; edits made through
todo entities flow through the same CRUD + commit path, so every client
stays in sync.
"""
from __future__ import annotations

import logging
from datetime import date, datetime

from homeassistant.components.todo import TodoItem, TodoItemStatus, TodoListEntity
from homeassistant.components.todo.const import TodoListEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN, SIGNAL_UPDATED
from .models import parse_due
from .store import TasksStore
from .ws_common import commit

_LOGGER = logging.getLogger(__name__)


def _to_todo_item(task: dict, hass: HomeAssistant) -> TodoItem:
    """Map a stored task to a native TodoItem."""
    due: date | datetime | None = None
    if task.get("due_date"):
        if task.get("due_time"):
            due = parse_due(task, hass)
        else:
            try:
                due = date.fromisoformat(task["due_date"])
            except ValueError:
                due = None
    return TodoItem(
        uid=task["id"],
        summary=task["title"],
        status=TodoItemStatus.COMPLETED
        if task["status"] == "completed"
        else TodoItemStatus.NEEDS_ACTION,
        description=task.get("notes") or None,
        due=due,
    )


class TasksTodoListEntity(TodoListEntity):
    """One Tasks list as a todo list entity."""

    _attr_supported_features = (
        TodoListEntityFeature.CREATE_TODO_ITEM
        | TodoListEntityFeature.DELETE_TODO_ITEM
        | TodoListEntityFeature.UPDATE_TODO_ITEM
        | TodoListEntityFeature.MOVE_TODO_ITEM
        | TodoListEntityFeature.SET_DESCRIPTION_ON_ITEM
        | TodoListEntityFeature.SET_DUE_DATE_ON_ITEM
        | TodoListEntityFeature.SET_DUE_DATETIME_ON_ITEM
    )
    _attr_should_poll = False

    def __init__(self, task_list: dict) -> None:
        """Create the entity for one list (unique id = list id)."""
        self._list_id = task_list["id"]
        self._store: TasksStore | None = None
        self._attr_name = task_list["name"]
        self._attr_unique_id = f"{DOMAIN}_{task_list['id']}"
        self._attr_todo_items = []

    async def async_added_to_hass(self) -> None:
        """Bind the store and track update signals."""
        await super().async_added_to_hass()
        self._store = self.hass.data[DOMAIN]
        if self._refresh(state_update=False) is None:
            # the list was deleted before this entity got added
            self.hass.async_create_task(
                self._async_remove_permanently(),
                f"{DOMAIN} remove todo entity {self._list_id}",
            )
            return
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_UPDATED, self._on_store_updated)
        )

    @callback
    def _on_store_updated(self) -> None:
        """Refresh items after any store mutation."""
        if self._refresh() is None:
            self.hass.async_create_task(
                self._async_remove_permanently(),
                f"{DOMAIN} remove todo entity {self._list_id}",
            )

    async def _async_remove_permanently(self) -> None:
        """Drop the entity *and* its registry entry so no unavailable ghost remains."""
        registry = er.async_get(self.hass)
        if self.entity_id and registry.async_get(self.entity_id) is not None:
            registry.async_remove(self.entity_id)
        else:
            await self.async_remove(force_remove=True)

    @callback
    def _refresh(self, state_update: bool = True):
        """Rebuild ``_attr_todo_items``; returns the list or None."""
        if self._store is None:
            return None
        task_list = self._store.list(self._list_id)
        if task_list is None:
            return None
        self._attr_name = task_list["name"]
        tasks = sorted(
            (
                task
                for task in self._store.tasks()
                if task["list_id"] == self._list_id
            ),
            key=lambda task: (task["status"] == "completed", task.get("order", 0)),
        )
        self._attr_todo_items = [_to_todo_item(task, self.hass) for task in tasks]
        if state_update:
            self.async_write_ha_state()
        return task_list

    async def async_create_todo_item(self, item: TodoItem) -> None:
        """Add an item via the native todo UI/services."""
        fields: dict = {"notes": item.description or ""}
        _apply_due(fields, item.due)
        try:
            self._store.add_task(self._list_id, item.summary or "", **fields)
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err
        await commit(self.hass, self._store)

    async def async_update_todo_item(self, item: TodoItem) -> None:
        """Update an item via the native todo UI/services."""
        if not item.uid:
            raise HomeAssistantError("todo item has no uid")
        try:
            current = self._store.task(item.uid)
            if current is None or current["list_id"] != self._list_id:
                raise ValueError(f"unknown item: {item.uid}")
            fields: dict = {
                "title": item.summary or current["title"],
                "notes": item.description or "",
            }
            _apply_due(fields, item.due)
            self._store.update_task(item.uid, **fields)
            completed = item.status == TodoItemStatus.COMPLETED
            if (current["status"] == "completed") != completed:
                self._store.set_completed(item.uid, completed, None)
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err
        await commit(self.hass, self._store)

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        """Delete items via the native todo UI/services."""
        self._store.delete_tasks(uids)
        await commit(self.hass, self._store)

    async def async_move_todo_item(
        self, uid: str, previous_uid: str | None = None
    ) -> None:
        """Move an item after ``previous_uid``."""
        ordered = [
            task["id"]
            for task in sorted(
                (
                    task
                    for task in self._store.tasks()
                    if task["list_id"] == self._list_id and task["status"] == "open"
                ),
                key=lambda task: task.get("order", 0),
            )
        ]
        if uid not in ordered:
            raise HomeAssistantError(f"unknown item: {uid}")
        position = 0
        if previous_uid in ordered and previous_uid != uid:
            position = ordered.index(previous_uid) + 1
        ordered.remove(uid)
        ordered.insert(min(position, len(ordered)), uid)
        self._store.reorder_tasks(self._list_id, ordered)
        await commit(self.hass, self._store)


def _apply_due(fields: dict, due: date | datetime | None) -> None:
    """Translate a native todo due value into due_date/due_time fields."""
    if due is None:
        fields["due_date"] = None
        fields["due_time"] = None
    elif isinstance(due, datetime):
        local = dt_util.as_local(due)
        fields["due_date"] = local.date().isoformat()
        fields["due_time"] = local.strftime("%H:%M")
    else:
        fields["due_date"] = due.isoformat()
        fields["due_time"] = None


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the to-do platform: one entity per list."""
    store: TasksStore = hass.data[DOMAIN]
    added = {lst["id"]: TasksTodoListEntity(lst) for lst in store.lists()}
    async_add_entities(list(added.values()))

    @callback
    def rebuild_entities() -> None:
        """Add todo entities for new lists; forget deleted ones."""
        current = {lst["id"]: lst for lst in store.lists()}
        for list_id in list(added):
            if list_id not in current:
                del added[list_id]
        to_add = {
            list_id: TasksTodoListEntity(lst)
            for list_id, lst in current.items()
            if list_id not in added
        }
        if to_add:
            added.update(to_add)
            async_add_entities(list(to_add.values()))

    config_entry.async_on_unload(
        async_dispatcher_connect(hass, SIGNAL_UPDATED, rebuild_entities)
    )
    _LOGGER.debug("To-do platform set up (%d list(s))", len(added))
