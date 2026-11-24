"""Unit tests, component: claim processing and search queries (10)."""

from __future__ import annotations

import pytest

from src.services.claim_preprocessing_service import ClaimPreprocessingService
from src.services.query_generation_service import QueryGenerationService
from src.services.web_search_service import WebSearchService, normalize_url
from src.utils.text_normalizer import detect_language, normalize_bengali_text
from src.utils.url_validator import is_safe_url

PRE = ClaimPreprocessingService()
QUERIES = QueryGenerationService()


def scope(text):
    return PRE.process_claim(text)["temporal_profile"]["timeline_scope"]


@pytest.mark.parametrize("text, lang", [("সব স্কুল বন্ধ", "bn"), ("All schools closed", "en"), ("", "unknown")])
def test_language_is_detected(text, lang):
    assert detect_language(text) == lang


def test_share_bait_links_and_hashtags_are_stripped():
    out = normalize_bengali_text("URGENT!! সব স্কুল বন্ধ #viral https://t.co/x")
    assert "http" not in out and "#" not in out and "URGENT" not in out and "স্কুল" in out


def test_obfuscated_bangla_spelling_is_restored():
    assert "আগুন" in normalize_bengali_text("আ'গু'ন")


@pytest.mark.parametrize("text, expected", [
    ("আগামীকাল সব স্কুল বন্ধ", "DAY"),
    ("এই মাসে বেতন বাড়বে", "MONTH"),
    ("আগামী বছর নির্বাচন", "YEAR"),
    ("পদ্মা সেতু চালু হয়েছে", "GENERAL"),
])
def test_time_reference_is_found(text, expected):
    assert scope(text) == expected


def test_time_words_do_not_fire_inside_other_words():
    assert scope("সকাল থেকে আজাদ সাহেব অফিসে") == "GENERAL"


def test_a_calendar_date_does_not_restrict_the_search():
    assert PRE.process_claim("১৫ নভেম্বর ২০২৬ পরীক্ষা")["temporal_profile"]["timelimit_param"] is None


def test_queries_start_with_the_claim_and_are_unique_and_bounded():
    queries = QUERIES.generate_queries("সরকার আগামীকাল দেশের সব বিশ্ববিদ্যালয় বন্ধ ঘোষণা করেছে")
    assert "বিশ্ববিদ্যালয়" in queries[0] or "বিশ্ববিদ্যালয়" in queries[0]
    assert len(queries) == len(set(queries)) <= QUERIES.max_queries


def test_a_quoted_speaker_is_also_searched_without():
    queries = QUERIES.generate_queries("আগুনের কারণ শর্ট সার্কিট নয়: তোজাম্মেল হক")
    assert any("তোজাম্মেল" not in q for q in queries)


def test_tracking_parameters_do_not_make_duplicate_sources():
    assert normalize_url("https://a.com/x?utm_source=fb&id=1") == normalize_url("https://a.com/x?id=1")
    assert WebSearchService().search_queries([])["performed"] is False


@pytest.mark.parametrize("url", ["http://127.0.0.1/x", "http://localhost:5432", "file:///etc/passwd", "ftp://a.com", "", "http://10.0.0.5/"])
def test_internal_and_non_http_addresses_are_never_fetched(url):
    assert is_safe_url(url) is False
