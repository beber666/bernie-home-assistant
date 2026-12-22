"""Confirmation of a resume requested from Home Assistant (Settings › Repairs).

Resuming a paused job fires the laser again: like a start, Bernie Link waits for a confirmation from the device that
asked for it. The resume button only sends the request; the user confirms it here, in a dialog that automations
cannot answer.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components.repairs import RepairsFlow
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import issue_registry as ir

from .api import BernieLinkError
from .const import DOMAIN


class ConfirmResumeFlow(RepairsFlow):
    """Confirm (or withdraw) the resume request."""

    def __init__(self, entry_id: str, request_id: int) -> None:
        self._entry_id = entry_id
        self._request_id = request_id

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        entry = self.hass.config_entries.async_get_entry(self._entry_id)
        if entry is None or not hasattr(entry, "runtime_data"):
            return self.async_abort(reason="expired")
        coordinator = entry.runtime_data.coordinator
        if user_input is None:
            issue = ir.async_get(self.hass).async_get_issue(DOMAIN, self.issue_id)
            return self.async_show_form(
                step_id="confirm",
                data_schema=vol.Schema({}),
                description_placeholders=issue.translation_placeholders if issue else None,
            )
        # Still waiting? (Bernie Link withdraws it after 2 minutes, or the job was stopped.)
        await coordinator.async_refresh()
        if coordinator.pending_resume_id() != self._request_id:
            ir.async_delete_issue(self.hass, DOMAIN, self.issue_id)
            return self.async_abort(reason="expired")
        try:
            await coordinator.client.async_confirm(self._request_id)
        except BernieLinkError as err:
            return self.async_abort(
                reason="refused", description_placeholders={"error": str(err)}
            )
        ir.async_delete_issue(self.hass, DOMAIN, self.issue_id)
        await coordinator.async_request_refresh()
        return self.async_create_entry(data={})


async def async_create_fix_flow(
    hass: HomeAssistant,
    issue_id: str,
    data: dict[str, str | int | float | None] | None,
) -> RepairsFlow:
    """Create the confirmation flow of a resume request."""
    data = data or {}
    return ConfirmResumeFlow(str(data.get("entry_id")), int(data.get("request_id") or 0))
