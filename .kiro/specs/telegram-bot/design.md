# Design Document: Telegram Bot

## Overview

The bot is one Python process in `bot/`. It does two jobs:

1. **Intake.** It receives resident messages from Telegram, turns each supported message into a `reports/{auto-id}` document, and sends the fixed bilingual acknowledgement.
2. **Outbox.** It polls Firestore `messages/` for documents with `status: "approved"`, sends their text to the resident, and sets `status: "sent"`.

The bot makes no decisions. It never drafts text, dispatches rescuers, or touches `cases`, `roads`, `plans` or `log`.

Stack: Python 3.11+, `python-telegram-bot` v21 (async, long polling), `firebase-admin` (Firestore), `python-dotenv`, and `Pillow` (new, see Assumption A1).

## Architecture

```
                 Telegram
                   │  ▲
        updates    │  │  send_message (ack + approved replies)
                   ▼  │
 ┌───────────────────────────────────────────────┐
 │ bot/main.py  (Application, asyncio event loop) │
 │                                               │
 │  intake.py ── images.py                       │
 │     │          (Pillow, pure function)        │
 │     ▼                                         │
 │  reports.py  (build report dict, pure)        │
 │     │                                         │
 │  outbox.py   (poll loop, asyncio task)        │
 │     │                                         │
 │  store.py    (Firestore calls, run in thread) │
 └─────┼─────────────────────────────────────────┘
       ▼
   Firestore: reports/ (create)   messages/ (read, update status)
```

### Key decisions

**Long polling, not webhooks.** `Application.run_polling()` needs no public URL, which suits a hackathon demo run from a laptop.

**Outbox uses polling, not a Firestore `on_snapshot` listener.** I compared the two:

| | `on_snapshot` listener | Poll every 3 s |
|---|---|---|
| Latency | under 1 s | up to 3 s |
| Retrying a failed send | No new event fires, so a separate retry timer is needed anyway | Retry happens naturally on the next poll |
| Startup backlog (Req 5.9) | Handled by the first snapshot | Handled by the first poll |
| Threading | Callbacks run on a Firestore thread and must be passed to the asyncio loop | Everything stays on the asyncio loop |
| Firestore reads | Only changes | One query every 3 s. Cheap at demo scale, and the query returns only approved docs |

Polling is simpler and handles retries for free. A 3-second delay is fine because a human has just approved the message. The interval is a constant (`OUTBOX_POLL_SECONDS = 3`) if the team wants it faster.

**No job queue extra.** `python-telegram-bot`'s `JobQueue` needs the `[job-queue]` extra (APScheduler), which would be another new library. The poll loop is a plain `asyncio` task started in `post_init` and cancelled in `post_shutdown`.

**Blocking Firestore calls run in a thread.** `firebase-admin` is synchronous. Every Firestore call goes through `asyncio.to_thread(...)` so a slow write doesn't block other updates.

## Components and Interfaces

### `config.py`

```python
@dataclass(frozen=True)
class Config:
    telegram_token: str
    credentials_path: str
    sender_salt: str

def load_config() -> Config
```

- Calls `load_dotenv()`, then reads `TELEGRAM_TOKEN`, `GOOGLE_APPLICATION_CREDENTIALS` and `SENDER_SALT`.
- Collects every missing or empty variable and raises `ConfigError` naming all of them (Req 7.2).
- Resolves a relative `GOOGLE_APPLICATION_CREDENTIALS` path against the **repo root** (the parent of `bot/`), not the current directory. `.env.example` uses `serviceAccount.json`, and without this the bot would only find the key when started from the repo root.
- Checks that the credentials file exists, otherwise raises `ConfigError` naming `GOOGLE_APPLICATION_CREDENTIALS` (Req 7.3).
- `main.py` catches `ConfigError`, prints the message to stderr, and exits with code 1.
- `Config.__repr__` hides the token and salt so they can't leak into a traceback or log (Req 7.4).

### `reports.py` (pure, no I/O)

```python
def sender_hash(chat_id: str, salt: str) -> str
    # hashlib.sha256((chat_id + salt).encode("utf-8")).hexdigest()

def build_report(*, chat_id: str, salt: str,
                 text: str | None = None,
                 image_b64: str | None = None,
                 location: dict | None = None) -> dict
```

`build_report` returns exactly the 9 contract fields (Req 2.7):

```python
{
    "source": "telegram",
    "text": text,
    "image_b64": image_b64,
    "location": location,          # {"lat": float, "lon": float} or None
    "chat_id": chat_id,
    "sender_hash": sender_hash(chat_id, salt),
    "received_at": firestore.SERVER_TIMESTAMP,
    "processed": False,
    "case_id": None,
}
```

