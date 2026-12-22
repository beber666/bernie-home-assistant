"""Config flow of Bernie Link: found on the network (Bonjour / mDNS) or typed in, then the pairing code."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .api import (
    BernieLinkAuthError,
    BernieLinkClient,
    BernieLinkConnectionError,
    BernieLinkError,
    BernieLinkNotSupportedError,
)
from .const import CONF_CODE, DEFAULT_PORT, DOMAIN
from .entity import device_name

_LOGGER = logging.getLogger(__name__)

CODE_SCHEMA = vol.Schema({vol.Required(CONF_CODE): str})


def clean_code(code: str) -> str:
    """Pairing code as Bernie Link shows it (8 characters, upper case, no spaces)."""
    return "".join(code.split()).upper()


class BernieLinkConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up a Bernie Link."""

    VERSION = 1

    def __init__(self) -> None:
        self._host: str | None = None
        self._port: int = DEFAULT_PORT
        self._info: dict[str, Any] = {}

    def _client(self, code: str = "") -> BernieLinkClient:
        assert self._host is not None
        return BernieLinkClient(
            async_get_clientsession(self.hass), self._host, self._port, code
        )

    async def _read_info(self) -> str | None:
        """Read `info` (no code needed); an error key, or None."""
        try:
            self._info = await self._client().async_info()
        except BernieLinkNotSupportedError:
            return "not_bernie_link"
        except BernieLinkError:
            return "cannot_connect"
        return None

    def _unique_id(self) -> str:
        """Stable identifier of Bernie Link (a Mac sharing its laser has none: its address)."""
        return str(self._info.get("id") or f"{self._host}:{self._port}")

    async def _check_code(self, code: str) -> str | None:
        """Try the code once; an error key, or None. Each wrong code counts: Bernie Link draws a new one after 8."""
        try:
            await self._client(code).async_status()
        except BernieLinkAuthError:
            return "invalid_code"
        except BernieLinkConnectionError:
            return "cannot_connect"
        except BernieLinkError:
            return "unknown"
        return None

    def _entry_data(self, code: str) -> dict[str, Any]:
        return {CONF_HOST: self._host, CONF_PORT: self._port, CONF_CODE: code}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Address typed in by the user."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._host = user_input[CONF_HOST].strip()
            self._port = user_input[CONF_PORT]
            if (error := await self._read_info()) is None:
                await self.async_set_unique_id(self._unique_id())
                self._abort_if_unique_id_configured(
                    updates={CONF_HOST: self._host, CONF_PORT: self._port}
                )
                return await self.async_step_pair()
            errors["base"] = error
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Required(CONF_HOST): str,
                        vol.Required(CONF_PORT, default=DEFAULT_PORT): vol.All(
                            vol.Coerce(int), vol.Range(min=1, max=65535)
                        ),
                    }
                ),
                user_input,
            ),
            errors=errors,
        )

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        """Bernie Link found on the network (`_bernie-hub._tcp`)."""
        self._host = discovery_info.host
        self._port = discovery_info.port or DEFAULT_PORT
        if await self._read_info() is not None:
            return self.async_abort(reason="cannot_connect")
        await self.async_set_unique_id(self._unique_id())
        self._abort_if_unique_id_configured(
            updates={CONF_HOST: self._host, CONF_PORT: self._port}
        )
        self.context["title_placeholders"] = {"name": device_name(self._info.get("name"))}
        return await self.async_step_pair()

    async def async_step_pair(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pairing code shown by Bernie Link."""
        errors: dict[str, str] = {}
        if user_input is not None:
            code = clean_code(user_input[CONF_CODE])
            if (error := await self._check_code(code)) is None:
                return self.async_create_entry(
                    title=device_name(self._info.get("name")),
                    data=self._entry_data(code),
                )
            errors["base"] = error
        return self.async_show_form(
            step_id="pair",
            data_schema=CODE_SCHEMA,
            errors=errors,
            description_placeholders={
                "name": device_name(self._info.get("name")),
                "host": str(self._host),
            },
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """The code was refused: Bernie Link probably drew a new one."""
        self._host = entry_data[CONF_HOST]
        self._port = entry_data[CONF_PORT]
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """New pairing code."""
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            code = clean_code(user_input[CONF_CODE])
            if (error := await self._check_code(code)) is None:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_CODE: code}
                )
            errors["base"] = error
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=CODE_SCHEMA,
            errors=errors,
            description_placeholders={"name": entry.title},
        )
