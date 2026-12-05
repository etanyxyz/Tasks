"""Config flow for the Tasks integration."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN
from .ws_common import commit

_REMINDER_LABELS = {
    0: "At due time",
    5: "5 minutes before",
    15: "15 minutes before",
    30: "30 minutes before",
    60: "1 hour before",
    120: "2 hours before",
    240: "4 hours before",
    720: "12 hours before",
    1440: "1 day before",
    2880: "2 days before",
    10080: "1 week before",
}


class TasksConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the initial config flow (single instance)."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Create the single Tasks entry."""
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input is not None:
            return self.async_create_entry(title="Tasks", data={})
        return self.async_show_form(step_id="user", data_schema=vol.Schema({}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> TasksOptionsFlow:
        """Return the options flow."""
        return TasksOptionsFlow()


class TasksOptionsFlow(OptionsFlow):
    """Edit settings (also editable in the Tasks panel settings screen)."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Show / save the settings form."""
        store = self.hass.data.get(DOMAIN)
        if store is None:
            return self.async_abort(reason="not_set_up")
        settings = store.settings()
        if user_input is not None:
            store.update_settings(
                {
                    "default_reminders": [int(v) for v in user_input["default_reminders"]],
                    "digest_enabled": user_input["digest_enabled"],
                    "digest_time": user_input["digest_time"],
                    "history_retention_days": user_input["history_retention_days"],
                }
            )
            store.prune_history(int(settings.get("history_retention_days", 0)))
            await commit(self.hass, store)
            return self.async_create_entry(title="", data={})
        schema = vol.Schema(
            {
                vol.Required(
                    "default_reminders",
                    default=settings.get("default_reminders", [30]),
                ): cv.multi_select(
                    {str(key): label for key, label in _REMINDER_LABELS.items()}
                ),
                vol.Required(
                    "digest_enabled", default=settings.get("digest_enabled", False)
                ): bool,
                vol.Required(
                    "digest_time", default=settings.get("digest_time", "08:00")
                ): vol.All(str, vol.Match(r"^([01]\d|2[0-3]):[0-5]\d$")),
                vol.Required(
                    "history_retention_days",
                    default=settings.get("history_retention_days", 0),
                ): vol.All(vol.Coerce(int), vol.Range(min=0)),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
