"""Client for the Hermes bridge HTTP API."""

from __future__ import annotations

from typing import Any

import httpx

from .const import BRIDGE_CONVERSATION_PATH, HEALTH_PATH, INFO_PATH, MAX_TEXT_LENGTH


class HermesBridgeError(Exception):
    """Base bridge error."""


class HermesBridgeAuthError(HermesBridgeError):
    """Authentication failed."""


class HermesBridgeTimeout(HermesBridgeError):
    """Bridge request timed out."""


class HermesBridgeUnavailable(HermesBridgeError):
    """Bridge is unreachable."""


class HermesBridgeClient:
    """Async client that talks to the Hermes bridge."""

    def __init__(
        self,
        bridge_url: str,
        token: str,
        timeout: float = 30,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        """Initialize client.

        Pass Home Assistant's shared client (``get_async_client``) from HA code: creating
        an ``httpx.AsyncClient`` loads TLS certificates and blocks the event loop.
        """
        self.bridge_url = bridge_url.rstrip("/")
        self.token = token
        self.timeout = float(timeout)
        self._owns_client = client is None
        self._client = client if client is not None else httpx.AsyncClient(timeout=self.timeout)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        }

    async def health_check(self) -> dict[str, Any]:
        """Call the unauthenticated bridge /health endpoint (reachability only)."""
        return await self._get(HEALTH_PATH)

    async def info(self) -> dict[str, Any]:
        """Call the authenticated /api/info endpoint; validates the token."""
        return await self._get(INFO_PATH)

    async def _get(self, path: str) -> dict[str, Any]:
        url = f"{self.bridge_url}{path}"
        try:
            response = await self._client.get(url, headers=self._headers(), timeout=self.timeout)
        except httpx.TimeoutException as err:
            raise HermesBridgeTimeout(f"Request to {path} timed out: {err}") from err
        except httpx.TransportError as err:
            raise HermesBridgeUnavailable(f"Bridge unavailable: {err}") from err
        return self._parse_response(response)

    @staticmethod
    def _parse_response(response: httpx.Response) -> dict[str, Any]:
        """Map HTTP errors to bridge errors and require a JSON object body."""
        if response.status_code == 401:
            raise HermesBridgeAuthError("Invalid bridge token")
        if not response.is_success:
            raise HermesBridgeError(f"Bridge returned HTTP {response.status_code}")
        try:
            data = response.json()
        except ValueError as err:
            raise HermesBridgeError(f"Invalid JSON from bridge: {err}") from err
        if not isinstance(data, dict):
            raise HermesBridgeError("Unexpected response from bridge: expected a JSON object")
        return data

    async def send_request(
        self,
        text: str,
        conversation_id: str,
        language: str,
        user_name: str | None = None,
        user_id: str | None = None,
        device_id: str | None = None,
    ) -> dict[str, Any]:
        """Send a conversation request to the bridge."""
        if len(text) > MAX_TEXT_LENGTH:
            text = text[:MAX_TEXT_LENGTH]

        payload = {
            "text": text,
            "conversation_id": conversation_id,
            "language": language,
            "user_name": user_name,
            "user_id": user_id,
            "device_id": device_id,
            "agent_id": "hermes",
            "metadata": {"source": "assist", "ha_agent": "hermes_conversation"},
        }

        url = f"{self.bridge_url}{BRIDGE_CONVERSATION_PATH}"
        try:
            response = await self._client.post(
                url, json=payload, headers=self._headers(), timeout=self.timeout
            )
        except httpx.TimeoutException as err:
            raise HermesBridgeTimeout(f"Request timed out: {err}") from err
        except httpx.TransportError as err:
            raise HermesBridgeUnavailable(f"Bridge unavailable: {err}") from err

        return self._parse_response(response)

    async def async_close(self) -> None:
        """Close the underlying client if this object created it."""
        if self._owns_client:
            await self._client.aclose()
