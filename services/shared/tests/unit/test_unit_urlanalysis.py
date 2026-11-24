"""Unit tests, component: URL analysis (10). Structure only; no network."""

from __future__ import annotations

import pytest

from factlens_common.urlanalysis import UrlAnalyzer, normalize_url


@pytest.fixture(scope="module")
def analyzer():
    return UrlAnalyzer(follow_redirects=False)


def codes(analyzer, url):
    return {f.code for f in analyzer.analyze(url).flags}


def test_bare_domain_gets_a_scheme():
    assert normalize_url("example.com/x") == "http://example.com/x" and normalize_url("  ") == ""


def test_ordinary_https_site_has_no_flags(analyzer):
    result = analyzer.analyze("https://www.prothomalo.com/bangladesh")
    assert result.flags == [] and result.risk_score == 0


def test_plain_http_is_flagged(analyzer):
    assert "no_https" in codes(analyzer, "http://example.com")


def test_cheap_throwaway_tld_is_flagged(analyzer):
    assert "high_risk_tld" in codes(analyzer, "https://prize.xyz")


def test_raw_ip_is_flagged(analyzer):
    assert "raw_ip_host" in codes(analyzer, "http://203.0.113.9/login")


def test_hidden_credentials_are_critical(analyzer):
    flags = analyzer.analyze("https://bkash.com@evil.example/").flags
    assert any(f.code == "embedded_credentials" and f.severity == "CRITICAL" for f in flags)


def test_unusual_port_and_scheme_are_flagged(analyzer):
    assert "unusual_port" in codes(analyzer, "https://example.com:8081/")
    assert "unusual_scheme" in codes(analyzer, "ftp://example.com/")


def test_lookalike_brand_domain_scores_higher_than_the_real_one(analyzer):
    assert analyzer.analyze("https://bkash-offer.xyz").risk_score > analyzer.analyze("https://www.bkash.com").risk_score


def test_domain_and_tld_are_split(analyzer):
    result = analyzer.analyze("https://news.example.com.bd/a")
    assert result.domain == "news.example.com.bd" and result.registered_domain == "example.com.bd"


@pytest.mark.parametrize("junk", ["", "http://", "http://[bad", "::::"])
def test_junk_never_raises(analyzer, junk):
    assert analyzer.analyze(junk).risk_score <= 100
