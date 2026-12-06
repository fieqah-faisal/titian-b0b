"""Put Firestore into a clean, known demo state for Titian.

Run from the repo root, with the same .env the backend uses
(FIREBASE_PROJECT_ID, plus GOOGLE_APPLICATION_CREDENTIALS or a gcloud sign-in):

    python scripts/seed_demo.py --clean          # wipe test data, then seed demo roads
    python scripts/seed_demo.py --clean --hero   # same, plus a ready-made hero case

What it writes:
  * roads/: every road inside data/flood_area.geojson is "unverified", except the
    two approach chains in data/demo_roads.json, which are "verified_open".
    This is what makes the demo behave: close _tap_first and the route switches
    to the second approach; close _tap_second too and only a boat can get in.
  * --hero: one confirmed case at the hero surau, as a backup if the live
    paste flow misbehaves on stage.

--clean deletes EVERY document in reports, cases, plans, messages, log and
roads first. Only use it to reset before a rehearsal or the demo.
"""

from __future__ import annotations

import argparse
import json
import os

import firebase_admin
from dotenv import load_dotenv
from firebase_admin import firestore

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WIPE = ["reports", "cases", "plans", "messages", "log", "roads"]
HERO_ID = "demo-hero"


def wipe(db, name: str) -> int:
    deleted = 0
    while True:
        docs = list(db.collection(name).limit(400).stream())
        if not docs:
            return deleted
        batch = db.batch()
        for doc in docs:
            batch.delete(doc.reference)
        batch.commit()
        deleted += len(docs)


def seed_roads(db, demo: dict) -> tuple[int, int]:
    verified = sorted(set(demo["bridge"]) | set(demo["second_approach"]))
    unverified = [r for r in demo["_unverified"] if r not in set(verified)]
    writes = [(r, "unverified") for r in unverified] + [(r, "verified_open") for r in verified]
    batch, pending = db.batch(), 0
    for road_id, status in writes:
        batch.set(
            db.collection("roads").document(road_id),
            {"status": status, "set_by": "seed", "updated_at": firestore.SERVER_TIMESTAMP},
        )
        pending += 1
        if pending == 400:
            batch.commit()
            batch, pending = db.batch(), 0
    if pending:
        batch.commit()
    return len(unverified), len(verified)


def seed_hero(db, demo: dict) -> None:
    loc = demo["_hero_location"]
    db.collection("cases").document(HERO_ID).set(
        {
            "people": 4,
            "needs": ["mobility"],
            "landmark": "surau",
            "summary_en": "4 people behind the surau; the mother cannot walk.",
            "original_text": "Kami 4 orang belakang surau, mak tak boleh jalan",
            "language": "bm",
            "location": {"lat": loc["lat"], "lon": loc["lon"]},
            "location_status": "confirmed",
            "candidates": [],
            # Populated so the dashboard trust badge renders a tier (not the
            # grey "Not scored" chip, which shows when score is null OR signals
            # is empty). Contract: score is a float 0-1 (>=0.6 green "Trusted",
            # 0.3-0.6 amber "Verify by call", <0.3 red "Held"); signals is a
            # non-empty array of {label, effect: "+"|"-"}. Adjust the score/
            # signals to fit the demo story.
            "trust": {
                "score": 0.88,
                "signals": [
                    {"label": "Landmark matches map (surau)", "effect": "+"},
                    {"label": "Shared live location earlier", "effect": "+"},
                    {"label": "Consistent with nearby reports", "effect": "+"},
                ],
            },
            "status": "new",
            "merged_into": None,
            "report_ids": [],
            "chat_id": None,
            "current_plan_id": None,
            "created_at": firestore.SERVER_TIMESTAMP,
            "updated_at": firestore.SERVER_TIMESTAMP,
            "dispatched_at": None,
        }
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Reset Firestore to the Titian demo state.")
    parser.add_argument("--clean", action="store_true", help="wipe test data first")
    parser.add_argument("--hero", action="store_true", help="also write a ready-made hero case")
    args = parser.parse_args()

    load_dotenv(os.path.join(ROOT, ".env"))
    firebase_admin.initialize_app(options={"projectId": os.environ["FIREBASE_PROJECT_ID"]})
    db = firestore.client()

    if args.clean:
        for name in WIPE:
            print(f"wiped {name}: {wipe(db, name)} documents")

    with open(os.path.join(ROOT, "data", "demo_roads.json"), encoding="utf-8") as f:
        demo = json.load(f)
    unverified, verified = seed_roads(db, demo)
    print(f"roads: {unverified} unverified, {verified} verified_open")
    print(f"tap first : {demo['_tap_first']['name']} ({demo['_tap_first']['road_id']})")
    print(f"tap second: {demo['_tap_second']['name']} ({demo['_tap_second']['road_id']})")

    if args.hero:
        seed_hero(db, demo)
        print(f"hero case written: cases/{HERO_ID}")

    print("done. Now start the backend: python scripts/serve_demo.py")


if __name__ == "__main__":
    main()
