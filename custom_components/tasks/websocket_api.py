"""WebSocket API registration for the Tasks integration."""
from __future__ import annotations

from homeassistant.core import HomeAssistant

from . import ws_lists, ws_tasks, ws_views


def async_register(hass: HomeAssistant) -> None:
    """Register every Tasks WebSocket command."""
    ws_lists.register(hass)
    ws_tasks.register(hass)
    ws_views.register(hass)
