"""Global Pomodoro engine: keeps running while you switch pages.

One instance (``ENGINE``) lives for the whole app. The study-timer page and the
floating mini timer subscribe with ``ENGINE.listen(callback)``; the tick loop is
started once from ARCADIA.py with ``page.run_task(ENGINE.run)``.
"""
from __future__ import annotations

import asyncio
import math
import time
from typing import Callable, Optional

PHASES = {
    "focus": "Focus",
    "short_break": "Short break",
    "long_break": "Long break",
}
MAX_MINUTES = 180


def fmt_clock(seconds: int) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


class TimerEngine:
    def __init__(self) -> None:
        self.focus_min = 25
        self.short_break_min = 5
        self.long_break_min = 15
        self.sessions_before_long = 4
        self.auto_start_breaks = False
        self.auto_start_focus = False

        self.phase = "focus"
        self.total = self.focus_min * 60
        self.remaining = self.total
        self.running = False
        self.completed_focus = 0          # focus sessions finished in this cycle
        self.completed_today = 0          # finished focus sessions since the app started
        self.label = ""                   # what you are studying (logged with the session)
        self._end_at: Optional[float] = None
        self._listeners: list[Callable[[], None]] = []       # structural changes (start/pause/phase...)
        self._tick_listeners: list[Callable[[], None]] = []  # once per second while running (must be cheap)
        self._loop_started = False
        self.on_phase_complete: Optional[Callable[[str, str], None]] = None  # (finished, next)

    # ------------------------------------------------------------ listeners
    def listen(self, cb: Callable[[], None]) -> None:
        if cb not in self._listeners:
            self._listeners.append(cb)

    def unlisten(self, cb: Callable[[], None]) -> None:
        if cb in self._listeners:
            self._listeners.remove(cb)

    def listen_tick(self, cb: Callable[[], None]) -> None:
        if cb not in self._tick_listeners:
            self._tick_listeners.append(cb)

    def clear_listeners(self) -> None:
        self._listeners.clear()
        self._tick_listeners.clear()

    def notify_tick(self) -> None:
        for cb in list(self._tick_listeners):
            try:
                cb()
            except Exception:
                if cb in self._tick_listeners:
                    self._tick_listeners.remove(cb)

    def notify(self) -> None:
        for cb in list(self._listeners):
            try:
                cb()
            except Exception:
                self.unlisten(cb)

    # ------------------------------------------------------------ settings
    def load_settings(self, s: dict) -> None:
        def clamp(v, lo, hi, default):
            try:
                return max(lo, min(hi, int(v)))
            except (TypeError, ValueError):
                return default

        self.focus_min = clamp(s.get("focus_min"), 1, MAX_MINUTES, 25)
        self.short_break_min = clamp(s.get("short_break_min"), 1, 60, 5)
        self.long_break_min = clamp(s.get("long_break_min"), 1, 90, 15)
        self.sessions_before_long = clamp(s.get("sessions_before_long"), 1, 12, 4)
        self.auto_start_breaks = bool(s.get("auto_start_breaks", False))
        self.auto_start_focus = bool(s.get("auto_start_focus", False))
        if not self.running and self.remaining == self.total:
            self.set_phase(self.phase, autostart=False)

    def phase_minutes(self, phase: str) -> int:
        return {"focus": self.focus_min, "short_break": self.short_break_min,
                "long_break": self.long_break_min}.get(phase, self.focus_min)

    # ------------------------------------------------------------ state
    @property
    def is_break(self) -> bool:
        return self.phase != "focus"

    @property
    def active(self) -> bool:
        """True while a session is running or paused mid-way (used by the mini timer)."""
        return self.running or 0 < self.remaining < self.total

    @property
    def progress(self) -> float:
        return self.remaining / self.total if self.total else 0.0

    @property
    def clock(self) -> str:
        return fmt_clock(self.remaining)

    @property
    def phase_label(self) -> str:
        return PHASES.get(self.phase, "Focus")

    @property
    def next_cycle_position(self) -> int:
        return self.completed_focus % self.sessions_before_long + (1 if self.phase == "focus" else 0)

    def _sync_remaining(self) -> None:
        if self.running and self._end_at is not None:
            self.remaining = max(0, math.ceil(self._end_at - time.monotonic()))

    # ------------------------------------------------------------ actions
    def set_phase(self, phase: str, autostart: bool = False) -> None:
        self.phase = phase if phase in PHASES else "focus"
        self.total = self.phase_minutes(self.phase) * 60
        self.remaining = self.total
        self.running = False
        self._end_at = None
        if autostart:
            self.start()
        else:
            self.notify()

    def set_focus_minutes(self, minutes: int) -> None:
        self.focus_min = max(1, min(MAX_MINUTES, int(minutes)))
        self.set_phase("focus")

    def start(self) -> None:
        if self.remaining <= 0:
            self.remaining = self.total
        self.running = True
        self._end_at = time.monotonic() + self.remaining
        self.notify()

    def pause(self) -> None:
        self._sync_remaining()
        self.running = False
        self._end_at = None
        self.notify()

    def toggle(self) -> None:
        self.pause() if self.running else self.start()

    def reset(self) -> None:
        self.running = False
        self._end_at = None
        self.remaining = self.total
        self.notify()

    def skip(self) -> None:
        """Jump to the next phase without logging the current one."""
        self.running = False
        nxt = self._next_phase(count_focus=False)
        self.set_phase(nxt, autostart=False)

    def reset_all(self) -> None:
        self.completed_focus = 0
        self.completed_today = 0
        self.label = ""
        self.set_phase("focus")

    def _next_phase(self, count_focus: bool) -> str:
        if self.phase == "focus":
            done = self.completed_focus + (1 if count_focus else 0)
            if count_focus and done % self.sessions_before_long == 0:
                return "long_break"
            return "short_break"
        return "focus"

    def _complete(self) -> None:
        finished = self.phase
        nxt = self._next_phase(count_focus=True)
        if finished == "focus":
            self.completed_focus += 1
            self.completed_today += 1
        autostart = self.auto_start_breaks if nxt != "focus" else self.auto_start_focus
        if self.on_phase_complete is not None:
            try:
                self.on_phase_complete(finished, nxt)
            except Exception:
                pass
        self.set_phase(nxt, autostart=autostart)

    # ------------------------------------------------------------ loop
    async def run(self) -> None:
        if self._loop_started:
            return
        self._loop_started = True
        try:
            while True:
                await asyncio.sleep(0.5)
                if not self.running:
                    continue
                before = self.remaining
                self._sync_remaining()
                if self.remaining <= 0:
                    self._complete()
                elif self.remaining != before:
                    self.notify_tick()
        finally:
            self._loop_started = False


ENGINE = TimerEngine()
