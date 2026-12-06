"""The shared ``process_report`` core, pending query, and listener seam.

This module is the **single code path** for SOS intake (Requirement 2.1): both
the one-shot ``Process_Pending_Command`` and the (inactive) ``Listener_Seam``
route every report through :func:`process_report`, so intake behaviour cannot
drift between batch and live invocation (Requirements 2.1, 2.4).

``process_report`` wires together the already-built, independently-tested
pieces:

* :mod:`backend.extractor` — the swappable ``extract(text) -> dict`` interface
  (fake offline / real Gemini), selected by injecting a concrete extractor into
  :class:`Deps`;
* :func:`backend.validator.validate` — the single ``cases/`` contract
  enforcement point, which also copies ``original_text`` verbatim from the
  passed-in report text (Requirement 4.6);
* :func:`backend.case_writer.write_case_for_report` — the single-transaction
  create-case + link-report write (Requirements 8, 9);
* :func:`backend.logging_safe.safe_log` — the only logging entry point, which
  guarantees ``report.text`` and secrets are never emitted (Requirement 9.5).

Side-effect discipline
-----------------------
``process_report`` is pure of side effects except for (1) the Firestore write
performed by :mod:`backend.case_writer` and (2) structured logging through
:func:`~backend.logging_safe.safe_log`. It performs no other I/O, mutates no
module state, and never logs ``report.text`` or any secret — only safe fields
(the report id, the outcome kind, and a short reason/failure category) ever
reach the log (Requirements 9.5, 11.1, 11.2).

Import safety
-------------
This module must import **without a live Firebase connection**. It imports
:mod:`backend.case_writer` (which in turn imports ``firebase_admin`` — a cheap,
credential-free import that only reaches for credentials when an app is
actually initialized) and the pure helpers above. It never initializes
Firebase or opens a connection at import time. ``google-genai`` is not imported
here at all. Firestore *types* are referenced only under
``TYPE_CHECKING``/defensively, so there is no hard runtime dependency on any
particular Firestore class.

The Outcome model
-----------------
:func:`process_report` returns an :class:`Outcome`: an enum
:class:`ProcessOutcome` paired with a small immutable value object, mirroring
the ``ValidationResult`` / ``WriteResult`` shapes used by the sibling modules
so the processor tests (Tasks 10.2–10.4) can assert on the kind and payload
directly. The five variants are:

* ``WRITTEN`` — a new case was created and the report linked; ``case_id`` is the
  created case's Firestore auto-id (Requirements 8.1, 8.2, 9.1).
* ``REJECTED`` — the validator rejected the extractor result; ``reason`` is a
  short category string. No case written; ``report.processed`` stays ``false``
  (Requirements 5.7, 5.8, 9.2).
* ``NOOP_ALREADY_LINKED`` — the report was already linked at the start of the
  write transaction, so nothing was committed (Requirement 8.4).
* ``FAILED`` — the write transaction failed to commit (or another unexpected
  error occurred); ``error_summary`` is a **safe** summary (an exception *type*
  name, never the SOS text or a secret). Nothing was written and
  ``report.processed`` stays ``false``, so the report remains recoverable
  (Requirements 8.6, 9.4, 9.5).
* ``SKIPPED_NOT_PENDING`` — the report did not satisfy the pending-paste
  predicate (``source == "paste"`` AND ``processed`` falsy AND ``text`` is a
  non-empty string) at the moment it was handed to :func:`process_report`.
  Represented as its **own** variant, distinct from ``NOOP_ALREADY_LINKED``
  (which means "already linked in Firestore"), so Property 1 can assert
  selection precisely (Requirements 2.2, 4.1).

Accepted report input shapes
-----------------------------
:func:`process_report` normalizes its ``report`` argument so the same core
serves both the emulator tests (which pass real Firestore snapshots) and the
offline unit/property tests (which pass lightweight stand-ins). It accepts any
of:

* a Firestore ``DocumentSnapshot`` — exposes ``.id`` and ``.to_dict()`` (and
  usually ``.reference``);
* a Firestore ``DocumentReference`` — exposes ``.id`` and ``.get()`` returning
  a snapshot; the fields are read via ``.get().to_dict()``;
* a plain mapping (``dict``) — must carry an ``id`` key plus the report fields
  (``source``, ``text``, ``processed``, ``case_id``);
* any lightweight object exposing an ``id`` attribute plus the report fields as
  attributes **or** via a ``to_dict()`` method.

From whichever shape, the id and the four fields ``source`` / ``text`` /
``processed`` / ``case_id`` are extracted. When a ``DocumentReference`` is
available it is passed to the writer (so the transaction operates on the real
ref); otherwise the report id string is passed and the writer resolves it
against the ``reports/`` collection.

Requirements: 2.1, 2.2, 2.3, 2.4, 4.1, 4.6, 5.8, 9.2, 9.5.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any, Iterable

from backend.cache import ExtractionCache
from backend.case_writer import WriteOutcome, write_case_for_report
from backend.extractor.base import Extractor
from backend.locate import match_landmark
from backend.logging_safe import safe_log
from backend.schema import (
    CASE_CANDIDATES,
    CASE_LANDMARK,
    CASE_LOCATION,
    CASE_LOCATION_STATUS,
    REPORT_CASE_ID,
    REPORT_PROCESSED,
    REPORT_SOURCE,
    REPORT_TEXT,
)
from backend.validator import validate

if TYPE_CHECKING:  # pragma: no cover - import only for type checkers
    from google.cloud.firestore import (
        Client as FirestoreClient,
        DocumentReference,
        DocumentSnapshot,
    )

__all__ = [
    "ProcessOutcome",
    "Outcome",
    "Deps",
    "process_report",
    "query_pending_paste_reports",
    "run_process_pending",
    "listener_seam",
]

# The ingestion channels Checkpoint 1 processes. Both the dashboard paste box
# (source "paste") and Person C's Telegram bot (source "telegram") write text
# reports with the same reports/ contract, so the intake core handles both.
# Kept as module constants so the predicate and the pending query agree in one
# place (Requirement 4.1, extended to accept telegram-sourced text reports).
_PASTE_SOURCE = "paste"
_TELEGRAM_SOURCE = "telegram"
_TEXT_SOURCES = (_PASTE_SOURCE, _TELEGRAM_SOURCE)

# Firestore collection the pending query reads (contract-fixed).
_REPORTS_COLLECTION = "reports"


# ---------------------------------------------------------------------------
# Outcome model
# ---------------------------------------------------------------------------


class ProcessOutcome(Enum):
    """The kind of an :class:`Outcome` returned by :func:`process_report`.

    See the module docstring for the full semantics of each variant.
    """

    WRITTEN = "written"
    REJECTED = "rejected"
    NOOP_ALREADY_LINKED = "noop_already_linked"
    FAILED = "failed"
    SKIPPED_NOT_PENDING = "skipped_not_pending"


@dataclass(frozen=True, slots=True)
class Outcome:
    """Immutable result of :func:`process_report`.

    ``kind`` is the :class:`ProcessOutcome`. The payload fields are populated
    per variant and are otherwise ``None``:

    * ``WRITTEN`` -> ``case_id`` is the created case's Firestore auto-id;
    * ``REJECTED`` -> ``reason`` is the validator's short rejection message;
    * ``FAILED`` -> ``error_summary`` is a **safe** summary (an exception type
      name, never the SOS text or a secret);
    * ``NOOP_ALREADY_LINKED`` / ``SKIPPED_NOT_PENDING`` -> no payload.

    The convenience constructors keep each shape well-formed.
    """

    kind: ProcessOutcome
    case_id: str | None = None
    reason: str | None = None
    error_summary: str | None = None

    # -- constructors -------------------------------------------------------

    @classmethod
    def written(cls, case_id: str) -> "Outcome":
        """A new case was created and the report linked (Requirements 8.1, 9.1)."""
        return cls(kind=ProcessOutcome.WRITTEN, case_id=case_id)

    @classmethod
    def rejected(cls, reason: str) -> "Outcome":
        """The validator rejected the result; no write (Requirements 5.8, 9.2)."""
        return cls(kind=ProcessOutcome.REJECTED, reason=reason)

    @classmethod
    def noop_already_linked(cls) -> "Outcome":
        """The report was already linked; nothing committed (Requirement 8.4)."""
        return cls(kind=ProcessOutcome.NOOP_ALREADY_LINKED)

    @classmethod
    def failed(cls, error_summary: str) -> "Outcome":
        """The write failed; report stays recoverable (Requirements 8.6, 9.4)."""
        return cls(kind=ProcessOutcome.FAILED, error_summary=error_summary)

    @classmethod
    def skipped_not_pending(cls) -> "Outcome":
        """The report was not a pending paste report (Requirements 2.2, 4.1)."""
        return cls(kind=ProcessOutcome.SKIPPED_NOT_PENDING)

    # -- convenience predicates --------------------------------------------

    @property
    def is_written(self) -> bool:
        """True when a case was created and the report linked."""
        return self.kind is ProcessOutcome.WRITTEN


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Deps:
    """Injectable dependency container for the processing core.

    Holding the Firestore client and the selected extractor here (rather than
    importing a concrete extractor or constructing a client inside
    :func:`process_report`) keeps the core testable: offline tests inject a
    :class:`~backend.extractor.fake.FakeExtractor` and either the Firestore
    emulator client or a mock ``db``; production wires the real client (from
    :func:`backend.firebase_client.get_firestore_client`) and the extractor
    selected by configuration (Requirement 3.6). The extractor is swapped
    without touching :func:`process_report` (Requirements 2.1, 3.6).

    Fields:

    ``db``
        A Firestore client (``firebase_admin.firestore.client()`` or an
        emulator/mock equivalent). Used for the pending query and handed to the
        ``Case_Writer`` transaction.
    ``extractor``
        Any object satisfying the :class:`~backend.extractor.base.Extractor`
        protocol (``extract(text) -> dict``).
    ``cache``
        Optional :class:`~backend.cache.ExtractionCache`. When present and
        enabled, a cache hit on the report text skips the extractor call for an
        instant demo (Requirement 15); the cached result still goes through the
        validator. ``None`` disables caching entirely (every text is extracted
        fresh).
    ``landmarks_path``
        Optional path to the landmark GeoJSON used by the locate step
        (Requirement 7). ``None`` uses :mod:`backend.locate`'s default
        (``data/landmarks.geojson``). A missing/unreadable file yields no
        candidates and ``location_status == "uncertain"`` (fail-soft).
    """

    db: Any
    extractor: Extractor
    cache: ExtractionCache | None = None
    landmarks_path: str | None = None


# ---------------------------------------------------------------------------
# Report normalization
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _NormalizedReport:
    """The report id, its fields, and (when available) its DocumentReference.

    ``ref`` is a Firestore ``DocumentReference`` when the input exposed one
    (snapshot/reference inputs); it is ``None`` for plain mapping/object inputs,
    in which case the writer is handed ``report_id`` and resolves the ref
    itself.
    """

    report_id: str | None
    fields: dict[str, Any]
    ref: Any | None


def _normalize_report(report: Any) -> _NormalizedReport:
    """Extract ``(id, fields, ref)`` from any accepted report input shape.

    Tolerant of the shapes documented in the module docstring: a Firestore
    ``DocumentSnapshot``, a ``DocumentReference``, a plain mapping with an
    ``id`` key, or a lightweight object exposing ``id`` plus the fields as
    attributes or via ``to_dict()``. Never raises for a missing field: an
    absent field simply surfaces as ``None`` in ``fields`` and is handled by
    the pending-paste predicate.
    """
    # --- DocumentReference: has .id and .get() but no .to_dict() of its own.
    #     Resolve the snapshot and recurse-ish into the snapshot handling.
    if _looks_like_reference(report):
        ref = report
        report_id = getattr(ref, "id", None)
        try:
            snapshot = ref.get()
        except Exception:
            # Cannot read the doc (e.g. no connection). Treat as empty fields;
            # the predicate will skip it rather than raising here.
            return _NormalizedReport(report_id=report_id, fields={}, ref=ref)
        fields = _fields_from_snapshot(snapshot)
        return _NormalizedReport(report_id=report_id, fields=fields, ref=ref)

    # --- DocumentSnapshot: has .id and .to_dict(); usually .reference.
    if _looks_like_snapshot(report):
        report_id = getattr(report, "id", None)
        fields = _fields_from_snapshot(report)
        ref = getattr(report, "reference", None)
        return _NormalizedReport(report_id=report_id, fields=fields, ref=ref)

    # --- Plain mapping: an ``id`` key plus the report fields.
    if isinstance(report, dict):
        report_id = report.get("id")
        # Copy so downstream never mutates the caller's dict; the ``id`` key is
        # harmless to leave in ``fields`` since the predicate reads named keys.
        fields = dict(report)
        return _NormalizedReport(report_id=report_id, fields=fields, ref=None)

    # --- Lightweight object: ``id`` attribute plus fields via to_dict() or attrs.
    report_id = getattr(report, "id", None)
    ref = getattr(report, "reference", None)
    to_dict = getattr(report, "to_dict", None)
    if callable(to_dict):
        fields = dict(to_dict() or {})
    else:
        fields = {
            REPORT_SOURCE: getattr(report, REPORT_SOURCE, None),
            REPORT_TEXT: getattr(report, REPORT_TEXT, None),
            REPORT_PROCESSED: getattr(report, REPORT_PROCESSED, None),
            REPORT_CASE_ID: getattr(report, REPORT_CASE_ID, None),
        }
    return _NormalizedReport(report_id=report_id, fields=fields, ref=ref)


def _fields_from_snapshot(snapshot: Any) -> dict[str, Any]:
    """Return a snapshot's fields as a dict, tolerating a None/empty document."""
    to_dict = getattr(snapshot, "to_dict", None)
    if callable(to_dict):
        return dict(to_dict() or {})
    return {}


