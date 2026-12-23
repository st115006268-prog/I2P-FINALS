# Arcadia — AI study companion (Python + Flet 1.0)

Arcadia is a desktop study app: an AI study assistant, AI-generated flashcards & quizzes,
a study planner synced with Google Calendar, a Pomodoro study timer, reminders and a weekly summary.

This version is a full port from Flet 0.28 to **Flet 1.0** plus the features listed below.

## What's new in this version

| Area | Change |
| --- | --- |
| Study planner | Full 24-hour calendar (00:00–24:00) with a "now" line; the task dialog has any date (date picker), start/end hour **and minute** (5-min steps), quick durations, notes, edit/delete, and you can click an empty hour slot to add a task there. |
| Study timer | Runs globally: a floating **mini timer** and the window title show the countdown on every page. A **sound** plays when a session ends (4 sounds, volume, test button). |
| Focus & break | Configurable focus, short break, long break, "long break after N sessions", auto-start breaks / focus, Skip, cycle dots, session label, today's log. |
| Sign-in | **Google accounts only** (OAuth 2.0 + PKCE). The backend verifies the token with Google and requires a verified email, so fake addresses can't sign in. Old accounts with the same Gmail address are linked automatically. |
| Google Calendar | Two-way sync: tasks → Google events, Google events → planner (blue), edits/deletes in either place are mirrored. Auto-sync on planner open and after each change. |
| AI flashcards | Generate a deck (or add cards to an existing deck) from a topic or pasted notes with Gemini; "Make flashcards" button on every AI chat answer. |
| Reminders & weekly summary | Reminder toast + sound N minutes before a planned task (with "Start focus timer"). Weekly summary dialog (focus per day vs goal, sessions, tasks, streak, best day, top subjects, change vs last week); shown automatically once each new week. |
| AI chat buttons | Clear toolbar (file, image, video, audio, prompt templates, clear input), Stop button, per-message Copy / Make flashcards / Add to planner / Regenerate / Edit & resend, header Copy conversation / Clear / Delete / API key. |
| Profile settings | New **Settings** tab: theme (light/dark), font, timer defaults & sounds, reminders, weekly summary, Google account & Calendar, Gemini key, AI answer language, log out. |
| Font | One consistent font for the whole app (Inter by default) with 6 choices. Variable fonts are used so every weight (regular → bold) renders correctly. |

## Project structure

```text
ARCADIA.py              # Entry point: shell, router, mini timer, toasts, background loops
backend_fastapi.py      # FastAPI routes (also called directly when the server isn't running)
requirements.txt
.env.example            # copy to .env
assets/sounds/          # timer & reminder sounds (.wav)
database/my_database.db # SQLite (migrated automatically from the old version)
core/
  config.py             # .env loading and settings
  db.py                 # schema + migrations + default user settings
  ai.py                 # Gemini: chat, file analysis, flashcard generation
  google.py             # Google OAuth (desktop loopback flow) + Calendar REST API
  math_formatter.py     # LaTeX → readable Unicode for AI answers
styles/
  theme.py              # light / dark palettes (C.PRIMARY, C.SURFACE, …)
  fonts.py              # font choices
  page_styles.py        # logo, shadows
pages/
  app.py                # APP: navigation, toasts, sounds, clipboard, calendar sync
  components.py         # shared buttons, inputs, dialogs, cards
  timer_engine.py       # global Pomodoro engine
  reminders.py          # reminder loop + weekly-summary trigger
  weekly_summary.py     # weekly summary dialog
  sidebar.py, login.py, ai_assistant.py, flashcards.py, study_view.py,
  study_planner.py, study_timer.py, profile.py
  backend/client.py     # HTTP client with in-process fallback
  backend/state.py      # signed-in user, settings, current chat/deck
```

## Getting started

### 1. Install

Python **3.10 or newer** is required (Flet 1.0).

```bash
python -m venv venv
# Windows
.\venv\Scripts\Activate.ps1
# macOS / Linux
source venv/bin/activate

pip install -r requirements.txt
```

### 2. Create `.env`

Copy `.env.example` to `.env` and fill in the keys (next two sections).

### 3. Gemini API key

Create a free key at <https://aistudio.google.com/app/apikey> and put it in `.env` as
`GEMINI_API_KEY=...` — or add it later in **Profile → Settings → AI assistant**.
Never put the key in the README or commit `.env` (it is in `.gitignore`); Google revokes leaked keys.

### 4. Set up Google sign-in & Calendar (one time, ~5 minutes)

1. Open <https://console.cloud.google.com/> and create a project (e.g. "Arcadia").
2. **APIs & Services → Library** → search **Google Calendar API** → **Enable**.
3. **APIs & Services → OAuth consent screen** (Google Auth Platform):
   - User type **External**, app name "Arcadia", your email as support/developer contact.
   - **Audience / Test users** → add every Gmail address that will use the app
     (while the app is in *Testing* mode only these accounts can sign in).
   - **Data access / Scopes**: `openid`, `.../auth/userinfo.email`, `.../auth/userinfo.profile`,
     `.../auth/calendar.events`.
4. **Credentials → Create credentials → OAuth client ID → Application type: Desktop app**.
5. Copy the **Client ID** and **Client secret** into `.env`:

   ```env
   GOOGLE_CLIENT_ID=1234-abc.apps.googleusercontent.com
   GOOGLE_CLIENT_SECRET=GOCSPX-...
   ```
6. Restart Arcadia. Click **Continue with Google** — your browser opens, you choose the account,
   and Arcadia signs you in. Connect Calendar from the planner ("Connect Google Calendar") or
   **Profile → Settings → Google**.

Google may show "Google hasn't verified this app" while the app is in Testing mode — click
**Continue** (only your test users see this).

Until Google is configured, the login page shows the setup steps and an
**offline demo account** button so you can still try the app.

### 5. Run

```bash
python ARCADIA.py
```

Optional — run the REST API as well (other terminal; docs at <http://127.0.0.1:8000/docs>):

```bash
python backend_fastapi.py
```

The app uses the API when it is running and otherwise calls the same functions directly,
so one terminal is enough.

## Notes

- **Sounds**: with `flet-audio` installed the app plays sounds through Flet; otherwise (or if the
  desktop client has no audio support) it uses the operating system player (Windows `winsound`,
  macOS `afplay`, Linux `paplay`/`aplay`). On Linux, Flet audio needs GStreamer.
- **Fonts** are downloaded from Google Fonts the first time they're used, then cached.
- **Database**: the old database is migrated automatically on first start (task end time and colour
  move into real columns, focus sessions are stored per session for the weekly summary).
- Old email/password accounts can no longer sign in directly. Sign in with Google using the **same
  Gmail address** and the old data (chats, decks, tasks) is linked to the Google account.

## Team (Group 24)

- **林家民** — Team Leader, Backend, Google Calendar Sync, Meeting Minutes
- **李嘉昌** — Frontend, UI/UX Design, Flashcards, Study Timer
- **黃志忠** — GitHub Manager, Study Planner, AI Study Assistant
