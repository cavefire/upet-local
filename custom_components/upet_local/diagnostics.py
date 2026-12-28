"""For bug reports: the last state, without anything private."""
from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_KEY
from .coordinator import UpetConfigEntry

PRIVATE = {CONF_KEY, "host", "sn", "name", "birthday", "notes", "server_id"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: UpetConfigEntry) -> dict[str, Any]:
    data = entry.runtime_data.data
    return {"entry": async_redact_data(dict(entry.data), PRIVATE), "connected": entry.runtime_data.last_update_success,
            "state": async_redact_data({**data, "boxes": list(data["boxes"].values()), "cats": list(data["cats"].values())}, PRIVATE)}