def _looks_like_snapshot(report: Any) -> bool:
    """Heuristically detect a Firestore ``DocumentSnapshot``.

    A snapshot exposes both ``id`` and a callable ``to_dict``. A plain ``dict``
    also has ``to_dict``? No — but it is handled earlier; here we additionally
    require it is *not* a ``dict`` so a mapping never misclassifies.
    """
    if isinstance(report, dict):
        return False
    return hasattr(report, "id") and callable(getattr(report, "to_dict", None))


def _looks_like_reference(report: Any) -> bool:
    """Heuristically detect a Firestore ``DocumentReference``.

    A reference exposes ``id`` and a callable ``get`` but **no** ``to_dict`` of
    its own (its data is fetched via ``get()``). Excluding anything with a
    ``to_dict`` keeps snapshots and mappings out of this branch.
    """
    if isinstance(report, dict):
        return False
    if callable(getattr(report, "to_dict", None)):
        return False
    return hasattr(report, "id") and callable(getattr(report, "get", None))


# ---------------------------------------------------------------------------
# The pending-paste predicate
# ---------------------------------------------------------------------------


def _is_pending_text_report(fields: dict[str, Any]) -> bool:
    """Return True iff ``fields`` describe a pending text report to process.

    The predicate (Requirement 4.1, extended): ``source`` is a text channel
    (``"paste"`` or ``"telegram"``) AND ``processed`` is falsy (``false`` /
    absent) AND ``text`` is a **non-empty string** (a non-null ``str`` with at
    least one character). ``text`` being ``None``, a non-string, or the empty
    string fails the guard — so a Telegram *image-only* report (``text`` null,
    ``image_b64`` set) is correctly skipped, since screenshot extraction is out
    of scope for Checkpoint 1. This mirrors the query filter (``source in
    {paste, telegram}`` AND ``processed == false``) and adds the non-empty text
    guard the design places inside :func:`process_report` rather than in the
    query.
    """
    if fields.get(REPORT_SOURCE) not in _TEXT_SOURCES:
        return False
    if fields.get(REPORT_PROCESSED):  # True (or any truthy) -> not pending
        return False
    text = fields.get(REPORT_TEXT)
    if not isinstance(text, str) or text == "":
        return False
    return True


