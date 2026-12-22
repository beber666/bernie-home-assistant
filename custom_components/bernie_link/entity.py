"""Base entity of Bernie Link: one device per Bernie Link."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import BernieLinkConfigEntry, BernieLinkCoordinator


def device_name(name: str | None) -> str:
    """Device name: « Bernie Link <name> » (the default name of Bernie Link is « Bernie Link » itself)."""
    name = (name or "").strip()
    if not name:
        return "Bernie Link"
    if name.lower().startswith("bernie link"):
        return name
    return f"Bernie Link {name}"


class BernieLinkEntity(CoordinatorEntity[BernieLinkCoordinator]):
    """Entity of a Bernie Link device."""

    _attr_has_entity_name = True

    def __init__(self, entry: BernieLinkConfigEntry, key: str) -> None:
        coordinator = entry.runtime_data.coordinator
        super().__init__(coordinator)
        info = entry.runtime_data.info
        status = coordinator.data or {}
        link = status.get("link") or info.get("link") or {}
        self._attr_unique_id = f"{coordinator.unique_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.unique_id)},
            name=device_name(info.get("name")),
            manufacturer="Bernie",
            model=status.get("profile") or "Bernie Link",
            sw_version=link.get("version"),
            hw_version=(status.get("machine") or {}).get("firmware"),
            configuration_url=entry.runtime_data.client.url,
        )

    @property
    def status(self) -> dict[str, Any]:
        """Last state read from Bernie Link."""
        return self.coordinator.data or {}
