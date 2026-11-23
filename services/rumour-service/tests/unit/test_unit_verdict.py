"""Unit tests, component: verdict (10). The model's output must reach the user unaltered."""

from __future__ import annotations

import pytest

from factlens_common.providers import Prediction

from src.services.result_precedence import MODEL_DECISIVE_CONFIDENCE, ResultPrecedenceGate, measure_evidence

GATE = ResultPrecedenceGate()


def model(label, confidence):
    p_fake = confidence if label == "FAKE" else 1 - confidence
    return Prediction(available=True, label=label, confidence=confidence,
                      probabilities={"FAKE": p_fake, "REAL": 1 - p_fake}, raw={"p_fake": p_fake, "threshold": 0.485})


def ev(stance, score=90, reliability=90, **kw):
    key = "support_score" if stance == "SUPPORTING" else "contradiction_score"
    return {"stance": stance, key: score, "source_reliability": reliability, **kw}


@pytest.mark.parametrize("label, verdict", [("FAKE", "CONTRADICTED"), ("REAL", "SUPPORTED")])
def test_a_confident_model_decides(label, verdict):
    d = GATE.decide([], model(label, 0.93))
    assert (d.verdict, d.decided_by) == (verdict, "model")


@pytest.mark.parametrize("evidence", [[], [ev("SUPPORTING")], [ev("CONTRADICTING", 40, 50)], [ev("SUPPORTING")] * 6])
def test_the_models_confidence_is_never_adjusted(evidence):
    assert GATE.decide(evidence, model("REAL", 0.8765)).confidence == 0.8765


def test_clear_evidence_decides_even_against_a_confident_model_and_weak_evidence_does_not():
    clear, weak = GATE.decide([ev("CONTRADICTING")], model("REAL", 0.97)), GATE.decide([ev("CONTRADICTING", 70, 20)], model("REAL", 0.97))
    assert (clear.verdict, clear.decided_by) == ("CONTRADICTED", "evidence") and clear.disagreement
    assert (weak.verdict, weak.decided_by, weak.confidence) == ("SUPPORTED", "model", 0.97) and weak.disagreement


def test_the_bar_is_exact():
    assert GATE.decide([], model("REAL", MODEL_DECISIVE_CONFIDENCE)).verdict == "SUPPORTED"
    assert GATE.decide([], model("REAL", MODEL_DECISIVE_CONFIDENCE - 0.001)).verdict == "UNVERIFIED"


def test_below_the_bar_the_evidence_decides_with_its_own_strength():
    items = [ev("CONTRADICTING", 80, 90)]
    d = GATE.decide(items, model("REAL", 0.6))
    assert d.decided_by == "evidence" and d.verdict == "CONTRADICTED"
    assert d.confidence == pytest.approx(measure_evidence(items)["contradiction_strength"])


def test_split_evidence_decides_nothing():
    d = GATE.decide([ev("SUPPORTING"), ev("CONTRADICTING")], model("REAL", 0.6))
    assert d.verdict == "UNVERIFIED" and d.confidence == 0


def test_nothing_decisive_claims_no_confidence():
    for prediction in (model("FAKE", 0.7), model("REAL", 0.7), Prediction.unavailable("m", "v", "busy")):
        d = GATE.decide([], prediction)
        assert d.verdict.startswith("UNVERIFIED") and d.confidence == 0


def test_a_missing_model_leaves_the_evidence():
    d = GATE.decide([ev("SUPPORTING")], Prediction.unavailable("m", "v", "busy"))
    assert (d.verdict, d.decided_by) == ("SUPPORTED", "evidence")


def test_syndicated_copies_and_weak_sources_count_for_less():
    one = measure_evidence([ev("SUPPORTING", 50)])
    copied = measure_evidence([ev("SUPPORTING", 50), ev("SUPPORTING", 50, is_syndicated_copy=True)])
    assert copied["support_strength"] == one["support_strength"]
    assert measure_evidence([ev("SUPPORTING", 90, 20)])["support_strength"] < measure_evidence([ev("SUPPORTING", 90, 95)])["support_strength"]


def test_unverified_is_explained_as_not_false():
    assert any("not a finding that the claim is false" in r for r in GATE.decide([], model("FAKE", 0.6)).rationale)
