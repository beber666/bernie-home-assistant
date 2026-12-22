"""Bernie Link: follow a laser engraver shared by Bernie Link, pause it, stop it.

A job never starts from Home Assistant: Bernie Link only starts a job confirmed by a person on the device that sent
it. Resuming a paused job is a start too: it is confirmed by the user in Settings › Repairs.
"""

from __future__ import annotations

from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import BernieLinkClient, BernieLinkError
from .const import CONF_CODE, DOMAIN
from .coordinator import (
    BernieLinkConfigEntry,
    BernieLinkCoordinator,
    BernieLinkData,
    resume_issue_id,
)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CAMERA,
    Platform.SENSOR,
]


async def async_setup_entry(hass: HomeAssistant, entry: BernieLinkConfigEntry) -> bool:
    """Set up Bernie Link from a config entry."""
    client = BernieLinkClient(
        async_get_clientsession(hass),
        entry.data[CONF_HOST],
        entry.data[CONF_PORT],
        entry.data[CONF_CODE],
    )
    try:
        info = await client.async_info()
    except BernieLinkError as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
            translation_placeholders={"error": str(err)},
        ) from err
    coordinator = BernieLinkCoordinator(
        hass, entry, client, entry.unique_id or entry.entry_id
    )
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = BernieLinkData(client=client, coordinator=coordinator, info=info)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BernieLinkConfigEntry) -> bool:
    """Unload a config entry."""
    ir.async_delete_issue(hass, DOMAIN, resume_issue_id(entry))
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
