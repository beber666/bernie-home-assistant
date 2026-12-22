"""Fixtures of the Bernie Link tests: a Bernie Link answered by `aioclient_mock`."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant

from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.bernie_link.const import CONF_CODE, DOMAIN

HOST = "192.168.1.50"
PORT = 46490
URL = f"http://{HOST}:{PORT}"
CODE = "8QV43SP4"
DEVICE_ID = "0123456789abcdef"

INFO: dict[str, Any] = {
    "service": "bernie-hub",
    "version": 1,
    "name": "Atelier",
    "confirm": "client",
    "busy": False,
    "camera": True,
    "link": {"version": "2.0.27", "self_update": True},
    "id": DEVICE_ID,
}

IDLE: dict[str, Any] = {
    "name": "Atelier",
    "id": DEVICE_ID,
    "link": {"version": "2.0.27", "self_update": True},
    "confirm": "client",
    "connected": True,
    "port": "/dev/ttyUSB0",
    "state": "Idle",
    "work_pos": [0.0, 0.0, 0.0],
    "job_running": False,
    "progress": None,
    "error": None,
    "silent": False,
    "firing": False,
    "pending": None,
    "last_decision": None,
    "machine": {"firmware": "1.1h", "s_max": 1000.0},
    "profile": "Longer Ray5 20W",
    "features": ["home", "unlock", "goto", "jog", "frame", "focus", "camera"],
    "camera": "USB Camera",
    "job_report": {"completed": True, "lines": 10, "error": None, "at": 1000.0, "name": "Old job"},
    "alarm": None,
    "usage": {"work_h": 12.5, "laser_h": 7.25, "jobs": 40, "due": None},
    "queue": [],
    "running": None,
    "clients": [],
    "activity": [],
    "now": 2000.0,
    "host": False,
}


def running_status(done: int = 50, total: int = 200, state: str = "Run") -> dict[str, Any]:
    """State of Bernie Link while a job runs."""
    status = copy.deepcopy(IDLE)
    status.update(
        state=state,
        job_running=True,
        progress=[done, total],
        running={
            "name": "Plaque 42",
            "client": "iPad",
            "mine": False,
            "started": 1900.0,
            "elapsed_s": 100.0,
            "remaining_s": 300.0,
            "estimate_s": 400.0,
        },
    )
    return status


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Load the integration from custom_components."""
    yield


@pytest.fixture
def mock_entry() -> MockConfigEntry:
    """Config entry of the Bernie Link « Atelier »."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Bernie Link Atelier",
        unique_id=DEVICE_ID,
        data={CONF_HOST: HOST, CONF_PORT: PORT, CONF_CODE: CODE},
    )


def answer(
    aioclient_mock: AiohttpClientMocker,
    status: dict[str, Any] | None = None,
    *,
    info: dict[str, Any] | None = None,
    status_code: int = 200,
) -> None:
    """Bernie Link answering `info` and `status` (replaces the previous answers)."""
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{URL}/hub/v1/info", json=info or INFO)
    if status_code == 200:
        aioclient_mock.get(f"{URL}/hub/v1/status", json=status or IDLE)
    else:
        aioclient_mock.get(
            f"{URL}/hub/v1/status", status=status_code, json={"error": "wrong pairing code"}
        )


async def setup_entry(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    """Set up the entry against the mocked Bernie Link."""
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
