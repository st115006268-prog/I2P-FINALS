"""Google Gemini helpers: chat replies, file analysis and flashcard generation."""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx

from .config import gemini_key
from .math_formatter import format_scientific_text

GEMINI_MODELS = [
    "gemini-flash-latest",
    "gemini-flash-lite-latest",
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash",
]
API_ROOT = "https://generativelanguage.googleapis.com"

VIDEO_EXTS = {
    ".mp4": "video/mp4", ".mov": "video/quicktime", ".avi": "video/x-msvideo",
    ".webm": "video/webm", ".mkv": "video/x-matroska", ".flv": "video/x-flv",
    ".wmv": "video/x-ms-wmv", ".3gp": "video/3gpp", ".m4v": "video/x-m4v",
    ".mpeg": "video/mpeg", ".mpg": "video/mpeg",
}
TEXT_EXTS = {
    ".txt", ".py", ".c", ".cpp", ".h", ".hpp", ".java", ".cs", ".go", ".rs",
    ".js", ".jsx", ".ts", ".tsx", ".html", ".htm", ".css", ".scss", ".json",
    ".xml", ".yaml", ".yml", ".md", ".markdown", ".csv", ".tsv", ".sql",
    ".sh", ".bat", ".ps1", ".r", ".m", ".kt", ".swift", ".dart", ".rb", ".php",
}

KEY_MISSING_MSG = (
    "⚠️ **Gemini API key required**\n\n"
    "Arcadia needs a Google Gemini API key to answer questions and generate flashcards.\n\n"
    "1. Create a free key at **[Google AI Studio](https://aistudio.google.com/app/apikey)**.\n"
    "2. Open **Profile → Settings → AI assistant** (or the 🔑 button in the chat) and paste it.\n"
    "3. Send your question again."
)

# Remembers the last uploaded file per chat so follow-up questions can refer to it.
_chat_attachments: Dict[int, Dict[str, Any]] = {}


def language_rule(language: str) -> str:
    if not language or language == "Auto":
        return "Always answer in the same language the student writes in."
    return f"Always answer in {language}."


def _post_generate(payload: dict, timeout: float = 120.0) -> Tuple[Optional[str], str]:
    """Try each Gemini model in order. Returns (text, error)."""
    key = gemini_key()
    if not key:
        return None, "missing_key"
    last_error = ""
    for model in GEMINI_MODELS:
        url = f"{API_ROOT}/v1beta/models/{model}:generateContent"
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(url, json=payload, headers={"x-goog-api-key": key})
        except Exception as exc:  # network error -> try next model
            last_error = f"{model}: {exc}"
            continue
        if resp.status_code == 200:
            data = resp.json()
            candidates = data.get("candidates") or []
            if candidates and "content" in candidates[0]:
                parts = candidates[0]["content"].get("parts", [])
                text = "".join(p.get("text", "") for p in parts if "text" in p and not p.get("thought"))
                if text.strip():
                    return text.strip(), ""
            last_error = f"{model}: empty response"
        elif resp.status_code in (401, 403):
            return None, "invalid_key"
        else:
            last_error = f"{model}: HTTP {resp.status_code}"
    return None, last_error or "unreachable"


def _upload_file(file_bytes: bytes, filename: str, mime_type: str) -> Optional[str]:
    """Upload big files / videos to the Gemini Files API and wait until they are ACTIVE."""
    key = gemini_key()
    if not key:
        return None
    try:
        with httpx.Client(timeout=180.0) as client:
            r1 = client.post(
                f"{API_ROOT}/upload/v1beta/files",
                headers={
                    "x-goog-api-key": key,
                    "X-Goog-Upload-Protocol": "resumable",
                    "X-Goog-Upload-Command": "start",
                    "X-Goog-Upload-Header-Content-Length": str(len(file_bytes)),
                    "X-Goog-Upload-Header-Content-Type": mime_type,
                    "Content-Type": "application/json",
                },
                json={"file": {"display_name": filename}},
            )
            upload_url = r1.headers.get("X-Goog-Upload-URL")
            if r1.status_code != 200 or not upload_url:
                return None
            r2 = client.post(
                upload_url,
                headers={
                    "X-Goog-Upload-Command": "upload, finalize",
                    "X-Goog-Upload-Offset": "0",
                    "Content-Length": str(len(file_bytes)),
                },
                content=file_bytes,
            )
            if r2.status_code != 200:
                return None
            info = r2.json().get("file", {})
            name, uri, state = info.get("name"), info.get("uri"), info.get("state")
            if state == "PROCESSING" and name:
                for _ in range(75):
                    time.sleep(2.0)
                    cr = client.get(f"{API_ROOT}/v1beta/{name}", headers={"x-goog-api-key": key})
                    if cr.status_code == 200:
                        state = cr.json().get("state")
                        if state == "ACTIVE":
                            return uri
                        if state == "FAILED":
                            return None
                return None
            return uri
    except Exception:
        return None


