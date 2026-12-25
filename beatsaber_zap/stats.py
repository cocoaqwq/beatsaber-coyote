from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ShockStats:
    session_shocks: int = 0
    song_shocks: int = 0
    song_name: str = ""
    last_shock_at: float | None = None
    armed: bool = False
    dry_run: bool = False
    _listeners: list[Any] = field(default_factory=list, repr=False)

    def snapshot(self) -> dict[str, Any]:
        return {
            "sessionShocks": self.session_shocks,
            "songShocks": self.song_shocks,
            "songName": self.song_name,
            "lastShockAt": self.last_shock_at,
            "armed": self.armed,
            "dryRun": self.dry_run,
        }

    def set_armed(self, armed: bool, dry_run: bool = False) -> None:
        self.armed = armed
        self.dry_run = dry_run
        self._notify()

    def set_song(self, song_name: str, in_level: bool) -> None:
        name = song_name if in_level else ""
        if name != self.song_name:
            self.song_name = name
            self.song_shocks = 0
            self._notify()
        elif not in_level and self.song_shocks:
            self.song_name = ""
            self.song_shocks = 0
            self._notify()

    def add_shocks(self, count: int) -> None:
        if count <= 0:
            return
        self.session_shocks += count
        self.song_shocks += count
        self.last_shock_at = time.time()
        self._notify()

    def reset_session(self) -> None:
        self.session_shocks = 0
        self.song_shocks = 0
        self.last_shock_at = None
        self._notify()

    def subscribe(self, queue: Any) -> None:
        self._listeners.append(queue)

    def unsubscribe(self, queue: Any) -> None:
        if queue in self._listeners:
            self._listeners.remove(queue)

    def _notify(self) -> None:
        payload = self.snapshot()
        for queue in list(self._listeners):
            try:
                queue.put_nowait(payload)
            except Exception:
                pass
