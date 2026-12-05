"""Configuration loading with fail-fast validation (Requirements 1.3, 1.7, 3.6).

This module reads the backend's settings from the process environment (populated
from ``backend/.env`` in local dev — the PowerShell loader in ``design.md`` sets
those variables into the session) into a single frozen :class:`Config` value.

The exact env keys and when each is required are fixed by ``design.md``'s
env-key table and ``backend/.env.example``:

===========================  =======================================  ===========
Env key                      Required                                 Default
===========================  =======================================  ===========
``FIREBASE_PROJECT_ID``      always                                   —
``EXTRACTOR``                optional                                 ``"fake"``
``GEMINI_API_KEY``           only when ``EXTRACTOR == "real"``        —
``GEMINI_MODEL``             only when ``EXTRACTOR == "real"``        —
``FIRESTORE_EMULATOR_HOST``  optional                                 ``None``
===========================  =======================================  ===========

Fail-fast behaviour (Requirement 1.7): when a required value is missing,
:func:`load_config` raises :class:`MissingConfigError` naming **only the first
missing required key**. The error message contains that key's *name* and never
the *value* of any other configuration entry or secret. ``EXTRACTOR`` is also
validated against its allowed set; an invalid value raises
:class:`InvalidConfigError` naming the key only — the offending value is not
echoed, so a mistyped secret pasted into the wrong slot can never leak.

Purity (Requirement 3.6 selection seam): this module is standard library plus
``typing`` only. It imports no ``firebase-admin`` or ``google-genai``, logs
nothing, and prints nothing at import or load time, so loading config can never
emit a secret.

Requirements: 1.3, 1.7, 3.6.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Env-key constants (exact spellings — single source of truth)
# ---------------------------------------------------------------------------

ENV_FIREBASE_PROJECT_ID = "FIREBASE_PROJECT_ID"
ENV_EXTRACTOR = "EXTRACTOR"
ENV_GEMINI_API_KEY = "GEMINI_API_KEY"
ENV_GEMINI_MODEL = "GEMINI_MODEL"
ENV_FIRESTORE_EMULATOR_HOST = "FIRESTORE_EMULATOR_HOST"

#: Allowed values of the ``EXTRACTOR`` selection seam (Requirement 3.6).
EXTRACTOR_FAKE = "fake"
EXTRACTOR_REAL = "real"
ALLOWED_EXTRACTORS: frozenset[str] = frozenset({EXTRACTOR_FAKE, EXTRACTOR_REAL})

#: Value used when ``EXTRACTOR`` is unset (offline, credential-free default).
DEFAULT_EXTRACTOR = EXTRACTOR_FAKE


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class ConfigError(Exception):
    """Base class for configuration failures raised by :func:`load_config`."""


class MissingConfigError(ConfigError):
    """A required configuration key is absent (Requirement 1.7).

    Carries the missing key's *name* on :attr:`key` so callers (and the paired
    unit test) can inspect exactly which key was missing. The message names the
    key only; it never includes the value of any other configuration entry or
    secret.
    """

    def __init__(self, key: str) -> None:
        self.key = key
        super().__init__(f"Missing required configuration key: {key}")


class InvalidConfigError(ConfigError):
    """A present configuration key holds a value outside its allowed set.

    Carries the offending key's *name* on :attr:`key`. The message names the
    key and (for a small fixed enum such as ``EXTRACTOR``) the allowed values,
    but never echoes the supplied value, so a secret mistakenly placed in this
    slot cannot leak through the error.
    """

    def __init__(self, key: str, allowed: frozenset[str]) -> None:
        self.key = key
        self.allowed = allowed
        allowed_display = ", ".join(repr(value) for value in sorted(allowed))
        super().__init__(
            f"Invalid value for configuration key {key}: "
            f"must be one of {allowed_display}"
        )


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Config:
    """Immutable snapshot of the backend's configuration.

    Fields:

    ``firebase_project_id``
        Firebase project identifier (``FIREBASE_PROJECT_ID``, always required).
    ``extractor``
        Selected extractor: ``"fake"`` or ``"real"`` (``EXTRACTOR``).
    ``gemini_api_key``
        Gemini API key; present only when ``extractor == "real"`` (else
        ``None``).
    ``gemini_model``
        Gemini model name; present only when ``extractor == "real"`` (else
        ``None``).
    ``firestore_emulator_host``
        Optional Firestore emulator host (``FIRESTORE_EMULATOR_HOST``);
        ``None`` when unset, routing Firestore to the live project.
    """

    firebase_project_id: str
    extractor: str
    gemini_api_key: str | None
    gemini_model: str | None
    firestore_emulator_host: str | None


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


def _get(env: Mapping[str, str], key: str) -> str | None:
    """Return a trimmed non-empty value for ``key`` in ``env`` or ``None``.

    A key that is absent, empty, or whitespace-only is treated as unset so that
    a blank entry in ``.env`` (e.g. ``FIRESTORE_EMULATOR_HOST=``) is ``None``
    rather than an empty string.
    """
    value = env.get(key)
    if value is None:
        return None
    value = value.strip()
    return value or None


def load_config(env: Mapping[str, str] | None = None) -> Config:
    """Read and validate configuration, failing fast on the first missing key.

    Args:
        env: Mapping to read from. Defaults to :data:`os.environ`. Injectable so
            tests can supply a plain dict without touching the real process
            environment.

    Returns:
        A frozen :class:`Config`.

    Raises:
        MissingConfigError: A required key is missing. Only the *first* missing
            required key is named; the error carries that key on ``.key`` and
            never includes another key's value (Requirement 1.7).
        InvalidConfigError: ``EXTRACTOR`` is present but not ``"fake"`` or
            ``"real"``. The error names the key and allowed set, never the
            supplied value.
    """
    if env is None:
        env = os.environ

    # FIREBASE_PROJECT_ID is required in every mode — check it first so it is
    # the key named when several required values are missing at once.
    firebase_project_id = _get(env, ENV_FIREBASE_PROJECT_ID)
    if firebase_project_id is None:
        raise MissingConfigError(ENV_FIREBASE_PROJECT_ID)

    # EXTRACTOR is optional (defaults to "fake") but, when present, must be a
    # member of the allowed set. The invalid value is never echoed.
    extractor = _get(env, ENV_EXTRACTOR) or DEFAULT_EXTRACTOR
    if extractor not in ALLOWED_EXTRACTORS:
        raise InvalidConfigError(ENV_EXTRACTOR, ALLOWED_EXTRACTORS)

    # Gemini settings are required only in the real-extractor mode.
    gemini_api_key = _get(env, ENV_GEMINI_API_KEY)
    gemini_model = _get(env, ENV_GEMINI_MODEL)
    if extractor == EXTRACTOR_REAL:
        if gemini_api_key is None:
            raise MissingConfigError(ENV_GEMINI_API_KEY)
        if gemini_model is None:
            raise MissingConfigError(ENV_GEMINI_MODEL)

    firestore_emulator_host = _get(env, ENV_FIRESTORE_EMULATOR_HOST)

    return Config(
        firebase_project_id=firebase_project_id,
        extractor=extractor,
        gemini_api_key=gemini_api_key,
        gemini_model=gemini_model,
        firestore_emulator_host=firestore_emulator_host,
    )
