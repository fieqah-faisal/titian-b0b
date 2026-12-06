"""Extraction cache: sha256(text) -> structured extraction result.

The demo pastes the same handful of SOS messages repeatedly. Calling Gemini
every time is slow and burns quota, so the backend caches each *successful*
extraction keyed by a hash of the exact source text (Requirement 15). A repeated
message then returns instantly from disk.

Safety and correctness rules (Requirement 15):

* **Validation is never bypassed.** The cache stores only the raw extractor
  *output dict*. The processor still runs every cached result through the same
  Validator as a fresh extraction, so a cache hit can never put an unvalidated
  or contract-invalid case into Firestore. This module deliberately knows
  nothing about validation.
* **No secrets in the cache.** Keys are a sha256 of the input text; values are
  structured extraction fields only. The Gemini API key, Firebase credentials,
  and service-account contents are never written here. (The input text itself
  is *hashed* into the key, not stored in plaintext as a key; the value dict may
  contain ``original_text`` as the extractor returns it, which is report
  content, not a secret.)
* **Fail-soft (Requirement 15.6).** A missing, unreadable, or malformed
  ``cache.json`` is treated as an empty cache; a write failure is swallowed so a
  cache problem never breaks processing. The cache is an optimization, not a
  source of truth.
* **Git-ignored on disk (Requirement 15.4).** The default path is ``cache.json``
  at the repo root, which the root ``.gitignore`` already excludes.
* **Bypassable (Requirement 15.7).** ``ExtractionCache(enabled=False)`` turns
  every ``get`` into a miss and every ``set`` into a no-op, so the real
  extractor path can be exercised directly.

Pure standard library (``json``, ``hashlib``, ``os``); no firebase/genai
imports, so this stays importable and testable offline.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
from typing import Any

# Default cache location: repo root (parent of the backend/ package). The root
# .gitignore already lists cache.json, so cached results never enter version
# control (Requirement 15.4).
_DEFAULT_CACHE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "cache.json"
)


def cache_key(text: str) -> str:
    """Return the deterministic cache key for a source text (sha256 hex).

    Hashing (rather than using the raw text as the key) keeps keys fixed-length
    and avoids putting the full SOS text in the key position (Requirement 15.1).
    """
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class ExtractionCache:
    """A tiny JSON-file cache of ``sha256(text) -> extraction output dict``.

    The cache is loaded once on construction and written back on each ``set``
    (atomically via a temp file + replace). All disk errors are swallowed so the
    cache can never break the processing pipeline.
    """

    def __init__(self, path: str | None = None, *, enabled: bool = True) -> None:
        """Create a cache.

        Args:
            path: Cache file path. Defaults to ``cache.json`` at the repo root.
            enabled: When ``False``, the cache is a no-op — every ``get`` misses
                and every ``set`` does nothing (Requirement 15.7, bypass).
        """
        self.path = path or _DEFAULT_CACHE_PATH
        self.enabled = enabled
        self._store: dict[str, dict[str, Any]] = {} if not enabled else self._load()

    def _load(self) -> dict[str, dict[str, Any]]:
        """Load the cache file, returning an empty dict on any problem."""
        try:
            with open(self.path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict):
            return {}
        # Keep only well-formed string-keyed dict entries.
        return {
            k: v
            for k, v in data.items()
            if isinstance(k, str) and isinstance(v, dict)
        }

    def get(self, text: str) -> dict[str, Any] | None:
        """Return the cached extraction output for ``text``, or ``None``.

        Always a miss when the cache is disabled (Requirement 15.7). A hit
        returns a *copy* so a caller mutating the result cannot corrupt the
        in-memory store.
        """
        if not self.enabled:
            return None
        hit = self._store.get(cache_key(text))
        # Deep copy so a caller mutating a nested list (e.g. ``needs``) in the
        # returned dict cannot corrupt the in-memory store.
        return copy.deepcopy(hit) if hit is not None else None

    def set(self, text: str, result: dict[str, Any]) -> None:
        """Store ``result`` as the cached extraction output for ``text``.

        A no-op when disabled. Persists to disk atomically; any write error is
        swallowed (Requirement 15.6) so a read-only or full disk never breaks
        processing.
        """
        if not self.enabled:
            return
        # Deep copy on store too, so later mutation of the caller's dict (incl.
        # nested lists) cannot change what's cached.
        self._store[cache_key(text)] = copy.deepcopy(result)
        self._flush()

    def _flush(self) -> None:
        """Write the store to disk atomically, swallowing any error."""
        tmp = f"{self.path}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self._store, fh, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
        except OSError:
            # Best-effort: clean up the temp file if we can, then give up.
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass
