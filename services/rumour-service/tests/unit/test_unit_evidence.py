"""Unit tests, component: evidence matching and source reliability (10)."""

from __future__ import annotations

from src.services.claim_preprocessing_service import ClaimPreprocessingService
from src.services.evidence_matching_service import EvidenceMatchingService
from src.services.source_reliability_service import SourceReliabilityService
from src.utils.source_registry import evaluate_source_reliability

PRE, MATCH = ClaimPreprocessingService(), EvidenceMatchingService()
# Verb-final, as Bangla headlines are. The matcher takes no position on claims that
# end in their subject, or that have only two content words.
PLAIN = "দেশের সব বিশ্ববিদ্যালয় বন্ধ ঘোষণা করা হয়েছে"


def look(claim, title, snippet="", **kw):
    item = {"title": title, "snippet": snippet, "url": "https://example.com/n", **kw}
    return MATCH.analyze_evidence_item(PRE.process_claim(claim), item)


def test_the_same_statement_supports():
    assert look(PLAIN, PLAIN)["stance"] == "SUPPORTING"


def test_a_headline_calling_it_false_contradicts():
    assert look(PLAIN, "দেশের সব বিশ্ববিদ্যালয় বন্ধ ঘোষণার খবরটি ভুয়া")["stance"] == "CONTRADICTING"


def test_the_opposite_word_contradicts():
    assert look("দেশের সব স্কুল আগামী সপ্তাহে বন্ধ থাকবে", "দেশের সব স্কুল আগামী সপ্তাহে খোলা থাকবে")["stance"] == "CONTRADICTING"


def test_an_unrelated_article_takes_no_position():
    result = look(PLAIN, "ক্রিকেটে বাংলাদেশের বড় জয়")
    assert result["stance"] in ("INSUFFICIENT", "NEUTRAL") and result["support_score"] <= 25


def test_a_question_headline_takes_no_position():
    assert look(PLAIN, PLAIN + "?")["stance"] == "NEUTRAL"


def test_scores_stay_between_0_and_100():
    result = look(PLAIN, PLAIN, PLAIN * 5)
    for key in ("relevance_score", "directness_score", "support_score", "contradiction_score"):
        assert 0 <= result[key] <= 100


def test_an_old_article_cannot_speak_to_a_claim_about_today():
    result = look("আজ সব বিশ্ববিদ্যালয় বন্ধ", "আজ সব বিশ্ববিদ্যালয় বন্ধ", article_age_days=400.0)
    assert result["stance"] == "INSUFFICIENT"


def test_official_sites_outrank_news_and_news_outranks_social_media():
    rank = [evaluate_source_reliability(u)["source_reliability"] for u in
            ("https://moedu.gov.bd/x", "https://www.prothomalo.com/x", "https://www.facebook.com/x")]
    assert rank == sorted(rank, reverse=True) and len(set(rank)) == 3


def test_the_word_news_in_a_hostname_is_not_a_credential():
    named = evaluate_source_reliability("https://best-news-tv-daily.xyz/a")
    plain = evaluate_source_reliability("https://qwerty.xyz/a")
    assert named["source_reliability"] == plain["source_reliability"]


def test_copies_of_one_wire_story_are_marked():
    story = {"title": "সরকার সব বিশ্ববিদ্যালয় বন্ধ ঘোষণা করেছে", "snippet": "একই খবর"}
    out = SourceReliabilityService().cluster_and_deduplicate([story, dict(story), {"title": "ক্রিকেট ম্যাচ", "snippet": "জয়"}])
    assert out["independent_sources_count"] == 2
    assert [i["is_syndicated_copy"] for i in out["items"]] == [False, True, False]
