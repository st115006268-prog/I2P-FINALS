"""Weekly summary: focus minutes per day, tasks, streak and week-over-week change."""
from __future__ import annotations

from datetime import date

import flet as ft

from styles import C
from pages.app import APP
from pages.backend import client
from pages.components import dialog, fmt_minutes, ghost_button, icon_button, primary_button, txt

BAR_MAX_H = 150


def _stat(value: str, label: str, icon) -> ft.Container:
    return ft.Container(
        expand=True,
        padding=14,
        border_radius=12,
        bgcolor=C.SURFACE_2,
        border=ft.Border.all(1, C.BORDER),
        content=ft.Column(
            [
                ft.Row([ft.Icon(icon, size=16, color=C.PRIMARY_TEXT), txt(label, 12, C.MUTED)], spacing=6),
                txt(value, 20, C.INK, ft.FontWeight.W_700),
            ],
            spacing=6,
        ),
    )


def build_summary_body(data: dict, intro: str = "") -> ft.Column:
    days = data["days"]
    goal = max(1, int(data.get("goal_min", 90)))
    top = max([d["minutes"] for d in days] + [goal, 1])
    today_iso = date.today().isoformat()

    bars = []
    for d in days:
        h = max(4, BAR_MAX_H * d["minutes"] / top)
        hit = d["minutes"] >= goal
        is_today = d["day"] == today_iso
        bars.append(
            ft.Column(
                [
                    txt(fmt_minutes(d["minutes"]) if d["minutes"] else "–", 11, C.MUTED),
                    ft.Container(
                        width=34,
                        height=h,
                        border_radius=ft.BorderRadius.only(top_left=8, top_right=8, bottom_left=3, bottom_right=3),
                        bgcolor=C.PRIMARY if hit else (C.PRIMARY_DISABLED if d["minutes"] else C.BORDER),
                        tooltip=f"{d['minutes']} min · {d['sessions']} session(s)",
                    ),
                    txt(d["label"], 12, C.PRIMARY_TEXT if is_today else C.MUTED,
                        ft.FontWeight.W_700 if is_today else ft.FontWeight.W_500),
                ],
                spacing=6,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                alignment=ft.MainAxisAlignment.END,
            )
        )
    goal_line_h = BAR_MAX_H * goal / top

    chart = ft.Container(
        height=BAR_MAX_H + 48,
        content=ft.Stack(
            [
                ft.Container(left=0, right=0, bottom=26 + goal_line_h, height=1, bgcolor=C.WARNING, opacity=0.6),
                ft.Container(right=0, bottom=30 + goal_line_h, content=txt(f"goal {goal}m", 10.5, C.WARNING)),
                ft.Container(left=0, right=0, bottom=0, top=0,
                             content=ft.Row(bars, alignment=ft.MainAxisAlignment.SPACE_AROUND,
                                            vertical_alignment=ft.CrossAxisAlignment.END)),
            ]
        ),
    )

    change = data.get("change_pct")
    if change is None:
        change_text = "First tracked week — keep going!" if data["total_minutes"] else "No focus sessions this week yet."
        change_color = C.MUTED
    elif change >= 0:
        change_text = f"▲ {change}% more focus time than the week before"
        change_color = C.SUCCESS
    else:
        change_text = f"▼ {abs(change)}% less focus time than the week before"
        change_color = C.DANGER

    highlights: list[ft.Control] = []
    if data.get("best_day"):
        highlights.append(txt(f"• Best day: {data['best_day']} ({fmt_minutes(data['best_day_minutes'])})", 13, C.TEXT))
    if data.get("top_subjects"):
        subjects = ", ".join(f"{s['label']} ({fmt_minutes(s['minutes'])})" for s in data["top_subjects"])
        highlights.append(txt(f"• Most studied: {subjects}", 13, C.TEXT))
    if data.get("done_task_titles"):
        highlights.append(txt("• Finished: " + ", ".join(data["done_task_titles"]), 13, C.TEXT))
    highlights.append(txt(f"• Daily goal reached on {data['goal_days_hit']} of 7 days", 13, C.TEXT))

    start = date.fromisoformat(data["week_start"])
    end = date.fromisoformat(data["week_end"])
    controls: list[ft.Control] = []
    if intro:
        controls.append(txt(intro, 14, C.PRIMARY_TEXT, ft.FontWeight.W_600))
    controls += [
        txt(f"{start.strftime('%b %d')} – {end.strftime('%b %d, %Y')}", 13, C.MUTED),
        ft.Row(
            [
                _stat(fmt_minutes(data["total_minutes"]), "Focus time", ft.Icons.TIMER_OUTLINED),
                _stat(str(data["sessions"]), "Sessions", ft.Icons.CHECK_CIRCLE_OUTLINE),
                _stat(f"{data['tasks_done']}/{data['tasks_total']}", "Tasks done", ft.Icons.TASK_ALT),
                _stat(f"{data['streak_days']} d", "Streak", ft.Icons.LOCAL_FIRE_DEPARTMENT_OUTLINED),
            ],
            spacing=10,
        ),
        chart,
        txt(change_text, 13, change_color, ft.FontWeight.W_600),
        ft.Column(highlights, spacing=4),
    ]
    return ft.Column(controls, spacing=14, tight=True)


def open_weekly_summary(week_offset: int = 0, intro: str = "") -> None:
    st = {"offset": week_offset}
    body = ft.Container()
    title_text = txt("", 13, C.MUTED)

    def load():
        try:
            data = client.api_weekly_summary(st["offset"])
        except Exception as exc:
            body.content = txt(f"Could not load summary: {exc}", 13, C.DANGER)
            return
        body.content = build_summary_body(data, intro if st["offset"] == week_offset else "")
        title_text.value = "This week" if st["offset"] == 0 else (
            "Last week" if st["offset"] == -1 else f"{abs(st['offset'])} weeks ago")

    def shift(delta: int):
        def handler(_):
            if st["offset"] + delta > 0:
                return
            st["offset"] += delta
            load()
            try:
                body.update()
                title_text.update()
            except Exception:
                pass
        return handler

    load()
    nav = ft.Row(
        [
            icon_button(ft.Icons.CHEVRON_LEFT, shift(-1), "Previous week"),
            title_text,
            icon_button(ft.Icons.CHEVRON_RIGHT, shift(1), "Next week"),
        ],
        spacing=6,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )

    def go_timer(_):
        APP.close_dialog()
        APP.go("/studytimer")

    dlg = dialog(
        "Weekly summary",
        ft.Column([nav, body], spacing=10, tight=True, scroll=ft.ScrollMode.AUTO),
        [ghost_button("Close", lambda _: APP.close_dialog()), primary_button("Start a focus session", go_timer)],
        width=560,
        icon=ft.Icons.INSIGHTS,
    )
    APP.show_dialog(dlg)
