# Requirements Document

## Introduction

The Titian Telegram bot (bot/, owned by Person C) is the resident-facing intake and delivery channel for Titian. Residents send text, photos and locations to the bot. The bot writes each supported message to Firestore `reports/` for the backend agent to process. The bot also delivers coordinator-approved replies from Firestore `messages/` back to residents. The bot makes no rescue decisions: it does not draft replies, dispatch rescuers or close roads. All field names and enum values follow the data contract in AGENTS.md exactly.

Implementation language: Python, using python-telegram-bot and firebase-admin.

### Assumptions

- **A1 (new library):** Pillow will be added to bot/requirements.txt for image resizing and JPEG encoding. The user approved this when told Pillow was needed. The team should be told that a library is being added.
- **A2 (acknowledgement):** The bot sends a short, fixed acknowledgement after storing a report. The user confirmed it should be in both English and Malay. Because the bot does no language detection, it sends one bilingual text: English first, then Malay. The team should confirm the exact wording.
- **A3 (no grouping):** Each Telegram message produces its own report. Merging separate text, photo and location messages from one resident is the job of Person A's duplicate check in the backend.
- **A5 (welcome language):** The user asked for the `/start` welcome to depend on the language the resident uses. `/start` is the first thing a new resident sends, so no message text exists yet to judge. The bot uses Telegram's Language_Code instead: Malay when it starts with `ms`, English otherwise. The team should confirm this.
- **A6 (service account):** The Firebase service account key is a JSON file loaded with `credentials.Certificate(path)`. It lives at the repo root as `serviceAccount.json`, which .gitignore already excludes.
- **A4 (out of scope):** Syncing data/ files into dashboard/public/data/ is Person C's job but is outside this spec.

## Glossary

- **Bot**: The Python Telegram bot process in bot/.
- **Resident**: A person who messages the Bot on Telegram.
- **Report**: A document in Firestore `reports/{auto-id}` as defined in AGENTS.md.
- **Message_Doc**: A document in Firestore `messages/{auto-id}` as defined in AGENTS.md.
- **Chat_Id**: The Telegram chat identifier of the Resident's chat, stored as a string.
- **Sender_Hash**: The lowercase hex SHA-256 digest of the Chat_Id string concatenated with the Salt.
- **Salt**: The value of the `SENDER_SALT` environment variable.
- **Image_Processor**: The Bot component that converts a Telegram photo into the stored image format.
- **Stored_Image**: A JPEG image whose longest side is at most 800 px and whose encoded size is under 900 KB (921,600 bytes), stored as a base64 string.
- **Outbox_Watcher**: The Bot component that listens to `messages/` and delivers approved Message_Docs.
- **Supported_Message**: A Telegram message containing text, a photo (with or without caption), or a shared location.
- **Unsupported_Message**: Any other Telegram message type, such as stickers, voice notes, audio, video, documents, contacts and polls.
- **Acknowledgement**: A fixed, predefined bilingual text the Bot sends after a Report is stored, containing an English part followed by a Malay part with the same meaning. It confirms receipt and invites the Resident to share a location pin.
- **Welcome**: One of two fixed, predefined texts (English or Malay) the Bot sends in reply to `/start`.
- **Language_Code**: The IETF language tag Telegram attaches to the sender (`from_user.language_code`), taken from the Resident's Telegram app language. It may be absent.
- **Config**: The environment values `TELEGRAM_TOKEN`, `GOOGLE_APPLICATION_CREDENTIALS` and `SENDER_SALT`, read from the process environment or a `.env` file.

## Requirements

### Requirement 1: Receive resident messages

**User Story:** As a resident in a flood, I want to send text, photos and my location to the bot, so that rescuers learn about my situation.

#### Acceptance Criteria

