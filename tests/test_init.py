"""Entities, polling, buttons, events, resume confirmation and camera of Bernie Link."""

from __future__ import annotations

import copy
from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
import pytest

from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN, SERVICE_PRESS
from homeassistant.components.camera import async_get_image
from homeassistant.components.repairs import repairs_flow_manager
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.setup import async_setup_component

from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.bernie_link.const import (
    DOMAIN,
    EVENT_ALARM,
    EVENT_JOB_FINISHED,
)
from custom_components.bernie_link.coordinator import resume_issue_id
from custom_components.bernie_link.diagnostics import async_get_config_entry_diagnostics

from .conftest import CODE, DEVICE_ID, IDLE, URL, answer, running_status, setup_entry


def status_calls(aioclient_mock: AiohttpClientMocker) -> int:
    return sum(1 for c in aioclient_mock.mock_calls if c[1].path == "/hub/v1/status")


async def tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory, seconds: float) -> None:
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_entities(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """One device « Bernie Link Atelier », its sensors and buttons."""
    answer(aioclient_mock)
    await setup_entry(hass, mock_entry, aioclient_mock)
    assert mock_entry.state is ConfigEntryState.LOADED
    device = device_registry.async_get_device(identifiers={(DOMAIN, DEVICE_ID)})
    assert device.name == "Bernie Link Atelier"
    assert device.sw_version == "2.0.27"
    assert device.model == "Longer Ray5 20W"
    assert hass.states.get("sensor.bernie_link_atelier_laser_state").state == "idle"
    assert hass.states.get("binary_sensor.bernie_link_atelier_laser_connected").state == STATE_ON
    assert hass.states.get("binary_sensor.bernie_link_atelier_job_running").state == STATE_OFF
    assert hass.states.get("sensor.bernie_link_atelier_laser_hours").state == "7.25"
    assert hass.states.get("sensor.bernie_link_atelier_last_job").state == "completed"
    assert hass.states.get("camera.bernie_link_atelier_camera") is not None
    for key in ("pause", "resume", "stop"):
        assert hass.states.get(f"button.bernie_link_atelier_{key}") is not None
    # Home and unlock exist (Bernie Link without a screen) but stay disabled until the user enables them.
    for key in ("home", "unlock"):
        entity_id = entity_registry.async_get_entity_id("button", DOMAIN, f"{DEVICE_ID}_{key}")
        assert entity_id is not None
        assert entity_registry.async_get(entity_id).disabled_by is er.RegistryEntryDisabler.INTEGRATION
    # Never a button to start a job.
    assert not any(
        "start" in e.unique_id for e in er.async_entries_for_config_entry(entity_registry, mock_entry.entry_id)
    )


async def test_no_remote_commands_on_a_mac(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """A Mac sharing its laser announces no remote command, nor a camera: no home, unlock, camera."""
    status = copy.deepcopy(IDLE)
    status.update(features=[], camera=None, confirm="screen")
    info = {"service": "bernie-hub", "version": 1, "name": "Mac de l'atelier", "camera": False}
    answer(aioclient_mock, status, info=info)
    await setup_entry(hass, mock_entry, aioclient_mock)
    assert entity_registry.async_get_entity_id("button", DOMAIN, f"{DEVICE_ID}_home") is None
    assert hass.states.get("camera.bernie_link_mac_de_l_atelier_camera") is None


async def test_job_running_polls_every_second(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """During a job: progress, name, remaining time; Bernie Link read every second, then every 5 s."""
    answer(aioclient_mock, running_status())
    await setup_entry(hass, mock_entry, aioclient_mock)
    assert hass.states.get("sensor.bernie_link_atelier_laser_state").state == "run"
    assert hass.states.get("sensor.bernie_link_atelier_progress").state == "25.0"
    job = hass.states.get("sensor.bernie_link_atelier_job")
    assert job.state == "Plaque 42"
    assert job.attributes["client"] == "iPad"
    remaining = hass.states.get("sensor.bernie_link_atelier_remaining_time")
    assert float(remaining.state) == pytest.approx(5.0)  # 300 s shown in minutes
    assert hass.states.get("binary_sensor.bernie_link_atelier_job_running").state == STATE_ON
    before = status_calls(aioclient_mock)
    await tick(hass, freezer, 1.1)
    assert status_calls(aioclient_mock) == before + 1
    # Job over: back to every 5 s.
    answer(aioclient_mock, IDLE)
    await tick(hass, freezer, 1.1)
    assert status_calls(aioclient_mock) == 1
    await tick(hass, freezer, 1.1)
    assert status_calls(aioclient_mock) == 1
    await tick(hass, freezer, 4.0)
    assert status_calls(aioclient_mock) == 2
    assert hass.states.get("sensor.bernie_link_atelier_remaining_time").state == "unknown"


async def test_refused_code_stops_polling(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """First 401: no more requests with the old code (Bernie Link changes it after 8), a reauthentication starts."""
    answer(aioclient_mock)
    await setup_entry(hass, mock_entry, aioclient_mock)
    answer(aioclient_mock, status_code=401)
    await tick(hass, freezer, 5.1)
    assert status_calls(aioclient_mock) == 1
    flows = hass.config_entries.flow.async_progress()
    assert [f["context"]["source"] for f in flows] == [SOURCE_REAUTH]
    for _ in range(10):
        await tick(hass, freezer, 5.1)
    assert status_calls(aioclient_mock) == 1
    assert hass.states.get("sensor.bernie_link_atelier_laser_state").state == STATE_UNAVAILABLE
    # The camera does not ask either.
    with pytest.raises(HomeAssistantError):
        await async_get_image(hass, "camera.bernie_link_atelier_camera")
    assert not any(c[1].path == "/hub/v1/camera" for c in aioclient_mock.mock_calls)


async def test_buttons(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    """Pause and stop sent with the code; a refusal is shown to the user."""
    answer(aioclient_mock, running_status())
    aioclient_mock.post(f"{URL}/hub/v1/pause", json={"ok": True})
    aioclient_mock.post(f"{URL}/hub/v1/stop", json={"ok": True})
    await setup_entry(hass, mock_entry, aioclient_mock)
    for key in ("pause", "stop"):
        await hass.services.async_call(
            BUTTON_DOMAIN,
            SERVICE_PRESS,
            {ATTR_ENTITY_ID: f"button.bernie_link_atelier_{key}"},
            blocking=True,
        )
        call = next(c for c in aioclient_mock.mock_calls if c[1].path == f"/hub/v1/{key}")
        assert call[0] == "POST"
        assert call[3]["Authorization"] == f"Bearer {CODE}"
    answer(aioclient_mock, IDLE)
    aioclient_mock.post(f"{URL}/hub/v1/pause", status=409, json={"error": "no job running"})
    with pytest.raises(HomeAssistantError, match="no job running"):
        await hass.services.async_call(
            BUTTON_DOMAIN,
            SERVICE_PRESS,
            {ATTR_ENTITY_ID: "button.bernie_link_atelier_pause"},
            blocking=True,
        )


async def test_resume_confirmed_by_the_user(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    issue_registry: ir.IssueRegistry,
) -> None:
    """The resume button only asks; the user confirms in Settings › Repairs, then Bernie Link resumes."""
    assert await async_setup_component(hass, "repairs", {})
    paused = running_status(state="Hold")
    answer(aioclient_mock, paused)
    await setup_entry(hass, mock_entry, aioclient_mock)
    waiting = copy.deepcopy(paused)
    waiting["pending"] = {"id": 7, "kind": "resume", "name": None, "client": "Home Assistant", "mine": True}
    answer(aioclient_mock, waiting)
    aioclient_mock.post(f"{URL}/hub/v1/resume", status=202, json={"id": 7, "waiting": "confirmation"})
    aioclient_mock.post(f"{URL}/hub/v1/confirm", json={"id": 7, "started": True})
    await hass.services.async_call(
        BUTTON_DOMAIN,
        SERVICE_PRESS,
        {ATTR_ENTITY_ID: "button.bernie_link_atelier_resume"},
        blocking=True,
    )
    await hass.async_block_till_done()
    issue_id = resume_issue_id(mock_entry)
    issue = issue_registry.async_get_issue(DOMAIN, issue_id)
    assert issue is not None and issue.is_fixable
    # Nothing confirmed yet.
    assert not any(c[1].path == "/hub/v1/confirm" for c in aioclient_mock.mock_calls)

    flow_manager = repairs_flow_manager(hass)
    result = await flow_manager.async_init(DOMAIN, data={"issue_id": issue_id})
    assert result["step_id"] == "confirm"
    result = await flow_manager.async_configure(result["flow_id"], {})
    assert result["type"] == "create_entry"
    confirm = next(c for c in aioclient_mock.mock_calls if c[1].path == "/hub/v1/confirm")
    assert b'"id": 7' in confirm[2]
    assert issue_registry.async_get_issue(DOMAIN, issue_id) is None


async def test_resume_expired(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    issue_registry: ir.IssueRegistry,
) -> None:
    """Request expired before the confirmation: nothing is sent, the issue goes away."""
    assert await async_setup_component(hass, "repairs", {})
    answer(aioclient_mock, running_status(state="Hold"))
    aioclient_mock.post(f"{URL}/hub/v1/resume", status=202, json={"id": 9, "waiting": "confirmation"})
    await setup_entry(hass, mock_entry, aioclient_mock)
    await hass.services.async_call(
        BUTTON_DOMAIN,
        SERVICE_PRESS,
        {ATTR_ENTITY_ID: "button.bernie_link_atelier_resume"},
        blocking=True,
    )
    # The refresh that followed saw no request waiting: issue already gone; a flow opened before ends without sending.
    ir.async_create_issue(
        hass,
        DOMAIN,
        resume_issue_id(mock_entry),
        is_fixable=True,
        severity=ir.IssueSeverity.WARNING,
        translation_key="confirm_resume",
        translation_placeholders={"name": "Bernie Link Atelier", "client": "Home Assistant"},
        data={"entry_id": mock_entry.entry_id, "request_id": 9},
    )
    flow_manager = repairs_flow_manager(hass)
    result = await flow_manager.async_init(DOMAIN, data={"issue_id": resume_issue_id(mock_entry)})
    result = await flow_manager.async_configure(result["flow_id"], {})
    assert result["type"] == "abort"
    assert result["reason"] == "expired"
    assert not any(c[1].path == "/hub/v1/confirm" for c in aioclient_mock.mock_calls)


async def test_events(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Job finished and alarm: one event each, not for what was there before Home Assistant started."""
    finished = async_capture_events(hass, EVENT_JOB_FINISHED)
    alarms = async_capture_events(hass, EVENT_ALARM)
    answer(aioclient_mock, running_status())
    await setup_entry(hass, mock_entry, aioclient_mock)
    assert finished == [] and alarms == []
    status = copy.deepcopy(IDLE)
    status["state"] = "Alarm"
    status["alarm"] = {"code": 12, "meaning": "flame detected", "at": 2500.0}
    status["job_report"] = {
        "completed": False,
        "lines": 120,
        "error": "alarm 12: flame detected",
        "at": 2501.0,
        "name": "Plaque 42",
        "client": "iPad",
        "duration_s": 340.0,
    }
    answer(aioclient_mock, status)
    await tick(hass, freezer, 1.1)
    await tick(hass, freezer, 5.1)
    device = device_registry.async_get_device(identifiers={(DOMAIN, DEVICE_ID)})
    assert len(finished) == 1
    assert finished[0].data["name"] == "Plaque 42"
    assert finished[0].data["completed"] is False
    assert finished[0].data["duration_s"] == 340.0
    assert finished[0].data["device_id"] == device.id
    assert len(alarms) == 1
    assert alarms[0].data["code"] == 12
    assert alarms[0].data["meaning"] == "flame detected"
    assert hass.states.get("binary_sensor.bernie_link_atelier_alarm").state == STATE_ON
    assert hass.states.get("sensor.bernie_link_atelier_last_alarm").state == "flame detected"
    assert hass.states.get("sensor.bernie_link_atelier_last_job").state == "interrupted"


async def test_camera(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    """Image of the camera read with the code."""
    answer(aioclient_mock)
    aioclient_mock.get(f"{URL}/hub/v1/camera", content=b"\xff\xd8JPEG", headers={"Content-Type": "image/jpeg"})
    await setup_entry(hass, mock_entry, aioclient_mock)
    image = await async_get_image(hass, "camera.bernie_link_atelier_camera")
    assert image.content == b"\xff\xd8JPEG"


async def test_diagnostics_without_code(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    """The pairing code never appears in the diagnostics."""
    answer(aioclient_mock)
    await setup_entry(hass, mock_entry, aioclient_mock)
    diagnostics = await async_get_config_entry_diagnostics(hass, mock_entry)
    assert CODE not in str(diagnostics)
    assert diagnostics["status"]["state"] == "Idle"


async def test_not_ready_then_unload(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    """Bernie Link off: retried later; unloaded cleanly."""
    aioclient_mock.get(f"{URL}/hub/v1/info", exc=TimeoutError)
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    assert mock_entry.state is ConfigEntryState.SETUP_RETRY
    answer(aioclient_mock)
    await hass.config_entries.async_reload(mock_entry.entry_id)
    assert mock_entry.state is ConfigEntryState.LOADED
    assert await hass.config_entries.async_unload(mock_entry.entry_id)
    assert mock_entry.state is ConfigEntryState.NOT_LOADED
