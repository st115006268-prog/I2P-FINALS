# Arcadia — AI Study Companion (Python + Flet 1.0)

Arcadia is a desktop study app built with **Python**, **Flet 1.0+**, and **FastAPI**. It combines an AI study assistant, AI-generated flashcards & quizzes, a 24-hour study planner with two-way Google Calendar & Google Tasks sync, a global Pomodoro study timer, and background study reminders.

## Features

| Area | Details |
| --- | --- |
| **Accounts & Sign-in** | Local **username + password** sign-up and login stored in SQLite (PBKDF2-SHA256 hashed passwords) with automatic session restore (`database/.session.json`). Existing email-style accounts (e.g. `user@gmail.com`) continue to work as usernames. |
| **AI Study Assistant** | Gemini-powered study chat supporting file, image, video, and audio attachments, prompt templates, Stop button, LaTeX → Unicode math formatting, and configurable answer language (`Auto`, `English`, `Bahasa Indonesia`, `中文`). Includes per-message **Copy**, **Make flashcards**, **Add to planner**, **Regenerate**, and **Edit & resend**, plus conversation copy/clear/delete. |
| **Flashcards & Quizzes** | Create decks manually or generate cards with Gemini from a topic or pasted notes (into a new or existing deck). Study with animated flip cards (`Space` to flip, `←`/`→` to navigate) or take auto-generated multiple-choice **Quizzes**. |
| **Study Planner** | Responsive **To-do** list (`Today`, `Upcoming`, `Done`) paired with a full 24-hour **Day / Week / Month** calendar (00:00–24:00) featuring a live current-time line, dedicated **All-day** banner row, multi-day event spans, and overlapping event layout. Task dialog supports start & end dates, **All-day event** toggle, 5-minute start/end pickers, quick duration chips, categories, notes, completion status, and 1-click **Focus on this** timer launch. |
| **Google Calendar & Tasks Sync** | Two-way sync with **Google Calendar** (timed, all-day, and multi-day events) and **Google Tasks** across all task lists. Connect via the 2-step **Google Account & Calendar Sync** dialog (paste OAuth credentials or import `client_secret.json`). Auto-syncs on planner open, after edits/deletes, and every 45 seconds in the background. Note: Google's Tasks API v1 only exposes due dates (not clock times); if you assign a specific time to an imported Google Task inside Arcadia, Arcadia preserves it across future syncs. |
| **Study Timer** | Responsive Pomodoro timer with configurable Focus, Short break, Long break, cycle length, auto-start breaks/focus, session label (or pick from today's planner), and 4 alert sounds (`Chime`, `Bell`, `Digital beeps`, `Soft`) with volume control. Runs globally with a draggable, collapsible floating **mini timer** and live countdown in the window title. |
| **Study Reminders** | Background reminder loop showing toast notifications (with sound and quick **Start focus timer** / **Open planner** actions) before upcoming timed planner tasks. |
| **Profile & Settings** | **Overview** tab (profile card, active decks, monthly task completion, personal info) and **Settings** tab (Light/Dark theme, 6 Google variable fonts + System default with bundled **Bitter** display headlines, timer & sound preferences, reminder lead time, Google Account & Calendar sync, Gemini API key, AI answer language, and account actions). |

## Project Structure

```text
ARCADIA.py              # Entry point: app shell, router, floating mini timer, toasts, background loops
backend_fastapi.py      # FastAPI REST backend (also called in-process when the server isn't running)
run.bat                 # Windows one-click launcher (creates venv, installs dependencies, starts app)
requirements.txt        # Python dependencies
.env.example            # Template for .env (Gemini API key & optional Google OAuth credentials)
assets/
  logo.png              # App icon & brand mark
  fonts/                # Bundled Bitter display font (works offline)
  sounds/               # Timer & reminder alert sounds (.wav)
  suits/                # Decorative card suit SVGs
database/
  my_database.db        # SQLite database (created & migrated automatically on startup)
core/
  config.py             # .env loading, paths, and configuration helpers
  db.py                 # SQLite schema, automatic migrations, and default user settings
  ai.py                 # Google Gemini integration (chat, attachments, flashcard generation)
  google.py             # Desktop OAuth 2.0 (PKCE loopback) + Google Calendar & Tasks REST helpers
  math_formatter.py     # LaTeX → readable Unicode formatter for AI answers
styles/
  theme.py              # Light & dark palettes (C.PRIMARY, C.SURFACE, task category colors, …)
  fonts.py              # Variable font registry (Inter, Plus Jakarta Sans, Nunito, Outfit, Lexend, DM Sans)
  page_styles.py        # Brand logo, card shadows, decorative fan
pages/
  app.py                # Shared AppContext: navigation, toasts, sounds, clipboard, background sync
  components.py         # Reusable buttons, cards, inputs, dialogs, headers, responsive helpers
  timer_engine.py       # Global Pomodoro countdown engine
  reminders.py          # Background study reminder loop
  sidebar.py            # Shared navigation sidebar + recent chats + Google sync shortcut
  login.py              # Username + password login & sign-up screen
  ai_assistant.py       # AI chat interface with attachments & message actions
  flashcards.py         # Deck list, AI deck generator, and quiz launcher
  study_view.py         # Flashcard flip study mode & multiple-choice quiz mode
  study_planner.py      # To-do + Day/Week/Month calendar + Google Calendar/Tasks connection dialog
  study_timer.py        # Pomodoro timer & focus/break settings page
  profile.py            # Profile overview & app settings page
  weekly_summary.py     # Weekly summary helper module
  backend/
    client.py           # FastAPI HTTP client with automatic in-process fallback
    state.py            # Shared in-memory session state (user, settings, Google status, active chat/deck)
```

## Getting Started

### 1. Install

Python **3.10 or newer** is required (Flet 1.0+).

**Quick launch on Windows:** double-click `run.bat` (creates `venv`, installs `requirements.txt`, and launches `ARCADIA.py`).

**Manual setup (Windows / macOS / Linux):**

```bash
python -m venv venv
# Windows (PowerShell)
.\venv\Scripts\Activate.ps1
# macOS / Linux
source venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure `.env` (Optional)

Copy `.env.example` to `.env` if you want to supply your own API keys:

```env
GEMINI_API_KEY=your_gemini_api_key_here
GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=your-client-secret
```

- **Gemini API key**: Create a free key at <https://aistudio.google.com/app/apikey> and put it in `.env`, or enter it directly inside the app under **Profile → Settings → AI assistant** (or the API key button in AI Assistant). Never commit `.env` to Git (it is ignored in `.gitignore`).

### 3. Set Up Google Calendar & Tasks Sync (Optional)

You can configure Google OAuth either in `.env` or right inside the app via **Study planner → Connect Google Calendar** (or **Profile → Settings → Google Account & Calendar**), where you can paste credentials or import `client_secret.json`.

If setting up your own Google Cloud project:
1. Open <https://console.cloud.google.com/> and create a project (e.g., `"Arcadia"`).
2. Go to **APIs & Services → Library** and enable both:
   - **Google Calendar API**
   - **Google Tasks API**
3. Go to **Google Auth Platform / OAuth consent screen**:
   - Choose **External**, add your app name and contact email.
   - Under **Audience / Test users**, add every Gmail address that will connect while the app is in *Testing* mode.
   - Include scopes: `openid`, `.../auth/userinfo.email`, `.../auth/userinfo.profile`, `.../auth/calendar.events`, `.../auth/tasks`.
4. Go to **Credentials → Create credentials → OAuth client ID → Desktop app**, then copy the Client ID & Client Secret into `.env` (or import the downloaded `client_secret.json` inside Arcadia).
5. In Arcadia, sign in with your Arcadia username and password, then click **Connect Google Calendar** and grant calendar & tasks permissions in the browser window.

### 4. Run

```bash
python ARCADIA.py
```

Optional — run the FastAPI REST server separately (interactive docs at <http://127.0.0.1:8000/docs>):

```bash
python backend_fastapi.py
```

When `backend_fastapi.py` is running, the desktop app talks to it over HTTP; otherwise it calls the same route functions directly in-process, so a single terminal is enough.

## Notes

- **Audio**: Uses `flet-audio` when available and automatically falls back to the OS player (Windows `winsound`, macOS `afplay`, Linux `paplay`/`aplay`).
- **Fonts**: UI body fonts download from Google Fonts on first use and are cached; the **Bitter** headline font is bundled locally in `assets/fonts/`.
- **Database**: `database/my_database.db` is created and migrated automatically on startup (including adding `all_day`, `end_date`, `end_time`, `color`, `notes`, and `FocusSessions` columns/tables without losing existing data).
- **Responsive Layout**: Designed to work cleanly across desktop monitors and DPI-scaled laptop screens (minimum window size `900×600`).

## Team (Group 24)

- **林家民** — Team Leader, Backend, Google Calendar Sync, Meeting Minutes
- **李嘉昌** — Frontend, UI/UX Design, Flashcards, Study Timer
- **黃志忠** — GitHub Manager, Study Planner, AI Study Assistant
