"""The ``Case_Writer``: single-transaction create-case + link-report.

This module performs the final persistence step of SOS intake. Given a
Firestore client, the source report, and a **validated, contract-complete**
case dict (produced by :mod:`backend.validator`), it creates exactly one
``cases/{auto-id}`` document and links it back to the source
``reports/{id}`` document — the duplicate-guard read, the case creation, and
the report-link update all inside **one** Firestore transaction (Requirements
8.1, 8.2, 8.3, 8.4, 8.6, 9.1, 9.3, 9.4, 6.8).

Why a single transaction
-------------------------
Firestore's Python transaction API supports creating a new document and
updating an existing one in the same transaction. A new case ref is obtained
with ``db.collection("cases").document()``, which allocates an auto-id
*client-side* without writing. Inside the transaction we then:

1. re-read the report (the duplicate guard),
2. if the report already has a non-null ``case_id`` **or** ``processed ==
   true``, commit nothing and report :data:`NOOP_ALREADY_LINKED` (Requirement
   8.4),
3. otherwise ``transaction.set(case_ref, case_doc)`` to create the case and
   ``transaction.update(report_ref, {...})`` to set the report's ``case_id``
   and ``processed = true`` — **both commit together** (Requirements 9.1, 9.3,
   8.2).

Because the guard read and the writes are in the same transaction, between
reading ``case_id``/``processed`` and committing no other worker can interleave
a conflicting write: Firestore aborts and retries on contention. The first
committer links the report; any later attempt re-reads a non-null ``case_id``
(or ``processed == true``) and commits nothing. Processing the same report N
times therefore yields exactly one linked case (Requirements 8.4, 8.5).

Retry safety
------------
Firestore may **re-run** the function decorated with ``@firestore.transactional``
when it detects contention. The inner function is written to be safe to re-run:

* It never mutates the caller's ``case_fields`` dict. On each attempt it builds
  a **fresh** case document with ``dict(case_fields)`` and then stamps
  ``report_ids``, ``created_at``, and ``updated_at`` onto that copy. A retry
  therefore cannot accumulate state (e.g. appended duplicate ``report_ids`` or
  stacked timestamps) in the caller's dict.
* It re-allocates a new case ref on each attempt. This is harmless: a ref
  allocated on a losing attempt is never written (its ``set`` is part of the
  aborted transaction), so no orphan case is created.
* The guard read is part of the same transaction, so a re-run re-observes the
  latest committed report state.

Outcome model
-------------
:func:`write_case_for_report` returns a :class:`WriteResult`:

* :meth:`WriteResult.written` — ``kind == WRITTEN``, ``case_id`` is the created
  case's Firestore auto-id;
* :data:`NOOP_ALREADY_LINKED` (``kind == NOOP_ALREADY_LINKED``) — the report
  was already linked, nothing was written.

On a **commit failure** the underlying exception is **not swallowed**: nothing
is partially written (the transaction guarantees all-or-nothing), the report's
``case_id``/``report_ids``/``processed`` fields are left unchanged, and the
exception propagates to the caller so the processor can record a ``FAILED``
outcome, log safely via :func:`backend.logging_safe.safe_log` (never the raw
SOS text or a secret), and leave the report eligible for retry (Requirements
8.6, 9.4, 9.5). Propagating rather than returning ``FAILED`` here keeps this
module's contract simple — success returns a :class:`WriteResult`, failure
raises — and lets the processor own the single, safe failure-logging path.

Requirements: 8.1, 8.2, 8.3, 8.4, 8.6, 9.1, 9.3, 9.4, 6.8.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any

from firebase_admin import firestore

from backend.schema import (
    CASE_CREATED_AT,
    CASE_REPORT_IDS,
    CASE_UPDATED_AT,
    REPORT_CASE_ID,
    REPORT_PROCESSED,
)

if TYPE_CHECKING:  # pragma: no cover - import only for type checkers
    from google.cloud.firestore import (
        Client as FirestoreClient,
        DocumentReference,
        Transaction,
    )

__all__ = [
    "WriteOutcome",
    "WriteResult",
    "NOOP_ALREADY_LINKED",
    "write_case_for_report",
]

# Collection names (contract-fixed).
_CASES_COLLECTION = "cases"
_REPORTS_COLLECTION = "reports"


class WriteOutcome(Enum):
    """The kind of a :class:`WriteResult`.

    * ``WRITTEN`` — a new case was created and the report linked, both in one
      committed transaction. The accompanying ``case_id`` is the created case's
      Firestore auto-id (Requirements 8.1, 8.2, 9.1).
    * ``NOOP_ALREADY_LINKED`` — the report already had a non-null ``case_id`` or
      ``processed == true`` at the start of the transaction, so nothing was
      committed (Requirement 8.4).

    A failed commit is **not** an outcome here: it surfaces as a raised
    exception (see the module docstring and Requirements 8.6, 9.4).
    """

    WRITTEN = "written"
    NOOP_ALREADY_LINKED = "noop_already_linked"


@dataclass(frozen=True, slots=True)
class WriteResult:
    """Immutable result of :func:`write_case_for_report`.

    ``kind`` is the :class:`WriteOutcome`. ``case_id`` is the created case's
    Firestore auto-id when ``kind is WriteOutcome.WRITTEN``, and ``None`` for a
    no-op.
    """

    kind: WriteOutcome
    case_id: str | None = None

    @classmethod
    def written(cls, case_id: str) -> "WriteResult":
        """Build a ``WRITTEN`` result carrying the created case auto-id."""
        return cls(kind=WriteOutcome.WRITTEN, case_id=case_id)

    @property
    def is_written(self) -> bool:
        """True when a case was created and the report linked."""
        return self.kind is WriteOutcome.WRITTEN


#: Shared sentinel for the "already linked, nothing written" outcome
#: (Requirement 8.4). A singleton so callers can compare by identity
#: (``result is NOOP_ALREADY_LINKED``) as well as by ``result.kind``.
NOOP_ALREADY_LINKED = WriteResult(kind=WriteOutcome.NOOP_ALREADY_LINKED, case_id=None)


def _resolve_report_ref(
    db: "FirestoreClient", report: "DocumentReference | str"
) -> "DocumentReference":
    """Return a report ``DocumentReference`` from a ref or an id string.

    Accepting either keeps the caller flexible: the processor may already hold
    a ``DocumentReference`` from its pending-reports query, or may pass a bare
    report id. A string is resolved against the ``reports/`` collection.
    """
    if isinstance(report, str):
        return db.collection(_REPORTS_COLLECTION).document(report)
    return report


def write_case_for_report(
    db: "FirestoreClient",
    report: "DocumentReference | str",
    case_fields: dict[str, Any],
) -> WriteResult:
    """Create one linked case for ``report`` inside a single transaction.

    Parameters
    ----------
    db:
        A Firestore client (from :func:`backend.firebase_client.get_firestore_client`).
    report:
        Either the source report's ``DocumentReference`` or its id string. An
        id string is resolved against the ``reports/`` collection.
    case_fields:
        The **validated, contract-complete** case dict from
        :mod:`backend.validator` — i.e. *without* ``report_ids``, ``case_id``,
        ``created_at``, or ``updated_at``. This dict is **not mutated**; the
        function copies it before stamping the link fields and timestamps, so
        the caller's dict is safe across Firestore transaction re-runs.

    Returns
    -------
    WriteResult
        :meth:`WriteResult.written` with the created case auto-id when a case
        was created and the report linked (Requirements 8.1, 8.2, 9.1), or
        :data:`NOOP_ALREADY_LINKED` when the report was already linked at the
        start of the transaction (Requirement 8.4).

    Raises
    ------
    Exception
        If the transaction fails to commit, the underlying Firestore exception
        propagates. Nothing is partially written (all-or-nothing), so the
        report's ``case_id``/``report_ids``/``processed`` fields are unchanged
        and the report stays eligible for retry (Requirements 8.6, 9.4). The
        caller is responsible for safe failure logging (Requirement 9.5).
    """
    report_ref = _resolve_report_ref(db, report)
    transaction = db.transaction()
    return _link_report_to_new_case(transaction, db, report_ref, case_fields)


@firestore.transactional
def _link_report_to_new_case(
    transaction: "Transaction",
    db: "FirestoreClient",
    report_ref: "DocumentReference",
    case_fields: dict[str, Any],
) -> WriteResult:
    """Transactional body: guard-read the report, then create+link or no-op.

    Decorated with ``@firestore.transactional`` so that passing the
    ``transaction`` as the first argument runs this whole function inside one
    Firestore transaction, retrying automatically on contention. The function
    is written to be **safe to re-run** (see the module docstring): it builds a
    fresh case doc from a copy of ``case_fields`` on every attempt and never
    mutates the caller's dict, so a retry cannot accumulate ``report_ids`` or
    timestamps.

    Steps:

    (a) re-read the report inside the transaction (duplicate guard);
    (b) if ``case_id`` is non-null OR ``processed == true`` -> commit nothing,
        return :data:`NOOP_ALREADY_LINKED` (Requirement 8.4);
    (c) else allocate a new case ref (client-side auto-id, no write yet), set
        ``report_ids = [report_ref.id]`` and ``created_at``/``updated_at`` to
        server timestamps on a fresh copy of ``case_fields`` (Requirements 8.1,
        6.8), then ``set`` the case and ``update`` the report's ``case_id`` and
        ``processed`` — both committed together (Requirements 9.1, 9.3, 8.2).
    """
    # (a) Re-read the report *inside* the transaction so the guard and the
    #     writes are atomic together.
    snapshot = report_ref.get(transaction=transaction)
    data = snapshot.to_dict() or {}

    # (b) Duplicate guard: a non-null case_id or processed == true means this
    #     report is already linked; commit nothing (Requirement 8.4).
    if data.get(REPORT_CASE_ID) is not None or data.get(REPORT_PROCESSED) is True:
        return NOOP_ALREADY_LINKED

    # (c) Allocate a new case ref: client-side auto-id, no write happens yet.
    case_ref = db.collection(_CASES_COLLECTION).document()

    # Build the case doc on a FRESH COPY so a transaction re-run never mutates
    # or accumulates state in the caller's dict (retry safety).
    case_doc: dict[str, Any] = dict(case_fields)
    case_doc[CASE_REPORT_IDS] = [report_ref.id]          # exactly the source (R8.1)
    case_doc[CASE_CREATED_AT] = firestore.SERVER_TIMESTAMP  # R6.8
    case_doc[CASE_UPDATED_AT] = firestore.SERVER_TIMESTAMP  # R6.8

    # Create the case and link the report — both in this one transaction.
    transaction.set(case_ref, case_doc)                  # create case
    transaction.update(
        report_ref,
        {
            REPORT_CASE_ID: case_ref.id,                 # link (R8.2)
            REPORT_PROCESSED: True,                       # link (R8.2, R9.3)
        },
    )

    return WriteResult.written(case_ref.id)
