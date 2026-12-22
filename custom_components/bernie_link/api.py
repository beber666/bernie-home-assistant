"""Small client for the Bernie Link HTTP API (``/hub/v1``).

Bernie Link draws a new pairing code after 8 wrong codes in a row: as soon as one request is refused (HTTP 401), this
client stops sending requests with the code until the integration is set up again with a new one.

Starting a job is deliberately not possible from here: Bernie Link only starts a job confirmed by a person on the
device that sent it.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import aiohttp

from .const import CLIENT_NAME

REQUEST_TIMEOUT = 10


class BernieLinkError(Exception):
    """Base error of the Bernie Link client."""


class BernieLinkConnectionError(BernieLinkError):
    """Bernie Link cannot be reached."""


class BernieLinkAuthError(BernieLinkError):
    """The pairing code was refused (or a previous request was refused)."""


class BernieLinkNotSupportedError(BernieLinkError):
    """The device answered, but it is not Bernie Link."""


class BernieLinkCommandError(BernieLinkError):
    """Bernie Link refused a command (no job running, laser not paused…)."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def base_url(host: str, port: int) -> str:
    """URL of Bernie Link (IPv6 addresses between brackets)."""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return f"http://{host}:{port}"


class BernieLinkClient:
    """Requests to one Bernie Link."""

    def __init__(
        self, session: aiohttp.ClientSession, host: str, port: int, code: str
    ) -> None:
        self._session = session
        self._url = base_url(host, port)
        self._code = code.strip().upper()
        # A refused code is never sent again (Bernie Link changes its code after 8 refusals).
        self.auth_failed = False

    @property
    def url(self) -> str:
        """Base URL (Bernie Studio is served there when Bernie Link has it)."""
        return f"{self._url}/"

    async def _request(
        self,
        method: str,
        path: str,
        *,
        auth: bool = True,
        body: dict[str, Any] | None = None,
        raw: bool = False,
    ) -> Any:
        if auth and self.auth_failed:
            raise BernieLinkAuthError("pairing code refused")
        headers = {"X-Bernie-Client": CLIENT_NAME}
        if auth:
            headers["Authorization"] = f"Bearer {self._code}"
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT):
                async with self._session.request(
                    method, self._url + path, headers=headers, data=data
                ) as resp:
                    content = await resp.read()
                    status = resp.status
        except (aiohttp.ClientError, TimeoutError, OSError) as err:
            raise BernieLinkConnectionError(str(err) or type(err).__name__) from err
        if status == 401:
            if auth:
                self.auth_failed = True
            raise BernieLinkAuthError("pairing code refused")
        if status >= 400:
            message = ""
            try:
                message = json.loads(content).get("error", "")
            except (ValueError, AttributeError):
                message = content.decode(errors="replace")[:200]
            raise BernieLinkCommandError(status, message or f"HTTP {status}")
        if raw:
            return content
        if not content:
            return {}
        try:
            return json.loads(content)
        except ValueError as err:
            raise BernieLinkNotSupportedError("not a JSON answer") from err

    async def async_info(self) -> dict[str, Any]:
        """Name, API version, identifier, camera (no pairing code needed)."""
        info = await self._request("GET", "/hub/v1/info", auth=False)
        if not isinstance(info, dict) or info.get("service") != "bernie-hub":
            raise BernieLinkNotSupportedError("not Bernie Link")
        return info

    async def async_status(self) -> dict[str, Any]:
        """State of the laser, the job and the queue."""
        status = await self._request("GET", "/hub/v1/status")
        if not isinstance(status, dict):
            raise BernieLinkNotSupportedError("unexpected status")
        return status

    async def async_pause(self) -> None:
        """Pause the running job."""
        await self._request("POST", "/hub/v1/pause")

    async def async_request_resume(self) -> int:
        """Ask to resume the paused job: the request waits for its confirmation (its identifier is returned)."""
        reply = await self._request("POST", "/hub/v1/resume")
        return int(reply.get("id", 0))

    async def async_confirm(self, request_id: int) -> None:
        """Confirm a request sent by this device (only used for a resume, after the user confirmed it)."""
        await self._request("POST", "/hub/v1/confirm", body={"id": request_id})

    async def async_withdraw(self, request_id: int) -> None:
        """Withdraw a request sent by this device."""
        await self._request("DELETE", f"/hub/v1/job?id={request_id}")

    async def async_stop(self) -> None:
        """Stop the job (always allowed)."""
        await self._request("POST", "/hub/v1/stop")

    async def async_home(self) -> None:
        """Home the laser (Bernie Link without a screen only)."""
        await self._request("POST", "/hub/v1/home")

    async def async_unlock(self) -> None:
        """Unlock the laser after an alarm (Bernie Link without a screen only)."""
        await self._request("POST", "/hub/v1/unlock")

    async def async_camera_image(self) -> bytes:
        """Last image of the camera (JPEG)."""
        return await self._request("GET", "/hub/v1/camera", raw=True)
