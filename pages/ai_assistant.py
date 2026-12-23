"""AI Assistant page — chat with Gemini, attach files, and act on answers.

New in this version:
* clear icon buttons in the composer (file / image / video / prompt templates / API key)
* per-message actions: copy, regenerate, "make flashcards", edit & resend
* stop button while the AI is answering, clear-chat and delete-chat in the header
"""
from __future__ import annotations

import asyncio
import itertools
import os
from typing import Optional

import flet as ft

from styles import C, WHITE, arcadia_logo
from pages.app import APP
from pages.backend import client, state
from pages.components import (
    confirm, dialog, focus, ghost_button, hover_bg, icon_button, primary_button, text_field, txt,
)
from pages.sidebar import build_sidebar

VIDEO_EXTS = (".mp4", ".mov", ".avi", ".webm", ".mkv", ".m4v", ".wmv", ".3gp", ".mpeg", ".mpg")
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".ogg", ".aac", ".flac")

PROMPT_TEMPLATES = [
    (ft.Icons.SUMMARIZE_OUTLINED, "Summarize", "Summarize the following notes into key points:\n\n"),
    (ft.Icons.CHILD_CARE, "Explain simply", "Explain this concept simply, with an everyday example:\n\n"),
    (ft.Icons.QUIZ_OUTLINED, "Quiz me", "Give me 5 practice questions (with answers at the end) about: "),
    (ft.Icons.CALENDAR_MONTH_OUTLINED, "Study plan", "Make a 7-day study plan for my exam on: "),
    (ft.Icons.COMPARE_ARROWS, "Compare", "Compare and contrast these two concepts in a table: "),
    (ft.Icons.TRANSLATE, "Translate", "Translate to English and explain the key vocabulary:\n\n"),
]


# --------------------------------------------------------------------------
# In-flight AI requests live at module level (not on the page object), because the page is rebuilt every
# time the user switches tabs. This way a running answer is never lost: when the user comes back the chat
# shows the "thinking" bubble again, and when the answer arrives it lands in the right chat (or a toast
# tells the user it is ready if they are on another page).
# --------------------------------------------------------------------------
_INFLIGHT: dict[int, dict] = {}              # chat_id -> {"token": int, "label": str, "user_text": Optional[str]}
_TOKENS = itertools.count(1)
_ACTIVE: Optional["AssistantPage"] = None    # the most recently built assistant page


def clear_inflight() -> None:
    """Discard any tracked in-flight requests (e.g. on logout or account switch)."""
    _INFLIGHT.clear()


def _deliver(chat_id: int, answer: str) -> None:
    """Put a finished answer into chat `chat_id`, wherever the user currently is."""
    page_obj = _ACTIVE
    on_assistant = APP.route == "/ai-assistant" and page_obj is not None
    if on_assistant:
        page_obj.apply_answer(chat_id, answer)
        if page_obj.current.get("chat_id") != chat_id:
            APP.toast("Arcadia finished answering in another chat.", kind="success", title="Answer ready",
                      actions=[("Open chat", lambda cid=chat_id: page_obj.open_chat(cid))], duration=8)
        return

    def open_it() -> None:
        state.CURRENT_CHAT_ID = chat_id
        APP.go("/ai-assistant")

    APP.toast("Your study assistant has finished answering.", kind="success", title="Answer ready",
              actions=[("Open chat", open_it)], duration=10)


def _markdown(value: str) -> ft.Markdown:
    kwargs = dict(
        value=value,
        selectable=True,
        extension_set=ft.MarkdownExtensionSet.GITHUB_WEB,
        on_tap_link=lambda e: APP.page.run_task(APP.open_url, getattr(e, "url", None) or e.data),
    )
    code_theme = getattr(getattr(ft, "MarkdownCodeTheme", None), "ATOM_ONE_DARK", None)
    if code_theme is not None:
        kwargs["code_theme"] = code_theme
    return ft.Markdown(**kwargs)


