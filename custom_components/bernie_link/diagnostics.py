"""Diagnostics of Bernie Link (pairing code removed)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_CODE
from .coordinator import BernieLinkConfigEntry

TO_REDACT = {CONF_CODE, "ip"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: BernieLinkConfigEntry
) -> dict[str, Any]:
    """Config entry, information and last state of Bernie Link."""
    data = entry.runtime_data
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "info": data.info,
        "status": async_redact_data(data.coordinator.data or {}, TO_REDACT),
    }
