"""Unit tests, component: scam assessment (10). ScamNet-BN's output must reach the user unaltered."""

from __future__ import annotations

import pytest

from factlens_common.urlanalysis import UrlAnalyzer

from src.services.model_indicators import INDICATORS, as_reasons, describe
from src.services.risk_aggregator import ModelRiskAggregator, ScamExplanationBuilder
from src.providers.scamnet import ModelCall
from src.services.scam_service import ScamAlertService, detect_language, extract_urls, normalize_text

AGG, EXPLAIN = ModelRiskAggregator(), ScamExplanationBuilder()


def pred(risk, cls, smish):
    return {"risk": risk, "class": cls, "probabilities": {"normal": 1 - smish, "promo": 0.0, "smish": smish}, "model_version": "v"}


@pytest.mark.parametrize("risk, level", [("High", "HIGH_RISK"), ("Medium", "MEDIUM_RISK"), ("Low", "LOW_RISK")])
def test_risk_level_is_the_models(risk, level):
    assert AGG.aggregate(pred(risk, "smish", 0.5)).risk_level == level


def test_score_and_confidence_come_straight_from_the_probability():
    a = AGG.aggregate(pred("High", "smish", 0.9731))
    assert a.risk_score == pytest.approx(97.31) and a.confidence == pytest.approx(0.9731)


def test_low_risk_confidence_is_the_confidence_in_low():
    assert AGG.aggregate(pred("Low", "normal", 0.02)).confidence == pytest.approx(0.98)


def test_low_risk_promotion_is_labelled_promotional():
    assert AGG.aggregate(pred("Low", "promo", 0.02)).display_label == "Promotional message"
    assert AGG.aggregate(pred("High", "promo", 0.95)).display_label == "High Risk"


def test_link_flags_are_shown_but_never_affect_the_risk():
    url = UrlAnalyzer(follow_redirects=False).analyze("http://bkash-bonus.top/claim")
    a = AGG.aggregate(pred("Low", "normal", 0.01))
    e = EXPLAIN.build(a, [], [url])
    links = [r for r in e["reasons"] if r["source"] == "url_info"]
    assert links and all(r["affects_risk"] is False for r in links) and e["risk"] == "Low"


def test_every_indicator_has_text_in_both_languages():
    for code in INDICATORS:
        assert describe(code)["description"] and describe(code)["description_bn"]
    assert as_reasons(["something_new"])[0]["text"]


def test_explanation_names_the_model_and_gives_advice_in_both_languages():
    e = EXPLAIN.build(AGG.aggregate(pred("High", "smish", 0.97)), ["url"], [])
    assert "ScamNet-BN" in e["model_note"] and e["recommendation"] and e["recommendation_bn"]
    assert e["scoring"]["decided_by"] == "scamnet-bn"


def test_links_are_extracted_once_and_at_most_five():
    text = "a.com a.com " + " ".join(f"http://s{i}.xyz" for i in range(9)) + " e.g"
    found = extract_urls(text)
    assert len(found) == 5 and len(set(found)) == 5 and "e.g" not in found
    # Amounts, dates, e-mail addresses and missing spaces are not links.
    notice = "Cash In Tk 2,000.00 successful.Fee Tk5.00. Balance Tk 2,450.50 on 14.11.2026, me.you@gmail.com Md.Rafiq"
    assert extract_urls(notice) == []
    assert extract_urls("bit.ly/3x, services.nidw.gov.bd or http://1.2.3.4/a") == ["bit.ly/3x", "services.nidw.gov.bd", "http://1.2.3.4/a"]


@pytest.mark.parametrize("text, lang", [("আপনি জিতেছেন", "bn"), ("You won", "en"), ("আপনি won", "mixed"), ("123", "unknown")])
def test_language_label_and_whitespace(text, lang):
    assert detect_language(text) == lang and normalize_text("a \t b\r\n\r\n\r\n\r\nc") == "a b\n\nc"


@pytest.mark.parametrize("reason, status", [("unavailable", "FAILED"), ("busy", "FAILED"), ("error", "FAILED"), ("timeout", "TIMEOUT")])
def test_without_a_model_answer_nothing_guesses_the_risk(reason, status):
    service = ScamAlertService(None, model_runtime=object(), url_analyzer=object())
    a = service._no_verdict(ModelCall(status="X", version="v", reason=reason, error="e"), [], "en", 0.0)
    assert (a.status, a.outcome.result, a.outcome.confidence) == (status, "UNABLE_TO_ANALYZE", 0.0)
    assert a.outcome.explanation["reasons"] == [] and a.outcome.detail["scamnet"] is None