def open_gemini_key_dialog(on_saved=None) -> None:
    key_field = text_field("Gemini API key", os.environ.get("GEMINI_API_KEY", ""), "Paste your key here",
                           password=True, can_reveal_password=True)

    def save(_):
        val = (key_field.value or "").strip()
        if len(val) < 10:
            key_field.error_text = "That doesn't look like an API key."
            key_field.update()
            return
        try:
            client.api_save_gemini_key(val)
        except Exception as exc:
            key_field.error_text = str(exc)
            key_field.update()
            return
        APP.close_dialog()
        APP.toast("Gemini API key saved. AI features are ready.", kind="success")
        if on_saved:
            on_saved()

    content = ft.Column(
        [
            txt("Arcadia uses Google Gemini for the assistant and AI flashcards. The key is stored only in your "
                "local .env file.", 13, C.MUTED),
            key_field,
            ft.TextButton(content="Get a free key at aistudio.google.com/app/apikey",
                          on_click=lambda _: APP.page.run_task(APP.open_url,
                                                               "https://aistudio.google.com/app/apikey")),
        ],
        spacing=12,
        tight=True,
    )
    APP.show_dialog(dialog("Gemini API key", content,
                           [ghost_button("Cancel", lambda _: APP.close_dialog()), primary_button("Save key", save)],
                           icon=ft.Icons.KEY))


