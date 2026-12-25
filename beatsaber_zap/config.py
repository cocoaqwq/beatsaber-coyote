from __future__ import annotations

import argparse
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path

from .protocol import MAX_CHANNEL_POWER, MAX_PULSE_INTENSITY, clamp


ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = ROOT / "config.toml"


@dataclass
class AppConfig:
    beatsaber_host: str = "127.0.0.1"
    beatsaber_port: int = 2946
    coyote_address: str = ""
    channel_power_a: int = 200
    channel_power_b: int = 200
    pulse_intensity: int = 100
    pulse_frequency: int = 10
    duration_s: float = 0.2
    soft_limit_a: int = 200
    soft_limit_b: int = 200
    max_continuous_s: float = 1.0
    require_confirm: bool = True
    dry_run: bool = False
    skip_confirm: bool = False
    mock_game: bool = False
    scan_only: bool = False
    test_zap: bool = False
    run_seconds: float | None = None
    overlay_enabled: bool = True
    overlay_host: str = "127.0.0.1"
    overlay_port: int = 8765

    def live_url(self) -> str:
        return f"ws://{self.beatsaber_host}:{self.beatsaber_port}/BSDataPuller/LiveData"

    def map_url(self) -> str:
        return f"ws://{self.beatsaber_host}:{self.beatsaber_port}/BSDataPuller/MapData"

    def normalized(self) -> "AppConfig":
        return replace(
            self,
            channel_power_a=clamp(self.channel_power_a, 0, MAX_CHANNEL_POWER),
            channel_power_b=clamp(self.channel_power_b, 0, MAX_CHANNEL_POWER),
            pulse_intensity=clamp(self.pulse_intensity, 0, MAX_PULSE_INTENSITY),
            pulse_frequency=clamp(self.pulse_frequency, 10, 1000),
            duration_s=max(0.025, float(self.duration_s)),
            soft_limit_a=clamp(self.soft_limit_a, 0, MAX_CHANNEL_POWER),
            soft_limit_b=clamp(self.soft_limit_b, 0, MAX_CHANNEL_POWER),
            max_continuous_s=max(float(self.duration_s), float(self.max_continuous_s)),
        )


def load_toml(path: Path) -> dict:
    if not path.exists():
        return {}
    with path.open("rb") as handle:
        return tomllib.load(handle)


def config_from_mapping(data: dict) -> AppConfig:
    beatsaber = data.get("beatsaber", {})
    coyote = data.get("coyote", {})
    safety = data.get("safety", {})
    overlay = data.get("overlay", {})
    return AppConfig(
        beatsaber_host=str(beatsaber.get("host", "127.0.0.1")),
        beatsaber_port=int(beatsaber.get("port", 2946)),
        coyote_address=str(coyote.get("address", "") or ""),
        channel_power_a=int(coyote.get("channel_power_a", coyote.get("channel_power", 200))),
        channel_power_b=int(coyote.get("channel_power_b", coyote.get("channel_power", 200))),
        pulse_intensity=int(coyote.get("pulse_intensity", 100)),
        pulse_frequency=int(coyote.get("pulse_frequency", 10)),
        duration_s=float(coyote.get("duration_s", 0.2)),
        soft_limit_a=int(coyote.get("soft_limit_a", 200)),
        soft_limit_b=int(coyote.get("soft_limit_b", 200)),
        max_continuous_s=float(coyote.get("max_continuous_s", 1.0)),
        require_confirm=bool(safety.get("require_confirm", True)),
        overlay_enabled=bool(overlay.get("enabled", True)),
        overlay_host=str(overlay.get("host", "127.0.0.1")),
        overlay_port=int(overlay.get("port", 8765)),
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Shock on Beat Saber misses using a Coyote 3.0."
    )
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="Path to config.toml")
    parser.add_argument("--host", help="DataPuller host")
    parser.add_argument("--port", type=int, help="DataPuller port")
    parser.add_argument("--address", help="Coyote BLE address, skip scanning")
    parser.add_argument("--power", type=int, help="Channel power for A and B (0-200)")
    parser.add_argument("--power-a", type=int, help="Channel A power (0-200)")
    parser.add_argument("--power-b", type=int, help="Channel B power (0-200)")
    parser.add_argument("--pulse-intensity", type=int, help="Pulse intensity (0-100)")
    parser.add_argument("--frequency", type=int, help="Pulse frequency (10-1000)")
    parser.add_argument("--duration", type=float, help="Zap duration in seconds")
    parser.add_argument("--max-continuous", type=float, help="Max stacked zap length in seconds")
    parser.add_argument("--dry-run", action="store_true", help="Detect misses without talking to the Coyote")
    parser.add_argument("--yes", action="store_true", help="Skip the startup confirmation")
    parser.add_argument("--mock-game", action="store_true", help="Run a fake DataPuller that emits a miss")
    parser.add_argument("--scan", action="store_true", help="Scan for Coyote 3.0 devices and exit")
    parser.add_argument("--test-zap", action="store_true", help="Connect and fire one zap, then exit")
    parser.add_argument("--seconds", type=float, help="Exit after this many seconds")
    parser.add_argument("--overlay-port", type=int, help="OBS overlay HTTP port")
    parser.add_argument("--no-overlay", action="store_true", help="Disable the OBS overlay server")
    return parser


def load_config(argv: list[str] | None = None) -> AppConfig:
    parser = build_parser()
    args = parser.parse_args(argv)
    cfg = config_from_mapping(load_toml(Path(args.config)))

    if args.host:
        cfg.beatsaber_host = args.host
    if args.port:
        cfg.beatsaber_port = args.port
    if args.address:
        cfg.coyote_address = args.address
    if args.power is not None:
        cfg.channel_power_a = args.power
        cfg.channel_power_b = args.power
        cfg.soft_limit_a = max(cfg.soft_limit_a, args.power)
        cfg.soft_limit_b = max(cfg.soft_limit_b, args.power)
    if args.power_a is not None:
        cfg.channel_power_a = args.power_a
    if args.power_b is not None:
        cfg.channel_power_b = args.power_b
    if args.pulse_intensity is not None:
        cfg.pulse_intensity = args.pulse_intensity
    if args.frequency is not None:
        cfg.pulse_frequency = args.frequency
    if args.duration is not None:
        cfg.duration_s = args.duration
    if args.max_continuous is not None:
        cfg.max_continuous_s = args.max_continuous

    cfg.dry_run = bool(args.dry_run)
    cfg.skip_confirm = bool(args.yes)
    cfg.mock_game = bool(args.mock_game)
    cfg.scan_only = bool(args.scan)
    cfg.test_zap = bool(args.test_zap)
    cfg.run_seconds = args.seconds
    if args.overlay_port is not None:
        cfg.overlay_port = args.overlay_port
    if args.no_overlay:
        cfg.overlay_enabled = False
    return cfg.normalized()
