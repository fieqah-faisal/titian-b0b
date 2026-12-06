"""Follow-up questions and shared Telegram locations, for scripts/serve_demo.py.

Two agent steps that run inside the serve loop:

1. draft_followups(db): for every open case whose location isn't confirmed, the
   agent drafts the one question that unblocks the rescue ("Which surau?") and
   writes it to messages/ with status "waiting". The coordinator edits or
   approves it on the dashboard; the bot sends approved messages. Pasted cases
   have no chat_id, so the dashboard shows "Mark sent by phone" instead.

   The question is built from structured fields only (candidate names from our
   own landmarks file, the case language). Resident text never goes into an
   outgoing message, so a prank or a prompt-injection message can't make Titian
   say anything.

2. attach_text_replies(db): when a resident who was asked a question replies on
   Telegram, the reply joins their case instead of becoming a new case. If it
   names one of the candidate places ("Al-Muhtadin", or just "1"), that place
   is confirmed. Otherwise the reply goes into the trace for the coordinator.

3. attach_shared_locations(db): when a resident shares a Telegram location
   (a report with a location and no text), attach it to that chat's open case
   and confirm it. The serve loop then plans the case. A location outside the
   mapped area is never used; the coordinator confirms the spot on the map.

Nothing here edits backend/. Messages follow the messages/ contract in AGENTS.md.
"""

from __future__ import annotations

import json
import os
from typing import Any

from firebase_admin import firestore

OPEN_STATUSES = ("new", "needs_info", "ready")

# Bounds of the routable road graph (data/roads.geojson), with a small margin.
DEMO_AREA = {"lat_min": 3.0140, "lat_max": 3.0510, "lon_min": 101.5160, "lon_max": 101.5510}

MAX_CHOICES = 3

# First word of a landmark name -> (English word, Malay word).
_PLACE_WORDS = {
    "surau": ("surau", "Surau"),
    "masjid": ("mosque", "Masjid"),
    "sekolah": ("school", "Sekolah"),
    "dewan": ("hall", "Dewan"),
    "kuil": ("temple", "Kuil"),
}

_SHARE_EN = "If you can, tap 📎 and share your Location."
_SHARE_BM = "Jika boleh, tekan 📎 dan kongsi Lokasi anda."


# ---------------------------------------------------------------------------
# Pure helpers (no Firestore)
# ---------------------------------------------------------------------------


def in_demo_area(loc: dict[str, Any] | None) -> bool:
    if not loc:
        return False
    lat, lon = loc.get("lat"), loc.get("lon")
    if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
        return False
    a = DEMO_AREA
    return a["lat_min"] <= lat <= a["lat_max"] and a["lon_min"] <= lon <= a["lon_max"]


_FLOOD_FILE = os.environ.get("TITIAN_FLOOD_PATH") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "dashboard", "public", "data", "flood_area.geojson",
)
_flood_ring: list[list[float]] | None = None


def _flood_polygon() -> list[list[float]]:
    """Outer ring [[lon, lat], ...] of the monitored flood area; [] if unavailable."""
    global _flood_ring
    if _flood_ring is None:
        try:
            with open(_FLOOD_FILE, encoding="utf-8") as fh:
                data = json.load(fh)
            geom = data.get("geometry") or (data.get("features") or [{}])[0].get("geometry") or {}
            _flood_ring = geom.get("coordinates", [[]])[0] if geom.get("type") == "Polygon" else []
        except Exception:
            _flood_ring = []
    return _flood_ring


def in_flood_area(loc: dict[str, Any]) -> bool:
    ring = _flood_polygon()
    if not ring:
        return False
    x, y = loc["lon"], loc["lat"]
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1:
            inside = not inside
    return inside


def ordered_candidates(case: dict[str, Any]) -> list[dict[str, Any]]:
    """Distinct, named, mappable candidates: inside the flood area first, then the rest of the map."""
    seen: set[str] = set()
    flood, other = [], []
    for cand in case.get("candidates") or []:
        name = str(cand.get("name") or "").strip()
        key = " ".join(name.lower().replace("-", " ").split())
        if not name or name.lower() == "none" or key in seen or not in_demo_area(cand):
            continue
        seen.add(key)
        (flood if in_flood_area(cand) else other).append(cand)
    return flood + other


