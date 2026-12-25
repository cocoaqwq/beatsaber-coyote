from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from bleak import BleakClient, BleakScanner
from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak.backends.device import BLEDevice

from .config import AppConfig
from .protocol import (
    DEVICE_NAME,
    MODE_SET_BOTH,
    MODE_UNCHANGED,
    NOTIFY_UUID,
    WRITE_UUID,
    active_channels,
    build_b0,
    build_bf,
    parse_b1,
    silent_channels,
)

log = logging.getLogger("coyote")


class Coyote3:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.client: BleakClient | None = None
        self.device: BLEDevice | None = None
        self._write_with_response = False
        self._seq = 0
        self._awaiting_seq: int | None = None
        self._strength_event = asyncio.Event()
        self.reported_a = 0
        self.reported_b = 0
        self._zap_until = 0.0
        self._loop_task: asyncio.Task[None] | None = None
        self._stop = asyncio.Event()
        self.connected = False

    async def scan(self, timeout: float = 8.0) -> list[tuple[BLEDevice, int]]:
        found: list[tuple[BLEDevice, int]] = []
        discovered = await BleakScanner.discover(timeout=timeout, return_adv=True)
        if isinstance(discovered, dict):
            items = discovered.values()
            for device, adv in items:
                name = device.name or getattr(adv, "local_name", None) or ""
                rssi = getattr(adv, "rssi", None)
                if name == DEVICE_NAME:
                    found.append((device, rssi if rssi is not None else -999))
        else:
            for device in discovered:
                if (device.name or "") == DEVICE_NAME:
                    found.append((device, getattr(device, "rssi", None) or -999))
        found.sort(key=lambda item: item[1], reverse=True)
        return found

    async def connect(self) -> None:
        target: BLEDevice | str
        if self.config.coyote_address:
            target = self.config.coyote_address
            log.info("Connecting to Coyote at %s", target)
        else:
            log.info("Scanning for Coyote 3.0 (%s)...", DEVICE_NAME)
            matches = await self.scan()
            if not matches:
                raise RuntimeError(
                    "No Coyote 3.0 found. Power it on, keep the phone app disconnected, "
                    "and make sure PC Bluetooth is enabled."
                )
            self.device = matches[0][0]
            target = self.device
            log.info("Found %s [%s] RSSI %s", self.device.name, self.device.address, matches[0][1])

        self.client = BleakClient(target, disconnected_callback=self._on_disconnect)
        await self.client.connect()
        if not self.client.is_connected:
            raise RuntimeError("Failed to connect to the Coyote 3.0")

        write_char = self.client.services.get_characteristic(WRITE_UUID)
        if write_char is None:
            raise RuntimeError("Coyote write characteristic 0x150A was not found")
        props = set(write_char.properties)
        self._write_with_response = "write" in props and "write-without-response" not in props

        await self.client.start_notify(NOTIFY_UUID, self._on_notify)
        await self._write(
            build_bf(
                self.config.soft_limit_a,
                self.config.soft_limit_b,
            )
        )
        self.connected = True
        self._stop.clear()
        self._loop_task = asyncio.create_task(self._output_loop(), name="coyote-output")
        await self.set_strength(0, 0)
        log.info(
            "Coyote connected. Soft limits A/B = %s/%s",
            self.config.soft_limit_a,
            self.config.soft_limit_b,
        )

    def _on_disconnect(self, _client: BleakClient) -> None:
        self.connected = False
        log.warning("Coyote disconnected")

    def _on_notify(self, _characteristic: BleakGATTCharacteristic, data: bytearray) -> None:
        parsed = parse_b1(bytes(data))
        if parsed is None:
            return
        seq, strength_a, strength_b = parsed
        self.reported_a = strength_a
        self.reported_b = strength_b
        if self._awaiting_seq is not None and seq == self._awaiting_seq:
            self._awaiting_seq = None
            self._strength_event.set()

    async def _write(self, payload: bytes) -> None:
        if self.client is None or not self.client.is_connected:
            raise RuntimeError("Coyote is not connected")
        try:
            await self.client.write_gatt_char(
                WRITE_UUID, payload, response=self._write_with_response
            )
        except Exception:
            if self._write_with_response:
                raise
            self._write_with_response = True
            await self.client.write_gatt_char(WRITE_UUID, payload, response=True)

    def _next_seq(self) -> int:
        self._seq = self._seq % 15 + 1
        return self._seq

    async def set_strength(self, strength_a: int, strength_b: int) -> None:
        seq = self._next_seq()
        self._awaiting_seq = seq
        self._strength_event.clear()
        freq_a, inten_a = silent_channels(self.config.pulse_frequency)
        freq_b, inten_b = silent_channels(self.config.pulse_frequency)
        packet = build_b0(
            sequence=seq,
            mode=MODE_SET_BOTH,
            strength_a=strength_a,
            strength_b=strength_b,
            freq_a=freq_a,
            intensity_a=inten_a,
            freq_b=freq_b,
            intensity_b=inten_b,
        )
        await self._write(packet)
        try:
            await asyncio.wait_for(self._strength_event.wait(), timeout=1.0)
        except asyncio.TimeoutError:
            log.warning("No B1 strength ack; continuing with requested values")
            self._awaiting_seq = None

    def trigger_zap(self, misses: int = 1) -> None:
        now = time.monotonic()
        extra = max(1, misses) * self.config.duration_s
        start = self._zap_until if self._zap_until > now else now
        self._zap_until = min(now + self.config.max_continuous_s, start + extra)
        log.info(
            "Zap armed for %.2fs on A/B at power %s/%s",
            self._zap_until - now,
            self.config.channel_power_a,
            self.config.channel_power_b,
        )

    def panic(self) -> None:
        self._zap_until = 0.0

    async def _output_loop(self) -> None:
        zapping = False
        try:
            while not self._stop.is_set():
                started = time.monotonic()
                should_zap = started < self._zap_until
                try:
                    if should_zap and not zapping:
                        await self.set_strength(
                            self.config.channel_power_a, self.config.channel_power_b
                        )
                        zapping = True
                    elif not should_zap and zapping:
                        await self.set_strength(0, 0)
                        zapping = False

                    if should_zap:
                        freq_a, inten_a = active_channels(
                            self.config.pulse_frequency, self.config.pulse_intensity
                        )
                        freq_b, inten_b = active_channels(
                            self.config.pulse_frequency, self.config.pulse_intensity
                        )
                    else:
                        freq_a, inten_a = silent_channels(self.config.pulse_frequency)
                        freq_b, inten_b = silent_channels(self.config.pulse_frequency)

                    packet = build_b0(
                        sequence=0,
                        mode=MODE_UNCHANGED,
                        strength_a=0,
                        strength_b=0,
                        freq_a=freq_a,
                        intensity_a=inten_a,
                        freq_b=freq_b,
                        intensity_b=inten_b,
                    )
                    await self._write(packet)
                except Exception:
                    log.exception("Coyote output loop error")
                    self.connected = False
                    break

                elapsed = time.monotonic() - started
                await asyncio.sleep(max(0.0, 0.1 - elapsed))
        finally:
            if self.client and self.client.is_connected:
                try:
                    await self.set_strength(0, 0)
                except Exception:
                    pass

    async def close(self) -> None:
        self.panic()
        self._stop.set()
        if self._loop_task is not None:
            try:
                await asyncio.wait_for(self._loop_task, timeout=1.5)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                self._loop_task.cancel()
        if self.client is not None:
            try:
                if self.client.is_connected:
                    await self.set_strength(0, 0)
                    await self.client.stop_notify(NOTIFY_UUID)
                    await self.client.disconnect()
            except Exception:
                log.debug("Coyote close cleanup failed", exc_info=True)
        self.connected = False


class DummyCoyote:
    """Used by --dry-run so miss detection can be tested without hardware."""

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.connected = True

    async def connect(self) -> None:
        log.info("Dry run: Coyote output disabled")

    def trigger_zap(self, misses: int = 1) -> None:
        log.info(
            "Dry run zap x%s: %.2fs A/B power %s/%s pulse %s",
            misses,
            self.config.duration_s,
            self.config.channel_power_a,
            self.config.channel_power_b,
            self.config.pulse_intensity,
        )

    def panic(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def scan(self, timeout: float = 8.0) -> list[Any]:
        return []
