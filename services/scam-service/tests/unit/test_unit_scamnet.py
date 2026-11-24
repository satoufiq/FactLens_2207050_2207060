"""
Unit tests, component: ScamNet-BN (10).

The model's own preprocessing and thresholds, and the runtime around it. The
weights are not loaded.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest

from src.providers import scam_model_provider as net
from src.providers.scamnet import PUBLIC_FIELDS, ScamNetRuntime, public_view, weights_present

CONFIG = Path(__file__).resolve().parents[4] / "models" / "scamnet" / "scamnet_config.json"


class Provider:
    def __init__(self, delay=0.0, exc=None, loads=True):
        self.delay, self.exc, self.loads, self.seen = delay, exc, loads, []

    def load(self):
        return self.loads

    def is_available(self):
        return self.loads

    def version(self):
        return "scamnet-test"

    def last_error(self):
        return None if self.loads else "weights missing"

    def predict(self, text):
        self.seen.append(text)
        time.sleep(self.delay)
        if self.exc:
            raise self.exc
        return {"risk": "High", "class": "smish", "probabilities": {"normal": 0.01, "promo": 0.01, "smish": 0.98},
                "indicators": ["url"], "branch_weights": {}, "normalized_text": "n", "model_version": "scamnet-test"}


def runtime(provider, timeout_s=2.0):
    rt = ScamNetRuntime("unused", timeout_s=timeout_s, provider_factory=lambda: provider)
    rt.load(warm_up=False)
    return rt


def test_links_phones_money_and_codes_become_tags():
    out = net.normalize("Send Tk 500 to 01712345678, code 4821, visit http://x.top/a")
    for tag in ("[MONEY]", "[PHONE]", "[CODE]", "[URL]"):
        assert tag in out


def test_hidden_characters_and_lookalike_letters_are_undone():
    assert net.normalize("b​k​ash") == net.normalize("bkash")
    assert net.normalize("раy") == "pay"          # Cyrillic р, а


def test_bangla_digits_are_read_as_numbers():
    assert "[PHONE]" in net.normalize("০১৭১২৩৪৫৬৭৮")


def test_feature_vector_matches_the_names_the_model_was_trained_with():
    assert net.features("hello [URL]").shape == (len(net.FEATURE_NAMES),)
    if CONFIG.exists():
        assert json.loads(CONFIG.read_text(encoding="utf-8"))["feature_names"] == net.FEATURE_NAMES


@pytest.mark.parametrize("p, risk", [(0.95, "High"), (0.91, "High"), (0.909, "Medium"), (0.5, "Medium"), (0.499, "Low")])
def test_risk_follows_the_configured_thresholds(p, risk):
    provider = net.ScamModelProvider("unused", device="cpu")
    provider.threshold_high, provider.threshold_medium = 0.91, 0.5
    assert provider.risk(p) == risk


def test_missing_weights_are_unavailable_not_an_exception(tmp_path):
    provider = net.ScamModelProvider(str(tmp_path), device="cpu")
    assert provider.load() is False and provider.last_error()
    assert weights_present(str(tmp_path))["complete"] is False


def test_message_reaches_the_model_exactly_as_submitted():
    p, raw = Provider(), " Apnar  bKash!! http://x.top \n"
    runtime(p).predict(raw)
    assert p.seen == [raw]


def test_private_fields_are_never_public():
    call = runtime(Provider()).predict("x")
    assert set(public_view(call.prediction)) == set(PUBLIC_FIELDS)
    assert "normalized_text" not in PUBLIC_FIELDS and public_view(None) is None


def test_timeout_then_busy_never_queue():
    rt = runtime(Provider(delay=0.6), timeout_s=0.1)
    assert rt.predict("a").status == "TIMEOUT"
    assert rt.predict("b").reason == "busy"


def test_crash_and_failed_load_are_reported():
    assert runtime(Provider(exc=RuntimeError("oom"))).predict("x").status == "ERROR"
    call = runtime(Provider(loads=False)).predict("x")
    assert call.status == "UNAVAILABLE" and not call.ok and threading.active_count() >= 1