# ---------------------------------------------------------------------------
# Locate step (Requirement 7, Option a)
# ---------------------------------------------------------------------------


def _apply_locate(case: dict[str, Any], landmarks_path: str | None) -> None:
    """Enrich an accepted ``case`` with landmark candidates, in place.

    If ``case[landmark]`` is set, match it against the landmark file and, when
    one or more landmarks match, fill ``case[candidates]`` with ``{name, lat,
    lon}`` maps and set ``case[location_status] = "located"``. ``location`` is
    left ``None`` — a landmark match provides candidates, never a confirmed
    position (Requirements 7.2, 7.4, 7.5).

    With no landmark, or no match, the case is left exactly as the validator
    produced it (empty ``candidates``; ``location_status`` "uncertain" for a
    landmark-only case, else "unknown"). The match is fail-soft via
    :func:`backend.locate.match_landmark`: a missing/unreadable landmark file
    simply yields no candidates (Requirement 7.7).
    """
    landmark = case.get(CASE_LANDMARK)
    if not landmark:
        return
    candidates = match_landmark(landmark, path=landmarks_path)
    if not candidates:
        return
    case[CASE_CANDIDATES] = candidates
    case[CASE_LOCATION_STATUS] = "located"
    # Invariant: a landmark match never asserts an exact location (R7.2).
    case[CASE_LOCATION] = None


