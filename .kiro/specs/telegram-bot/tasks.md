# Implementation Plan

- [ ] 1. Dependencies and config
  - Add `Pillow` to `bot/requirements.txt`; pin `python-telegram-bot>=21,<22`. Create `bot/requirements-dev.txt` with `pytest` and `hypothesis`.
  - Write `bot/config.py`: `Config` dataclass and `load_config()` that reads env/.env, resolves a relative credentials path against the repo root, collects all missing values into `ConfigError`, and hides secrets in `__repr__`.
  - _Requirements: 7.1, 7.2, 7.3, 7.4, A6_

- [ ] 2. Pure helpers: reports, hash, messages text
  - Write `bot/reports.py`: `sender_hash()` and `build_report()` returning exactly the 9 contract fields.
  - Write `bot/messages_text.py`: `ACKNOWLEDGEMENT`, `WELCOME_EN`, `WELCOME_MS`, `welcome_for()`.
  - _Requirements: 2.2–2.8, 4.2–4.4, 6.1, 9.2, 9.3, 9.5_

- [ ] 3. Image processing
  - Write `bot/images.py`: `to_stored_image(raw) -> str` with EXIF transpose, RGB convert, 800 px thumbnail, quality + downscale loop under the base64 cap, base64 output, `ImageError` on failure.
  - _Requirements: 3.2–3.8_

- [ ] 4. Firestore store
  - Write `bot/store.py`: init app from the key file, `add_report()`, `approved_messages()`, `mark_sent()` as an approved→sent transaction.
  - _Requirements: 2.1, 5.2, 5.3, 5.5, 5.10, 6.2, 6.3_

- [ ] 5. Telegram intake handlers
  - Write `bot/intake.py`: text, photo, location and /start handlers. Build report, store in a thread, log without secrets, send acknowledgement. Welcome on /start. Per-message error handling.
  - _Requirements: 1.1–1.7, 3.1, 4.1, 8.1, 9.1, 9.4, 10.1_

- [ ] 6. Outbox poll loop
  - Write `bot/outbox.py`: poll approved messages, send once, mark sent, null chat_id handling, 60 s retry backoff, in-flight/delivered tracking.
  - _Requirements: 5.1, 5.2, 5.4, 5.6, 5.7, 5.8, 5.9_

- [ ] 7. Wire it together
  - Write `bot/main.py`: load config, configure logging (silence httpx), build Application, register handlers and error handler, start/stop outbox, run polling.
  - _Requirements: 5.1, 7.5, 8.2_

- [ ] 8. Tests
  - `bot/tests/test_reports.py`, `test_images.py`, `test_outbox.py` covering the correctness properties.
  - _Requirements: 2, 3, 5_

- [ ] 9. Docs
  - Write `bot/README.md`: setup, `.env`, service account placement, run and test commands.