def _candidate_names(case: dict[str, Any]) -> list[str]:
    return [" ".join(str(c["name"]).split()) for c in ordered_candidates(case)]


def _place_word(names: list[str]) -> tuple[str, str] | None:
    firsts = {n.split()[0].lower() for n in names if n.split()}
    if len(firsts) == 1:
        return _PLACE_WORDS.get(firsts.pop())
    return None


def _join(items: list[str], last_word: str) -> str:
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + f" {last_word} " + items[-1]


def draft_question(case: dict[str, Any]) -> tuple[str, str, str] | None:
    """Return (text, language, what_it_asks) for the one question that matters most.

    Location first, because nothing can be routed without it. If the location
    is fine but the headcount is missing, ask for that. Otherwise None.
    """
    language = "bm" if case.get("language") == "bm" else "en"
    bm = language == "bm"
    has_location = bool(case.get("location")) and case.get("location_status") == "confirmed"

    if not has_location:
        names = _candidate_names(case)
        if len(names) == 1:
            text = (
                f"Adakah anda di {names[0]}? {_SHARE_BM}"
                if bm
                else f"Are you at {names[0]}? {_SHARE_EN}"
            )
            return text, language, "location"
        if names:
            shown = names[:MAX_CHOICES]
            if len(names) > MAX_CHOICES:
                shown = shown + (["tempat lain"] if bm else ["somewhere else"])
            word = _place_word(names)
            if bm:
                head = f"{word[1]} yang mana?" if word else "Di tempat yang mana?"
                text = f"{head} {_join(shown, 'atau')}? {_SHARE_BM}"
            else:
                head = f"Which {word[0]} are you at?" if word else "Which place are you at?"
                text = f"{head} {_join(shown, 'or')}? {_SHARE_EN}"
            return text, language, "location"
        text = (
            "Di mana lokasi tepat anda? Beritahu surau, sekolah atau kedai yang paling "
            f"dekat. {_SHARE_BM}"
            if bm
            else "Where exactly are you? Tell us the nearest surau, school or shop. "
            f"{_SHARE_EN}"
        )
        return text, language, "location"

    if case.get("people") is None:
        text = "Berapa orang bersama anda sekarang?" if bm else "How many people are with you right now?"
        return text, language, "headcount"

    return None


# ---------------------------------------------------------------------------
# Firestore steps
# ---------------------------------------------------------------------------


def _log(db, case_id: str | None, tool: str, summary: str) -> None:
    db.collection("log").add(
        {
            "time": firestore.SERVER_TIMESTAMP,
            "case_id": case_id,
            "actor": "agent",
            "tool": tool,
            "summary": summary,
        }
    )


def _chat_id_for_case(db, case: dict[str, Any]) -> str | None:
    if case.get("chat_id"):
        return str(case["chat_id"])
    for report_id in case.get("report_ids") or []:
        snap = db.collection("reports").document(report_id).get()
        data = (snap.to_dict() or {}) if snap.exists else {}
        if data.get("source") == "telegram" and data.get("chat_id"):
            return str(data["chat_id"])
    return None


def draft_followups(db) -> int:
    """Draft one waiting follow-up per open case that needs one. Returns count."""
    drafted = 0
    for doc in db.collection("cases").where("status", "in", list(OPEN_STATUSES)).stream():
        case = doc.to_dict() or {}
        if case.get("merged_into") or case.get("followup_drafted"):
            continue
        question = draft_question(case)
        if question is None:
            continue
        text, language, asks = question
        chat_id = _chat_id_for_case(db, case)
        db.collection("messages").add(
            {
                "case_id": doc.id,
                "chat_id": chat_id,
                "text": text,
                "language": language,
                "status": "waiting",
                "created_at": firestore.SERVER_TIMESTAMP,
            }
        )
        update: dict[str, Any] = {"followup_drafted": True, "updated_at": firestore.SERVER_TIMESTAMP}
        if chat_id and not case.get("chat_id"):
            update["chat_id"] = chat_id
        doc.reference.update(update)
        channel = "Telegram" if chat_id else "a phone call"
        _log(db, doc.id, "draft_followup", f"Drafted a {asks} question ({language}) for {channel}. Waiting for approval.")
        drafted += 1
        print(f"serve: drafted {asks} follow-up for case {doc.id}")
    return drafted