The text is stored exactly as received. It is never parsed, trimmed or acted on (Req 6.1).

### `images.py` (pure, no I/O)

```python
MAX_SIDE = 800
MAX_B64_CHARS = 921_600        # 900 KB, applied to the base64 string

def to_stored_image(raw: bytes) -> str   # returns base64, raises ImageError
```

Steps:

1. `Image.open(BytesIO(raw))`. Then `ImageOps.exif_transpose` so phone photos aren't sideways.
2. Convert to `RGB`, which drops alpha and palette modes so JPEG can encode the image.
3. `img.thumbnail((800, 800), Image.LANCZOS)`. This keeps the aspect ratio and never upscales, which covers Req 3.3 and 3.4.
4. Encode as JPEG at quality 85, 75, 65 and so on down to 35, stopping at the first result whose base64 length is under `MAX_B64_CHARS` (Req 3.5).
5. If quality 35 is still too big, halve the dimensions and repeat step 4. An 800 px JPEG this large is unusual, but this step means the loop always ends.
6. Return `base64.b64encode(jpeg).decode("ascii")`, with no `data:` prefix (Req 3.6).
7. Any Pillow error becomes an `ImageError` (Req 3.8).

**Why the limit is applied to the base64 string.** Firestore limits a document to 1 MiB (1,048,576 bytes). A 900 KB JPEG becomes about 1.2 MB once base64-encoded, so the write would fail. Capping the base64 string at 900 KB keeps the JPEG under roughly 675 KB and the document safely under 1 MiB. This also satisfies "under 900 KB" whichever way the contract is read. In practice Telegram's 800–1280 px photos are 100–300 KB, so the quality loop rarely runs.

### `store.py` (Firestore I/O)

```python
class Store:
    def __init__(self, credentials_path: str)
    def add_report(self, report: dict) -> str               # returns doc id
    def approved_messages(self) -> list[tuple[str, dict]]   # (id, data)
    def mark_sent(self, message_id: str) -> bool
```

- `__init__` loads the key the same way as your snippet: `firebase_admin.initialize_app(credentials.Certificate(credentials_path))`, then `db = firestore.client()`. The path comes from `Config`, not hardcoded.
- `add_report`: `db.collection("reports").add(report)`.
- `approved_messages`: `db.collection("messages").where(filter=FieldFilter("status", "==", "approved")).stream()`.
- `mark_sent`: runs a **transaction** that reads the doc and sets `{"status": "sent"}` only if the status is still `"approved"`. It returns `False` if the doc changed, for example if a coordinator set it to `sent_by_phone` in the meantime. Only `status` is written (Req 5.10).

These are the only three Firestore operations the bot performs, which enforces Req 6.2 and 6.3 by construction.

### `intake.py` (Telegram handlers)

```python
async def handle_text(update, context)
async def handle_photo(update, context)
async def handle_location(update, context)
```

Handler registration in `main.py`:

| Filter | Handler |
|---|---|
| `filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND` | `handle_text` |
| `filters.ChatType.PRIVATE & filters.PHOTO` | `handle_photo` |
| `filters.ChatType.PRIVATE & filters.LOCATION` | `handle_location` |

| `filters.ChatType.PRIVATE` + `CommandHandler("start")` | `handle_start` |

Everything else, such as stickers, voice notes, video, documents, contacts, polls, other commands, edited messages and group chats, matches no handler and is silently ignored (Req 1.7, 10.1).

`handle_start` replies with `welcome_for(update.effective_user.language_code)` and writes no report (Req 9.1). If the reply fails, it logs the error and carries on.

Each handler follows the same steps:

1. `chat_id = str(update.effective_chat.id)`.
2. Build the payload:
   - **text:** `message.text`.
   - **photo:** take `message.photo[-1]`, which Telegram orders so the last is largest (Req 3.1). Download it with `await file.download_as_bytearray()`, convert with `await asyncio.to_thread(to_stored_image, raw)`, and use `message.caption` (or `None`) as the text.
   - **location:** `{"lat": loc.latitude, "lon": loc.longitude}`.
3. `report = build_report(...)`, then `doc_id = await asyncio.to_thread(store.add_report, report)`.
4. Log `report stored id=<doc_id> kind=<text|photo|location>`. Resident text and image data are not logged.
5. `await message.reply_text(ACKNOWLEDGEMENT)`.

