"""Safety-critical structured logging with secret and SOS-text redaction.

This module is the single logging entry point for the Titian backend. It
guarantees that two classes of data are **never** emitted to any log output
(Requirements 9.5, 11.1, 11.2):

1. The raw SOS text from a report (``report.text`` and its common aliases).
2. Any secret-shaped value: the Gemini API key, Firebase credentials, and
   service-account JSON contents.

Design notes
------------
- The redaction rules (:data:`SENSITIVE_KEY_SUBSTRINGS`,
  :data:`SOS_TEXT_KEYS`) and the classifier (:func:`_is_sensitive_key`) are
  intentionally importable and inspectable so the paired property test
  (task 3.2) can exercise them deterministically.
- This is a safety-critical helper: when uncertain whether a field is
  sensitive, we err on the side of redacting. Key matching is substring-based
  and case-insensitive, so a key like ``"gemini_api_key"`` or
  ``"serviceAccountJson"`` is caught even though it was never listed verbatim.
- The module is non-intrusive about logging configuration: it uses a
  module-level logger ``titian.backend`` with a :class:`logging.NullHandler`
  and never calls :func:`logging.basicConfig`. Handler/level configuration is
  left to the application.

Standard library only — no firebase or genai imports.
"""

from __future__ import annotations

import json
import logging
from typing import Any

__all__ = [
    "REDACTION_MARKER",
    "SENSITIVE_KEY_SUBSTRINGS",
    "SOS_TEXT_KEYS",
    "logger",
    "safe_log",
    "redact_fields",
    "redact_value",
]

# The fixed marker substituted for any redacted value. No portion of the
# original secret or SOS text is ever included alongside it.
REDACTION_MARKER = "[REDACTED]"

# Field keys that conventionally hold the raw SOS report text. These are
# dropped entirely rather than masked, so not even a length or hash leaks
# (Requirement 11.2). Matching is exact (case-insensitive) on the key.
SOS_TEXT_KEYS: frozenset[str] = frozenset(
    {
        "text",
        "report_text",
        "report.text",
        "reporttext",
        "original_text",
        "originaltext",
        "sos",
        "sos_text",
        "sostext",
        "raw_text",
        "rawtext",
    }
)

# Substrings that mark a key as secret-shaped. A key is treated as a secret if
# it *contains* any of these (case-insensitively). Secret-shaped values are
# masked with ``REDACTION_MARKER`` (Requirement 11.1). Kept broad on purpose:
# when in doubt, redact.
SENSITIVE_KEY_SUBSTRINGS: tuple[str, ...] = (
    "key",
    "api_key",
    "apikey",
    "token",
    "secret",
    "credential",
    "password",
    "passwd",
    "service_account",
    "serviceaccount",
    "private_key",
    "privatekey",
    "auth",
    "session",
)

# Module-level logger. A NullHandler keeps imports side-effect-free: nothing is
# emitted and global logging config is not hijacked. The application is free to
# attach its own handlers to "titian.backend".
logger = logging.getLogger("titian.backend")
logger.addHandler(logging.NullHandler())


def _normalize_key(key: Any) -> str:
    """Return the lowercase string form of a field key for matching."""
    return str(key).strip().lower()


def _is_sos_text_key(key: Any) -> bool:
    """Return True if ``key`` conventionally holds raw SOS report text.

    Matching is case-insensitive against :data:`SOS_TEXT_KEYS`.
    """
    return _normalize_key(key) in SOS_TEXT_KEYS


def _is_secret_key(key: Any) -> bool:
    """Return True if ``key`` is secret-shaped (API key, credential, etc.).

    A key is secret-shaped when its normalized form contains any substring in
    :data:`SENSITIVE_KEY_SUBSTRINGS` (case-insensitive).
    """
    normalized = _normalize_key(key)
    return any(marker in normalized for marker in SENSITIVE_KEY_SUBSTRINGS)


def _is_sensitive_key(key: Any) -> bool:
    """Return True if a field named ``key`` must not have its value logged.

    This is the single classifier the redaction logic and the paired property
    test rely on. It is True for both raw SOS text keys (dropped) and
    secret-shaped keys (masked). Err on the side of redacting.
    """
    return _is_sos_text_key(key) or _is_secret_key(key)


def redact_value(key: Any, value: Any) -> tuple[bool, Any]:
    """Classify a single ``(key, value)`` pair for safe logging.

    Returns a ``(include, safe_value)`` tuple:

    - SOS text keys -> ``(False, None)``: the field is dropped entirely, so no
      content, length, or hash is emitted (Requirement 11.2).
    - Secret-shaped keys -> ``(True, REDACTION_MARKER)``: the key is kept for
      diagnostic context but the value is fully masked (Requirement 11.1).
    - Everything else -> ``(True, value)``: safe to log as-is.
    """
    if _is_sos_text_key(key):
        return (False, None)
    if _is_secret_key(key):
        return (True, REDACTION_MARKER)
    return (True, value)


def redact_fields(fields: dict[str, Any]) -> dict[str, Any]:
    """Return a redacted copy of ``fields`` safe for logging.

    SOS-text fields are omitted; secret-shaped fields have their value replaced
    with :data:`REDACTION_MARKER`; all other fields pass through unchanged. The
    input mapping is never mutated.
    """
    safe: dict[str, Any] = {}
    for key, value in fields.items():
        include, safe_value = redact_value(key, value)
        if include:
            safe[key] = safe_value
    return safe


def _render(event: str, safe_fields: dict[str, Any]) -> str:
    """Render the event and already-redacted fields as a stable log line."""
    try:
        payload = json.dumps(safe_fields, default=str, sort_keys=True, ensure_ascii=False)
    except (TypeError, ValueError):
        # Fall back to repr if a value is not JSON-serializable even via str.
        payload = repr(safe_fields)
    return f"{event} {payload}"


def safe_log(event: str, **fields: Any) -> None:
    """Emit a structured log line for ``event`` plus redacted ``fields``.

    Guarantees (safety-critical, Requirements 9.5, 11.1, 11.2):

    - The raw SOS text is never emitted. Any field whose key conventionally
      holds report text (``text``, ``report_text``, ``original_text``, ``sos``,
      and similar) is dropped entirely.
    - No secret-shaped value is ever emitted. Any field whose key looks like a
      credential (contains ``key``, ``token``, ``secret``, ``credential``,
      ``api_key``, ``password``, ``service_account``, and similar) has its
      value replaced with ``[REDACTED]`` — no prefix or suffix of the secret is
      included.

    Redaction happens before the value reaches the logging machinery, so the
    guarantee holds regardless of handler or formatter configuration.
    """
    safe_fields = redact_fields(fields)
    logger.info(_render(event, safe_fields))
