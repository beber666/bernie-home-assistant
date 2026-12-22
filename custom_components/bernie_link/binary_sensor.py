"""Binary sensors of Bernie Link: laser connected, job running, laser firing, door open, alarm."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import BernieLinkConfigEntry
from .entity import BernieLinkEntity
from .sensor import is_marking, laser_state


@dataclass(frozen=True, kw_only=True)
class BernieLinkBinarySensorDescription(BinarySensorEntityDescription):
    """Binary sensor read from the state of Bernie Link."""

    value: Callable[[dict[str, Any]], bool]


BINARY_SENSORS: tuple[BernieLinkBinarySensorDescription, ...] = (
    BernieLinkBinarySensorDescription(
        key="connected",
        translation_key="connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value=lambda s: laser_state(s) != "disconnected",
    ),
    BernieLinkBinarySensorDescription(
        key="job_running",
        translation_key="job_running",
        device_class=BinarySensorDeviceClass.RUNNING,
        value=lambda s: bool(s.get("job_running") or is_marking(s)),
    ),
    BernieLinkBinarySensorDescription(
        key="firing",
        translation_key="firing",
        value=lambda s: bool(s.get("firing")),
    ),
    BernieLinkBinarySensorDescription(
        key="door",
        translation_key="door",
        device_class=BinarySensorDeviceClass.DOOR,
        value=lambda s: laser_state(s) == "door",
    ),
    BernieLinkBinarySensorDescription(
        key="alarm",
        translation_key="alarm",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value=lambda s: laser_state(s) == "alarm",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BernieLinkConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the binary sensors."""
    async_add_entities(BernieLinkBinarySensor(entry, d) for d in BINARY_SENSORS)


class BernieLinkBinarySensor(BernieLinkEntity, BinarySensorEntity):
    """Binary sensor of Bernie Link."""

    entity_description: BernieLinkBinarySensorDescription

    def __init__(
        self,
        entry: BernieLinkConfigEntry,
        description: BernieLinkBinarySensorDescription,
    ) -> None:
        super().__init__(entry, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool:
        return self.entity_description.value(self.status)