Error handling: if step 2 or 3 fails, the handler logs the exception type and the Telegram `message_id` and returns **without** acknowledging (Req 3.8, 8.1). An app-level `error_handler` catches anything else so one bad update never stops the bot (Req 8.2).

If the acknowledgement send itself fails, for example because the resident blocked the bot, the error is logged and ignored. The report is already stored, which is what matters.

### `messages_text.py`

```python
ACKNOWLEDGEMENT = (
    "Your message has been received by the volunteer rescue team.\n"
    "Mesej anda telah diterima oleh pasukan penyelamat sukarelawan."
)
```

This is one constant, sent the same way to every resident (Req 4.2–4.4). A Malay speaker on the team should check the wording.

```python
WELCOME_EN = (
    "This is the volunteer flood rescue team. Tell us what is happening, "
    "how many people are with you, and anyone who needs special help. "
    "You can also send a photo and share your location."
)
WELCOME_MS = (
    "Ini pasukan penyelamat banjir sukarelawan. Beritahu kami apa yang "
    "berlaku, berapa orang bersama anda, dan sesiapa yang memerlukan "
    "bantuan khas. Anda juga boleh hantar gambar dan kongsi lokasi anda."
)

def welcome_for(language_code: str | None) -> str:
    if language_code and language_code.lower().startswith("ms"):
        return WELCOME_MS
    return WELCOME_EN
```

**Why the welcome uses Telegram's language setting.** You asked for the welcome to follow the resident's language. `/start` is the first message a resident sends, so there's no text yet to judge. Telegram attaches `from_user.language_code` from the resident's app language. `ms` means Malay, and anything else (or nothing) gets English (Req 9.2, 9.3). Detecting the language from text would need Gemini or a language-detection library, which is the backend's job and outside the bot's scope.

### `outbox.py`

```python
OUTBOX_POLL_SECONDS = 3
RETRY_BACKOFF_SECONDS = 60

class Outbox:
    def __init__(self, store: Store, bot: telegram.Bot)
    async def run(self) -> None        # loop forever until cancelled
    async def poll_once(self) -> None
```

In-memory state:
- `in_flight: set[str]`: ids currently being sent.
- `delivered: set[str]`: ids whose Telegram send succeeded but whose `mark_sent` hasn't been confirmed yet.
- `next_attempt: dict[str, float]`: backoff deadline for ids whose send failed.
- `warned_no_chat: set[str]`: ids already logged for having a null `chat_id`, so the log isn't spammed every 3 s.

`poll_once` gets `approved_messages()` and, for each `(id, doc)`:

1. If `id in in_flight`, skip it.
2. If `doc["chat_id"]` is null, log it once and skip it. The doc is not modified (Req 5.6).
3. If `id in delivered`, the text was already sent, so only retry `mark_sent`. **Don't resend** (Req 5.8).
4. If `now < next_attempt[id]`, skip it because it's in backoff.
5. Add `id` to `in_flight`, then `await bot.send_message(chat_id, doc["text"])`.
   - On success, add `id` to `delivered`. Then if `mark_sent(id)` succeeds, or returns `False` because someone else already changed it, remove `id` from `delivered`.
   - On `TelegramError`, log it, set `next_attempt[id] = now + 60`, and leave the status as `"approved"` (Req 5.7).
   - In both cases, remove `id` from `in_flight` at the end.

Docs with status `waiting`, `sent` or `sent_by_phone` never appear in the query, so they're never touched (Req 5.4, 5.5). The first poll runs right after startup, which covers the approved backlog (Req 5.9). An exception inside `poll_once` is logged, and the loop sleeps and continues.

**Known limitation (duplicate risk).** If the process crashes after Telegram accepts a message but before `mark_sent` commits, the in-memory `delivered` set is lost. On restart the message is still `approved` and will be sent again. Avoiding this would need an extra status such as `"sending"`, which isn't in the data contract. The window is one Firestore write long, so a rare duplicate after a crash is acceptable. A duplicate is safer than a lost message.

### `main.py`

```python
def main():
    config = load_config()                 # exits 1 on ConfigError
    configure_logging()
    store = Store(config.credentials_path)
    app = (Application.builder().token(config.telegram_token)
           .post_init(start_outbox).post_shutdown(stop_outbox).build())
    register_handlers(app, store, config.sender_salt)
    app.add_error_handler(log_error)
    app.run_polling(allowed_updates=["message"])
```

`allowed_updates=["message"]` means Telegram never sends edited messages or channel posts, so live-location updates (which arrive as edits) are ignored.