# ---------------------------------------------------------------------------
# The shared processing core (Requirement 2.1)
# ---------------------------------------------------------------------------


def process_report(report: Any, deps: Deps) -> Outcome:
    """Process one report end-to-end: the single intake code path (R2.1).

    Steps:

    1. Normalize ``report`` to its id, fields, and (if available) its
       ``DocumentReference`` (see the module docstring for accepted shapes).
    2. Re-check the pending-paste predicate (``source == "paste"`` AND
       ``processed`` falsy AND ``text`` a non-empty string). If it is not a
       pending paste report, return :meth:`Outcome.skipped_not_pending`
       (Requirements 2.2, 4.1).
    3. Extract candidate fields with ``deps.extractor.extract(text)``.
    4. Validate with :func:`backend.validator.validate`, passing the report's
       ``text`` as ``report_text`` so ``original_text`` is copied verbatim
       (Requirement 4.6). On rejection, :func:`~backend.logging_safe.safe_log`
       a text-free event and return :meth:`Outcome.rejected`; no case is
       written and ``report.processed`` stays ``false`` (Requirements 5.8,
       9.2).
    5. On acceptance, call
       :func:`backend.case_writer.write_case_for_report`. Map ``WRITTEN`` ->
       :meth:`Outcome.written`, ``NOOP_ALREADY_LINKED`` ->
       :meth:`Outcome.noop_already_linked`. If the write raises (commit
       failure), :func:`~backend.logging_safe.safe_log` a text-free failure
       event and return :meth:`Outcome.failed` with a safe summary so the
       report stays recoverable (Requirements 8.6, 9.4, 9.5).

    Side effects are limited to the ``Case_Writer`` Firestore write and
    ``safe_log``. ``report.text`` and secrets are never logged — only the
    report id, outcome kind, and a reason/failure category (Requirement 9.5).
    """
    normalized = _normalize_report(report)
    report_id = normalized.report_id
    fields = normalized.fields

    # (2) Re-check the predicate. Not a pending text report -> skip.
    if not _is_pending_text_report(fields):
        safe_log(
            "process_report.skipped_not_pending",
            report_id=report_id,
            outcome=ProcessOutcome.SKIPPED_NOT_PENDING.value,
        )
        return Outcome.skipped_not_pending()

    text = fields[REPORT_TEXT]  # guaranteed a non-empty str by the predicate

    # (3) Extract, with an optional cache in front (Requirement 15). A cache hit
    #     returns the stored extractor output and skips the extractor call for an
    #     instant demo; a miss extracts fresh and stores the result. The cached
    #     result still flows through the validator below, so caching never
    #     bypasses contract validation (Requirement 15.3). An extractor error
    #     becomes a safe FAILED, never a leak.
    raw = deps.cache.get(text) if deps.cache is not None else None
    if raw is None:
        try:
            raw = deps.extractor.extract(text)
        except Exception as exc:  # noqa: BLE001 - surfaced as a safe FAILED outcome
            summary = type(exc).__name__
            safe_log(
                "process_report.extract_failed",
                report_id=report_id,
                outcome=ProcessOutcome.FAILED.value,
                error=summary,
            )
            return Outcome.failed(summary)
        if deps.cache is not None:
            # Best-effort store; cache write errors are swallowed inside set().
            deps.cache.set(text, raw)

    # (4) Validate. ``report_text=text`` makes the validator copy original_text
    #     byte-for-byte from the report, never from the extractor (R4.6).
    result = validate(raw, report_text=text)
    if not result.ok:
        # Rejected: no write, report.processed stays false (R5.8, R9.2). The
        # reason is a short category string and carries no SOS text, so it is
        # safe to log.
        safe_log(
            "process_report.rejected",
            report_id=report_id,
            outcome=ProcessOutcome.REJECTED.value,
            reason=result.reason,
        )
        return Outcome.rejected(result.reason or "rejected")

    # (4.5) Locate (Requirement 7, Option a). If the validated case carries a
    #       landmark, match it against data/landmarks.geojson. Matches populate
    #       the ``candidates`` array with {name, lat, lon} maps and bump
    #       ``location_status`` to "located" — but ``location`` stays None: a
    #       landmark match offers candidates for the Dashboard_User to confirm,
    #       it never asserts an exact position (Requirements 7.2, 7.4, 7.5).
    #       No match leaves candidates empty and the status as the validator set
    #       it ("uncertain" for a landmark-only case). The locate read is
    #       fail-soft: a missing/unreadable landmark file yields no candidates
    #       and never fails the report (Requirement 7.7).
    _apply_locate(result.case, deps.landmarks_path)

    # (5) Accepted -> transactional write. Prefer the DocumentReference when we
    #     have one (real snapshot/ref inputs); otherwise hand the writer the id
    #     string and let it resolve the ref against reports/.
    write_target = normalized.ref if normalized.ref is not None else report_id
    if write_target is None:
        # No ref and no id: we cannot locate the report to link. Treat as a
        # safe failure rather than raising, so batch runs continue.
        safe_log(
            "process_report.failed",
            report_id=report_id,
            outcome=ProcessOutcome.FAILED.value,
            error="missing report id and reference",
        )
        return Outcome.failed("missing report id and reference")

    try:
        write_result = write_case_for_report(deps.db, write_target, result.case)
    except Exception as exc:  # noqa: BLE001 - commit failure -> safe FAILED (R8.6, R9.4)
        # Nothing was committed (the transaction is all-or-nothing), so the
        # report's case_id/report_ids/processed are unchanged and it stays
        # eligible for retry. Log only a safe summary — never report.text or a
        # secret (R9.5).
        summary = type(exc).__name__
        safe_log(
            "process_report.write_failed",
            report_id=report_id,
            outcome=ProcessOutcome.FAILED.value,
            error=summary,
        )
        return Outcome.failed(summary)

    if write_result.kind is WriteOutcome.WRITTEN:
        safe_log(
            "process_report.written",
            report_id=report_id,
            outcome=ProcessOutcome.WRITTEN.value,
            case_id=write_result.case_id,
        )
        return Outcome.written(write_result.case_id or "")

    # The only other WriteOutcome is NOOP_ALREADY_LINKED (Requirement 8.4).
    safe_log(
        "process_report.noop_already_linked",
        report_id=report_id,
        outcome=ProcessOutcome.NOOP_ALREADY_LINKED.value,
    )
    return Outcome.noop_already_linked()


