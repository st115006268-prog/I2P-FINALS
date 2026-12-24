"""Flashcards page — decks, AI-generated decks and the quiz launcher."""
from __future__ import annotations

import asyncio
from typing import Callable, Optional

import flet as ft

from styles import C, DISPLAY_FONT, WHITE, card_fan
from pages.app import APP
from pages.backend import client, state
from pages.components import (
    card, confirm, danger_button, dialog, dropdown, empty_state, ghost_button, icon_button, page_header,
    primary_button, secondary_button, segmented, soft_button, text_field, txt,
)
from pages.sidebar import build_sidebar

ACCENTS = ["#C1121F", "#3A5585", "#D98E04", "#2F7D5B", "#7A4E9E", "#1E8FC4", "#C2571A", "#5A6580"]


# ---------------------------------------------------------------- AI flashcards dialog (also used by the chat)
def open_ai_deck_dialog(source: str = "", title: str = "", deck_id: Optional[int] = None,
                        on_done: Optional[Callable[[dict], None]] = None) -> None:
    """Generate flashcards with Gemini from a topic or pasted notes."""
    source_f = text_field("Topic or notes", source, "e.g. “Photosynthesis” or paste your lecture notes…",
                          multiline=True, min_lines=5, max_lines=10)
    title_f = text_field("Deck title (optional)", title[:60], "Leave empty to name it automatically", expand=True)
    subject_f = text_field("Subject (optional)", "", "e.g. Biology", expand=True)
    count_dd = dropdown("Number of cards", "10", [(str(n), f"{n} cards") for n in (5, 8, 10, 15, 20, 30)],
                        width=150)
    status = txt("", 13, C.MUTED)
    progress = ft.ProgressBar(visible=False, color=C.PRIMARY_TEXT, bgcolor=C.BORDER)
    st = {"busy": False}

    async def generate(_):
        if st["busy"]:
            return
        text = (source_f.value or "").strip()
        if not text:
            source_f.error_text = "Type a topic or paste some notes first."
            source_f.update()
            return
        st["busy"] = True
        source_f.error_text = None
        progress.visible = True
        status.value = "Gemini is writing your flashcards…"
        APP.page.update()
        try:
            result = await asyncio.to_thread(
                client.api_ai_generate_deck, text, int(count_dd.value or 10),
                (title_f.value or "").strip(), (subject_f.value or "").strip(), deck_id,
            )
        except Exception as exc:
            st["busy"] = False
            progress.visible = False
            status.value = f"⚠️ {exc}"
            status.color = C.DANGER
            APP.page.update()
            return
        APP.close_dialog()
        state.CURRENT_DECK_ID = result["deck_id"]
        msg = f"Created {result['created']} flashcards."
        if result.get("note"):
            APP.toast(result["note"], kind="warning", title=msg, duration=8)
        else:
            APP.toast(msg, kind="success", title="AI flashcards ready",
                      actions=[("Study now", lambda: APP.go("/studyview"))])
        if on_done:
            on_done(result)
        else:
            APP.reload() if APP.route in ("/flashcards", "/studyview") else None

    hint = "Cards will be added to the current deck." if deck_id else "A new deck will be created."
    content = ft.Column(
        [
            txt("Paste notes, a chapter summary or just a topic. " + hint, 13, C.MUTED),
            source_f,
            ft.Row([title_f, subject_f], spacing=10),
            count_dd,
            progress,
            status,
        ],
        spacing=12,
        tight=True,
        scroll=ft.ScrollMode.AUTO,
    )
    APP.show_dialog(dialog("Generate flashcards with AI", content,
                           [ghost_button("Cancel", lambda _: APP.close_dialog()),
                            primary_button("Generate", generate, icon=ft.Icons.AUTO_AWESOME)],
                           width=560, icon=ft.Icons.AUTO_AWESOME))


