from __future__ import annotations

import logging
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)


class MaxApiError(RuntimeError):
    pass


class MaxClient:
    """Thin async client for MAX Bot API (platform-api2.max.ru)."""

    def __init__(self, token: str, base_url: str = "https://platform-api2.max.ru"):
        self.token = token
        self.base_url = base_url.rstrip("/")
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            headers={
                "Authorization": self.token,
                "Content-Type": "application/json",
            },
            timeout=httpx.Timeout(100.0, connect=30.0),
            verify=True,
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[dict[str, Any]] = None,
        json: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        response = await self._client.request(method, path, params=params, json=json)
        if response.status_code >= 400:
            raise MaxApiError(
                f"MAX API {method} {path} -> {response.status_code}: {response.text}"
            )
        if not response.content:
            return {}
        data = response.json()
        if isinstance(data, dict):
            return data
        return {"data": data}

    async def get_me(self) -> dict[str, Any]:
        return await self._request("GET", "/me")

    async def get_updates(
        self,
        *,
        marker: Optional[int] = None,
        limit: int = 100,
        timeout: int = 30,
        types: Optional[list[str]] = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"limit": limit, "timeout": timeout}
        if marker is not None:
            params["marker"] = marker
        if types:
            params["types"] = ",".join(types)
        return await self._request("GET", "/updates", params=params)

    async def subscribe(
        self,
        url: str,
        *,
        update_types: Optional[list[str]] = None,
        secret: Optional[str] = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"url": url}
        if update_types:
            payload["update_types"] = update_types
        if secret:
            payload["secret"] = secret
        return await self._request("POST", "/subscriptions", json=payload)

    async def unsubscribe(self, url: Optional[str] = None) -> dict[str, Any]:
        params = {"url": url} if url else None
        return await self._request("DELETE", "/subscriptions", params=params)

    async def download_file(self, url: str) -> bytes:
        headers = {"Authorization": self.token}
        if url.startswith("http"):
            async with httpx.AsyncClient(timeout=60.0, verify=True) as tmp:
                response = await tmp.get(url, headers=headers)
        else:
            response = await self._client.get(url)
        if response.status_code >= 400:
            raise MaxApiError(f"Failed to download file: {response.status_code}")
        return response.content
