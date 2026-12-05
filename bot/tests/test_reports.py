"""Tests for report building and sender hashing (correctness properties 1, 2)."""

import hashlib

from hypothesis import given
from hypothesis import strategies as st

from titian_bot.messages_text import (
    ACKNOWLEDGEMENT,
    WELCOME_EN,
    WELCOME_MS,
    welcome_for,
)
from titian_bot.reports import build_report, sender_hash

CONTRACT_KEYS = {
    "source",
    "text",
    "image_b64",
    "location",
    "chat_id",
    "sender_hash",
    "received_at",
    "processed",
    "case_id",
}


@given(
    chat_id=st.text(min_size=1),
    salt=st.text(),
    text=st.one_of(st.none(), st.text()),
    image_b64=st.one_of(st.none(), st.text()),
    location=st.one_of(
        st.none(),
        st.fixed_dictionaries({"lat": st.floats(-90, 90), "lon": st.floats(-180, 180)}),
    ),
)
def test_report_has_exact_contract_shape(chat_id, salt, text, image_b64, location):
    report = build_report(
        chat_id=chat_id,
        salt=salt,
        text=text,
        image_b64=image_b64,
        location=location,
    )
    assert set(report.keys()) == CONTRACT_KEYS
    assert report["source"] == "telegram"
    assert report["processed"] is False
    assert report["case_id"] is None
    assert report["chat_id"] == chat_id
    assert report["text"] == text
    assert report["image_b64"] == image_b64
    assert report["location"] == location


@given(chat_id=st.text(), salt=st.text())
def test_sender_hash_is_deterministic_hex(chat_id, salt):
    h1 = sender_hash(chat_id, salt)
    h2 = sender_hash(chat_id, salt)
    assert h1 == h2
    assert len(h1) == 64
    assert all(c in "0123456789abcdef" for c in h1)
    assert h1 == hashlib.sha256((chat_id + salt).encode("utf-8")).hexdigest()


def test_acknowledgement_is_bilingual_and_makes_no_promise():
    low = ACKNOWLEDGEMENT.lower()
    # Confirms receipt in both languages.
    assert "received" in low
    assert "diterima" in low
    # Invites a location pin (optional nudge) in both languages.
    assert "location" in low
    assert "lokasi" in low
    # No promise of rescue, arrival time or dispatch. Naming the "rescue team"
    # is fine; promising rescue/arrival/timing is not.
    for banned in (
        "on the way",
        "arriv",      # arriving, arrival
        "dispatch",
        "coming to",
        "minute",
        "sedang datang",   # "is coming" (ms)
        "akan tiba",       # "will arrive" (ms)
    ):
        assert banned not in low


@given(
    code=st.one_of(
        st.none(),
        st.sampled_from(["ms", "ms-MY", "MS", "en", "en-US", "zh", "", "id"]),
        st.text(),
    )
)
def test_welcome_for_returns_one_of_two_texts(code):
    result = welcome_for(code)
    assert result in (WELCOME_EN, WELCOME_MS)
    if code and code.lower().startswith("ms"):
        assert result == WELCOME_MS
    else:
        assert result == WELCOME_EN
