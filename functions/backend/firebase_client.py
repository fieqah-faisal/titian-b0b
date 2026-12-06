"""Firebase Admin SDK initialization and Firestore client handle.

This module is the single place the Titian backend turns Application Default
Credentials (ADC) into a ready-to-use Firestore client (Requirement 1.5). It
exposes one public function, :func:`get_firestore_client`, which:

* initializes ``firebase-admin`` **idempotently** using
  :class:`credentials.ApplicationDefault` and the configured project id, and
* returns a Firestore client (:func:`firebase_admin.firestore.client`).

Design notes
------------
- **Import has no side effects.** Importing this module does *not* initialize
  Firebase or require any credentials. The ``firebase_admin`` import is cheap
  and credential-free; the SDK only reaches for ADC when an app is actually
  initialized, which happens exclusively inside
  :func:`get_firestore_client`. This keeps the offline test suite (fake
  extractor, no credentials) importable and fast.

- **Idempotent initialization.** The Firebase Admin SDK keeps a process-global
  registry of named apps and raises ``ValueError`` if you initialize the
  default app twice. We guard against that by first asking the SDK whether the
  default app already exists (:func:`firebase_admin.get_app`); only when it does
  not do we call :func:`firebase_admin.initialize_app`. The ``get_app`` /
  ``initialize_app`` pair is additionally wrapped so that a concurrent
  "already exists" race degrades to reusing the existing app rather than
  crashing. The net effect: calling ``get_firestore_client`` any number of
  times, from any number of call sites, initializes Firebase at most once and
  never raises on the second call.

- **Credential discovery (Option a — both auth paths).**
  :class:`credentials.ApplicationDefault` runs Google's standard ADC discovery.
  Its first step loads the service-account file named by
  ``GOOGLE_APPLICATION_CREDENTIALS`` (the team convention, e.g.
  ``serviceAccount.json``); when that variable is unset it falls back to user
  credentials from ``gcloud auth application-default login``. So **both** auth
  paths work with no code branching. Relative credential paths (such as
  ``serviceAccount.json``) resolve against the current working directory —
  **run backend commands from the repo root** so that path resolves.

- **``.env`` is loaded before Firebase initializes.** The first time an app is
  initialized we call :func:`dotenv.load_dotenv` on ``backend/.env`` (if
  present) so ``GOOGLE_APPLICATION_CREDENTIALS``, ``FIREBASE_PROJECT_ID`` and
  friends are in the environment *before* ``ApplicationDefault`` reads them.
  ``load_dotenv`` never overrides variables already exported in the shell
  (``override=False``), so an explicit environment always wins, and it is a
  no-op when ``python-dotenv`` is not installed or no ``.env`` exists.

- **Firestore emulator seam (Requirement 13.2).** The Google client libraries
  honor the ``FIRESTORE_EMULATOR_HOST`` environment variable automatically — if
  it is set, the returned client talks to the local emulator instead of a live
  project, with no credential exchange. We therefore do *not* special-case the
  emulator in the client-creation path. As a convenience, if a non-empty
  ``firestore_emulator_host`` is present on the :class:`Config`, we mirror it
  into ``os.environ["FIRESTORE_EMULATOR_HOST"]`` *before* creating the client,
  so callers that configure the emulator purely through ``Config`` (e.g. a
  ``.env`` entry) still get emulator routing without exporting the env var
  themselves. We never overwrite an env var the operator set directly — an
  explicit environment value always wins.

- **No secrets in logs.** This module logs nothing sensitive. Credentials and
  project identifiers are never emitted; if diagnostic logging is ever added
  here it must route through :mod:`backend.logging_safe`, which redacts
  secret-shaped fields.

Requirements: 1.5, 13.2.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import firebase_admin
from firebase_admin import credentials, firestore

if TYPE_CHECKING:  # pragma: no cover - import only for type checkers
    from google.cloud.firestore import Client as FirestoreClient

    from backend.config import Config

__all__ = ["get_firestore_client"]

# Name of the environment variable the Google client libraries read to route
# Firestore traffic to a local emulator. Defined here so the one string lives
# in one place.
_FIRESTORE_EMULATOR_HOST_ENV = "FIRESTORE_EMULATOR_HOST"

# Path to the backend's local env file, resolved relative to this module so it
# works regardless of the process working directory.
_BACKEND_ENV_PATH = os.path.join(os.path.dirname(__file__), ".env")

# Guard so .env is loaded at most once per process.
_dotenv_loaded = False


def _load_env_once() -> None:
    """Load ``backend/.env`` into the environment before credentials are read.

    Idempotent and dependency-tolerant: a no-op after the first call, when
    ``python-dotenv`` is not installed, or when no ``backend/.env`` exists.
    ``override=False`` means a variable already exported in the shell always
    wins over the file, so deliberate overrides are never clobbered. This runs
    before :class:`credentials.ApplicationDefault` so that
    ``GOOGLE_APPLICATION_CREDENTIALS`` and ``FIREBASE_PROJECT_ID`` from the file
    are visible to ADC discovery (Option a — both auth paths).
    """
    global _dotenv_loaded
    if _dotenv_loaded:
        return
    try:
        from dotenv import load_dotenv  # lazy: optional dependency
    except ImportError:
        _dotenv_loaded = True
        return
    load_dotenv(_BACKEND_ENV_PATH, override=False)
    _dotenv_loaded = True


def _resolve_config(config: "Config | None") -> "Config":
    """Return a usable :class:`Config`, loading one lazily if not supplied.

    The import of :mod:`backend.config` is intentionally deferred to call time
    rather than module top level. That keeps this module importable even while
    ``config.py`` is being written in the same wave, and preserves the
    no-side-effect-on-import guarantee: nothing reads the environment until a
    caller actually asks for a client.
    """
    if config is not None:
        return config

    from backend.config import load_config  # lazy, local import by design

    return load_config()


def _apply_emulator_host(config: "Config") -> None:
    """Mirror ``config.firestore_emulator_host`` into the environment, if set.

    The Google client libraries pick up ``FIRESTORE_EMULATOR_HOST`` from the
    process environment automatically, so this is the only thing needed to
    route the returned client to the emulator (Requirement 13.2). We only set
    the variable when the config carries a non-empty value **and** the operator
    has not already exported one: an explicit environment value always wins, so
    we never clobber a deliberate override.
    """
    host = getattr(config, "firestore_emulator_host", None)
    if not host:
        return
    if os.environ.get(_FIRESTORE_EMULATOR_HOST_ENV):
        return
    os.environ[_FIRESTORE_EMULATOR_HOST_ENV] = host


def _ensure_default_app(project_id: str) -> firebase_admin.App:
    """Return the default Firebase app, initializing it at most once.

    Idempotency is guaranteed by checking for an existing default app first.
    ``firebase_admin.get_app()`` raises ``ValueError`` when no app has been
    initialized yet; in that case we initialize with Application Default
    Credentials and the configured project id (Requirement 1.5). The
    initialize call is itself guarded against an "already exists" race so that
    a second caller that lost the race reuses the existing app instead of
    crashing.
    """
    try:
        return firebase_admin.get_app()
    except ValueError:
        pass  # no default app yet -> initialize below

    # Load backend/.env before ADC discovery so GOOGLE_APPLICATION_CREDENTIALS
    # and FIREBASE_PROJECT_ID from the file are visible to ApplicationDefault.
    _load_env_once()

    cred = credentials.ApplicationDefault()
    options = {"projectId": project_id} if project_id else None
    try:
        return firebase_admin.initialize_app(cred, options)
    except ValueError:
        # Another path initialized the default app between our get_app() check
        # and this call. Reuse it rather than propagating "app already exists".
        return firebase_admin.get_app()


def get_firestore_client(config: "Config | None" = None) -> "FirestoreClient":
    """Initialize Firebase (idempotently) and return a Firestore client.

    Parameters
    ----------
    config:
        An optional :class:`backend.config.Config`. When ``None`` (the default)
        the configuration is loaded lazily via ``backend.config.load_config``.
        Passing an explicit config keeps coupling light and makes the function
        easy to drive from tests.

    Behavior
    --------
    1. Resolves configuration (supplied or lazily loaded).
    2. If ``config.firestore_emulator_host`` is set and the operator has not
       already exported ``FIRESTORE_EMULATOR_HOST``, mirrors it into the
       environment so the returned client talks to the Firestore emulator
       (Requirement 13.2).
    3. Idempotently initializes the default Firebase app with Application
       Default Credentials and ``config.firebase_project_id`` (Requirement
       1.5); repeated calls reuse the existing app and never raise.
    4. Returns a Firestore client. The client honors
       ``FIRESTORE_EMULATOR_HOST`` transparently via the Google client
       libraries, so no emulator special-casing is needed here.

    Notes
    -----
    This performs real credential discovery when first initializing the app, so
    the first successful call requires ADC to be available in the environment.
    Resolving live credentials is exercised by the credential-dependent
    acceptance step, not by offline import checks.
    """
    resolved = _resolve_config(config)

    # Honor the emulator seam before any client is created.
    _apply_emulator_host(resolved)

    project_id = getattr(resolved, "firebase_project_id", None)
    _ensure_default_app(project_id)

    return firestore.client()
