from __future__ import annotations

import asyncio
import logging
import sys

from .config import AppConfig, load_config
from .coyote import Coyote3, DummyCoyote
from .datapuller import listen_endpoint
from .miss_detector import MissDetector
from .mock_game import run_mock_datapuller
from .overlay import OverlayServer
from .stats import ShockStats

log = logging.getLogger("beatsaber-zap")


def confirm_or_exit(config: AppConfig) -> None:
    if config.skip_confirm or not config.require_confirm or config.scan_only or config.dry_run:
        return
    print()
    print("Coyote 3.0 will fire on Beat Saber misses.")
    print(
        f"  A/B power: {config.channel_power_a}/{config.channel_power_b}  "
        f"(device max is 200)"
    )
    print(f"  Pulse intensity: {config.pulse_intensity}  (device max is 100)")
    print(f"  Duration: {config.duration_s:.2f}s")
    print("Start lower with --power 20 if this setup is new.")
    print("Keep a way to power the box off. Ctrl+C stops this program and zeros both channels.")
    answer = input("Type YES to arm: ").strip()
    if answer != "YES":
        print("Not armed.")
        raise SystemExit(1)


async def scan_and_print() -> None:
    coyote = Coyote3(load_config(["--yes", "--scan"]))
    matches = await coyote.scan()
    if not matches:
        print("No Coyote 3.0 found. Bluetooth name should be 47L121000.")
        return
    for device, rssi in matches:
        print(f"{device.address}  {device.name}  RSSI {rssi}")


async def run(config: AppConfig) -> None:
    stop = asyncio.Event()
    detector = MissDetector()
    stats = ShockStats()
    coyote: Coyote3 | DummyCoyote
    coyote = DummyCoyote(config) if config.dry_run else Coyote3(config)
    overlay: OverlayServer | None = None

    mock_task: asyncio.Task[None] | None = None
    if config.mock_game:
        mock_task = asyncio.create_task(
            run_mock_datapuller(config.beatsaber_host, config.beatsaber_port, stop)
        )
        await asyncio.sleep(0.2)

    if config.overlay_enabled and not config.test_zap:
        overlay = OverlayServer(stats, config.overlay_host, config.overlay_port)
        await overlay.start()
        print(f"OBS browser source: {overlay.url}")
        print(f"Preview in a normal browser: {overlay.url}?preview=1")

    live_task: asyncio.Task[None] | None = None
    map_task: asyncio.Task[None] | None = None
    try:
        await coyote.connect()
        stats.set_armed(True, dry_run=config.dry_run)

        if config.test_zap:
            log.info("Firing one test zap")
            coyote.trigger_zap(1)
            stats.add_shocks(1)
            await asyncio.sleep(config.duration_s + 0.4)
            return

        async def on_map(payload: dict) -> None:
            detector.update_map(payload)
            state = detector.map
            stats.set_song(state.song_name, state.in_level)
            if state.seen:
                log.debug(
                    "Map %s in_level=%s paused=%s",
                    state.song_name or "-",
                    state.in_level,
                    state.paused,
                )

        async def on_live(payload: dict) -> None:
            misses = detector.consume_live(payload)
            if misses:
                log.info("Miss x%s (total %s)", misses, payload.get("Misses"))
                coyote.trigger_zap(misses)
                stats.add_shocks(misses)

        live_task = asyncio.create_task(listen_endpoint(config.live_url(), on_live, stop))
        map_task = asyncio.create_task(listen_endpoint(config.map_url(), on_map, stop))

        log.info("Watching DataPuller at %s", config.live_url())
        log.info(
            "Armed: %.2fs zap, A/B %s/%s, pulse %s. Miss a block to fire.",
            config.duration_s,
            config.channel_power_a,
            config.channel_power_b,
            config.pulse_intensity,
        )

        try:
            if config.run_seconds is not None:
                await asyncio.wait_for(stop.wait(), timeout=config.run_seconds)
            else:
                await stop.wait()
        except (asyncio.CancelledError, asyncio.TimeoutError):
            pass
    finally:
        stop.set()
        coyote.panic()
        stats.set_armed(False, dry_run=config.dry_run)
        if live_task is not None:
            live_task.cancel()
        if map_task is not None:
            map_task.cancel()
        if mock_task is not None:
            mock_task.cancel()
        if overlay is not None:
            await overlay.close()
        await coyote.close()


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    config = load_config(argv)
    if config.scan_only:
        asyncio.run(scan_and_print())
        return

    confirm_or_exit(config)
    try:
        asyncio.run(run(config))
    except KeyboardInterrupt:
        print("\nStopped.")
    except Exception as exc:
        log.error("%s", exc)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main(sys.argv[1:])
