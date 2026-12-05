"""Tests for backend.cache.ExtractionCache — sha256 keyed, fail-soft, bypassable."""

from __future__ import annotations

from backend.cache import ExtractionCache, cache_key


def test_cache_key_is_sha256_hex():
    k = cache_key("hello")
    assert len(k) == 64 and all(c in "0123456789abcdef" for c in k)


def test_miss_then_hit(tmp_path):
    path = str(tmp_path / "cache.json")
    c = ExtractionCache(path=path)
    assert c.get("Kami 4 orang") is None
    c.set("Kami 4 orang", {"people": 4, "needs": ["mobility"]})
    assert c.get("Kami 4 orang") == {"people": 4, "needs": ["mobility"]}


def test_persists_across_instances(tmp_path):
    path = str(tmp_path / "cache.json")
    ExtractionCache(path=path).set("text", {"people": 1})
    assert ExtractionCache(path=path).get("text") == {"people": 1}


def test_disabled_always_misses_and_never_writes(tmp_path):
    path = str(tmp_path / "cache.json")
    c = ExtractionCache(path=path, enabled=False)
    c.set("text", {"people": 1})
    assert c.get("text") is None
    # Disabled cache must not create the file.
    assert not (tmp_path / "cache.json").exists()


def test_get_returns_copy_not_reference(tmp_path):
    path = str(tmp_path / "cache.json")
    c = ExtractionCache(path=path)
    c.set("text", {"needs": ["mobility"]})
    got = c.get("text")
    got["needs"].append("medical")  # mutate the returned copy
    # The stored value must be unaffected.
    assert c.get("text") == {"needs": ["mobility"]}


def test_missing_file_fails_soft(tmp_path):
    # Non-existent path -> empty cache, not an error.
    c = ExtractionCache(path=str(tmp_path / "nope" / "cache.json"))
    assert c.get("anything") is None


def test_malformed_file_treated_as_empty(tmp_path):
    path = tmp_path / "cache.json"
    path.write_text("not valid json {", encoding="utf-8")
    c = ExtractionCache(path=str(path))
    assert c.get("anything") is None