### Logging and secrets

- Format: `%(asctime)s %(levelname)s %(name)s: %(message)s` at INFO.
- **The `httpx` logger is set to WARNING.** At INFO, `httpx` logs every request URL, and Telegram URLs contain the bot token (`https://api.telegram.org/bot<TOKEN>/...`). Silencing it is required for Req 7.4.
- Logs include document ids, Telegram `message_id`s and error types. They never include resident text, `image_b64`, the salt, the token or the service account contents (Req 7.4, 7.5).

## Data Models

The bot uses only contract fields.

**Written:** `reports/{auto-id}`. The 9 fields are listed under `build_report`.

**Read:** `messages/{auto-id}`: `chat_id`, `text`, `status`.

**Updated:** `messages/{auto-id}.status`, only from `"approved"` to `"sent"`.

## Correctness Properties

These are tested with property-based tests.

1. **Report shape.** For any combination of `text`, `image_b64` and `location` (each a value or `None`) and any `chat_id`, `build_report` returns exactly the 9 contract keys, with `source == "telegram"`, `processed is False` and `case_id is None` (Req 2.2–2.7).
2. **Hash.** For any `chat_id` and salt, `sender_hash` is a 64-character lowercase hex string, it's the same every time for the same input, and it equals `sha256(chat_id + salt)` (Req 2.6, 2.8).
3. **Image bounds.** For any generated image (random size from 1×1 to 4000×4000, any mode among RGB, RGBA, L, P, random noise to defeat compression), decoding `to_stored_image` output gives a JPEG with longest side ≤ 800 and base64 length < 921,600 (Req 3.2–3.7).
4. **No upscaling.** For any image whose longest side is ≤ 800, the output has the same dimensions (Req 3.4).
5. **Outbox status filter.** For any set of fake message docs with random statuses and chat_ids, `poll_once` sends only `approved` docs with a non-null `chat_id`, and calls `mark_sent` only on those (Req 5.2–5.6).
6. **At most once.** For any sequence of polls returning the same approved doc, with `mark_sent` failing a random number of times, `send_message` is called for that doc exactly once (Req 5.8).
7. **Failure keeps status.** If `send_message` raises, `mark_sent` is not called and the next eligible poll retries (Req 5.7).
8. **Welcome choice.** For any string or `None`, `welcome_for` returns `WELCOME_MS` exactly when the value starts with `ms` (any case), and `WELCOME_EN` otherwise (Req 9.2, 9.3, 9.5).

## Error Handling Summary

| Failure | Behaviour | Req |
|---|---|---|
| Missing env var / credentials file | Exit 1, naming each problem | 7.2, 7.3 |
| Photo download or conversion fails | Log, no report, no ack | 3.8 |
| Firestore `add_report` fails | Log, no ack | 8.1 |
| Ack send fails | Log, report kept | 8.2 |
| Any handler exception | App error handler logs it, bot keeps running | 8.2 |
| Approved message with null `chat_id` | Log once, leave untouched | 5.6 |
| Telegram send fails (blocked bot, text over 4,096 chars, network) | Log, stay `approved`, retry after 60 s | 5.7 |
| `mark_sent` fails after a successful send | Keep id in `delivered`, retry the update only | 5.8 |
| Doc changed by someone else before `mark_sent` | Transaction does nothing | 5.5 |

## Testing Strategy

- **Unit and property tests** for `reports.py`, `images.py` and `outbox.py`, using fake `Store` and fake `Bot` objects. No network or Firestore is needed.
- **Manual end-to-end check** against the team's Firebase project. Send a text, a photo and a location to the bot and confirm three reports in the Firestore console. Set a test message to `approved` and confirm it arrives and flips to `sent`.
- **Test libraries need team approval:** `pytest` and `hypothesis` would go in a separate `bot/requirements-dev.txt` so they don't ship with the bot. If the team says no, the properties above become hand-written example tests with `pytest` only, or with the standard library's `unittest`.

## Files

```
bot/
  main.py
  config.py
  reports.py
  images.py
  store.py
  intake.py
  outbox.py
  messages_text.py
  requirements.txt        # add Pillow; pin python-telegram-bot>=21,<22
  requirements-dev.txt    # pytest, hypothesis (pending approval)
  README.md               # setup and run instructions
  tests/
    test_reports.py
    test_images.py
    test_outbox.py
```

## Open Questions for the Team

1. **Test libraries.** Approve `pytest` and `hypothesis` as dev-only dependencies?
2. **Welcome and acknowledgement wording.** A Malay speaker should check both texts.
