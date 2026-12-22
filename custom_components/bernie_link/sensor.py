"""Sensors of Bernie Link: laser state, job, progress, remaining time, last alarm, laser hours."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import LASER_STATES
from .coordinator import BernieLinkConfigEntry
from .entity import BernieLinkEntity


def laser_state(status: dict[str, Any]) -> str:
    """GRBL state of the laser (lower case), or « disconnected »."""
    if not status.get("connected"):
        for board in ("galvo", "k40"):
            if (status.get(board) or {}).get("connected"):
                return "run" if is_marking(status) else "idle"
        return "disconnected"
    state = str(status.get("state") or "unknown").lower()
    return state if state in LASER_STATES else "unknown"


def is_marking(status: dict[str, Any]) -> bool:
    """A galvo board or a K40 is running a job."""
    return (status.get("galvo") or {}).get("activity") == "marking" or (
        status.get("k40") or {}
    ).get("activity") == "running"


def progress_percent(status: dict[str, Any]) -> float | None:
    """Progress of the running job (%)."""
    progress = status.get("progress")
    if isinstance(progress, list) and len(progress) == 2 and progress[1]:
        return round(100 * progress[0] / progress[1], 1)
    for board in ("galvo", "k40"):
        b = status.get(board) or {}
        if b.get("total") and is_marking(status):
            return round(100 * (b.get("sent") or 0) / b["total"], 1)
    return None


def running(status: dict[str, Any]) -> dict[str, Any]:
    """Job being engraved (empty when none)."""
    return status.get("running") or {}


def last_job(status: dict[str, Any]) -> str | None:
    """Result of the last job: completed or interrupted."""
    report = status.get("job_report")
    if not report:
        return None
    return "completed" if report.get("completed") else "interrupted"


@dataclass(frozen=True, kw_only=True)
class BernieLinkSensorDescription(SensorEntityDescription):
    """Sensor read from the state of Bernie Link."""

    value: Callable[[dict[str, Any]], Any]
    attributes: Callable[[dict[str, Any]], dict[str, Any] | None] = lambda _: None


SENSORS: tuple[BernieLinkSensorDescription, ...] = (
    BernieLinkSensorDescription(
        key="laser_state",
        translation_key="laser_state",
        device_class=SensorDeviceClass.ENUM,
        options=LASER_STATES,
        value=laser_state,
    ),
    BernieLinkSensorDescription(
        key="progress",
        translation_key="progress",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value=progress_percent,
    ),
    BernieLinkSensorDescription(
        key="job",
        translation_key="job",
        value=lambda s: running(s).get("name"),
        attributes=lambda s: {
            "client": running(s).get("client"),
            "elapsed_s": running(s).get("elapsed_s"),
        }
        if running(s)
        else None,
    ),
    BernieLinkSensorDescription(
        key="remaining_time",
        translation_key="remaining_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=0,
        value=lambda s: running(s).get("remaining_s"),
    ),
    BernieLinkSensorDescription(
        key="queue",
        translation_key="queue",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda s: len(s.get("queue") or []),
    ),
    BernieLinkSensorDescription(
        key="last_job",
        translation_key="last_job",
        device_class=SensorDeviceClass.ENUM,
        options=["completed", "interrupted"],
        value=last_job,
        attributes=lambda s: {
            k: (s.get("job_report") or {}).get(k)
            for k in ("name", "client", "error", "duration_s", "lines")
        }
        if s.get("job_report")
        else None,
    ),
    BernieLinkSensorDescription(
        key="last_alarm",
        translation_key="last_alarm",
        value=lambda s: (s.get("alarm") or {}).get("meaning"),
        attributes=lambda s: {"code": s["alarm"].get("code")} if s.get("alarm") else None,
    ),
    BernieLinkSensorDescription(
        key="laser_hours",
        translation_key="laser_hours",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=1,
        value=lambda s: (s.get("usage") or {}).get("laser_h"),
    ),
    BernieLinkSensorDescription(
        key="work_hours",
        translation_key="work_hours",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=1,
        entity_registry_enabled_default=False,
        value=lambda s: (s.get("usage") or {}).get("work_h"),
    ),
    BernieLinkSensorDescription(
        key="maintenance",
        translation_key="maintenance",
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda s: (s.get("usage") or {}).get("due"),
    ),
    BernieLinkSensorDescription(
        key="version",
        translation_key="version",
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda s: (s.get("link") or {}).get("version"),
    ),
    BernieLinkSensorDescription(
        key="firmware",
        translation_key="firmware",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value=lambda s: (s.get("machine") or {}).get("firmware"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BernieLinkConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors."""
    async_add_entities(BernieLinkSensor(entry, d) for d in SENSORS)


class BernieLinkSensor(BernieLinkEntity, SensorEntity):
    """Sensor of Bernie Link."""

    entity_description: BernieLinkSensorDescription

    def __init__(
        self, entry: BernieLinkConfigEntry, description: BernieLinkSensorDescription
    ) -> None:
        super().__init__(entry, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        value = self.entity_description.value(self.status)
        if isinstance(value, str) and len(value) > 255:
            return value[:254] + "…"
        return value

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        return self.entity_description.attributes(self.status)