# ---------------------------------------------------------------- page
class FlashcardsPage:
    def __init__(self, page: ft.Page):
        self.page = page
        self.tab = "decks"
        self.query = ""
        self.decks: list[dict] = []
        self.body = ft.Column(spacing=0)
        self.reload_decks()

    def reload_decks(self) -> None:
        try:
            self.decks = client.api_get_decks()
        except Exception as exc:
            self.decks = []
            APP.toast(str(exc), kind="error")

    def study(self, deck_id: int, mode: str = "flashcards") -> None:
        state.CURRENT_DECK_ID = deck_id
        state.CURRENT_STUDY_MODE = mode
        APP.go("/studyview")

    def refresh(self) -> None:
        self.render()
        try:
            self.page.update()
        except Exception:
            pass

    # ------------------------------------------------------------ dialogs
    def new_deck_dialog(self, _=None) -> None:
        title_f = text_field("Deck title", "", "e.g. Calculus II", autofocus=True)
        subj_f = text_field("Subject", "", "e.g. Mathematics")
        q_f = text_field("First card — question (optional)", "")
        a_f = text_field("First card — answer (optional)", "")
        accent = {"value": ACCENTS[len(self.decks) % len(ACCENTS)]}
        swatches = ft.Row(spacing=8)

        def draw_swatches():
            swatches.controls = [
                ft.Container(width=26, height=26, border_radius=13, bgcolor=col, ink=True,
                             border=ft.Border.all(3, C.INK) if col == accent["value"] else None,
                             on_click=lambda _, c=col: pick(c))
                for col in ACCENTS
            ]

        def pick(col):
            accent["value"] = col
            draw_swatches()
            swatches.update()

        draw_swatches()

        def save(_):
            t = (title_f.value or "").strip()
            if not t:
                title_f.error_text = "Please enter a deck title"
                title_f.update()
                return
            try:
                created = client.api_create_deck(t, (subj_f.value or "").strip() or "General Study", accent["value"])
                q, a = (q_f.value or "").strip(), (a_f.value or "").strip()
                if q and a:
                    client.api_add_flashcard(created["deck_id"], q, a)
            except Exception as exc:
                APP.toast(str(exc), kind="error")
                return
            state.CURRENT_DECK_ID = created["deck_id"]
            APP.close_dialog()
            self.reload_decks()
            self.refresh()
            APP.toast(f"Deck “{t}” created.", kind="success")

        APP.show_dialog(dialog(
            "Create new deck",
            ft.Column([title_f, subj_f, txt("Colour", 12.5, C.MUTED), swatches, q_f, a_f], spacing=12, tight=True),
            [ghost_button("Cancel", lambda _: APP.close_dialog()), primary_button("Create deck", save)],
            icon=ft.Icons.LAYERS_OUTLINED,
        ))

    def edit_deck_dialog(self, deck: dict) -> None:
        did = deck["deck_id"]
        title_f = text_field("Deck title", deck.get("title", ""), expand=True)
        subj_f = text_field("Subject", deck.get("subject", ""), expand=True)
        try:
            cards_data = client.api_get_deck_cards(did)
        except Exception:
            cards_data = []
        rows: list[dict] = [
            {"card_id": c["card_id"], "q": text_field("Question", c["question"], multiline=True),
             "a": text_field("Answer", c["answer"], multiline=True), "deleted": False}
            for c in cards_data
        ]
        cards_col = ft.Column(spacing=10, scroll=ft.ScrollMode.AUTO, height=300)

        def draw():
            items = []
            for i, r in enumerate([r for r in rows if not r["deleted"]]):
                items.append(ft.Container(
                    bgcolor=C.SURFACE_2, border=ft.Border.all(1, C.BORDER), border_radius=10, padding=10,
                    content=ft.Column([
                        ft.Row([txt(f"Card {i + 1}", 12, C.PRIMARY_TEXT, ft.FontWeight.W_700),
                                icon_button(ft.Icons.DELETE_OUTLINE, lambda _, rr=r: remove(rr), "Delete card",
                                            color=C.DANGER, size=30)],
                               alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                        r["q"], r["a"],
                    ], spacing=8),
                ))
            cards_col.controls = items or [txt("No cards yet — add one below.", 13, C.MUTED)]

        def remove(r):
            r["deleted"] = True
            draw()
            cards_col.update()

        def add_row(_=None):
            rows.append({"card_id": None, "q": text_field("Question", "", multiline=True),
                         "a": text_field("Answer", "", multiline=True), "deleted": False})
            draw()
            cards_col.update()

        draw()

        def save(_):
            try:
                for r in rows:
                    q, a = (r["q"].value or "").strip(), (r["a"].value or "").strip()
                    if r["deleted"]:
                        if r["card_id"]:
                            client.api_delete_flashcard(r["card_id"])
                    elif q and a:
                        if r["card_id"]:
                            client.api_update_flashcard(r["card_id"], question=q, answer=a)
                        else:
                            client.api_add_flashcard(did, q, a)
                client.api_update_deck(did, title=(title_f.value or "").strip() or deck["title"],
                                       subject=(subj_f.value or "").strip() or deck["subject"])
            except Exception as exc:
                APP.toast(str(exc), kind="error")
                return
            APP.close_dialog()
            self.reload_decks()
            self.refresh()
            APP.toast("Deck saved.", kind="success")

        def delete_deck(_):
            APP.close_dialog()

            def do():
                client.api_delete_deck(did)
                self.reload_decks()
                self.refresh()
                APP.toast("Deck deleted.", kind="success")

            confirm("Delete deck?", f"“{deck['title']}” and all its cards will be deleted.", "Delete deck", do)

        def ai_more(_):
            APP.close_dialog()
            open_ai_deck_dialog(source=deck.get("title", ""), deck_id=did,
                                on_done=lambda _r: (self.reload_decks(), self.refresh()))

        content = ft.Column(
            [
                ft.Row([title_f, subj_f], spacing=10),
                ft.Row([txt("Cards", 14, C.INK, ft.FontWeight.W_600),
                        ft.Row([soft_button("Add with AI", ai_more, icon=ft.Icons.AUTO_AWESOME, height=34),
                                secondary_button("Add card", add_row, icon=ft.Icons.ADD, height=34)], spacing=8)],
                       alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                cards_col,
            ],
            spacing=12,
            tight=True,
        )
        APP.show_dialog(dialog(
            f"Edit deck · {deck.get('title', '')}", content,
            [danger_button("Delete deck", delete_deck, icon=ft.Icons.DELETE_OUTLINE), ft.Container(expand=True),
             ghost_button("Cancel", lambda _: APP.close_dialog()), primary_button("Save changes", save)],
            width=600, icon=ft.Icons.EDIT_OUTLINED,
        ))

    # ------------------------------------------------------------ widgets
    def deck_card(self, d: dict) -> ft.Container:
        n = int(d.get("card_count", 0))
        prog = float(d.get("progress", 0.0))
        pos = "No cards yet" if n == 0 else f"Card {min(d.get('last_card_idx', 0) + 1, n)} of {n} · {int(prog * 100)}%"
        body = ft.Column(
                [
                    ft.Row([txt(pos, 11.5, C.MUTED, ft.FontWeight.W_500)],
                           alignment=ft.MainAxisAlignment.START),
                    ft.Container(height=6),
                    txt(d["title"], 19, C.INK, ft.FontWeight.W_700, font_family=DISPLAY_FONT, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    txt(d.get("subtitle", ""), 13, C.MUTED, max_lines=2),
                    ft.Container(height=8),
                    ft.ProgressBar(value=prog, color=d.get("accent", C.PRIMARY), bgcolor=C.BORDER, bar_height=6,
                                   border_radius=3),
                    ft.Container(expand=True),
                    ft.Row([
                        primary_button("Study", lambda _, i=d["deck_id"]: self.study(i), height=36),
                        secondary_button("Quiz", lambda _, i=d["deck_id"]: self.study(i, "quiz"), height=36),
                        icon_button(ft.Icons.EDIT_OUTLINED, lambda _, dd=d: self.edit_deck_dialog(dd), "Edit deck"),
                        icon_button(ft.Icons.AUTO_AWESOME, lambda _, dd=d: open_ai_deck_dialog(
                            source=dd["title"], deck_id=dd["deck_id"],
                            on_done=lambda _r: (self.reload_decks(), self.refresh())), "Add cards with AI",
                            color=C.PRIMARY_TEXT),
                    ], spacing=8),
                ],
                spacing=2,
            )
        # A deck looks like the book in the logo: its colour is the spine.
        return card(
            ft.Row([ft.Container(width=12, bgcolor=d.get("accent", C.PRIMARY)),
                    ft.Container(content=body, expand=True, padding=ft.Padding.only(left=20, top=22, right=20, bottom=20))],
                   spacing=0, vertical_alignment=ft.CrossAxisAlignment.STRETCH),
            padding=0,
            radius=14,
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
            expand=True,
            height=236,
        )

    def create_card(self) -> ft.Container:
        def tile(icon, label, sub, on_click, bg):
            return ft.Container(
                expand=True, border_radius=12, bgcolor=bg, ink=True, on_click=on_click, padding=14,
                content=ft.Column([ft.Icon(icon, color=C.PRIMARY_TEXT, size=22), txt(label, 14, C.PRIMARY_TEXT,
                                   ft.FontWeight.W_700), txt(sub, 11.5, C.MUTED)], spacing=4,
                                  horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                                  alignment=ft.MainAxisAlignment.CENTER),
            )
        return ft.Container(
            expand=True, height=236, border_radius=16, border=ft.Border.all(1.5, C.PRIMARY_BORDER),
            bgcolor=C.PRIMARY_FAINT, padding=12,
            content=ft.Column([
                tile(ft.Icons.AUTO_AWESOME, "Generate with AI", "From a topic or your notes",
                     lambda _: open_ai_deck_dialog(), C.PRIMARY_SOFT),
                tile(ft.Icons.ADD, "Create manually", "Write your own cards", self.new_deck_dialog, None),
            ], spacing=10, horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
        )

    def hero(self) -> ft.Container:
        deck = next((d for d in self.decks if d["deck_id"] == state.CURRENT_DECK_ID), self.decks[0] if self.decks
                    else None)
        if not deck:
            sub, title, label = ("Start with AI: type any topic and get a ready-made deck",
                                 "No flashcard decks yet", "Generate with AI")
            action = lambda _: open_ai_deck_dialog()
        elif deck["card_count"] == 0:
            sub, title, label = ("This deck is empty", deck["title"], "Add cards with AI")
            action = lambda _, i=deck["deck_id"], t=deck["title"]: open_ai_deck_dialog(source=t, deck_id=i)
        else:
            n = deck["card_count"]
            sub = (f"Continue studying · card {min(deck['last_card_idx'] + 1, n)} of {n} "
                   f"({int(deck['progress'] * 100)}% complete)")
            title, label = f"{deck['title']} · {n} cards", "Continue studying"
            action = lambda _, i=deck["deck_id"]: self.study(i)
        return ft.Container(
            bgcolor=C.HERO_BG, border_radius=18, padding=ft.Padding.symmetric(horizontal=32, vertical=26),
            content=ft.Row(
                [
                    ft.Column([txt(sub, 13, C.HERO_SUB), txt(title, 24, C.HERO_TEXT, ft.FontWeight.W_700, font_family=DISPLAY_FONT)],
                              spacing=6, expand=True),
                    card_fan(62),
                    ft.Container(width=14),
                    ft.Container(content=txt(label, 14, C.HERO_BG if C.MODE == "light" else WHITE,
                                             ft.FontWeight.W_700),
                                 bgcolor=C.MINT_BTN, border_radius=10, ink=True, on_click=action,
                                 padding=ft.Padding.symmetric(horizontal=22, vertical=14)),
                ],
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
        )

    def render(self) -> None:
        q = self.query.strip().lower()
        decks = [d for d in self.decks if not q or q in d["title"].lower() or q in d.get("subject", "").lower()]
        tabs = segmented([("decks", "Flashcards"), ("quiz", "Quiz")], self.tab, self._set_tab, item_w=130)

        if self.tab == "decks":
            cards = [self.deck_card(d) for d in decks] + [self.create_card()]
            rows = []
            for i in range(0, len(cards), 3):
                chunk = cards[i:i + 3]
                while len(chunk) < 3:
                    chunk.append(ft.Container(expand=True))
                rows.append(ft.Row(chunk, spacing=20))
            section = ft.Column([
                self.hero(),
                ft.Container(height=24),
                ft.Row([txt("My decks", 20, C.INK, ft.FontWeight.W_700),
                        txt(f"{len(decks)} deck{'s' if len(decks) != 1 else ''}", 14, C.MUTED)],
                       alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ft.Container(height=14),
                ft.Column(rows, spacing=20),
            ], spacing=0)
        else:
            items = []
            for d in decks:
                items.append(ft.Container(
                    bgcolor=C.SURFACE, border=ft.Border.all(1, C.BORDER), border_radius=12,
                    padding=ft.Padding.symmetric(horizontal=20, vertical=14),
                    content=ft.Row([
                        ft.Column([txt(d["title"], 16, C.INK, ft.FontWeight.W_700), txt(d["subtitle"], 13, C.MUTED)],
                                  spacing=3, expand=True),
                        primary_button("Start quiz", lambda _, i=d["deck_id"]: self.study(i, "quiz"),
                                       icon=ft.Icons.QUIZ_OUTLINED, height=38,
                                       disabled=d["card_count"] < 2),
                    ]),
                ))
            section = card(ft.Column([
                txt("Practice quizzes", 20, C.INK, ft.FontWeight.W_700),
                txt("Multiple-choice questions built from your cards (needs at least 2 cards).", 13.5, C.MUTED),
                ft.Container(height=6),
                ft.Column(items, spacing=10) if items else empty_state(
                    ft.Icons.QUIZ_OUTLINED, "No decks yet", "Create a deck to start quizzing."),
            ], spacing=6), padding=28)

        self.body.controls = [ft.Container(
            padding=ft.Padding.symmetric(horizontal=36, vertical=24),
            content=ft.Column([tabs, ft.Container(height=20), section], spacing=0),
        )]

    def _set_tab(self, tab: str) -> None:
        self.tab = tab
        self.refresh()

    def _on_search(self, e) -> None:
        self.query = e.control.value or ""
        self.refresh()

    def build(self) -> ft.Control:
        search = text_field("", "", "Search decks", prefix_icon=ft.Icons.SEARCH, width=240, on_change=self._on_search)
        header = page_header("Flashcards", "Your decks and quizzes", [
            search,
            soft_button("AI flashcards", lambda _: open_ai_deck_dialog(), icon=ft.Icons.AUTO_AWESOME),
            primary_button("New deck", self.new_deck_dialog, icon=ft.Icons.ADD),
        ])
        self.render()
        return ft.Row(
            [
                build_sidebar("flashcards"),
                ft.Container(
                    expand=True, bgcolor=C.BG,
                    content=ft.Column([header, ft.Column([self.body], scroll=ft.ScrollMode.AUTO, expand=True)],
                                      spacing=0, expand=True),
                ),
            ],
            spacing=0,
            expand=True,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
        )


def build(page: ft.Page) -> ft.Control:
    return FlashcardsPage(page).build()
