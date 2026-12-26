"""Background study reminders and the automatic weekly summary.

``reminder_loop`` is started once from ARCADIA.py. Every 30 seconds it checks
today's planner tasks and shows a toast (+ sound) shortly before each one starts,
using the "Study reminders" switch and lead time from Profile → Settings.
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime

from pages.app import APP
from pages.backend import client, state

_reminded: set[tuple[int, str, float]] = set()


def _start_timer_for(task: dict):
    def action():
        from pages.timer_engine import ENGINE

        ENGINE.label = task["title"]
        ENGINE.set_phase("focus")
        ENGINE.start()
        APP.go("/studytimer")
    return action


async def check_reminders_once() -> None:
    if not state.LOGGED_IN or not state.PROFILE.get("reminders", True):
        return
    lead = int(state.SETTINGS.get("reminder_lead_min", 10) or 10)
    try:
        tasks = await asyncio.to_thread(client.api_get_tasks)
    except Exception:
        return
    now = datetime.now()
    today = date.today()
    now_h = now.hour + now.minute / 60 + now.second / 3600
    for t in tasks:
        if t.get("done") or t.get("all_day"):
            continue
        if t["day"] != today:
            continue
        minutes_left = (t["start"] - now_h) * 60
        key = (t["id"], today.isoformat(), t["start"])
        if -1 <= minutes_left <= lead and key not in _reminded:
            _reminded.add(key)
            mins = max(0, round(minutes_left))
            when = "now" if mins == 0 else f"in {mins} min"
            APP.toast(
                f"“{t['title']}” starts {when}.",
                kind="reminder",
                title="Study reminder",
                actions=[("Start focus timer", _start_timer_for(t)), ("Open planner", lambda: APP.go("/studyplanner"))],
                duration=25,
            )
            await APP.play_sound()


async def reminder_loop() -> None:
    while True:
        try:
            await check_reminders_once()
        except Exception:
            pass
        await asyncio.sleep(30)


def iso_week(d: date | None = None) -> str:
    y, w, _ = (d or date.today()).isocalendar()
    return f"{y}-W{w:02d}"


def maybe_show_weekly_summary() -> None:
    """Show last week's recap once per week (first time the app is opened in a new week)."""
    return  # weekly summary UI has been removed
    if not state.LOGGED_IN or not state.PROFILE.get("weekly_summary", True):
        return
    current = iso_week()
    last_seen = state.SETTINGS.get("last_summary_week") or ""
    if last_seen == current:
        return
    try:
        client.api_update_settings({"last_summary_week": current})
    except Exception:
        return
    if not last_seen:
        return  # brand-new account: nothing to summarise yet
    from pages.weekly_summary import open_weekly_summary

    open_weekly_summary(week_offset=-1, intro="Here's how your last week went 👋")


def reset_reminders() -> None:
    _reminded.clear()


def next_task_today() -> dict | None:
    try:
        tasks = client.api_get_tasks()
    except Exception:
        return None
    now = datetime.now()
    today = date.today()
    now_h = now.hour + now.minute / 60
    upcoming = [
        t for t in tasks
        if not t.get("done")
        and t["day"] <= today <= t.get("end_day", t["day"])
        and (t.get("all_day") or t.get("end_day", t["day"]) > today or t["end"] > now_h)
    ]
    upcoming.sort(key=lambda t: (1 if t.get("all_day") else 0, t["start"]))
    return upcoming[0] if upcoming else None