class AssistantPage:
    def __init__(self, page: ft.Page):
        self.page = page
        self.chats: list[dict] = []
        self.current: dict = {}
        self.attached: Optional[dict] = None

        self.chat_list = ft.Column(spacing=2, scroll=ft.ScrollMode.AUTO, expand=True)
        self.title = txt("", 22, C.INK, ft.FontWeight.W_700, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
        self.messages = ft.Column(spacing=18)
        self.empty = self._empty_state()
        self.attachment_box = ft.Container(visible=False, padding=ft.Padding.only(bottom=10))
        self.input = ft.TextField(
            hint_text="Ask Arcadia anything about your notes…  (Enter to send · Shift+Enter for a new line)",
            hint_style=ft.TextStyle(color=C.SUBTLE, size=15),
            text_style=ft.TextStyle(color=C.INK, size=15),
            border=ft.NoInputBorder(),
            content_padding=0,
            dense=True,
            multiline=True,
            min_lines=1,
            max_lines=8,
            shift_enter=True,
            cursor_color=C.PRIMARY,
            on_change=lambda _: self._sync_send_button(),
            on_submit=self.send,
        )
        self.send_icon = ft.Icon(ft.Icons.ARROW_UPWARD_ROUNDED, color=WHITE, size=22)
        self.send_btn = ft.Container(
            width=46, height=46, border_radius=12, bgcolor=C.PRIMARY_DISABLED, alignment=ft.Alignment.CENTER,
            tooltip="Send (Enter)", ink=True, on_click=self._send_or_stop, content=self.send_icon,
        )
        self.conversation = ft.ListView(expand=True, spacing=0, auto_scroll=True,
                                        padding=ft.Padding.symmetric(horizontal=48, vertical=28))
        self.load_chats(select=state.CURRENT_CHAT_ID)
        global _ACTIVE
        _ACTIVE = self

    @property
    def busy(self) -> bool:
        """True while the *current* chat is waiting for an answer."""
        return self.current.get("chat_id") in _INFLIGHT

    @staticmethod
    def _restore_pending(chat: dict) -> None:
        """If an answer for this chat is still being generated, show the thinking bubble again."""
        entry = _INFLIGHT.get(chat.get("chat_id"))
        if not entry:
            return
        msgs = chat.setdefault("messages", [])
        # Remove any stale pending bubbles before restoring the single active one.
        msgs[:] = [m for m in msgs if not m.get("pending")]
        user_text = entry.get("user_text")
        if user_text and not (msgs and msgs[-1].get("role") == "user" and msgs[-1].get("text") == user_text):
            msgs.append({"role": "user", "text": user_text})
        msgs.append({"role": "assistant", "text": entry["label"], "pending": True})

    def apply_answer(self, chat_id: int, answer: str) -> None:
        chat = next((c for c in self.chats if c.get("chat_id") == chat_id), None)
        if chat is None:
            return
        msgs = chat.setdefault("messages", [])
        msgs[:] = [m for m in msgs if not m.get("pending")]
        if not (msgs and msgs[-1].get("role") == "assistant" and msgs[-1].get("text") == answer):
            msgs.append({"role": "assistant", "text": answer})
        if self.current.get("chat_id") == chat_id:
            self.refresh()
        else:
            self._render_chat_list()
            try:
                self.chat_list.update()
            except Exception:
                pass

    # ------------------------------------------------------------ data
    def load_chats(self, select: Optional[int] = None) -> None:
        try:
            self.chats = client.api_get_chats()
        except Exception:
            self.chats = []
        if not self.chats:
            try:
                self.chats = [client.api_create_chat()]
            except Exception:
                self.chats = [{"chat_id": 0, "title": state.DEFAULT_TITLE, "messages": []}]
        for c in self.chats:
            self._restore_pending(c)
        self.current = next((c for c in self.chats if c["chat_id"] == select), self.chats[0])
        state.CURRENT_CHAT_ID = self.current["chat_id"]

    # ------------------------------------------------------------ layout
    def build(self) -> ft.Control:
        header = ft.Container(
            height=88,
            bgcolor=C.SURFACE,
            border=ft.Border.only(bottom=ft.BorderSide(1, C.BORDER)),
            padding=ft.Padding.only(left=40, right=32),
            content=ft.Row(
                [
                    ft.Column([self.title, txt("AI study assistant · powered by Gemini", 13, C.MUTED)],
                              spacing=2, expand=True, alignment=ft.MainAxisAlignment.CENTER),
                    icon_button(ft.Icons.CONTENT_COPY, self._copy_conversation, "Copy whole conversation"),
                    icon_button(ft.Icons.CLEANING_SERVICES_OUTLINED, self._clear_chat, "Clear messages"),
                    icon_button(ft.Icons.DELETE_OUTLINE, lambda _: self._delete_chat(self.current["chat_id"]),
                                "Delete this chat", color=C.DANGER),
                    icon_button(ft.Icons.KEY, lambda _: open_gemini_key_dialog(), "Gemini API key"),
                ],
                spacing=6,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
        )
        main = ft.Column(
            [header, ft.Container(content=self.conversation, expand=True), self._composer()],
            spacing=0,
            expand=True,
        )
        self.render()
        return ft.Row(
            [build_sidebar("assistant", chat_list_control=self.chat_list, on_new_chat=self.new_chat),
             ft.Container(content=main, expand=True, bgcolor=C.BG)],
            spacing=0,
            expand=True,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
        )

    def _empty_state(self) -> ft.Control:
        chips = ft.Row(
            [
                ft.Container(
                    height=42, border_radius=21, bgcolor=C.SURFACE, border=ft.Border.all(1, C.BORDER),
                    padding=ft.Padding.symmetric(horizontal=16), ink=True,
                    on_hover=hover_bg(C.SURFACE, C.SURFACE_HOVER),
                    on_click=lambda _, t=s: self._use_text(t),
                    content=ft.Row([txt(s, 13.5, C.INK)], tight=True),
                )
                for s in state.SUGGESTIONS
            ],
            spacing=10,
            wrap=True,
            alignment=ft.MainAxisAlignment.CENTER,
        )
        return ft.Container(
            padding=ft.Padding.only(top=70),
            content=ft.Column(
                [
                    arcadia_logo(58),
                    ft.Container(height=14),
                    txt("What are you studying?", 26, C.INK, ft.FontWeight.W_700),
                    txt("Ask a question, attach lecture notes or a video, then turn the answer into flashcards.",
                        15, C.MUTED, text_align=ft.TextAlign.CENTER),
                    ft.Container(height=14),
                    chips,
                ],
                spacing=6,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            ),
        )

    def _tool(self, icon, tip: str, on_click, color: Optional[str] = None) -> ft.Container:
        return ft.Container(
            width=40, height=40, border_radius=10, bgcolor=C.CHIP, alignment=ft.Alignment.CENTER,
            tooltip=tip, ink=True, on_click=on_click, on_hover=hover_bg(C.CHIP, C.BORDER),
            content=ft.Icon(icon, size=19, color=color or C.TEXT),
        )

    def _composer(self) -> ft.Control:
        templates = ft.PopupMenuButton(
            icon=ft.Icons.BOLT_OUTLINED,
            tooltip="Prompt templates",
            menu_position=ft.PopupMenuPosition.UNDER,
            items=[
                ft.PopupMenuItem(icon=icon, content=label, on_click=lambda _, t=text: self._use_text(t))
                for icon, label, text in PROMPT_TEMPLATES
            ],
        )
        toolbar = ft.Row(
            [
                self._tool(ft.Icons.ATTACH_FILE, "Attach a file (PDF, doc, code, notes)",
                           lambda e: self.page.run_task(self.pick_file, ft.FilePickerFileType.ANY)),
                self._tool(ft.Icons.IMAGE_OUTLINED, "Attach an image",
                           lambda e: self.page.run_task(self.pick_file, ft.FilePickerFileType.IMAGE)),
                self._tool(ft.Icons.VIDEOCAM_OUTLINED, "Attach a lecture video",
                           lambda e: self.page.run_task(self.pick_file, ft.FilePickerFileType.VIDEO), C.DANGER),
                self._tool(ft.Icons.MIC_NONE, "Attach an audio recording",
                           lambda e: self.page.run_task(self.pick_file, ft.FilePickerFileType.AUDIO)),
                ft.Container(width=40, height=40, border_radius=10, bgcolor=C.CHIP, alignment=ft.Alignment.CENTER,
                             content=templates),
                self._tool(ft.Icons.BACKSPACE_OUTLINED, "Clear the input", self._clear_input),
                ft.Container(expand=True),
                txt("Enter ↵ send", 11.5, C.SUBTLE),
                self.send_btn,
            ],
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
        box = ft.Container(
            bgcolor=C.SURFACE,
            border_radius=16,
            border=ft.Border.all(1, C.BORDER),
            padding=ft.Padding.only(left=18, top=16, right=16, bottom=14),
            shadow=ft.BoxShadow(blur_radius=4, offset=ft.Offset(0, 1), color=C.SHADOW),
            content=ft.Column([self.attachment_box, self.input, ft.Container(height=12), toolbar], spacing=0),
        )
        return ft.Container(
            padding=ft.Padding.only(left=48, right=48, bottom=14, top=4),
            content=ft.Column(
                [box, ft.Row([txt("Arcadia can make mistakes. Check important facts with your course material.",
                                  11.5, C.SUBTLE)], alignment=ft.MainAxisAlignment.CENTER)],
                spacing=10,
            ),
        )

    # ------------------------------------------------------------ rendering
    def render(self) -> None:
        self.title.value = self.current.get("title") or state.DEFAULT_TITLE
        self._render_chat_list()
        msgs = self.current.get("messages", [])
        if msgs:
            last_ai = max((i for i, m in enumerate(msgs) if m["role"] == "assistant"), default=-1)
            self.conversation.controls = [self._bubble(m, i == last_ai) for i, m in enumerate(msgs)]
        else:
            self.conversation.controls = [self.empty]
        self._sync_send_button()

    def _render_chat_list(self) -> None:
        rows = []
        for c in self.chats:
            active = c["chat_id"] == self.current.get("chat_id")
            normal = C.SURFACE_HOVER if active else None
            rows.append(ft.Container(
                height=42,
                border_radius=10,
                bgcolor=normal,
                padding=ft.Padding.only(left=14, right=6),
                ink=True,
                on_hover=None if active else hover_bg(normal, C.SURFACE_HOVER),
                on_click=lambda _, cid=c["chat_id"]: self.open_chat(cid),
                content=ft.Row(
                    [
                        ft.Icon(ft.Icons.CHAT_BUBBLE_OUTLINE, size=17, color=C.PRIMARY if active else C.SUBTLE),
                        txt(c.get("title") or state.DEFAULT_TITLE, 14, C.INK if active else C.MUTED, expand=True,
                            max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                        ft.Container(width=26, height=26, border_radius=6, alignment=ft.Alignment.CENTER,
                                     tooltip="Delete chat", on_click=lambda _, cid=c["chat_id"]: self._delete_chat(cid),
                                     content=ft.Icon(ft.Icons.CLOSE, size=14, color=C.SUBTLE)),
                    ],
                    spacing=10,
                ),
            ))
        self.chat_list.controls = rows

    def _msg_action(self, icon, tip: str, on_click) -> ft.Container:
        return ft.Container(
            height=28, border_radius=8, padding=ft.Padding.symmetric(horizontal=8), ink=True, tooltip=tip,
            on_click=on_click, on_hover=hover_bg(None, C.SURFACE_HOVER),
            content=ft.Row([ft.Icon(icon, size=15, color=C.MUTED), txt(tip, 12, C.MUTED)], spacing=5, tight=True),
        )

    def _bubble(self, msg: dict, is_last_ai: bool) -> ft.Control:
        role, value = msg["role"], msg["text"]
        if msg.get("pending"):
            return ft.Row([
                ft.Container(
                    bgcolor=C.SURFACE, border=ft.Border.all(1, C.BORDER), border_radius=14,
                    padding=ft.Padding.symmetric(horizontal=16, vertical=12),
                    content=ft.Row([ft.ProgressRing(width=16, height=16, stroke_width=2, color=C.PRIMARY),
                                    txt(value, 14, C.MUTED, italic=True)], spacing=10, tight=True),
                )
            ])
        if role == "user":
            long_text = len(value) > 70 or "\n" in value
            bubble = ft.Container(
                bgcolor=C.PRIMARY, border_radius=14, width=620 if long_text else None,
                padding=ft.Padding.symmetric(horizontal=16, vertical=12),
                content=ft.Text(value, size=15, color=WHITE, selectable=True),
            )
            actions = ft.Row([
                self._msg_action(ft.Icons.CONTENT_COPY, "Copy", lambda _, v=value: self.page.run_task(APP.copy, v)),
                self._msg_action(ft.Icons.EDIT_OUTLINED, "Edit & resend", lambda _, v=value: self._use_text(v)),
            ], spacing=2, alignment=ft.MainAxisAlignment.END)
            return ft.Column([ft.Row([bubble], alignment=ft.MainAxisAlignment.END), actions], spacing=4,
                             horizontal_alignment=ft.CrossAxisAlignment.END)

        bubble = ft.Container(
            bgcolor=C.SURFACE, border=ft.Border.all(1, C.BORDER), border_radius=14,
            padding=ft.Padding.symmetric(horizontal=18, vertical=14),
            content=_markdown(value),
        )
        acts = [
            self._msg_action(ft.Icons.CONTENT_COPY, "Copy", lambda _, v=value: self.page.run_task(APP.copy, v)),
            self._msg_action(ft.Icons.STYLE_OUTLINED, "Make flashcards", lambda _, v=value: self._make_flashcards(v)),
            self._msg_action(ft.Icons.EVENT_NOTE_OUTLINED, "Add to planner", lambda _, v=value: self._add_to_planner(v)),
        ]
        if is_last_ai and any(m["role"] == "user" for m in self.current.get("messages", [])):
            acts.append(self._msg_action(ft.Icons.REFRESH, "Regenerate", lambda _: self.page.run_task(self.regenerate)))
        return ft.Column([
            ft.Row([arcadia_logo(28), txt("Arcadia", 13, C.MUTED, ft.FontWeight.W_600)], spacing=8),
            bubble,
            ft.Row(acts, spacing=2),
        ], spacing=6)

    def _sync_send_button(self) -> None:
        has = bool((self.input.value or "").strip()) or self.attached is not None
        if self.busy:
            self.send_btn.bgcolor = C.DANGER
            self.send_icon.icon = ft.Icons.STOP_ROUNDED
            self.send_btn.tooltip = "Stop generating"
        else:
            self.send_btn.bgcolor = C.PRIMARY if has else C.PRIMARY_DISABLED
            self.send_icon.icon = ft.Icons.ARROW_UPWARD_ROUNDED
            self.send_btn.tooltip = "Send (Enter)"
        try:
            self.send_btn.update()
        except Exception:
            pass

    def refresh(self) -> None:
        self.render()
        try:
            self.page.update()
        except Exception:
            pass

    # ------------------------------------------------------------ attachments
    async def pick_file(self, file_type) -> None:
        try:
            files = await APP.file_picker().pick_files(
                dialog_title="Choose a study file for Arcadia", allow_multiple=False, file_type=file_type)
        except Exception as exc:
            APP.toast(f"Could not open the file picker: {exc}", kind="error")
            return
        if not files:
            return
        f = files[0]
        if not getattr(f, "path", None):
            APP.toast("This file can't be read from disk.", kind="error")
            return
        self.attached = {"name": f.name, "path": f.path, "size": f.size or 0}
        self._render_attachment()
        self._sync_send_button()

    def _render_attachment(self) -> None:
        if not self.attached:
            self.attachment_box.visible = False
            self.attachment_box.content = None
        else:
            name = self.attached["name"]
            ext = os.path.splitext(name)[1].lower()
            icon = (ft.Icons.VIDEOCAM if ext in VIDEO_EXTS else ft.Icons.IMAGE if ext in IMAGE_EXTS
                    else ft.Icons.AUDIOTRACK if ext in AUDIO_EXTS else ft.Icons.DESCRIPTION)
            size = self.attached.get("size", 0)
            size_s = f"{size / 1024 / 1024:.1f} MB" if size > 1024 * 1024 else f"{size / 1024:.0f} KB"
            self.attachment_box.content = ft.Row([ft.Container(
                bgcolor=C.PRIMARY_SOFT, border_radius=8, padding=ft.Padding.symmetric(horizontal=12, vertical=6),
                content=ft.Row([
                    ft.Icon(icon, size=16, color=C.PRIMARY),
                    txt(name, 13, C.INK, ft.FontWeight.W_600),
                    txt(f"({size_s})", 12, C.MUTED),
                    ft.Container(content=ft.Icon(ft.Icons.CLOSE, size=14, color=C.MUTED), tooltip="Remove file",
                                 on_click=self._remove_attachment, padding=2, border_radius=4),
                ], spacing=8, tight=True),
            )])
            self.attachment_box.visible = True
        try:
            self.attachment_box.update()
        except Exception:
            pass

    def _remove_attachment(self, _=None) -> None:
        self.attached = None
        self._render_attachment()
        self._sync_send_button()

    # ------------------------------------------------------------ actions
    def _use_text(self, value: str) -> None:
        self.input.value = value
        self._sync_send_button()
        try:
            self.input.update()
        except Exception:
            pass
        focus(self.input)

    def _clear_input(self, _=None) -> None:
        self.input.value = ""
        self._remove_attachment()
        try:
            self.input.update()
        except Exception:
            pass

    def new_chat(self, _=None) -> None:
        try:
            chat = client.api_create_chat()
        except Exception as exc:
            APP.toast(str(exc), kind="error")
            return
        self.chats.insert(0, chat)
        self.current = chat
        state.CURRENT_CHAT_ID = chat["chat_id"]
        self.refresh()

    def open_chat(self, chat_id: int) -> None:
        self.current = next((c for c in self.chats if c["chat_id"] == chat_id), self.current)
        state.CURRENT_CHAT_ID = self.current["chat_id"]
        self.refresh()

    def _delete_chat(self, chat_id: int) -> None:
        def do():
            _INFLIGHT.pop(chat_id, None)
            try:
                client.api_delete_chat(chat_id)
            except Exception as exc:
                APP.toast(str(exc), kind="error")
                return
            self.load_chats(select=None if chat_id == self.current.get("chat_id") else self.current.get("chat_id"))
            self.refresh()

        confirm("Delete chat?", "This conversation will be removed permanently.", "Delete", do)

    def _clear_chat(self, _=None) -> None:
        def do():
            chat_id = self.current["chat_id"]
            _INFLIGHT.pop(chat_id, None)
            try:
                client.api_clear_chat(chat_id)
            except Exception as exc:
                APP.toast(str(exc), kind="error")
                return
            self.current["messages"] = []
            self.current["title"] = state.DEFAULT_TITLE
            self.refresh()

        confirm("Clear messages?", "All messages in this chat will be deleted.", "Clear", do)

    def _copy_conversation(self, _=None) -> None:
        lines = [("You: " if m["role"] == "user" else "Arcadia: ") + m["text"]
                 for m in self.current.get("messages", []) if not m.get("pending")]
        if not lines:
            APP.toast("Nothing to copy yet.", kind="info", duration=2)
            return
        self.page.run_task(APP.copy, "\n\n".join(lines))

    def _make_flashcards(self, text: str) -> None:
        from pages.flashcards import open_ai_deck_dialog

        open_ai_deck_dialog(source=text, title=self.current.get("title", ""))

    def _add_to_planner(self, text: str) -> None:
        from pages.study_planner import open_task_dialog

        first = next((ln.strip(" #*-•") for ln in text.splitlines() if ln.strip(" #*-•")), "Study session")
        open_task_dialog(title=first[:60], notes=text[:1500])

    def _send_or_stop(self, e=None) -> None:
        if self.busy:
            _INFLIGHT.pop(self.current.get("chat_id"), None)  # ignore the pending answer when it arrives
            msgs = self.current.get("messages", [])
            msgs[:] = [m for m in msgs if not m.get("pending")]
            msgs.append({"role": "assistant", "text": "_Stopped._"})
            self.refresh()
            return
        self.page.run_task(self.send)

    async def send(self, e=None) -> None:
        if self.busy:
            return
        value = (self.input.value or "").strip()
        att = self.attached
        if not value and not att:
            return
        display = value
        if att:
            is_video = os.path.splitext(att["name"])[1].lower() in VIDEO_EXTS
            tag = "📹 **Attached Video:**" if is_video else "📎 **Attached File:**"
            if not value:
                value = ("Please analyze this lecture video and summarize the key concepts." if is_video
                         else "Please analyze and summarize this attached file.")
            display = f"{tag} `{att['name']}`\n\n{value}"

        self.input.value = ""
        self.attached = None
        self._render_attachment()

        # Bind this request strictly to the chat that initiated it (never rely on self.current after await).
        target_chat = self.current
        target_chat_id = target_chat["chat_id"]
        msgs = target_chat.setdefault("messages", [])
        if not msgs or target_chat.get("title") in (None, "", state.DEFAULT_TITLE):
            target_chat["title"] = (att["name"] if att else value)[:40]
        msgs[:] = [m for m in msgs if not m.get("pending")]
        pending_label = "Arcadia is thinking…" if not att else "Reading your file…"
        msgs.append({"role": "user", "text": display})
        msgs.append({"role": "assistant", "text": pending_label, "pending": True})

        token = next(_TOKENS)
        _INFLIGHT[target_chat_id] = {"token": token, "label": pending_label, "user_text": display}
        self.refresh()

        try:
            data = await asyncio.to_thread(client.api_ask, target_chat_id, display, att)
            answer = data.get("answer", "")
            new_id = data.get("chat_id")
            if new_id and new_id != target_chat_id:
                # A brand-new chat was created by the backend — move tracking to the real chat_id.
                entry = _INFLIGHT.pop(target_chat_id, None)
                if entry and entry["token"] == token:
                    _INFLIGHT[new_id] = entry
                target_chat["chat_id"] = new_id
                if self.current is target_chat:
                    state.CURRENT_CHAT_ID = new_id
                target_chat_id = new_id
        except Exception as exc:
            answer = f"⚠️ Error: {exc}"

        entry = _INFLIGHT.get(target_chat_id)
        if not entry or entry["token"] != token:
            return  # stopped or deleted by the user
        _INFLIGHT.pop(target_chat_id, None)
        _deliver(target_chat_id, answer)

    async def regenerate(self) -> None:
        if self.busy:
            return
        target_chat = self.current
        target_chat_id = target_chat["chat_id"]
        msgs = target_chat.get("messages", [])
        msgs[:] = [m for m in msgs if not m.get("pending")]
        if msgs and msgs[-1]["role"] == "assistant":
            msgs.pop()
        msgs.append({"role": "assistant", "text": "Writing a new answer…", "pending": True})
        token = next(_TOKENS)
        _INFLIGHT[target_chat_id] = {"token": token, "label": "Writing a new answer…", "user_text": None}
        self.refresh()
        try:
            answer = (await asyncio.to_thread(client.api_regenerate, target_chat_id)).get("answer", "")
        except Exception as exc:
            answer = f"⚠️ Error: {exc}"
        entry = _INFLIGHT.get(target_chat_id)
        if not entry or entry["token"] != token:
            return
        _INFLIGHT.pop(target_chat_id, None)
        _deliver(target_chat_id, answer)


def build(page: ft.Page) -> ft.Control:
    return AssistantPage(page).build()
