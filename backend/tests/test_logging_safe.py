# Feature: checkpoint1-sos-intake, Property 14: Logs never contain the SOS text or any secret
"""Property-based test for ``backend.logging_safe``.

Property 14 (design.md): *For any* report text and any secret value (Gemini API
key, Firebase credentials, service-account contents), and for any processing
outcome including failures, no emitted log entry contains the raw ``report.text``
or any secret value.

**Validates: Requirements 9.5, 11.1, 11.2, 14.5**

Strategy
--------
``safe_log`` is the single logging entry point; it redacts before handing the
line to the logging machinery and emits through the ``titian.backend`` logger at
INFO level. We attach a capturing handler to that logger, drive ``safe_log``
with:

- arbitrary report text (Unicode, emoji, newlines, control chars) placed under
  an SOS-text key (which the module drops entirely), and
- arbitrary secret values placed under secret-shaped keys (which the module
  masks with ``[REDACTED]``), plus
- benign context fields (notably ``report_id``) that must survive,

then assert the captured output string:

(a) never contains the raw SOS text (guarding the degenerate empty/whitespace
    case where ``"" in s`` is vacuously true),
(b) never contains any secret value (same degenerate guard), and
(c) still contains the benign ``report_id`` so we know logging works.

Both the normal and the failure-path event labels are exercised, since
``safe_log`` is the one entry point used for success and failure logging alike.
"""

from __future__ import annotations

import logging

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from backend.logging_safe import (
    REDACTION_MARKER,
    SENSITIVE_KEY_SUBSTRINGS,
    SOS_TEXT_KEYS,
    logger,
    safe_log,
)


class _Capture(logging.Handler):
    """A minimal handler that records every formatted record message."""

    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())

    @property
    def text(self) -> str:
        return "\n".join(self.messages)


@pytest.fixture
def captured_logs():
    """Attach a capturing handler to ``titian.backend`` for the duration of a test.

    The logger ships with a NullHandler and no configured level, so we force the
    level low enough to see INFO records and restore state afterwards.
    """
    handler = _Capture()
    previous_level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    try:
        yield handler
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous_level)


# --- Generators ------------------------------------------------------------
#
# A substring check for a *leak* is only meaningful when the sensitive value
# cannot coincidentally appear in the legitimately-logged benign content (the
# event label, the ``report_id`` digits, the ``[REDACTED]`` marker, JSON
# punctuation, etc.). A one-character secret like ``"1"`` or ``"["`` is not a
# leak when it matches a digit of ``report_id`` or a bracket of the marker.
#
# We therefore embed a unique, distinctive sentinel inside each sensitive value
# and assert on the sentinel. The sentinel uses a private-use Unicode block that
# never occurs in benign content or formatting, so any appearance in the output
# is an unambiguous leak — while the surrounding payload still carries the full
# range of nasty input (emoji, newlines, control chars) the module must handle.

# A marker drawn from a Unicode Private Use Area: guaranteed absent from the
# event labels, JSON structure, ``report_id`` digits, and ``[REDACTED]``.
_SENTINEL = "\ue000SENSITIVE\ue001"

# Arbitrary report text: full Unicode including emoji, newlines, and control
# characters, wrapped around the sentinel so a leak is detectable.
report_text_strategy = st.builds(
    lambda prefix, suffix: f"{prefix}{_SENTINEL}{suffix}",
    st.text(alphabet=st.characters(min_codepoint=0, max_codepoint=0x10FFFF), max_size=200),
    st.text(alphabet=st.characters(min_codepoint=0, max_codepoint=0x10FFFF), max_size=200),
)

# Secret-shaped values: likewise carry the sentinel so masking failures surface.
secret_value_strategy = st.builds(
    lambda prefix, suffix: f"{prefix}{_SENTINEL}{suffix}",
    st.text(alphabet=st.characters(min_codepoint=0x20, max_codepoint=0x10FFFF), max_size=60),
    st.text(alphabet=st.characters(min_codepoint=0x20, max_codepoint=0x10FFFF), max_size=60),
)

# A key known to be an SOS-text key (dropped entirely by the module).
sos_text_key_strategy = st.sampled_from(sorted(SOS_TEXT_KEYS))

# A key known to be secret-shaped: built from a marker substring so
# ``_is_secret_key`` classifies it, with optional prefix/suffix noise.
_safe_affix = st.text(alphabet="abcdefghijklmnopqrstuvwxyz_", max_size=8)
secret_key_strategy = st.builds(
    lambda prefix, marker, suffix: f"{prefix}{marker}{suffix}",
    _safe_affix,
    st.sampled_from(SENSITIVE_KEY_SUBSTRINGS),
    _safe_affix,
)

# Event labels covering both the normal and the failure/error logging paths.
event_strategy = st.sampled_from(
    [
        "case_written",
        "report_processed",
        "report_rejected",
        "transaction_failed",
        "extraction_error",
        "FAILED",
    ]
)


@settings(max_examples=200, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    event=event_strategy,
    report_text=report_text_strategy,
    sos_key=sos_text_key_strategy,
    secret_value=secret_value_strategy,
    secret_key=secret_key_strategy,
    report_id=st.integers(min_value=1, max_value=10_000_000),
)
def test_safe_log_never_emits_sos_text_or_secrets(
    captured_logs,
    event: str,
    report_text: str,
    sos_key: str,
    secret_value: str,
    secret_key: str,
    report_id: int,
):
    """safe_log drops SOS text and masks secrets while keeping benign context."""
    captured_logs.messages.clear()

    # A unique, benign marker so we can assert logging actually produced output.
    benign_tag = f"ctx-{report_id}"

    safe_log(
        event,
        report_id=report_id,
        status="new",
        marker=benign_tag,
        **{sos_key: report_text, secret_key: secret_value},
    )

    emitted = captured_logs.text

    # (c) Logging works: benign context survived redaction.
    assert benign_tag in emitted, "benign context field was unexpectedly dropped"
    assert str(report_id) in emitted, "benign report_id was unexpectedly dropped"

    # Both the SOS text and the secret carry the private-use sentinel, which
    # never occurs in benign content or formatting. If either value leaked, the
    # sentinel would appear in the output.
    assert _SENTINEL in report_text and _SENTINEL in secret_value

    # (a) The raw SOS text never appears in any form.
    assert report_text not in emitted, "raw SOS text leaked into the log"
    # (b) No secret value ever appears.
    assert secret_value not in emitted, "secret value leaked into the log"
    # Stronger: not even a fragment of either sensitive value survived.
    assert _SENTINEL not in emitted, "a sensitive value fragment leaked into the log"


@settings(max_examples=200, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    report_text=report_text_strategy,
    secret_value=secret_value_strategy,
)
def test_sos_key_is_dropped_and_secret_key_is_masked(
    captured_logs,
    report_text: str,
    secret_value: str,
):
    """The SOS-text field is omitted entirely; the secret field is masked."""
    captured_logs.messages.clear()

    safe_log(
        "report_processed",
        report_id=42,
        original_text=report_text,
        gemini_api_key=secret_value,
    )

    emitted = captured_logs.text

    # The SOS-text key is dropped entirely — not even the key name is emitted.
    assert "original_text" not in emitted
    # The secret value is replaced by the fixed marker; the key is retained.
    assert REDACTION_MARKER in emitted
    assert "gemini_api_key" in emitted
    # The secret value itself never appears (sentinel guards against false matches).
    assert secret_value not in emitted
    assert _SENTINEL not in emitted
