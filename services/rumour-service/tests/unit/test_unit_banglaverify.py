"""Unit tests, component: BanglaVerify runtime (10). A stand-in replaces the network."""

from __future__ import annotations

import threading
import time

import pytest

from factlens_common.providers import ProviderStatus

from src.adapters.banglabert_adapter import BanglaVerifyAdapter
from src.providers.banglaverify_runtime import BanglaVerifyRuntime


class Model:
    def __init__(self, p_fake=0.9, label=None, delay=0.0, exc=None, loads=True):
        self.p_fake, self.delay, self.exc, self.loads = p_fake, delay, exc, loads
        self.label = label or ("fake" if p_fake >= 0.485 else "real")
        self.calls = []

    def load(self):
        return self.loads

    def is_available(self):
        return self.loads

    def version(self):
        return "bv-test"

    def last_error(self):
        return "weights missing"

    def predict(self, text=None, headline=None, content=None):
        self.calls.append((text, headline, content))
        time.sleep(self.delay)
        if self.exc:
            raise self.exc
        return {"label": self.label, "p_fake": self.p_fake, "mode": "full" if content else "short",
                "threshold": 0.485, "n_tokens": 7, "model_version": "bv-test"}


def runtime(model, timeout_s=2.0):
    rt = BanglaVerifyRuntime("unused", timeout_s=timeout_s, model_factory=lambda: model)
    rt.load(warm_up=False)
    return rt


@pytest.mark.parametrize("p_fake, label, confidence", [(0.93, "FAKE", 0.93), (0.12, "REAL", 0.88)])
def test_label_and_confidence_are_the_models(p_fake, label, confidence):
    p = runtime(Model(p_fake)).classify(text="x")
    assert p.label == label and p.confidence == pytest.approx(confidence)


def test_the_models_threshold_decides_not_one_half():
    assert runtime(Model(p_fake=0.6, label="real")).classify(text="x").label == "REAL"


def test_probabilities_sum_to_one():
    assert sum(runtime(Model(0.37)).classify(text="x").probabilities.values()) == pytest.approx(1.0)


def test_text_reaches_the_model_exactly_as_submitted():
    m, raw = Model(), "  URGENT!! সব বন্ধ  #viral https://x.y "
    BanglaVerifyAdapter(runtime(m)).classify_claim(raw)
    assert m.calls == [(raw, None, None)]


def test_an_article_is_sent_as_headline_and_body():
    m = Model()
    p = BanglaVerifyAdapter(runtime(m)).classify_article("H", "B")
    assert m.calls == [(None, "H", "B")] and p.raw["mode"] == "full"


def test_a_failed_load_is_unavailable_with_the_reason():
    p = runtime(Model(loads=False)).classify(text="x")
    assert not p.available and "weights missing" in p.reason


def test_timeout_is_reported_as_timeout():
    p = runtime(Model(delay=0.6), timeout_s=0.1).classify(text="x")
    assert p.status == ProviderStatus.TIMEOUT and p.label is None


def test_a_busy_model_does_not_queue():
    rt = runtime(Model(delay=0.6), timeout_s=2)
    t = threading.Thread(target=lambda: rt.classify(text="first"))
    t.start()
    time.sleep(0.15)
    assert rt.classify(text="second").reason == "model busy"
    t.join()


def test_a_crash_is_an_error_and_releases_the_model():
    rt = runtime(Model(exc=RuntimeError("boom")))
    p = rt.classify(text="x")
    assert p.status == ProviderStatus.ERROR and "boom" in p.reason and not rt.busy


def test_loading_happens_once():
    built = []
    rt = BanglaVerifyRuntime("unused", model_factory=lambda: built.append(1) or Model())
    rt.load(warm_up=False)
    rt.load(warm_up=False)
    assert built == [1]