def _open_case_for_chat(db, chat_id: str) -> tuple[Any, dict[str, Any]] | None:
    """Newest open, unmerged case created from this chat, preferring unlocated ones."""
    case_ids: list[str] = []
    for rep in db.collection("reports").where("chat_id", "==", chat_id).stream():
        cid = (rep.to_dict() or {}).get("case_id")
        if cid and cid not in case_ids:
            case_ids.append(cid)
    found = []
    for cid in case_ids:
        snap = db.collection("cases").document(cid).get()
        if not snap.exists:
            continue
        case = snap.to_dict() or {}
        if case.get("status") not in OPEN_STATUSES or case.get("merged_into"):
            continue
        found.append((snap, case))
    if not found:
        return None

    def sort_key(item):
        _snap, case = item
        unlocated = case.get("location_status") != "confirmed"
        created = case.get("created_at")
        ts = created.timestamp() if hasattr(created, "timestamp") else 0
        return (unlocated, ts)

    found.sort(key=sort_key, reverse=True)
    return found[0]


def attach_shared_locations(db) -> int:
    """Attach pending Telegram location reports to their chat's open case. Returns count."""
    attached = 0
    pending = db.collection("reports").where("source", "==", "telegram").where("processed", "==", False)
    for rep in pending.stream():
        data = rep.to_dict() or {}
        loc = data.get("location")
        if not loc or (isinstance(data.get("text"), str) and data["text"].strip()):
            continue  # text reports belong to the normal processor
        chat_id = data.get("chat_id")
        if not chat_id:
            continue
        match = _open_case_for_chat(db, str(chat_id))
        if match is None:
            continue  # no case yet; try again once their text message becomes a case
        case_snap, case = match
        case_ref = case_snap.reference
        rep.reference.update({"processed": True, "case_id": case_snap.id})
        case_ref.update(
            {
                "report_ids": firestore.ArrayUnion([rep.id]),
                "updated_at": firestore.SERVER_TIMESTAMP,
            }
        )

        if case.get("location_status") == "confirmed" and case.get("location"):
            _log(db, case_snap.id, "attach_location", "Resident shared a location; the case is already confirmed, so it was kept as is.")
            continue
        if not in_demo_area(loc):
            _log(db, case_snap.id, "attach_location", "Resident shared a location outside the mapped area, so it wasn't used. Confirm the spot on the map.")
            print(f"serve: shared location for case {case_snap.id} is outside the map; not used")
            continue

        case_ref.update(
            {
                "location": {"lat": float(loc["lat"]), "lon": float(loc["lon"])},
                "location_status": "confirmed",
                "updated_at": firestore.SERVER_TIMESTAMP,
            }
        )
        # The location question no longer needs sending.
        for msg in db.collection("messages").where("case_id", "==", case_snap.id).where("status", "==", "waiting").stream():
            msg.reference.delete()
        _log(db, case_snap.id, "attach_location", "Resident shared their location on Telegram. Location confirmed.")
        print(f"serve: attached shared location to case {case_snap.id}")
        attached += 1
    return attached


# ---------------------------------------------------------------------------
# Text replies to a question we asked
# ---------------------------------------------------------------------------

_GENERIC_WORDS = {
    "surau", "masjid", "sekolah", "kebangsaan", "menengah", "rendah", "agama", "dewan",
    "kuil", "taman", "seksyen", "jalan", "al", "the", "sri", "seri", "and", "dan",
    "shah", "alam", "baru", "mbsa", "besar", "kebajikan", "rumah",
}