# ---------------------------------------------------------------------------
# Pending-paste query (Requirement 2.2)
# ---------------------------------------------------------------------------


def query_pending_paste_reports(db: Any) -> Iterable[Any]:
    """Query ``reports/`` for pending paste reports (Requirements 2.2, 4.1).

    Returns the Firestore query result (an iterable of ``DocumentSnapshot``)
    for ``reports/`` where ``source == "paste"`` AND ``processed == false``.

    The **non-null / non-empty text guard** is deliberately *not* expressed in
    this query — Firestore cannot filter on "field is a non-empty string" in a
    single equality query, and the design places that guard inside
    :func:`process_report`'s pending-paste predicate (see design.md's Property 1
    note). So a report that matches ``source``/``processed`` here but has a
    missing/empty/non-string ``text`` is still returned by this query and is
    then correctly skipped (``SKIPPED_NOT_PENDING``) by :func:`process_report`.
    """
    collection = db.collection(_REPORTS_COLLECTION)
    query = collection.where(REPORT_SOURCE, "in", list(_TEXT_SOURCES)).where(
        REPORT_PROCESSED, "==", False
    )
    return query.stream()


# ---------------------------------------------------------------------------
# One-shot command body (Requirement 2.2)
# ---------------------------------------------------------------------------


def run_process_pending(deps: Deps) -> list[Outcome]:
    """``Process_Pending_Command`` body: query + process each (Requirement 2.2).

    Queries the current pending paste reports via
    :func:`query_pending_paste_reports` and passes each one through the shared
    :func:`process_report` core, collecting and returning the outcomes in query
    order. This is the one-shot batch entry point the CLI's ``process-pending``
    command dispatches to; it shares the exact same core as the (inactive)
    listener seam, so behaviour cannot diverge (Requirements 2.1, 2.4).
    """
    outcomes: list[Outcome] = []
    for report in query_pending_paste_reports(deps.db):
        outcomes.append(process_report(report, deps))
    return outcomes


