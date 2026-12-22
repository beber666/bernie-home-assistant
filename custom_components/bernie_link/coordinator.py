"""Polling of Bernie Link: state every 5 s, every second during a job; events for automations."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr, issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import BernieLinkAuthError, BernieLinkClient, BernieLinkError
from .const import (
    CLIENT_NAME,
    DOMAIN,
    EVENT_ALARM,
    EVENT_JOB_FINISHED,
    ISSUE_CONFIRM_RESUME,
    SCAN_INTERVAL_IDLE,
    SCAN_INTERVAL_JOB,
)

_LOGGER = logging.getLogger(__name__)


@dataclass
class BernieLinkData:
    """Runtime data of a config entry."""

    client: BernieLinkClient
    coordinator: BernieLinkCoordinator
    info: dict[str, Any]


type BernieLinkConfigEntry = ConfigEntry[BernieLinkData]


def job_active(status: dict[str, Any]) -> bool:
    """A job is running, waiting for its confirmation or for its turn."""
    return bool(
        status.get("job_running")
        or status.get("running")
        or status.get("pending")
        or status.get("queue")
    )


def resume_issue_id(entry: ConfigEntry) -> str:
    """Repair issue asking to confirm a resume sent from Home Assistant."""
    return f"{ISSUE_CONFIRM_RESUME}_{entry.entry_id}"


class BernieLinkCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Reads ``GET /hub/v1/status``."""

    config_entry: BernieLinkConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: BernieLinkConfigEntry,
        client: BernieLinkClient,
        unique_id: str,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL_IDLE,
        )
        self.client = client
        self.unique_id = unique_id
        # Last job report and alarm seen (their time), to fire each event once.
        self._last_report: float | None = None
        self._last_alarm: tuple[Any, Any] | None = None
        self._first = True

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            status = await self.client.async_status()
        except BernieLinkAuthError as err:
            # No more polling: Home Assistant asks for the new pairing code (reauthentication).
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="auth_failed"
            ) from err
        except BernieLinkError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"error": str(err)},
            ) from err
        self.update_interval = (
            SCAN_INTERVAL_JOB if job_active(status) else SCAN_INTERVAL_IDLE
        )
        self._fire_events(status)
        self._sync_resume_issue(status)
        self._first = False
        return status

    def _device_id(self) -> str | None:
        # One device per config entry (async_get_device is deprecated: identifiers are unique per entry only).
        devices = dr.async_entries_for_config_entry(
            dr.async_get(self.hass), self.config_entry.entry_id
        )
        return devices[0].id if devices else None

    def _fire_events(self, status: dict[str, Any]) -> None:
        report = status.get("job_report") or {}
        report_at = report.get("at")
        alarm = status.get("alarm") or {}
        alarm_key = (alarm.get("code"), alarm.get("at")) if alarm else None
        if not self._first:
            if report_at is not None and report_at != self._last_report:
                self.hass.bus.async_fire(
                    EVENT_JOB_FINISHED,
                    {
                        "device_id": self._device_id(),
                        "entry_id": self.config_entry.entry_id,
                        "name": report.get("name"),
                        "completed": bool(report.get("completed")),
                        "error": report.get("error"),
                        "duration_s": report.get("duration_s"),
                        "lines": report.get("lines"),
                        "client": report.get("client"),
                    },
                )
            if alarm_key is not None and alarm_key != self._last_alarm:
                self.hass.bus.async_fire(
                    EVENT_ALARM,
                    {
                        "device_id": self._device_id(),
                        "entry_id": self.config_entry.entry_id,
                        "code": alarm.get("code"),
                        "meaning": alarm.get("meaning"),
                    },
                )
        self._last_report = report_at
        self._last_alarm = alarm_key

    def pending_resume_id(self, status: dict[str, Any] | None = None) -> int | None:
        """Resume request sent from Home Assistant and waiting for its confirmation."""
        status = status if status is not None else (self.data or {})
        pending = status.get("pending") or {}
        if pending.get("kind") == "resume" and pending.get("mine"):
            return pending.get("id")
        return None

    def _sync_resume_issue(self, status: dict[str, Any]) -> None:
        """The repair issue lives as long as the resume request waits (it expires after 2 minutes)."""
        if self.pending_resume_id(status) is None:
            ir.async_delete_issue(
                self.hass, DOMAIN, resume_issue_id(self.config_entry)
            )

    def create_resume_issue(self, request_id: int, name: str) -> None:
        """Ask the user to confirm the resume (Settings › Repairs)."""
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            resume_issue_id(self.config_entry),
            is_fixable=True,
            is_persistent=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_CONFIRM_RESUME,
            translation_placeholders={"name": name, "client": CLIENT_NAME},
            data={"entry_id": self.config_entry.entry_id, "request_id": request_id},
        )
