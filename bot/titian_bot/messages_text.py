"""Fixed resident-facing texts.

The bot composes no other reply content. These are the only messages it
originates; everything else a resident receives is a coordinator-approved
message delivered from Firestore. None of these promise rescue, arrival time
or dispatch.

A Malay speaker on the team should review the wording.
"""

from __future__ import annotations

# Sent after a report is stored. Bilingual (English then Malay) because the bot
# does no language detection on free text.
ACKNOWLEDGEMENT = (
    "Your message has been received by the volunteer rescue team. "
    "If you can, tap the paperclip and share your Location so we can find "
    "you faster.\n"
    "Mesej anda telah diterima oleh pasukan penyelamat sukarelawan. "
    "Jika boleh, tekan ikon klip kertas dan kongsi Lokasi anda supaya kami "
    "dapat mencari anda dengan lebih cepat."
)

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
    """Pick the welcome text from Telegram's language code.

    /start is the first thing a resident sends, so there is no message text to
    judge. Telegram's app language (from_user.language_code) is used instead:
    Malay when it starts with "ms", English otherwise.
    """
    if language_code and language_code.lower().startswith("ms"):
        return WELCOME_MS
    return WELCOME_EN
