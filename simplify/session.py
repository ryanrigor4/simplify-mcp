import asyncio
import os
from urllib.parse import unquote

import httpx

TRACKER_URL = "https://api.simplify.jobs/v2/candidate/me/tracker/"


class TrackerError(RuntimeError):
    """A tracker failure with a message safe to show to the caller."""


class TrackerSession:
    def __init__(self) -> None:
        self._access: tuple[str, str] | None = None
        self._refresh_lock = asyncio.Lock()

    @staticmethod
    async def _get(
        client: httpx.AsyncClient,
        params: dict[str, int | str],
        cookie_name: str,
        token: str,
        csrf: str,
    ) -> httpx.Response:
        # Build each request explicitly so the client's cookie jar cannot send
        # the long-lived refresh cookie alongside a cached access cookie.
        request = httpx.Request(
            "GET",
            TRACKER_URL,
            params=params,
            cookies={cookie_name: token, "csrf": csrf},
            headers={"Accept": "application/json", "X-CSRF-Token": unquote(csrf)},
        )
        return await client.send(request)

    async def get(
        self, client: httpx.AsyncClient, params: dict[str, int | str]
    ) -> httpx.Response:
        access = self._access
        if access is not None:
            response = await self._get(client, params, "authorization", *access)
            if response.status_code != 401:
                return response

        async with self._refresh_lock:
            # Another tool call may have refreshed the access cookie while
            # this request was in flight or waiting for the lock.
            latest = self._access
            if latest is not None and latest != access:
                response = await self._get(client, params, "authorization", *latest)
                if response.status_code != 401:
                    return response

            self._access = None
            refresh = os.getenv("SIMPLIFY_REFRESH")
            csrf = os.getenv("SIMPLIFY_CSRF")
            if not refresh or not csrf:
                raise TrackerError(
                    "Set SIMPLIFY_REFRESH and SIMPLIFY_CSRF using the README."
                )

            # Simplify issues a fresh access cookie on an authenticated tracker
            # read that uses the refresh cookie.
            response = await self._get(client, params, "refresh", refresh, csrf)
            if response.status_code == 200:
                token = response.cookies.get("authorization")
                if token:
                    self._access = (token, csrf)
            return response
