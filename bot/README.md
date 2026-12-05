# Titian Telegram bot

Owned by Person C.

The resident-facing intake and delivery channel for Titian. It does two things:

1. **Intake.** Receives resident text, photo and location messages and writes
   each one to Firestore `reports/` for the backend to process.
2. **Outbox.** Delivers coordinator-approved replies from Firestore `messages/`
   back to residents.

The bot makes no rescue decisions. It never drafts replies, dispatches
rescuers or closes roads, and it treats every resident message as data. A human
approves every message before the bot sends it.

## Layout

```
bot/
  run.py                   # start the bot:   python bot/run.py
  preflight.py             # check config:     python bot/preflight.py
  requirements.txt
  requirements-dev.txt
  pytest.ini
  README.md
  titian_bot/              # the package (all the logic)
    __init__.py
    app.py                 # wiring: loads config, registers handlers, runs polling
    config.py              # loads and validates env/.env, hides secrets
    intake.py              # Telegram handlers: text, photo, location, /start
    images.py              # resize a photo to a JPEG under the size cap (pure)
    reports.py             # build the report dict and sender hash (pure)
    messages_text.py       # fixed acknowledgement and welcome texts
    store.py               # the only Firestore operations the bot performs
    outbox.py              # poll loop that delivers approved messages
    preflight.py           # token + Firestore reachability checks
  tests/                   # unit and property tests (no network needed)
```

## Setup

From the repo root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r bot/requirements.txt
```

Copy `.env.example` to `.env` at the repo root and fill in:

- `TELEGRAM_TOKEN` — from @BotFather
- `SENDER_SALT` — any long random string (keep it stable; it must match other components that compute `sender_hash`)
- `GOOGLE_APPLICATION_CREDENTIALS` — path to the Firebase service account key. A
  relative path is resolved against the repo root, so `serviceAccount.json`
  means `<repo root>/serviceAccount.json`.

Place the service account JSON key at `serviceAccount.json` in the repo root.
`.env`, `.env.local` and `serviceAccount.json` are gitignored; never commit them.

## Run

Check your setup first (confirms the token works and Firestore is reachable,
prints no secrets):

```powershell
python bot/preflight.py
```

Then start the bot:

```powershell
python bot/run.py
```

The bot exits immediately with a clear message if any config is missing.

## Test

```powershell
pip install -r bot/requirements-dev.txt
pytest bot/tests
```

Tests use fakes for Firestore and Telegram, so they need no network and no real
credentials.

## Notes for the team

- **New library:** `Pillow` is used for image resizing.
- **One report per message:** text, photo and location sent together become
  three separate reports. Person A's duplicate check is expected to merge them.
- **Image size:** photos are stored as JPEG, longest side <= 800 px, with the
  base64 string kept under 900 KB so the Firestore document stays under 1 MiB.
- **Welcome language:** `/start` replies in Malay if the user's Telegram app
  language starts with `ms`, otherwise English.
- **Acknowledgement:** one bilingual text (English then Malay) after each
  stored report. A Malay speaker should review the wording in `messages_text.py`.
