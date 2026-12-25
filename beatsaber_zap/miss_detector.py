from __future__ import annotations

from dataclasses import dataclass
from typing import Any


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_bool(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes"}
    return bool(value)


@dataclass
class MapState:
    in_level: bool = False
    paused: bool = False
    failed: bool = False
    finished: bool = False
    quit: bool = False
    song_name: str = ""
    seen: bool = False

    @property
    def blocked(self) -> bool:
        return self.paused or self.failed or self.finished or self.quit

    @property
    def playable(self) -> bool:
        if not self.seen:
            # LiveData can arrive before MapData. After the baseline packet,
            # treat miss increments as real unless MapData later says otherwise.
            return True
        return self.in_level and not self.blocked


class MissDetector:
    """Turn DataPuller LiveData/MapData snapshots into miss counts.

    DataPuller increments LiveData.Misses for both fully missed notes and bad
    cuts. Fully missed notes also set EventTrigger to NoteMissed, but bad cuts
    are reported later as a ScoreChange, so the Misses counter is the source of
    truth. Bombs do not increment Misses.
    """

    def __init__(self) -> None:
        self.map = MapState()
        self._baseline_misses: int | None = None

    def update_map(self, payload: dict[str, Any]) -> None:
        in_level = payload.get("InLevel")
        if in_level is None:
            song = str(payload.get("SongName") or "")
            in_level = bool(song) and not _as_bool(payload.get("LevelQuit"))
        previous_in_level = self.map.in_level
        self.map = MapState(
            in_level=_as_bool(in_level),
            paused=_as_bool(payload.get("LevelPaused")),
            failed=_as_bool(payload.get("LevelFailed")),
            finished=_as_bool(payload.get("LevelFinished")),
            quit=_as_bool(payload.get("LevelQuit")),
            song_name=str(payload.get("SongName") or ""),
            seen=True,
        )
        if (not self.map.in_level or self.map.quit or self.map.finished) and previous_in_level:
            self.reset_baseline()
        if not self.map.in_level:
            self.reset_baseline()

    def reset_baseline(self) -> None:
        self._baseline_misses = None

    def consume_live(self, payload: dict[str, Any]) -> int:
        misses = _as_int(payload.get("Misses"), 0)

        if self._baseline_misses is None:
            self._baseline_misses = misses
            return 0

        if misses < self._baseline_misses:
            self._baseline_misses = misses
            return 0

        delta = misses - self._baseline_misses
        self._baseline_misses = misses

        if delta <= 0:
            return 0
        if not self.map.playable:
            return 0
        return delta