1. WHEN the Bot receives a text message, THE Bot SHALL write one Report with `text` set to the message text, `image_b64` set to null and `location` set to null.
2. WHEN the Bot receives a photo message, THE Bot SHALL write one Report with `image_b64` set to the Stored_Image produced from the photo and `location` set to null.
3. WHEN the Bot receives a photo message with a caption, THE Bot SHALL set the Report `text` to the caption.
4. WHEN the Bot receives a photo message without a caption, THE Bot SHALL set the Report `text` to null.
5. WHEN the Bot receives a shared location message, THE Bot SHALL write one Report with `location` set to a map `{lat, lon}` holding the shared latitude and longitude, `text` set to null and `image_b64` set to null.
6. WHEN the Bot receives a Supported_Message, THE Bot SHALL write exactly one Report for that message, independent of any other message from the same Resident (see Assumption A3).
7. WHEN the Bot receives an Unsupported_Message, THE Bot SHALL skip writing a Report.

### Requirement 2: Report document fields

**User Story:** As the backend agent (Person A), I want every bot report to match the data contract exactly, so that I can process reports without special cases.

#### Acceptance Criteria

1. THE Bot SHALL write each Report to the `reports` collection with a Firestore auto-generated document id.
2. THE Bot SHALL set `source` to `"telegram"` on every Report.
3. THE Bot SHALL set `received_at` to a Firestore server timestamp on every Report.
4. THE Bot SHALL set `processed` to `false` and `case_id` to null on every Report.
5. THE Bot SHALL set `chat_id` to the Chat_Id as a string on every Report.
6. THE Bot SHALL set `sender_hash` to the Sender_Hash computed from the Report's Chat_Id and the Salt.
7. THE Bot SHALL write each Report with exactly the fields `source`, `text`, `image_b64`, `location`, `chat_id`, `sender_hash`, `received_at`, `processed` and `case_id`.
8. FOR ALL Chat_Id values, computing the Sender_Hash twice with the same Salt SHALL produce the same value.

### Requirement 3: Image processing

**User Story:** As a coordinator, I want resident photos stored small and in one format, so that Firestore accepts them and the dashboard loads them fast.

#### Acceptance Criteria

1. WHEN the Bot receives a photo message, THE Bot SHALL download the largest available photo size from Telegram.
2. THE Image_Processor SHALL output a JPEG image.
3. THE Image_Processor SHALL scale the image so that the longest side is at most 800 px, preserving the aspect ratio.
4. WHILE the image's longest side is already 800 px or less, THE Image_Processor SHALL keep the original pixel dimensions.
5. IF the encoded JPEG is 900 KB or larger, THEN THE Image_Processor SHALL re-encode the image at lower JPEG quality until the encoded size is under 900 KB.
6. THE Image_Processor SHALL store the result in `image_b64` as a base64 string without a data-URI prefix.
7. FOR ALL valid input images, decoding the stored `image_b64` SHALL produce a JPEG image whose longest side is at most 800 px and whose byte size is under 900 KB.
8. IF the photo download or image conversion fails, THEN THE Bot SHALL log the error, skip writing a Report for that message, and continue handling other messages.

### Requirement 4: Acknowledgement to residents

**User Story:** As a resident, I want to know my message was received, so that I do not keep resending it, without being given false promises.

#### Acceptance Criteria

1. WHEN the Bot has written a Report, THE Bot SHALL send the Acknowledgement to the Report's Chat_Id (see Assumption A2).
2. THE Bot SHALL use one fixed, predefined Acknowledgement text containing an English part followed by a Malay part with the same meaning.
3. THE Bot SHALL send the same Acknowledgement text regardless of the language of the Resident's message.
4. THE Acknowledgement SHALL confirm receipt and invite the Resident to share a location pin, and SHALL contain no promise of rescue, arrival time or dispatch, in either language.
5. THE Acknowledgement SHALL describe sharing a location pin as an optional action the Resident may take, not a requirement.
6. THE Bot SHALL send no reply to residents other than the Acknowledgement, the Welcome (Requirement 9) and coordinator-approved Message_Docs.

### Requirement 5: Deliver approved messages

**User Story:** As a coordinator, I want replies I approve on the dashboard to reach the resident on Telegram, so that a human controls every message sent.

#### Acceptance Criteria

