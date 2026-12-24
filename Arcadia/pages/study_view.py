"""Study a deck: flip-card mode and multiple-choice quiz mode.

Keyboard: Space = reveal / hide, ← / → = previous / next card.
"""
from __future__ import annotations

import random

import flet as ft

from styles import C, DISPLAY_FONT, suit
from pages.app import APP
from pages.backend import client, state
from pages.components import (
    dialog, empty_state, ghost_button, primary_button, secondary_button, segmented, soft_button, text_field, txt,
)
from pages.sidebar import build_sidebar

DISTRACTORS = [
    "None of the other options",
    "It depends only on external conditions",
    "The inverse of the correct relationship",
    "Only applies in special cases",
]


class StudyView:
    def __init__(self, page: ft.Page):
        self.page = page
        try:
            decks = client.api_get_decks()
        except Exception:
            decks = []
        self.deck = next((d for d in decks if d["deck_id"] == state.CURRENT_DECK_ID), decks[0] if decks else None)
        if self.deck:
            state.CURRENT_DECK_ID = self.deck["deck_id"]
        self.cards: list[dict] = client.api_get_deck_cards(self.deck["deck_id"]) if self.deck else []
        self.mode = state.CURRENT_STUDY_MODE if state.CURRENT_STUDY_MODE in ("flashcards", "quiz") else "flashcards"
        self.idx = min(int(self.deck.get("last_card_idx", 0)), max(0, len(self.cards) - 1)) if self.deck else 0
        self.revealed = False
        self.quiz_idx = 0
        self.quiz_answers: dict[int, tuple[str, bool]] = {}
        self.quiz_options: dict[int, list[str]] = {}
        self.body = ft.Container()

    # ------------------------------------------------------------ helpers
    def save_progress(self) -> None:
        if not self.deck or not self.cards:
            return
        prog = round((self.idx + 1) / len(self.cards), 2)
        try:
            client.api_update_deck(self.deck["deck_id"], progress=prog, last_card_idx=self.idx)
        except Exception:
            pass

    def refresh(self) -> None:
        self.render()
        try:
            self.body.update()
        except Exception:
            pass

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        state.CURRENT_STUDY_MODE = mode
        self.refresh()

    def flip(self, _=None) -> None:
        if not self.cards:
            return
        self.revealed = not self.revealed
        self.refresh()

    def step(self, delta: int) -> None:
        if not self.cards:
            return
        self.idx = (self.idx + delta) % len(self.cards)
        self.revealed = False
        self.save_progress()
        self.refresh()

    def shuffle(self, _=None) -> None:
        random.shuffle(self.cards)
        self.idx, self.revealed = 0, False
        self.quiz_answers.clear()
        self.quiz_options.clear()
        self.refresh()
        APP.toast("Cards shuffled.", duration=2)

    def on_key(self, e) -> None:
        if APP.route != "/studyview":
            return
        key = getattr(e, "key", "")
        if self.mode == "flashcards":
            if key in (" ", "Space"):
                self.flip()
            elif key == "Arrow Right":
                self.step(1)
            elif key == "Arrow Left":
                self.step(-1)

    # ------------------------------------------------------------ dialogs
    def card_dialog(self, edit: bool = False) -> None:
        if not self.deck:
            return
        cur = self.cards[self.idx] if (edit and self.cards) else None
        q_f = text_field("Question", cur["question"] if cur else "", multiline=True, autofocus=True)
        a_f = text_field("Answer", cur["answer"] if cur else "", multiline=True)

        def save(_):
            q, a = (q_f.value or "").strip(), (a_f.value or "").strip()
            if not q or not a:
                return
            try:
                if cur:
                    client.api_update_flashcard(cur["card_id"], question=q, answer=a)
                    cur.update(question=q, answer=a)
                else:
                    self.cards.append(client.api_add_flashcard(self.deck["deck_id"], q, a))
                    self.idx = len(self.cards) - 1
            except Exception as exc:
                APP.toast(str(exc), kind="error")
                return
            self.revealed = False
            self.quiz_options.clear()
            APP.close_dialog()
            self.refresh()

        def delete(_):
            try:
                client.api_delete_flashcard(cur["card_id"])
            except Exception as exc:
                APP.toast(str(exc), kind="error")
                return
            self.cards.pop(self.idx)
            self.idx = max(0, min(self.idx, len(self.cards) - 1))
            self.quiz_options.clear()
            APP.close_dialog()
            self.refresh()

        actions = [ghost_button("Cancel", lambda _: APP.close_dialog()), primary_button("Save card", save)]
        if cur:
            actions.insert(0, ghost_button("Delete card", delete, icon=ft.Icons.DELETE_OUTLINE))
        APP.show_dialog(dialog("Edit card" if cur else f"Add card to {self.deck['title']}",
                               ft.Column([q_f, a_f], spacing=12, tight=True), actions,
                               icon=ft.Icons.EDIT_OUTLINED if cur else ft.Icons.ADD))

    def ai_cards(self, _=None) -> None:
        from pages.flashcards import open_ai_deck_dialog

        open_ai_deck_dialog(source=self.deck["title"], deck_id=self.deck["deck_id"],
                            on_done=lambda _r: APP.reload())

    # ------------------------------------------------------------ flashcard mode
    def flashcard_section(self) -> ft.Control:
        if not self.cards:
            return empty_state(ft.Icons.STYLE_OUTLINED, "This deck has no cards yet",
                               "Add cards yourself or let AI create them.",
                               ft.Row([soft_button("Add with AI", self.ai_cards, icon=ft.Icons.AUTO_AWESOME),
                                       primary_button("Add card", lambda _: self.card_dialog(), icon=ft.Icons.ADD)],
                                      spacing=10, alignment=ft.MainAxisAlignment.CENTER))
        c = self.cards[self.idx]
        n = len(self.cards)
        face = ft.Container(
            key=f"{self.idx}-{self.revealed}",
            bgcolor=C.SURFACE,
            border=ft.Border.all(1, C.BORDER),
            border_radius=18,
            padding=14,
            height=360,
            ink=True,
            on_click=self.flip,
            content=ft.Container(expand=True, border_radius=10, padding=ft.Padding.symmetric(horizontal=26, vertical=20),
                                 border=ft.Border.all(1.5, C.BREAK if self.revealed else C.PRIMARY),
                                 content=ft.Column(
                [
                    ft.Row([
                        suit("heart" if self.revealed else "spade", 22),
                        ft.Container(content=txt("ANSWER" if self.revealed else "QUESTION", 12, C.PRIMARY_TEXT,
                                                 ft.FontWeight.W_700),
                                     bgcolor=C.PRIMARY_SOFT, border_radius=16,
                                     padding=ft.Padding.symmetric(horizontal=12, vertical=6)),
                        txt(self.deck.get("subject", ""), 13, C.MUTED, expand=True, text_align=ft.TextAlign.RIGHT),
                    ], spacing=12),
                    ft.Container(expand=True),
                    txt(c["answer"] if self.revealed else c["question"], 28, C.INK, ft.FontWeight.W_700, font_family=DISPLAY_FONT,
                        text_align=ft.TextAlign.CENTER, selectable=True),
                    txt(f"Q: {c['question']}" if self.revealed else "Recall the answer, then click the card or press Space.",
                        14, C.MUTED, text_align=ft.TextAlign.CENTER),
                    ft.Container(expand=True),
                    ft.Row([suit("heart" if self.revealed else "spade", 22, flipped=True)],
                           alignment=ft.MainAxisAlignment.END),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            )),
        )
        flip_anim = ft.AnimatedSwitcher(content=face, transition=ft.AnimatedSwitcherTransition.SCALE, duration=220,
                                        reverse_duration=120)
        return ft.Column(
            [
                ft.Row([txt(f"Card {self.idx + 1} of {n}", 14, C.MUTED),
                        txt(f"{int((self.idx + 1) / n * 100)}%", 14, C.PRIMARY_TEXT, ft.FontWeight.W_600)],
                       alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ft.ProgressBar(value=(self.idx + 1) / n, color=C.PRIMARY_TEXT, bgcolor=C.BORDER, bar_height=6,
                               border_radius=3),
                ft.Container(height=10),
                flip_anim,
                ft.Container(height=10),
                ft.Row([
                    secondary_button("Previous", lambda _: self.step(-1), icon=ft.Icons.ARROW_BACK),
                    primary_button("Hide answer" if self.revealed else "Reveal answer", self.flip,
                                   icon=ft.Icons.VISIBILITY_OFF if self.revealed else ft.Icons.VISIBILITY),
                    primary_button("Next", lambda _: self.step(1), icon=ft.Icons.ARROW_FORWARD),
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ft.Row([txt("Tip: Space = flip · ← / → = previous / next", 12.5, C.SUBTLE)],
                       alignment=ft.MainAxisAlignment.CENTER),
            ],
            spacing=8,
        )

    # ------------------------------------------------------------ quiz mode
    def options_for(self, i: int) -> list[str]:
        if i in self.quiz_options:
            return self.quiz_options[i]
        correct = self.cards[i]["answer"]
        others = [c["answer"] for j, c in enumerate(self.cards) if j != i and c["answer"] != correct]
        random.shuffle(others)
        opts = others[:3]
        for d in DISTRACTORS:
            if len(opts) >= 3:
                break
            opts.append(d)
        opts.append(correct)
        random.shuffle(opts)
        self.quiz_options[i] = opts
        return opts

    def quiz_section(self) -> ft.Control:
        if len(self.cards) < 2:
            return empty_state(ft.Icons.QUIZ_OUTLINED, "Add at least 2 cards to start a quiz",
                               "Quiz options are built from your other answers.",
                               soft_button("Add cards with AI", self.ai_cards, icon=ft.Icons.AUTO_AWESOME))
        n = len(self.cards)
        i = self.quiz_idx % n
        c = self.cards[i]
        answered = self.quiz_answers.get(i)
        score = sum(1 for _, ok in self.quiz_answers.values() if ok)

        def choose(opt: str):
            if i in self.quiz_answers:
                return
            ok = opt == c["answer"]
            self.quiz_answers[i] = (opt, ok)
            self.refresh()
            if len(self.quiz_answers) == n:
                final = sum(1 for _, k in self.quiz_answers.values() if k)
                APP.toast(f"You scored {final} / {n} ({int(final / n * 100)}%).", kind="success",
                          title="Quiz complete 🎉", duration=8)

        def nav(delta: int):
            self.quiz_idx = (self.quiz_idx + delta) % n
            self.refresh()

        def restart(_=None):
            self.quiz_idx = 0
            self.quiz_answers.clear()
            self.quiz_options.clear()
            self.refresh()

        option_rows = []
        for k, opt in enumerate(self.options_for(i)):
            bg, border, color = C.SURFACE, C.BORDER, C.INK
            if answered:
                if opt == c["answer"]:
                    bg, border, color = C.SUCCESS_SOFT, C.SUCCESS, C.SUCCESS
                elif opt == answered[0]:
                    bg, border, color = C.DANGER_SOFT, C.DANGER, C.DANGER
            option_rows.append(ft.Container(
                bgcolor=bg, border=ft.Border.all(1.5, border), border_radius=12, ink=True,
                padding=ft.Padding.symmetric(horizontal=18, vertical=14),
                on_click=lambda _, o=opt: choose(o),
                content=ft.Row([
                    ft.Container(width=30, height=30, border_radius=8, bgcolor=C.PRIMARY_SOFT,
                                 alignment=ft.Alignment.CENTER,
                                 content=txt("ABCD"[k], 14, C.PRIMARY_TEXT, ft.FontWeight.W_700)),
                    txt(opt, 15, color, ft.FontWeight.W_500, expand=True),
                ], spacing=14),
            ))

        feedback = ft.Container()
        if answered:
            ok = answered[1]
            feedback = ft.Container(
                bgcolor=C.SUCCESS_SOFT if ok else C.DANGER_SOFT, border_radius=10, padding=14,
                content=txt("Correct! Great recall." if ok else f"Not quite. Correct answer: {c['answer']}", 14,
                            C.SUCCESS if ok else C.DANGER, ft.FontWeight.W_600),
            )

        return ft.Column(
            [
                ft.Row([txt(f"Question {i + 1} of {n}", 14, C.MUTED),
                        txt(f"Score {score} / {len(self.quiz_answers)}", 14, C.PRIMARY_TEXT, ft.FontWeight.W_700)],
                       alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ft.ProgressBar(value=len(self.quiz_answers) / n, color=C.PRIMARY_TEXT, bgcolor=C.BORDER, bar_height=6,
                               border_radius=3),
                ft.Container(
                    bgcolor=C.SURFACE, border=ft.Border.all(1, C.BORDER), border_radius=16, padding=30,
                    content=ft.Column([
                        ft.Row([ft.Container(content=txt("MULTIPLE CHOICE", 12, C.PRIMARY_TEXT, ft.FontWeight.W_700),
                                             bgcolor=C.PRIMARY_SOFT, border_radius=16,
                                             padding=ft.Padding.symmetric(horizontal=12, vertical=6)),
                                ghost_button("Restart quiz", restart, icon=ft.Icons.RESTART_ALT, height=34)],
                               alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                        txt(c["question"], 22, C.INK, ft.FontWeight.W_700),
                        ft.Column(option_rows, spacing=10),
                        feedback,
                    ], spacing=16),
                ),
                ft.Row([
                    secondary_button("Previous", lambda _: nav(-1), icon=ft.Icons.ARROW_BACK),
                    primary_button("Next question", lambda _: nav(1), icon=ft.Icons.ARROW_FORWARD),
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            ],
            spacing=10,
        )

    # ------------------------------------------------------------ layout
    def render(self) -> None:
        if not self.deck:
            self.body.content = empty_state(ft.Icons.LAYERS_OUTLINED, "No decks yet",
                                            "Create a deck on the Flashcards page first.",
                                            primary_button("Go to Flashcards", lambda _: APP.go("/flashcards")))
            return
        self.body.content = ft.Column(
            [
                ft.Row([
                    segmented([("flashcards", "Flashcards"), ("quiz", "Quiz")], self.mode, self.set_mode, item_w=120),
                    ft.Row([
                        ghost_button("Shuffle", self.shuffle, icon=ft.Icons.SHUFFLE, height=36),
                        ghost_button("Back to decks", lambda _: APP.go("/flashcards"), icon=ft.Icons.ARROW_BACK,
                                     height=36),
                    ], spacing=6),
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ft.Container(height=6),
                txt(self.deck["title"], 24, C.INK, ft.FontWeight.W_700, font_family=DISPLAY_FONT),
                txt(f"{self.deck.get('subject', '')} · {len(self.cards)} cards", 14, C.MUTED),
                ft.Container(height=10),
                self.flashcard_section() if self.mode == "flashcards" else self.quiz_section(),
            ],
            spacing=4,
        )

    def build(self) -> ft.Control:
        actions = []
        if self.deck:
            actions = [
                soft_button("Add with AI", self.ai_cards, icon=ft.Icons.AUTO_AWESOME),
                secondary_button("Edit card", lambda _: self.card_dialog(edit=True), icon=ft.Icons.EDIT_OUTLINED,
                                 disabled=not self.cards),
                primary_button("Add card", lambda _: self.card_dialog(), icon=ft.Icons.ADD),
            ]
        from pages.components import page_header

        header = page_header("Study deck", "Flip cards or test yourself with a quiz", actions)
        self.page.on_keyboard_event = self.on_key
        self.render()
        return ft.Row(
            [
                build_sidebar("flashcards"),
                ft.Container(
                    expand=True, bgcolor=C.BG,
                    content=ft.Column(
                        [header, ft.Column([ft.Container(content=self.body,
                                                         padding=ft.Padding.symmetric(horizontal=48, vertical=24))],
                                           scroll=ft.ScrollMode.AUTO, expand=True)],
                        spacing=0, expand=True,
                    ),
                ),
            ],
            spacing=0,
            expand=True,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
        )


def build(page: ft.Page) -> ft.Control:
    return StudyView(page).build()
