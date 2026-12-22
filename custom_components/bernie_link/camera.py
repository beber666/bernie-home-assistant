"""Camera of Bernie Link (camera plugged into the computer of Bernie Link, laser camera)."""

from __future__ import annotations

from homeassistant.components.camera import Camera
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import BernieLinkError
from .coordinator import BernieLinkConfigEntry
from .entity import BernieLinkEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BernieLinkConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the camera when Bernie Link serves one."""
    status = entry.runtime_data.coordinator.data or {}
    if entry.runtime_data.info.get("camera") or status.get("camera"):
        async_add_entities([BernieLinkCamera(entry)])


class BernieLinkCamera(BernieLinkEntity, Camera):
    """Last image of the camera of Bernie Link."""

    _attr_translation_key = "camera"
    # A still image (JPEG) read on demand: no faster than every 2 s.
    _attr_frame_interval = 2.0

    def __init__(self, entry: BernieLinkConfigEntry) -> None:
        BernieLinkEntity.__init__(self, entry, "camera")
        Camera.__init__(self)

    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        """Image of the camera; nothing once the pairing code was refused."""
        client = self.coordinator.client
        if client.auth_failed:
            return None
        try:
            return await client.async_camera_image()
        except BernieLinkError:
            return None
