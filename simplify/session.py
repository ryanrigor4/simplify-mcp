import asyncio
import os
from urllib.parse import unquote

import httpx

TRACKER_URL = "https://api.simplify.jobs/v2/candidate/me/tracker/"
COMPANY_URL = "https://api.simplify.jobs/v2/company/"
AUTH_REQUIRED = (
    "SIMPLIFY_AUTH_REQUIRED. The Simplify session is missing or invalid. "
    "Application status is unknown. Stop Simplify checks and tell the user "
    "to refresh their session. Sign in to Simplify, update SIMPLIFY_REFRESH "
    "and SIMPLIFY_CSRF together in the server's local .env, then restart "
    "the Simplify MCP server. Never ask for cookies in chat."
)


class TrackerError(RuntimeError):
    """A tracker failure with a message safe to show to the caller."""


class TrackerSession:
    def __init__(self) -> None:
        self._access: tuple[str, str] | None = None
        self._refresh_lock = asyncio.Lock()

    async def get(
        self,
        client: httpx.AsyncClient,
        params: dict[str, int | str],
        *,
        url: str = TRACKER_URL,
    ) -> httpx.Response:
        return await self._request(client, "GET", url, params=params)

    async def post(
        self, client: httpx.AsyncClient, payload: dict[str, object]
    ) -> httpx.Response:
        return await self._request(
            client, "POST", TRACKER_URL + "dunder/save", payload=payload
        )

    async def _request(
        self,
        client: httpx.AsyncClient,
        method: str,
        url: str,
        *,
        params: dict[str, int | str] | None = None,
        payload: dict[str, object] | None = None,
    ) -> httpx.Response:
        async def send(cookie_name: str, token: str, csrf: str) -> httpx.Response:
            # Explicit cookies keep the client's jar from sending refresh and
            # authorization together, including after a rejected access cookie.
            request = httpx.Request(
                method,
                url,
                params=params,
                json=payload,
                cookies={cookie_name: token, "csrf": csrf},
                headers={"Accept": "application/json", "X-CSRF-Token": unquote(csrf)},
            )
            return await client.send(request)

        access = self._access
        if access is not None:
            response = await send("authorization", *access)
            if response.status_code != 401:
                return response

        async with self._refresh_lock:
            # Another tool call may have refreshed the access cookie while
            # this request was in flight or waiting for the lock.
            latest = self._access
            if latest is not None and latest != access:
                response = await send("authorization", *latest)
                if response.status_code != 401:
                    return response

            self._access = None
            refresh = os.getenv("SIMPLIFY_REFRESH", "").strip()
            csrf = os.getenv("SIMPLIFY_CSRF", "").strip()
            if not refresh or not csrf:
                raise TrackerError(AUTH_REQUIRED)

            # A request using the refresh cookie can return a new access cookie.
            response = await send("refresh", refresh, csrf)
            if response.status_code == 200:
                token = response.cookies.get("authorization")
                if token:
                    self._access = (token, csrf)
            return response
