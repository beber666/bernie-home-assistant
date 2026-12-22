"""Buttons of Bernie Link: pause, resume (confirmed by the user), stop; home and unlock without a screen.

There is no button to start a job: Bernie Link only starts a job confirmed by a person on the device that sent it.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import BernieLinkAuthError, BernieLinkClient, BernieLinkCommandError, BernieLinkError
from .const import DOMAIN
from .coordinator import BernieLinkConfigEntry
from .entity import BernieLinkEntity, device_name


@dataclass(frozen=True, kw_only=True)
class BernieLinkButtonDescription(ButtonEntityDescription):
    """Command sent to Bernie Link."""

    press: Callable[[BernieLinkClient], Awaitable[object]]
    # Remote command announced by Bernie Link without a screen (`features` of the state).
    feature: str | None = None


BUTTONS: tuple[BernieLinkButtonDescription, ...] = (
    BernieLinkButtonDescription(
        key="pause",
        translation_key="pause",
        press=lambda c: c.async_pause(),
    ),
    BernieLinkButtonDescription(
        key="resume",
        translation_key="resume",
        press=lambda c: c.async_request_resume(),
    ),
    BernieLinkButtonDescription(
        key="stop",
        translation_key="stop",
        press=lambda c: c.async_stop(),
    ),
    # They move the head without confirmation: disabled until the user enables them.
    BernieLinkButtonDescription(
        key="home",
        translation_key="home",
        entity_category=EntityCategory.CONFIG,
        entity_registry_enabled_default=False,
        feature="home",
        press=lambda c: c.async_home(),
    ),
    BernieLinkButtonDescription(
        key="unlock",
        translation_key="unlock",
        entity_category=EntityCategory.CONFIG,
        entity_registry_enabled_default=False,
        feature="unlock",
        press=lambda c: c.async_unlock(),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BernieLinkConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the buttons (home and unlock only on Bernie Link without a screen)."""
    features = entry.runtime_data.coordinator.data.get("features") or []
    async_add_entities(
        BernieLinkButton(entry, d)
        for d in BUTTONS
        if d.feature is None or d.feature in features
    )


class BernieLinkButton(BernieLinkEntity, ButtonEntity):
    """Button of Bernie Link."""

    entity_description: BernieLinkButtonDescription

    def __init__(
        self, entry: BernieLinkConfigEntry, description: BernieLinkButtonDescription
    ) -> None:
        super().__init__(entry, description.key)
        self.entity_description = description
        self._entry = entry

    async def async_press(self) -> None:
        coordinator = self.coordinator
        try:
            result = await self.entity_description.press(coordinator.client)
        except BernieLinkAuthError as err:
            self._entry.async_start_reauth(self.hass)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="auth_failed"
            ) from err
        except BernieLinkCommandError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_refused",
                translation_placeholders={"error": err.message},
            ) from err
        except BernieLinkError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"error": str(err)},
            ) from err
        if self.entity_description.key == "resume" and isinstance(result, int):
            # The resume waits: the user confirms it in Settings › Repairs (2 minutes at most).
            coordinator.create_resume_issue(
                result, device_name(self._entry.runtime_data.info.get("name"))
            )
        await coordinator.async_request_refresh()
