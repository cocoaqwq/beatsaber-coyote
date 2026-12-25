from __future__ import annotations

import asyncio
import inspect
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

import websockets
from websockets.exceptions import ConnectionClosed

log = logging.getLogger("datapuller")

LiveHandler = Callable[[dict[str, Any]], Awaitable[None] | None]
MapHandler = Callable[[dict[str, Any]], Awaitable[None] | None]


async def _maybe_await(result: Awaitable[None] | None) -> None:
    if inspect.isawaitable(result):
        await result


async def listen_endpoint(url: str, handler: LiveHandler, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            log.info("Connecting to %s", url)
            async with websockets.connect(url, ping_interval=20, ping_timeout=20) as socket:
                log.info("Connected to %s", url)
                while not stop.is_set():
                    try:
                        raw = await asyncio.wait_for(socket.recv(), timeout=1.0)
                    except asyncio.TimeoutError:
                        continue
                    try:
                        payload = json.loads(raw)
                    except json.JSONDecodeError:
                        log.warning("Ignoring non-JSON payload from %s", url)
                        continue
                    if isinstance(payload, dict):
                        await _maybe_await(handler(payload))
        except (OSError, ConnectionClosed, asyncio.TimeoutError) as exc:
            if stop.is_set():
                break
            log.warning("DataPuller connection lost (%s). Retrying in 2s...", exc)
            try:
                await asyncio.wait_for(stop.wait(), timeout=2.0)
            except asyncio.TimeoutError:
                pass
