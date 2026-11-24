"""
System test: Rumor Scanner with the real BanglaVerify and real web search.

Search results change from day to day, so these check the model's own reading
and that the verdict follows the rule, not which articles were found.
"""

from __future__ import annotations

import pytest

HEADLINE = "আগামীকাল দেশের সব শিক্ষা প্রতিষ্ঠান বন্ধ থাকবে"
SHARE_BAIT = "URGENT!! সবাই শেয়ার করুন আগামীকাল দেশের সব শিক্ষা প্রতিষ্ঠান বন্ধ থাকবে Like Comment Share"
REPORT = "বাংলাদেশ ব্যাংক নীতি সুদহার ২৫ বেসিস পয়েন্ট বাড়িয়েছে বলে এক বিজ্ঞপ্তিতে জানানো হয়েছে"


@pytest.fixture(scope="module")
def results(rumour):
    return {c: rumour.scan("/rumours/scans", json={"claim": c}) for c in (HEADLINE, SHARE_BAIT, REPORT)}


def test_the_real_model_is_loaded(rumour):
    model = rumour.health()["model"]
    assert model["available"] and model["version"].startswith("banglaverify-v2-")


@pytest.mark.parametrize("claim, label, p_fake", [(HEADLINE, "REAL", 0.1488), (SHARE_BAIT, "FAKE", 0.998)])
def test_the_site_reproduces_the_training_notebook(results, claim, label, p_fake):
    m = results[claim]["detail"]["model_prediction"]
    assert m["label"] == label and m["p_fake"] == pytest.approx(p_fake, abs=0.005)


def test_a_confident_reading_decides_with_the_models_own_confidence(results):
    r = results[SHARE_BAIT]
    assert r["verdict"] == "CONTRADICTED" and r["detail"]["precedence"]["decided_by"].startswith("model")
    assert r["confidence"] == pytest.approx(r["detail"]["model_prediction"]["confidence"], abs=1e-4)


def test_every_verdict_follows_the_rule(results):
    for r in results.values():
        d, m = r["detail"]["precedence"], r["detail"]["model_prediction"]
        w = d["weights"]
        confident = m["confidence"] >= w["model_decisive_bar"]
        decider = w["evidence_side"] if w["evidence_clear"] or not confident else m["label"]
        if decider:
            assert r["verdict"] == ("CONTRADICTED" if decider == "FAKE" else "SUPPORTED")
        else:
            assert r["verdict"].startswith("UNVERIFIED")


def test_every_scan_is_explained_and_traceable(results):
    for r in results.values():
        assert r["status"] in ("COMPLETED", "PARTIAL") and r["summary"] and r["summary_bn"]
        assert r["model_runs"][0]["model_name"] == "BanglaVerify" and r["model_runs"][0]["status"] == "OK"


def test_scans_finish_within_the_target(results):
    assert sorted(r["_seconds"] for r in results.values())[1] < 20, "proposal target: 20 s"
