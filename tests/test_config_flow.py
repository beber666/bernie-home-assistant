"""Config flow: address typed in, Bernie Link found on the network, new pairing code."""

from __future__ import annotations

from ipaddress import ip_address

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.bernie_link.const import CONF_CODE, DOMAIN

from .conftest import CODE, DEVICE_ID, HOST, INFO, PORT, URL, answer


def zeroconf_info(host: str = HOST) -> ZeroconfServiceInfo:
    return ZeroconfServiceInfo(
        ip_address=ip_address(host),
        ip_addresses=[ip_address(host)],
        hostname="bernie-link.local.",
        name="Atelier._bernie-hub._tcp.local.",
        port=PORT,
        type="_bernie-hub._tcp.local.",
        properties={},
    )


async def test_user_flow(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """Address, then pairing code (typed in lower case with spaces)."""
    answer(aioclient_mock)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, CONF_PORT: PORT}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "pair"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CODE: " 8qv4 3sp4 "}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Bernie Link Atelier"
    assert result["data"] == {CONF_HOST: HOST, CONF_PORT: PORT, CONF_CODE: CODE}
    assert result["result"].unique_id == DEVICE_ID
    # The code went in the Authorization header, with the name of Home Assistant.
    status_calls = [c for c in aioclient_mock.mock_calls if c[1].path == "/hub/v1/status"]
    assert status_calls[-1][3]["Authorization"] == f"Bearer {CODE}"
    assert status_calls[-1][3]["X-Bernie-Client"] == "Home Assistant"


async def test_user_flow_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Nothing at the address, not Bernie Link, then a wrong code (asked again, not retried)."""
    aioclient_mock.get(f"{URL}/hub/v1/info", exc=TimeoutError)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, CONF_PORT: PORT}
    )
    assert result["errors"] == {"base": "cannot_connect"}

    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{URL}/hub/v1/info", json={"service": "something else"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, CONF_PORT: PORT}
    )
    assert result["errors"] == {"base": "not_bernie_link"}

    answer(aioclient_mock, status_code=401)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, CONF_PORT: PORT}
    )
    assert result["step_id"] == "pair"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CODE: "AAAAAAAA"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_code"}
    # One try per code typed: Bernie Link counts each wrong code.
    assert sum(1 for c in aioclient_mock.mock_calls if c[1].path == "/hub/v1/status") == 1

    answer(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CODE: CODE}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_zeroconf_flow(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """Bernie Link found on the network: only the pairing code is asked."""
    answer(aioclient_mock)
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_ZEROCONF},
        data=zeroconf_info(),
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "pair"
    assert result["description_placeholders"]["name"] == "Bernie Link Atelier"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CODE: CODE}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HOST] == HOST


async def test_zeroconf_updates_address(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Same Bernie Link (same identifier) at a new address: the entry follows it."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DEVICE_ID,
        data={CONF_HOST: "192.168.1.99", CONF_PORT: PORT, CONF_CODE: CODE},
    )
    entry.add_to_hass(hass)
    answer(aioclient_mock)
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_ZEROCONF},
        data=zeroconf_info(),
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == HOST


async def test_zeroconf_without_identifier(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A Mac sharing its laser has no identifier: its address is used."""
    info = {k: v for k, v in INFO.items() if k != "id"}
    answer(aioclient_mock, info=info)
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_ZEROCONF},
        data=zeroconf_info(),
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CODE: CODE}
    )
    assert result["result"].unique_id == f"{HOST}:{PORT}"


async def test_reauth_flow(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    """New pairing code typed after a refusal."""
    mock_entry.add_to_hass(hass)
    answer(aioclient_mock)
    result = await mock_entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    answer(aioclient_mock, status_code=401)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CODE: "AAAAAAAA"}
    )
    assert result["errors"] == {"base": "invalid_code"}
    answer(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CODE: "ZZZZ9999"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_entry.data[CONF_CODE] == "ZZZZ9999"