def _attachment_parts(attachment: Any, chat_id: Optional[int]) -> List[dict]:
    if not attachment:
        cached = _chat_attachments.get(chat_id) if chat_id else None
        if cached:
            return [{"file_data": {"file_uri": cached["file_uri"], "mime_type": cached["mime_type"]}}]
        return []

    filename = getattr(attachment, "filename", None) or "file"
    ext = os.path.splitext(filename)[1].lower()
    mime_type = VIDEO_EXTS.get(ext) or getattr(attachment, "mime_type", None)
    if not mime_type or mime_type == "application/octet-stream":
        mime_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"

    file_bytes: Optional[bytes] = None
    b64 = getattr(attachment, "file_data_base64", None)
    path = getattr(attachment, "file_path", None)
    if b64:
        try:
            file_bytes = base64.b64decode(b64)
        except Exception:
            file_bytes = None
    elif path and os.path.exists(path):
        with open(path, "rb") as f:
            file_bytes = f.read()
    if not file_bytes:
        return []

    if ext in TEXT_EXTS or mime_type.startswith("text/") or mime_type == "application/json":
        text = file_bytes.decode("utf-8", errors="replace")
        return [{"text": f"[Uploaded file: {filename}]\n```{ext.lstrip('.')}\n{text}\n```"}]

    if ext not in VIDEO_EXTS and len(file_bytes) <= 15 * 1024 * 1024:
        return [{"inline_data": {"mime_type": mime_type, "data": base64.b64encode(file_bytes).decode()}}]

    uri = _upload_file(file_bytes, filename, mime_type)
    if uri:
        if chat_id:
            _chat_attachments[chat_id] = {"file_uri": uri, "mime_type": mime_type}
        return [{"file_data": {"file_uri": uri, "mime_type": mime_type}}]
    return []


def _history_to_contents(history: List[Dict[str, Any]]) -> List[dict]:
    """Gemini needs strictly alternating user/model turns that start with the user."""
    contents: List[dict] = []
    for m in history:
        role = "model" if (m.get("sender") or m.get("role")) in ("AI", "assistant", "model") else "user"
        text = (m.get("content") or m.get("text") or "").strip()
        if not text:
            continue
        if not contents:
            if role != "user":
                continue
            contents.append({"role": "user", "parts": [{"text": text}]})
        elif contents[-1]["role"] == role:
            contents[-1]["parts"][0]["text"] += f"\n\n{text}"
        else:
            contents.append({"role": role, "parts": [{"text": text}]})
    return contents


def assistant_reply(
    prompt: str,
    history: Optional[List[Dict[str, Any]]] = None,
    user_info: Optional[Dict[str, Any]] = None,
    attachment: Any = None,
    chat_id: Optional[int] = None,
    language: str = "Auto",
) -> str:
    context = ""
    if user_info:
        bits = [f"Student: {user_info.get('name') or 'Student'}"]
        if user_info.get("major"):
            bits.append(f"Major: {user_info['major']}")
        if user_info.get("school"):
            bits.append(f"School: {user_info['school']}")
        context = " Context: " + ", ".join(bits) + "."

    system = (
        "You are Arcadia, a patient and effective AI study assistant." + context + " "
        "Help students learn deeply, prepare for exams, build study plans and master concepts. "
        "When files, images, documents, code or videos are uploaded, inspect them carefully and explain clearly. "
        "Format answers with clean Markdown (headings, bullet points, code blocks). "
        "The interface cannot render LaTeX, so write formulas with readable Unicode "
        "(e.g. E = mc², v = v₀ + at, ΔΦ_B / Δt, √x, ≤, ≥, →). " + language_rule(language)
    )

    contents = _history_to_contents(history or []) or [{"role": "user", "parts": [{"text": prompt}]}]
    parts = _attachment_parts(attachment, chat_id)
    if parts:
        if contents[-1]["role"] == "user":
            contents[-1]["parts"] = parts + contents[-1]["parts"]
        else:
            contents.append({"role": "user", "parts": parts + [{"text": prompt}]})

    text, error = _post_generate({
        "contents": contents,
        "system_instruction": {"parts": [{"text": system}]},
        "generationConfig": {"temperature": 0.7, "maxOutputTokens": 4096},
    })
    if text:
        return format_scientific_text(text)
    if error == "missing_key":
        return KEY_MISSING_MSG
    if error == "invalid_key":
        return (
            "⚠️ **Gemini API key invalid or revoked**\n\n"
            "Google rejected the key. Keys that were committed to GitHub or pasted into a README are "
            "revoked automatically. Create a new key at **[Google AI Studio](https://aistudio.google.com/app/apikey)** "
            "and save it in **Profile → Settings → AI assistant**."
        )
    return (
        "I couldn't reach Gemini right now, so here is a general study tip instead:\n\n"
        "1. Break the topic into definitions and key ideas.\n"
        "2. Turn them into flashcards (Flashcards → AI flashcards).\n"
        "3. Schedule a focus session in the Study timer.\n\n"
        f"*(Gemini notice: {error})*"
    )


