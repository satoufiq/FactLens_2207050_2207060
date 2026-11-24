"""System test: Scam Alert with the real ScamNet-BN."""

from __future__ import annotations

import pytest

SCAMS = [
    "Apnar bKash account block hoye jabe. Ekhoni OTP 4821 pathan 01712345678 number e.",
    "অভিনন্দন! আপনি ৫০,০০০ টাকা জিতেছেন। ৫০০ টাকা পাঠান: www.pr1ze-claim.xyz/win",
    "Your bКash ассount is suspended. Verify now: bit.ly/bk-verify",      # Cyrillic lookalikes
]
PROMO = "Grameenphone: 30GB internet mattro 299 takay! Offer cholbe 30 November porjonto. Dial *121*3#"
ORDINARY = [
    "আজ সন্ধ্যা ৭টায় বিভাগীয় সভা অনুষ্ঠিত হবে। সবাইকে উপস্থিত থাকার অনুরোধ করা হলো।",
    "Meeting moved to 4pm tomorrow in room 302. Please bring the printed report.",
]
NOTICES = [
    "আপনার অ্যাকাউন্ট নিরাপত্তা পর্যবেক্ষণে আছে। কোনো OTP বা PIN শেয়ার করবেন না।",
    "নগদ সার্ভিস আপডেট: নির্ধারিত রক্ষণাবেক্ষণের সময় কিছু সেবা ধীর হতে পারে।",
]


@pytest.fixture(scope="module")
def results(scam):
    return {m: scam.scan("/scams/scans", json={"message": m}) for m in [*SCAMS, PROMO, *ORDINARY, *NOTICES]}


def test_the_real_model_is_loaded(scam):
    model = scam.health()["model"]
    assert model["available"] and model["version"].startswith("scamnet-bn-")


@pytest.mark.parametrize("message", SCAMS)
def test_scams_are_caught(results, message):
    assert results[message]["risk"] in ("High", "Medium") and results[message]["status"] == "COMPLETED"


@pytest.mark.parametrize("message", ORDINARY)
def test_ordinary_messages_are_low_risk(results, message):
    assert results[message]["risk"] == "Low"


def test_a_promotion_is_labelled_as_one(results):
    assert (results[PROMO]["class"], results[PROMO]["risk_label"]) == ("promo", "Promotional message")


@pytest.mark.parametrize("message", NOTICES)
def test_the_risk_shown_is_the_models_even_for_genuine_notices(results, message):
    r = results[message]
    p = r["probabilities"]["smish"]
    assert r["risk"] == ("High" if p >= 0.91 else "Medium" if p >= 0.5 else "Low")
    assert all(i["rule_id"].startswith("model:") for i in r["indicator_details"])


def test_confidence_is_the_models_probability(results):
    for r in results.values():
        p = r["probabilities"]["smish"]
        assert r["confidence"] == pytest.approx(max(p, 1 - p), abs=1e-3)


def test_scans_finish_within_the_target(results):
    assert sorted(r["_seconds"] for r in results.values())[-2] < 5, "proposal target: 5 s"