# ---------------------------------------------------------------------------
# Listener seam — DEFINED but NOT activated in Checkpoint 1 (Requirement 2.3)
# ---------------------------------------------------------------------------


def listener_seam(db: Any, deps: Deps, *, activate: bool = False) -> Any:
    """``Listener_Seam``: defined, routed to the same core, inert in C1.

    When enabled (Checkpoint 2), this would attach a Firestore ``on_snapshot``
    listener to the pending-paste query and route **each changed report through
    the same** :func:`process_report` core, so the live listener and the
    one-shot command share one intake path (Requirements 2.3, 2.4).

    It is **not activated in Checkpoint 1**. Activation is gated behind the
    explicit, default-``False`` ``activate`` flag, so importing this module,
    running :func:`run_process_pending`, or calling ``listener_seam(db, deps)``
    with no flag is completely inert: no listener is attached, no callback is
    registered, and no background thread starts. Nothing in this module (in
    particular :func:`run_process_pending`) ever calls this function.

    Parameters
    ----------
    db:
        A Firestore client. Only read to build the pending-paste query when
        ``activate`` is True.
    deps:
        The :class:`Deps` forwarded to :func:`process_report` for each changed
        report.
    activate:
        Must be explicitly set to ``True`` to attach the listener. Left
        ``False`` in Checkpoint 1 (Requirement 2.3), in which case the function
        returns ``None`` without touching Firestore.

    Returns
    -------
    The ``on_snapshot`` watch handle when ``activate`` is True (so a future
    caller can ``unsubscribe()`` it), or ``None`` when inactive.
    """
    if not activate:
        # Checkpoint 1: the seam exists but does nothing. No on_snapshot call,
        # no thread, no connection use (Requirement 2.3).
        return None

    # --- Checkpoint 2 wiring (intentionally not reached in C1) --------------
    # Build the same pending-paste query and route every changed document
    # through the identical process_report core (Requirement 2.4).
    collection = db.collection(_REPORTS_COLLECTION)
    query = collection.where(REPORT_SOURCE, "in", list(_TEXT_SOURCES)).where(
        REPORT_PROCESSED, "==", False
    )

    def _on_snapshot(col_snapshot, changes, read_time) -> None:  # pragma: no cover - C2 only
        """Route each changed report through the shared core (Requirement 2.4)."""
        for doc in col_snapshot:
            process_report(doc, deps)

    return query.on_snapshot(_on_snapshot)