1. WHILE the Bot is running, THE Outbox_Watcher SHALL listen for Message_Docs whose `status` is `"approved"`.
2. WHEN a Message_Doc has `status` `"approved"` and a non-null `chat_id`, THE Outbox_Watcher SHALL send the Message_Doc `text` to that `chat_id` on Telegram.
3. WHEN a Telegram send succeeds, THE Outbox_Watcher SHALL set the Message_Doc `status` to `"sent"`.
4. THE Outbox_Watcher SHALL send only Message_Docs whose `status` is `"approved"`, leaving Message_Docs with `status` `"waiting"` unsent.
5. THE Outbox_Watcher SHALL leave Message_Docs with `status` `"sent"` or `"sent_by_phone"` unmodified.
6. IF an approved Message_Doc has a null `chat_id`, THEN THE Outbox_Watcher SHALL log the Message_Doc id and leave the Message_Doc unmodified.
7. IF a Telegram send fails, THEN THE Outbox_Watcher SHALL log the error, leave the Message_Doc `status` as `"approved"` for retry, and continue running.
8. WHEN the same approved Message_Doc is delivered to the Outbox_Watcher more than once, THE Outbox_Watcher SHALL send the Message_Doc text to Telegram at most once while a send for that Message_Doc is in progress or has succeeded.
9. WHEN the Bot starts, THE Outbox_Watcher SHALL process Message_Docs that already have `status` `"approved"`.
10. THE Outbox_Watcher SHALL modify only the `status` field of a Message_Doc.

### Requirement 6: Safety boundaries

**User Story:** As a rescue team lead, I want the bot limited to intake and delivery, so that no resident message can trigger a rescue action.

#### Acceptance Criteria

1. THE Bot SHALL treat Report text and captions as data, storing them verbatim without interpreting them as commands.
2. THE Bot SHALL write only to the `reports` collection and to the `status` field of Message_Docs.
3. THE Bot SHALL leave the `cases`, `roads`, `plans` and `log` collections unmodified.
4. THE Bot SHALL send resident-facing text only from the fixed Acknowledgement, the fixed Welcome texts and approved Message_Docs, and SHALL compose no other reply content.

### Requirement 7: Configuration and secrets

**User Story:** As a team member running the bot, I want secrets kept out of code and logs and clear startup errors, so that credentials stay safe and setup problems are obvious.

#### Acceptance Criteria

1. THE Bot SHALL read `TELEGRAM_TOKEN`, `GOOGLE_APPLICATION_CREDENTIALS` and `SENDER_SALT` from the process environment, loading a `.env` file when present.
2. IF any Config value is missing or empty at startup, THEN THE Bot SHALL exit with a non-zero status and an error message naming each missing variable.
3. IF the file at `GOOGLE_APPLICATION_CREDENTIALS` does not exist at startup, THEN THE Bot SHALL exit with a non-zero status and an error message naming the variable.
4. THE Bot SHALL exclude the Telegram token, the Salt and service account contents from all log output.
5. THE Bot SHALL exclude raw `image_b64` contents from all log output.

### Requirement 8: Resilience

**User Story:** As a coordinator during a flood, I want the bot to keep running when individual messages fail, so that intake does not stop.

#### Acceptance Criteria

1. IF writing a Report to Firestore fails, THEN THE Bot SHALL log the error, skip the Acknowledgement for that message, and continue handling other messages.
2. IF handling one Telegram message raises an error, THEN THE Bot SHALL log the error and continue handling subsequent messages.

### Requirement 9: Welcome on /start

**User Story:** As a new resident opening the bot, I want a short welcome in my language, so that I know I can send my situation, photo and location.

#### Acceptance Criteria

1. WHEN the Bot receives the `/start` command in a private chat, THE Bot SHALL reply with one Welcome text and SHALL write no Report.
2. WHEN the sender's Language_Code starts with `ms`, THE Bot SHALL send the Malay Welcome.
3. WHEN the sender's Language_Code is absent or does not start with `ms`, THE Bot SHALL send the English Welcome.
4. THE Welcome texts SHALL invite the Resident to send a description, a photo and a location, and SHALL contain no promise of rescue, arrival time or dispatch.
5. FOR ALL Language_Code values, choosing the Welcome SHALL return exactly one of the two fixed texts.

### Requirement 10: Private chats only

**User Story:** As a coordinator, I want the bot to take reports only from one-to-one chats, so that group chatter is not turned into rescue reports.

#### Acceptance Criteria

1. WHEN the Bot receives any message from a group, supergroup or channel, THE Bot SHALL write no Report and send no reply.
