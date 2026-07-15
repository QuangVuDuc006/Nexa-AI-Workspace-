"""A small reusable async HTTP runtime for non-streaming backend calls."""

from __future__ import annotations

import asyncio
import atexit
import os
import threading

import httpx


def env_int(name, default):
    try:
        return max(1, int(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        return default


class AsyncHTTPRuntime:
    def __init__(self):
        self._lock = threading.Lock()
        self._ready = threading.Event()
        self._loop = None
        self._thread = None
        self._client = None

    def _start(self):
        with self._lock:
            if self._loop is None:
                self._loop = asyncio.new_event_loop()

                def run_loop():
                    asyncio.set_event_loop(self._loop)
                    self._client = httpx.AsyncClient(
                        limits=httpx.Limits(
                            max_connections=env_int("ASYNC_HTTP_MAX_CONNECTIONS", 20),
                            max_keepalive_connections=env_int("ASYNC_HTTP_MAX_KEEPALIVE_CONNECTIONS", 10),
                            keepalive_expiry=30.0,
                        ),
                    )
                    self._ready.set()
                    self._loop.run_forever()

                self._thread = threading.Thread(target=run_loop, name="async-http", daemon=True)
                self._thread.start()

        self._ready.wait()

    async def _request_json(self, method, url, *, headers=None, json_body=None, timeout=30):
        response = await self._client.request(
            method,
            url,
            headers=headers,
            json=json_body,
            timeout=httpx.Timeout(timeout),
        )
        response.raise_for_status()
        return response.json()

    def request_json(self, method, url, *, headers=None, json_body=None, timeout=30):
        self._start()
        future = asyncio.run_coroutine_threadsafe(
            self._request_json(method, url, headers=headers, json_body=json_body, timeout=timeout),
            self._loop,
        )
        return future.result(timeout=max(1, float(timeout)) + 1)

    def close(self):
        if self._loop is None or self._loop.is_closed():
            return

        async def close_client():
            if self._client is not None:
                await self._client.aclose()

        try:
            asyncio.run_coroutine_threadsafe(close_client(), self._loop).result(timeout=2)
        except Exception:
            pass
        self._loop.call_soon_threadsafe(self._loop.stop)


async_http = AsyncHTTPRuntime()
atexit.register(async_http.close)
