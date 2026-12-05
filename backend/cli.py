"""Command-line entry point: ``process-pending`` and ``seed``.

Dispatched from ``python -m backend`` (see :mod:`backend.__main__`). Two
commands:

* ``process-pending`` — query ``reports/`` for pending paste reports and run
  each through the shared :func:`backend.processor.process_report` core,
  printing a one-line outcome per report (Requirement 2.2).
* ``seed`` — write the clearly-labelled fictional fixtures with stable ids for
  Person B's dashboard (Requirement 10), printing the ids written.

Config is loaded **first** via :func:`backend.config.load_config`, which
fail-fasts naming only a missing key and never echoes a secret (Requirement
1.7). Firebase is only reached after config succeeds. The extractor is selected
by config (Requirement 3.6): ``fake`` (default, offline) or ``real`` (Gemini,
imported lazily so the fake path needs neither ``google-genai`` nor a key).

Run backend commands from the **repo root** so a relative
``GOOGLE_APPLICATION_CREDENTIALS`` path (e.g. ``serviceAccount.json``) resolves
and ``data/landmarks.geojson`` / ``cache.json`` are found at their default
locations.
"""

from __future__ import annotations

import argparse
import sys
from typing import Any

from backend.config import ConfigError, load_config
from backend.extractor.base import Extractor

__all__ = ["main", "build_parser"]

_PROG = "python -m backend"


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser with the ``process-pending`` and ``seed`` subcommands."""
    parser = argparse.ArgumentParser(
        prog=_PROG,
        description="Titian backend — Checkpoint 1 SOS intake.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser(
        "process-pending",
        help="Process pending paste reports into cases (one-shot).",
    )
    sub.add_parser(
        "seed",
        help="Write fictional demo fixtures with stable ids for the dashboard.",
    )
    return parser


def _select_extractor(extractor_name: str) -> Extractor:
    """Return the extractor implementation named by config (Requirement 3.6).

    ``fake`` is imported eagerly (credential-free). ``real`` is imported lazily
    so that the offline/fake path never requires ``google-genai``. The config
    loader has already validated ``extractor_name`` against the allowed set, so
    only these two values reach here.
    """
    if extractor_name == "real":
        # Lazy import: only needed for the live Gemini path (Task 14.1).
        from backend.extractor.real_gemini import RealGeminiExtractor

        return RealGeminiExtractor()
    from backend.extractor.fake import FakeExtractor

    return FakeExtractor()


def _build_deps(config: Any) -> Any:
    """Construct the processor :class:`~backend.processor.Deps` from config.

    Imports of :mod:`backend.firebase_client` / :mod:`backend.processor` are
    deferred to here (after config succeeds) so that a config error fail-fasts
    before any Firebase import or client creation.
    """
    from backend.cache import ExtractionCache
    from backend.firebase_client import get_firestore_client
    from backend.processor import Deps

    db = get_firestore_client(config)
    extractor = _select_extractor(config.extractor)
    # Cache is enabled for the demo (instant repeats). When using the real
    # extractor we still cache — repeated demo messages should be instant — but
    # the cache can be bypassed by constructing Deps with cache=None elsewhere.
    cache = ExtractionCache()
    return Deps(db=db, extractor=extractor, cache=cache)


def _cmd_process_pending(config: Any) -> int:
    """Run the one-shot ``process-pending`` command (Requirement 2.2)."""
    from backend.processor import run_process_pending

    deps = _build_deps(config)
    outcomes = run_process_pending(deps)

    if not outcomes:
        print("process-pending: no pending paste reports found.")
        return 0

    # Summarize without echoing any SOS text — only ids, kinds, and categories.
    counts: dict[str, int] = {}
    for outcome in outcomes:
        kind = outcome.kind.value
        counts[kind] = counts.get(kind, 0) + 1
        detail = ""
        if outcome.case_id:
            detail = f" case_id={outcome.case_id}"
        elif outcome.reason:
            detail = f" reason={outcome.reason}"
        elif outcome.error_summary:
            detail = f" error={outcome.error_summary}"
        print(f"process-pending: {kind}{detail}")

    summary = ", ".join(f"{k}={v}" for k, v in sorted(counts.items()))
    print(f"process-pending: done ({len(outcomes)} report(s): {summary}).")
    return 0


def _cmd_seed(config: Any) -> int:
    """Run the ``seed`` command (Requirement 10)."""
    from backend.firebase_client import get_firestore_client
    from backend.seed import seed

    db = get_firestore_client(config)
    written = seed(db)
    print("seed: wrote fictional demo fixtures (stable ids, set-in-place):")
    for name, path in written.items():
        print(f"  {name}: {path}")
    print("seed: done. Person B can read these ids on the dashboard.")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Parse arguments, load config (fail-fast), and dispatch the command."""
    argv = sys.argv[1:] if argv is None else argv
    parser = build_parser()
    args = parser.parse_args(argv)

    # Load config first so a missing/invalid key fail-fasts with a safe message
    # before any Firebase import or access (Requirement 1.7).
    try:
        config = load_config()
    except ConfigError as exc:
        sys.stderr.write(f"configuration error: {exc}\n")
        return 2

    if args.command == "process-pending":
        return _cmd_process_pending(config)
    if args.command == "seed":
        return _cmd_seed(config)

    # argparse with required=True should prevent reaching here.
    parser.error(f"unknown command: {args.command!r}")
    return 2
