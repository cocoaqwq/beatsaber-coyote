from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from .stats import ShockStats

log = logging.getLogger("overlay")

STATIC_DIR = Path(__file__).resolve().parent / "static"
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
}


class OverlayServer:
    def __init__(self, stats: ShockStats, host: str = "127.0.0.1", port: int = 8765) -> None:
        self.stats = stats
        self.host = host
        self.port = port
        self._server: asyncio.AbstractServer | None = None
        self._clients: set[asyncio.StreamWriter] = set()

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}/"

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._handle, self.host, self.port)
        log.info("OBS overlay: %s", self.url)

    async def close(self) -> None:
        for writer in list(self._clients):
            try:
                writer.close()
            except Exception:
                pass
        self._clients.clear()
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._clients.add(writer)
        try:
            request_line = await asyncio.wait_for(reader.readline(), timeout=5)
            if not request_line:
                return
            parts = request_line.decode("latin1").strip().split()
            if len(parts) < 2:
                await self._send(writer, 400, b"Bad request", "text/plain; charset=utf-8")
                return
            method, raw_path = parts[0].upper(), parts[1]
            headers = await self._read_headers(reader)
            parsed = urlparse(raw_path)
            path = parsed.path or "/"

            if method == "GET" and path == "/events":
                await self._sse(writer)
                return
            if method == "GET" and path == "/api/stats":
                body = json.dumps(self.stats.snapshot()).encode("utf-8")
                await self._send(writer, 200, body, CONTENT_TYPES[".json"])
                return
            if method == "POST" and path == "/api/reset":
                length = int(headers.get("content-length", "0") or 0)
                if length:
                    await reader.readexactly(length)
                self.stats.reset_session()
                body = json.dumps(self.stats.snapshot()).encode("utf-8")
                await self._send(writer, 200, body, CONTENT_TYPES[".json"])
                return
            if method == "GET":
                await self._static(writer, path, parse_qs(parsed.query))
                return
            await self._send(writer, 405, b"Method not allowed", "text/plain; charset=utf-8")
        except (asyncio.TimeoutError, ConnectionResetError, BrokenPipeError, asyncio.IncompleteReadError):
            pass
        except Exception:
            log.exception("Overlay request failed")
        finally:
            self._clients.discard(writer)
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    async def _read_headers(self, reader: asyncio.StreamReader) -> dict[str, str]:
        headers: dict[str, str] = {}
        while True:
            line = await reader.readline()
            if line in {b"\r\n", b"\n", b""}:
                break
            decoded = line.decode("latin1")
            if ":" in decoded:
                key, value = decoded.split(":", 1)
                headers[key.strip().lower()] = value.strip()
        return headers

    async def _static(self, writer: asyncio.StreamWriter, path: str, _query: dict[str, list[str]]) -> None:
        relative = "overlay.html" if path in {"/", "/overlay", "/overlay.html"} else path.lstrip("/")
        target = (STATIC_DIR / relative).resolve()
        if target != STATIC_DIR and STATIC_DIR not in target.parents:
            await self._send(writer, 403, b"Forbidden", "text/plain; charset=utf-8")
            return
        if not target.is_file():
            await self._send(writer, 404, b"Not found", "text/plain; charset=utf-8")
            return
        content_type = CONTENT_TYPES.get(target.suffix, "application/octet-stream")
        await self._send(writer, 200, target.read_bytes(), content_type)

    async def _sse(self, writer: asyncio.StreamWriter) -> None:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.stats.subscribe(queue)
        header = (
            "HTTP/1.1 200 OK\r\n"
            "Content-Type: text/event-stream\r\n"
            "Cache-Control: no-cache\r\n"
            "Connection: keep-alive\r\n"
            "Access-Control-Allow-Origin: *\r\n"
            "\r\n"
        )
        writer.write(header.encode("latin1"))
        await writer.drain()
        try:
            await self._write_event(writer, self.stats.snapshot())
            while True:
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    writer.write(b": keepalive\n\n")
                    await writer.drain()
                    continue
                await self._write_event(writer, payload)
        finally:
            self.stats.unsubscribe(queue)

    async def _write_event(self, writer: asyncio.StreamWriter, payload: dict[str, Any]) -> None:
        writer.write(f"data: {json.dumps(payload)}\n\n".encode("utf-8"))
        await writer.drain()

    async def _send(
        self,
        writer: asyncio.StreamWriter,
        status: int,
        body: bytes,
        content_type: str,
    ) -> None:
        reason = {200: "OK", 400: "Bad Request", 403: "Forbidden", 404: "Not Found", 405: "Method Not Allowed"}.get(
            status, "OK"
        )
        header = (
            f"HTTP/1.1 {status} {reason}\r\n"
            f"Content-Type: {content_type}\r\n"
            f"Content-Length: {len(body)}\r\n"
            "Cache-Control: no-store\r\n"
            "Access-Control-Allow-Origin: *\r\n"
            "Connection: close\r\n"
            "\r\n"
        )
        writer.write(header.encode("latin1") + body)
        await writer.drain()
