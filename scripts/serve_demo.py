"""Run the whole Titian backend for the demo in one terminal.

Run from the repo root (venv active, same .env as the backend):

    python scripts/serve_demo.py

Every few seconds it:
  1. turns new pending reports (paste box or Telegram) into cases,
  2. folds a resident's Telegram reply into the case we asked about (and
     confirms the place if they name it), and attaches a shared Telegram
     location to their open case,
  3. if cases appeared or changed, merges duplicates and scores trust once,
  4. drafts one follow-up question ("Which surau?") for each case with no
     confirmed location; it waits on the dashboard for the coordinator,
  5. plans any open case that has a confirmed location but no plan yet
     (for example right after the coordinator clicks "Set location").
Continuously, it replans affected cases whenever a road is closed or reopened.

It reuses Person A's backend code unchanged. Stop with Ctrl+C.
Use EXTRACTOR=real in .env for Gemini; the default "fake" extractor is offline.
"""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.cli import _build_deps, _load_env  # noqa: E402
from backend.config import load_config  # noqa: E402
from backend.enrich import dedup_cases, score_all_cases  # noqa: E402
from backend.planner import (  # noqa: E402
    _OPEN_STATUSES,
    _ROUTABLE_STATUSES,
    replan_for_road_change,
    write_plan_for_case,
)
from backend.processor import ProcessOutcome, run_process_pending  # noqa: E402
try:  # run as `python scripts/serve_demo.py` (this folder is on sys.path)
    from followups import attach_shared_locations, attach_text_replies, draft_followups  # noqa: E402
except ImportError:  # run as `python -m scripts.serve_demo`
    from scripts.followups import attach_shared_locations, attach_text_replies, draft_followups  # noqa: E402

POLL_SECONDS = 3


def plan_unplanned(db) -> None:
    """Plan open, located cases that have no plan yet. Never re-plans."""
    for doc in db.collection("cases").where("status", "in", list(_OPEN_STATUSES)).stream():
        case = doc.to_dict() or {}
        if case.get("current_plan_id") or case.get("merged_into"):
            continue
        if not case.get("location") or case.get("location_status") not in _ROUTABLE_STATUSES:
            continue
        plan_id = write_plan_for_case(
            db,
            doc.id,
            what_changed="Initial plan computed.",
            reason="Fastest usable-road route from the nearest staging point.",
        )
        if plan_id:
            print(f"serve: planned case {doc.id} -> {plan_id}")


def watch_roads(db):
    """Replan on road changes, ignoring the first snapshot (existing roads)."""
    state = {"first": True}

    def on_snapshot(_snapshot, changes, _read_time):
        if state["first"]:
            state["first"] = False
            return
        for change in changes:
            if change.type.name in ("ADDED", "MODIFIED"):
                data = change.document.to_dict() or {}
                replanned = replan_for_road_change(db, change.document.id, data.get("status"))
                print(f"serve: road {change.document.id} -> {data.get('status')}, replanned {len(replanned)} case(s)")

    return db.collection("roads").on_snapshot(on_snapshot)


def _safe(name, fn, *args) -> int:
    """Run an optional follow-up step; a failure there never blocks routing."""
    try:
        return fn(*args) or 0
    except Exception as exc:  # never print SOS text
        print(f"serve: {name} skipped ({type(exc).__name__})")
        return 0


def main() -> None:
    _load_env()
    config = load_config()
    deps = _build_deps(config)
    db = deps.db
    print(f"serve: extractor = {config.extractor}")
    watch = watch_roads(db)
    print("serve: running. Paste or send a report, confirm a location, or close a road. Ctrl+C to stop.")
    try:
        while True:
            try:
                replies = _safe("replies", attach_text_replies, db)
                outcomes = run_process_pending(deps)
                for o in outcomes:
                    print(f"serve: report -> {o.kind.value} {o.case_id or o.reason or o.error_summary or ''}")
                attached = _safe("shared locations", attach_shared_locations, db)
                if replies or attached or any(o.kind == ProcessOutcome.WRITTEN for o in outcomes):
                    dedup_cases(db)
                    score_all_cases(db)
                _safe("follow-ups", draft_followups, db)
                plan_unplanned(db)
            except Exception as exc:  # keep the demo alive; never print SOS text
                print(f"serve: loop error ({type(exc).__name__}), retrying")
            time.sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        print("\nserve: stopping.")
        watch.unsubscribe()


if __name__ == "__main__":
    main()