def _tokens(text: str) -> list[str]:
    cleaned = "".join(ch.lower() if ch.isalnum() else " " for ch in text)
    return cleaned.split()


def _close(a: dict[str, Any], b: dict[str, Any], metres: float = 150.0) -> bool:
    dlat = (a["lat"] - b["lat"]) * 111_000
    dlon = (a["lon"] - b["lon"]) * 111_000
    return (dlat * dlat + dlon * dlon) ** 0.5 <= metres


_YES = {"yes", "ya", "yup", "yep", "betul", "ye", "yes.", "correct", "y"}


def match_reply_to_candidate(reply: str, case: dict[str, Any]) -> dict[str, Any] | None:
    """Return the candidate the reply names, or None if it's unclear."""
    cands = ordered_candidates(case)
    if not cands:
        return None
    words = _tokens(reply)
    if not words:
        return None
    shown = cands[:MAX_CHOICES]

    # "Are you at X?" -> "yes" / "ya" confirms X.
    if len(cands) == 1 and words[0] in _YES and len(words) <= 3:
        return cands[0]

    # A bare number picks from the list we sent ("1", "2", "3").
    if len(words) == 1 and words[0].isdigit():
        n = int(words[0])
        return shown[n - 1] if 1 <= n <= len(shown) else None

    reply_set = set(words)
    scored = []
    for c in cands:
        distinctive = {t for t in _tokens(str(c.get("name") or "")) if t not in _GENERIC_WORDS and len(t) >= 4}
        score = len(distinctive & reply_set)
        if score:
            scored.append((score, c))
    if not scored:
        return None
    best = max(score for score, _c in scored)
    top = [c for score, c in scored if score == best]
    if all(_close(top[0], c) for c in top[1:]):  # one place, maybe listed twice
        return top[0]
    return None


def _asked_already(db, case_id: str) -> bool:
    for msg in db.collection("messages").where("case_id", "==", case_id).stream():
        if (msg.to_dict() or {}).get("status") in ("approved", "sent"):
            return True
    return False


def attach_text_replies(db) -> int:
    """Fold Telegram replies into the case we asked about. Run before the processor."""
    handled = 0
    pending = db.collection("reports").where("source", "==", "telegram").where("processed", "==", False)
    for rep in pending.stream():
        data = rep.to_dict() or {}
        text = data.get("text")
        chat_id = data.get("chat_id")
        if not isinstance(text, str) or not text.strip() or not chat_id or data.get("location"):
            continue
        match = _open_case_for_chat(db, str(chat_id))
        if match is None:
            continue
        case_snap, case = match
        if case.get("location_status") == "confirmed" or not _asked_already(db, case_snap.id):
            continue  # not an answer to our question: the processor makes a new case

        case_ref = case_snap.reference
        rep.reference.update({"processed": True, "case_id": case_snap.id})
        case_ref.update(
            {
                "report_ids": firestore.ArrayUnion([rep.id]),
                "updated_at": firestore.SERVER_TIMESTAMP,
            }
        )
        handled += 1

        chosen = match_reply_to_candidate(text, case)
        if chosen and in_demo_area(chosen):
            case_ref.update(
                {
                    "location": {"lat": float(chosen["lat"]), "lon": float(chosen["lon"])},
                    "location_status": "confirmed",
                    "updated_at": firestore.SERVER_TIMESTAMP,
                }
            )
            for msg in db.collection("messages").where("case_id", "==", case_snap.id).where("status", "==", "waiting").stream():
                msg.reference.delete()
            _log(db, case_snap.id, "read_reply", f"Resident answered: {chosen.get('name')}. Location confirmed.")
            print(f"serve: reply confirmed location for case {case_snap.id}")
        else:
            short = " ".join(text.split())
            short = short if len(short) <= 80 else short[:77] + "..."
            _log(db, case_snap.id, "read_reply", f'Resident replied: "{short}". No single place matched; confirm the spot on the map.')
            print(f"serve: reply added to case {case_snap.id} (no place matched)")
    return handled
