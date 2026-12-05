"""The ``Extractor`` interface: ``extract(text) -> dict`` (Requirement 3.1).

An :class:`Extractor` converts one raw SOS message into a structured dict of
*candidate* Case fields. Two implementations satisfy this contract — the
credential-free :mod:`backend.extractor.fake` and the Gemini-backed
:mod:`backend.extractor.real_gemini` — and **both feed the identical
Validator**, so the ``cases/`` contract is enforced in exactly one place and
the fake and real paths cannot diverge on what reaches Firestore (Requirement
3.4).

Extraction is best-effort. Any field that is not present or cannot be
determined from the source text is returned as ``None`` (or, for ``needs``, an
empty list) and is **never** replaced with an inferred, default, or invented
value (Requirement 4.8).

Location is deliberately absent from the contract below: **neither
implementation sets ``location``**, because a coordinate map is never derived
from text — not even from a named landmark (Requirement 7.2). The processor and
validator keep ``location = None`` and let the Dashboard_User confirm
coordinates later; a mentioned landmark only populates ``landmark`` and drives
``location_status`` toward ``"uncertain"``.

This module is intentionally import-light: only ``typing`` plus the field-name
constants from :mod:`backend.schema`. It performs no extraction itself and
pulls in no ``firebase-admin`` or ``google-genai`` dependency, so it stays
trivially importable and testable offline. It defines a contract only; it is
exercised through ``fake.py`` and ``real_gemini.py``.

Requirements: 3.1, 4.8, 7.2.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from backend.schema import (
    CASE_LANDMARK,
    CASE_LANGUAGE,
    CASE_LOCATION_STATUS,
    CASE_NEEDS,
    CASE_ORIGINAL_TEXT,
    CASE_PEOPLE,
    CASE_SUMMARY_EN,
)

# ---------------------------------------------------------------------------
# Shared output-key constants
# ---------------------------------------------------------------------------
# The exact spelling of each key an Extractor produces, reusing the ``cases/``
# field-name constants from backend.schema so the extractors and the validator
# agree on key spelling in exactly one place. ``location`` is *not* here: no
# implementation ever sets it (Requirement 7.2).

EXTRACTOR_OUTPUT_KEYS: tuple[str, ...] = (
    CASE_PEOPLE,           # int | None
    CASE_NEEDS,            # list[str]  (raw; the Validator enforces the enum)
    CASE_LANDMARK,         # str | None
    CASE_LANGUAGE,         # str        (raw; the Validator enforces en|bm|mixed)
    CASE_LOCATION_STATUS,  # str        (raw; the Validator enforces the enum)
    CASE_SUMMARY_EN,       # str        (English summary — Requirement 4.7)
    CASE_ORIGINAL_TEXT,    # str        (MUST equal the input text verbatim)
)


@runtime_checkable
class Extractor(Protocol):
    """Converts raw SOS text into a structured dict of candidate Case fields.

    An implementation is any object exposing a compatible :meth:`extract`
    method; no base class need be subclassed (structural typing).
    """

    def extract(self, text: str) -> dict:
        """Return a structured dict of candidate Case fields for ``text``.

        Requirement 3.1. All values are best-effort: a field that is not
        present or cannot be determined from the source text is ``None`` (or an
        empty list for ``needs``) and is **never invented** (Requirement 4.8).

        Keys produced (see :data:`EXTRACTOR_OUTPUT_KEYS`):

        ``people``: ``int | None``
            Head count stated in the message; ``None`` if not stated.
        ``needs``: ``list[str]``
            Raw need strings. The Validator enforces membership of the
            Needs_Enum (dropping non-members and de-duplicating); an
            implementation does not pre-filter against the enum here.
        ``landmark``: ``str | None``
            A mentioned landmark string, or ``None``. A landmark never yields a
            ``location`` — see below.
        ``language``: ``str``
            Raw language tag. The Validator enforces exactly one of ``"en"``,
            ``"bm"``, or ``"mixed"``.
        ``location_status``: ``str``
            Raw status. The Validator enforces one of ``"confirmed"``,
            ``"located"``, ``"uncertain"``, or ``"unknown"``.
        ``summary_en``: ``str``
            An English-language summary of the message, regardless of the
            source language (Requirement 4.7). The Validator rejects a result
            whose ``summary_en`` is missing, non-string, or empty/whitespace.
        ``original_text``: ``str``
            The input ``text``; MUST equal it verbatim (Requirement 4.6). The
            processor re-sets this from ``report.text`` at write time so the
            byte-for-byte guarantee cannot be broken by an extractor.

        **No ``location`` key.** Neither implementation sets ``location``:
        coordinates are never derived from text, not even from a named landmark
        (Requirement 7.2). The processor/validator keep ``location = None`` and
        force ``location_status = "uncertain"`` when only a landmark is present.
        """
        ...
