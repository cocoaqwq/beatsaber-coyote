from __future__ import annotations

import asyncio
import json
import logging

from websockets.asyncio.server import ServerConnection, serve

log = logging.getLogger("mock")


async def run_mock_datapuller(host: str, port: int, stop: asyncio.Event) -> None:
    live_clients: set[ServerConnection] = set()
    map_clients: set[ServerConnection] = set()

    async def handler(socket: ServerConnection) -> None:
        path = ""
        request = getattr(socket, "request", None)
        if request is not None:
            path = getattr(request, "path", "") or ""
        if not path:
            path = getattr(socket, "path", "") or ""
        if path.endswith("/LiveData"):
            live_clients.add(socket)
        elif path.endswith("/MapData"):
            map_clients.add(socket)
        else:
            await socket.close()
            return
        try:
            await socket.wait_closed()
        finally:
            live_clients.discard(socket)
            map_clients.discard(socket)

    async def broadcast(clients: set[ServerConnection], payload: dict) -> None:
        message = json.dumps(payload)
        dead: list[ServerConnection] = []
        for client in list(clients):
            try:
                await client.send(message)
            except Exception:
                dead.append(client)
        for client in dead:
            clients.discard(client)

    async with serve(handler, host, port):
        log.info("Mock DataPuller listening on ws://%s:%s/BSDataPuller/LiveData", host, port)
        await asyncio.sleep(0.4)
        await broadcast(
            map_clients,
            {
                "InLevel": True,
                "LevelPaused": False,
                "LevelFailed": False,
                "LevelFinished": False,
                "LevelQuit": False,
                "SongName": "Mock Song",
            },
        )
        await broadcast(live_clients, {"Misses": 0, "Combo": 12, "EventTrigger": 4})
        await asyncio.sleep(0.6)
        log.info("Mock miss")
        await broadcast(live_clients, {"Misses": 1, "Combo": 0, "EventTrigger": 2})
        await asyncio.sleep(0.8)
        log.info("Mock bad cut")
        await broadcast(live_clients, {"Misses": 2, "Combo": 0, "EventTrigger": 4})
        await stop.wait()
