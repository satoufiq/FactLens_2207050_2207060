"""Unit tests, component: cache, rate limits, model registry, input hash (10)."""

from __future__ import annotations

import json

import pytest

from factlens_common.cache import VerdictCache
from factlens_common.providers import ModelRegistry, Prediction
from factlens_common.ratelimit import RateLimiter
from factlens_common.schema import compute_input_hash, generate_scan_id


class FakeRedis:
    def __init__(self):
        self.data, self.ttl = {}, {}

    def get(self, key):
        return self.data.get(key)

    def setex(self, key, ttl, value):
        self.data[key], self.ttl[key] = value, ttl

    def pipeline(self):
        return self

    def incr(self, key, n):
        self.data[key] = self.data.get(key, 0) + n
        self._last = self.data[key]

    def expire(self, *_):
        pass

    def execute(self):
        return [self._last]


def with_redis(obj):
    obj._client, obj._attempted = FakeRedis(), True
    return obj


def test_cache_returns_what_was_stored():
    cache = with_redis(VerdictCache())
    cache.set("SCAM", "h", {"result": "HIGH_RISK"}, "COMPLETED", "HIGH_RISK")
    assert cache.get("SCAM", "h")["result"] == "HIGH_RISK" and cache.get("RUMOR", "h") is None


@pytest.mark.parametrize("status", ["PARTIAL", "FAILED", "TIMEOUT", "AWAITING_INPUT"])
def test_degraded_scans_are_never_cached(status):
    cache = with_redis(VerdictCache())
    assert cache.set("SCAM", "h", {}, status, "HIGH_RISK") is False and cache.get("SCAM", "h") is None


def test_unverified_expires_sooner_than_supported():
    cache = with_redis(VerdictCache())
    cache.set("RUMOR", "a", {}, "COMPLETED", "UNVERIFIED")
    cache.set("RUMOR", "b", {}, "COMPLETED", "SUPPORTED")
    ttl = cache._client.ttl
    assert ttl[cache._key("RUMOR", "a")] < ttl[cache._key("RUMOR", "b")]


def test_cache_without_redis_is_a_no_op():
    cache = VerdictCache("redis://127.0.0.1:1/0")
    assert cache.get("SCAM", "h") is None and cache.set("SCAM", "h", {}, "COMPLETED", "LOW_RISK") is False


def test_rate_limit_blocks_after_the_limit():
    limiter = with_redis(RateLimiter())
    assert [limiter.check("ip:1", 2, 60).allowed for _ in range(3)] == [True, True, False]


def test_rate_limit_is_per_identity():
    limiter = with_redis(RateLimiter())
    limiter.check("ip:1", 1, 60)
    assert limiter.check("ip:2", 1, 60).allowed


def test_rate_limit_fails_open_without_redis():
    assert RateLimiter("redis://127.0.0.1:1/0").check("ip:1", 1, 60).allowed


def test_input_hash_ignores_case_and_spacing_but_not_content():
    assert compute_input_hash("  Hello   World ") == compute_input_hash("hello world")
    assert compute_input_hash("hello") != compute_input_hash("hullo")


def test_registry_reports_a_missing_artifact_as_unregistered(tmp_path):
    (tmp_path / "ok.json").write_text("{}")
    manifest = tmp_path / "registry.json"
    manifest.write_text(json.dumps({"models": [
        {"name": "A", "registered": True, "version": "1", "artifact": "ok.json"},
        {"name": "B", "registered": True, "version": "1", "artifact": "gone.json"},
    ]}))
    registry = ModelRegistry(manifest)
    assert registry.get("A").is_registered and not registry.get("B").is_registered
    assert registry.get("missing") is None


def test_scan_ids_are_unique_and_a_missing_model_is_not_an_error():
    assert len({generate_scan_id() for _ in range(200)}) == 200
    prediction = Prediction.unavailable("BanglaVerify", "v", "busy")
    assert prediction.available is False and prediction.to_model_run()["status"] == "UNAVAILABLE"