# ---------------------------------------------------------------- flashcards
def _parse_json_list(raw: str) -> List[dict]:
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?", "", raw).strip()
    raw = re.sub(r"```$", "", raw).strip()
    try:
        data = json.loads(raw)
    except ValueError:
        match = re.search(r"\[.*\]", raw, re.S)
        if not match:
            return []
        try:
            data = json.loads(match.group(0))
        except ValueError:
            return []
    if isinstance(data, dict):
        data = data.get("cards") or data.get("flashcards") or []
    cards = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        q = str(item.get("question") or item.get("q") or "").strip()
        a = str(item.get("answer") or item.get("a") or "").strip()
        if q and a:
            cards.append({"question": q, "answer": a})
    return cards


def _offline_flashcards(source: str, count: int) -> List[dict]:
    """Very small rule-based fallback used when Gemini is unavailable."""
    cards: List[dict] = []
    sentences = re.split(r"(?<=[.!?])\s+|\n+", source)
    pattern = re.compile(r"^(.{2,80}?)\s+(is|are|means|refers to|adalah|merupakan|ialah)\s+(.{3,})$", re.I)
    for s in sentences:
        s = s.strip(" -•*\t")
        m = pattern.match(s)
        if m:
            subject, _, rest = m.groups()
            answer = rest.strip().rstrip(".") + "."
            cards.append({"question": f"What is {subject.strip()}?", "answer": answer[:1].upper() + answer[1:]})
        if len(cards) >= count:
            break
    return cards


def generate_flashcards(source: str, count: int = 10, language: str = "Auto") -> Tuple[List[dict], str]:
    """Returns (cards, note). ``note`` explains when the offline fallback was used."""
    count = max(3, min(30, int(count or 10)))
    source = (source or "").strip()
    if not source:
        return [], "Please enter a topic or paste some notes."

    prompt = (
        f"Create exactly {count} high-quality study flashcards from the material below. "
        "If the material is only a topic name, use your own knowledge of that topic. "
        "Each card tests ONE fact or concept. Questions are specific; answers are short (max 2 sentences). "
        "Mix definitions, explanations, examples and 'why/how' questions. "
        f"{language_rule(language)} "
        'Return ONLY a JSON array like [{"question": "...", "answer": "..."}].\n\n'
        f"MATERIAL:\n{source[:30000]}"
    )
    text, error = _post_generate({
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 4096, "responseMimeType": "application/json"},
    })
    if text:
        cards = _parse_json_list(text)
        if cards:
            return cards[:count], ""
    fallback = _offline_flashcards(source, count)
    reason = "Gemini API key missing" if error == "missing_key" else ("Gemini key invalid" if error == "invalid_key" else "Gemini unreachable")
    if fallback:
        return fallback, f"{reason} — created {len(fallback)} cards with the offline helper."
    return [], f"{reason}. Add a Gemini API key in Profile → Settings to generate flashcards with AI."


def suggest_title(source: str) -> str:
    first = (source or "").strip().splitlines()[0] if (source or "").strip() else "AI deck"
    first = re.sub(r"[#*`>]", "", first).strip()
    return (first[:40] + "…") if len(first) > 40 else (first or "AI deck")
