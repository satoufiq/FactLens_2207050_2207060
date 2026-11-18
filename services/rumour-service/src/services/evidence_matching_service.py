"""
Claim-evidence matching.

For each retrieved article, decide whether it is about the same proposition as
the claim and, if so, whether it says the same thing or the opposite.

1. Both texts are normalised and lightly stemmed (নুসরাতের -> নুসরাত), so
   inflection and quoting do not hide a match.
2. Every sentence of the article (headline first) is scored by how much of the
   claim's content it covers. A quoted speaker ("…: তোজাম্মেল হক") is not
   required -- outlets name the same person differently.
3. Polarity is compared, not counted. The claim may itself be a negation
   ("আগুনের কারণ শর্ট সার্কিট নয়"); an article saying the same negative thing
   supports it, and an article affirming it contradicts it. Negators and
   refuting words ("গুজব", "মিথ্যা") only count when they sit next to the
   matched words, and two of them cancel.
4. A sentence that only reports the claim as circulating ("ফেসবুকে একটি খবর
   ছড়িয়েছে যে …", "a viral post claims …") is not the outlet's assertion.
   Fact-checks restate the rumour before judging it, so the article's
   position comes from the verdict that follows ("এ খবর ভিত্তিহীন",
   "সত্যতা পাওয়া যায়নি") or from the headline; with no verdict it is neutral.
5. A headline that names the claim's subject and what it asserts and passes an
   explicit verdict on it ("… ঘোষণার খবরটি ভুয়া") states the article's
   position even when it omits the claim's details.
6. Saying nearly the same thing is not support. A sentence that gives another
   figure than the claim, only says the event is still to come, or is about an
   earlier year takes no position; nor does one that leaves out a person or place
   an English claim names.
7. For time-anchored claims (আজ / কাল / এই মাসে / ajke / kalke / ei mash e),
   only articles whose publication date falls inside that window can take a
   position; articles outside it are excluded, undated ones are down-weighted.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from rapidfuzz import fuzz

from ..utils.bn_text import (
    ClaimFrame,
    belongs_elsewhere,
    build_claim_frame,
    has_antonym_of,
    is_content,
    is_factcheck_page,
    is_hedged,
    is_light_verb,
    is_negator,
    is_prospective,
    is_refuter,
    is_reported_claim,
    refers_back,
    roles_swapped,
    norm,
    other_subject,
    polarity,
    split_clauses,
    split_sentences,
    stem,
    stems_match,
    tokens,
    verdict,
)
from ..utils.date_parser import resolve_article_publication_date
from ..utils.quantities import mentions, quantities, values_in, years_in

FACTCHECK_URL_PATTERNS = [
    "factcheck", "fact-check", "rumorscanner", "factwatch", "boombd", "jachai",
    "snopes", "politifact", "afp.com", "reuters.com/fact-check", "altnews",
]

# A sentence must cover this much of the claim to take a position on it.
STANCE_MATCH_THRESHOLD = 0.60
# Below this the article is not about the claim at all.
RELEVANCE_FLOOR = 30.0
# A headline with an explicit verdict ("… খবরটি ভুয়া") decides the stance when
# it names what the claim asserts and covers this much of the claim.
TITLE_VERDICT_COVERAGE = 0.40
TITLE_VERDICT_SCORE = 0.45
# How many following sentences may carry the verdict on a reported claim
VERDICT_LOOKAHEAD = 2
# Search snippets run several sentences together; words far apart in one are not
# one statement, so a long one is read in overlapping windows of this many words.
LONG_SENTENCE = 45
WINDOW, WINDOW_STEP = 36, 18
# Links to other stories inside an article ("আরও পড়ুন: …")
_MORE_LINK = re.compile(
    "|".join(rf"^\s*{unicodedata.normalize('NFC', w)}.*$" for w in ("আরও পড়ুন", "আরো পড়ুন", "আরও দেখুন", "read more", "also read", "read also")),
    re.IGNORECASE | re.MULTILINE,
)
_YEARS_AGO = re.compile(r"বছর আগে|বছর পূর্বে|years ago", re.IGNORECASE)


def _article_text(text: str) -> str:
    """Normalised, with line breaks kept as sentence ends and links to other stories dropped."""
    text = _MORE_LINK.sub("", unicodedata.normalize("NFC", text or ""))
    return norm(re.sub(r"\s*\n+\s*", " । ", text))


# In a claim this short every content word matters ("সোনার বৃষ্টি" is not "বৃষ্টি")
SHORT_CLAIM = 4
# A sentence about the claim's subject may confirm its figures
FIGURE_CONTEXT_COVERAGE = 0.40

# Publication windows (days) for time-anchored claims
WINDOW_DAYS = {"DAY": 3.0, "MONTH": 35.0, "YEAR": 366.0}


class _SegmentMatch:
    __slots__ = (
        "score", "coverage", "negated", "is_question", "is_hedged", "in_title", "text",
        "focus_found", "verdict", "reported", "context_verdict", "prospective", "old_year", "other_negation",
    )

    def __init__(self, score, coverage, negated, is_question, is_hedged, in_title, text,
                 focus_found=True, verdict=None, reported=False):
        self.score = score
        self.coverage = coverage
        self.negated = negated
        self.is_question = is_question
        self.is_hedged = is_hedged
        self.in_title = in_title
        self.text = text
        self.focus_found = focus_found      # names what the claim asserts
        self.verdict = verdict              # explicit true/false judgement in the sentence
        self.reported = reported            # reports the claim as circulating
        self.context_verdict = None         # judgement passed on it by the next sentences
        self.prospective = False            # only says it is still to come
        self.old_year = False               # about an earlier year than the claim
        self.other_negation = False         # says something around the claim did not happen


class EvidenceMatchingService:
    """Relevance, directness, temporal fit and stance for one evidence item."""

    def __init__(self) -> None:
        self._frames: Dict[str, ClaimFrame] = {}

    # -- claim ---------------------------------------------------------------

    def _frame(self, claim_data: Dict[str, Any]) -> ClaimFrame:
        text = claim_data.get("normalized_text") or claim_data.get("raw_text") or ""
        if text not in self._frames:
            self._frames[text] = build_claim_frame(text)
        return self._frames[text]

    # -- matching ------------------------------------------------------------

    @staticmethod
    def _coverage(frame: ClaimFrame, seg_stems: List[str], core: bool = False) -> Tuple[float, List[int]]:
        """Weighted share of claim content (or of its core statement) found in the segment, and where."""
        content, weights = (frame.core, frame.core_weights) if core else (frame.content, frame.weights)
        if not content:
            return 0.0, []
        got = 0.0
        positions: List[int] = []
        for c, w in zip(content, weights):
            for i, s in enumerate(seg_stems):
                if s and stems_match(c, s):
                    got += w
                    positions.append(i)
                    break
        return got / sum(weights), positions

    def _match_segment(self, frame: ClaimFrame, sentence: str, in_title: bool) -> Optional[_SegmentMatch]:
        clauses = split_clauses(sentence)
        if not clauses:
            return None
        flat: List[str] = [t for c in clauses for t in c]
        flat_stems = [stem(t) if is_content(t) else "" for t in flat]
        coverage, _ = self._coverage(frame, flat_stems)
        if coverage <= 0:
            return None

        # Polarity from the clause that carries the claim's focus (what it asserts),
        # then the most claim content.
        def focus_hits(stems_: List[str]) -> int:
            def named(f: str) -> bool:
                if any(s and stems_match(f, s) for s in stems_):
                    return True
                return any(s.startswith(r) and len(s) - len(r) <= 4 for r in frame.focus_roots if f.startswith(r) for s in stems_)

            return sum(1 for f in frame.focus if named(f))

        best_clause, best_key, best_pos = clauses[0], (-1, -1.0), []
        for clause in clauses:
            stems_ = [stem(t) if is_content(t) else "" for t in clause]
            cov, pos = self._coverage(frame, stems_)
            key = (focus_hits(stems_), cov)
            if key > best_key:
                best_clause, best_key, best_pos = clause, key, pos
        negated = polarity(best_clause, best_pos)
        clause_stems = [stem(t) if is_content(t) else "" for t in best_clause]
        antonym = has_antonym_of(frame.focus, clause_stems)
        if antonym:
            negated = not negated            # "খোলা থাকবে" answers "বন্ধ থাকবে" with its opposite
        focus_found = focus_hits(flat_stems) >= frame.focus_needed or antonym or not frame.focus
        hedged = is_hedged(best_clause, best_pos)

        # A refuting word elsewhere in the same sentence ("… — এই খবর ভুয়া")
        # frames the whole sentence as a denial.
        if not negated and len(clauses) > 1:
            others = [t for c in clauses if c is not best_clause for t in c]
            if any(is_refuter(t) for t in others):
                negated = True

        phrase = fuzz.partial_ratio(frame.text, sentence) / 100.0
        score = 0.8 * coverage + 0.2 * phrase
        if frame.core:
            # The sentence may report only the claim's main statement and not
            # its extra details: that is support for the part it states, so it
            # scores on the core, discounted by how much of the rest is missing.
            core_cov, _ = self._coverage(frame, flat_stems, core=True)
            core_phrase = fuzz.partial_ratio(frame.core_text, sentence) / 100.0
            core_score = (0.8 * core_cov + 0.2 * core_phrase) * (0.8 + 0.2 * coverage)
            score = max(score, core_score)
        if not focus_found:
            # Same subject, but nothing about what the claim asserts
            score = min(score, STANCE_MATCH_THRESHOLD - 0.05)
        match = _SegmentMatch(
            score=score,
            coverage=coverage,
            negated=negated,
            is_question="?" in sentence,
            is_hedged=hedged,
            in_title=in_title,
            text=sentence[:300],
            focus_found=focus_found,
            verdict=verdict(flat),
            reported=is_reported_claim(flat, frame.content),
        )
        match.other_negation = not in_title and not negated and any(is_negator(t) for t in best_clause)
        match.prospective = frame.completed and is_prospective(best_clause)
        if not years_in(frame.text):
            match.old_year = bool(_YEARS_AGO.search(sentence)) or any(
                y < datetime.now(timezone.utc).year - 1 for y in years_in(sentence)
            )
        return match

    @staticmethod
    def _pieces(block: str) -> List[str]:
        """The block's sentences, long run-on ones cut into overlapping windows."""
        out: List[str] = []
        for sentence in split_sentences(block):
            words = sentence.split()
            if len(words) <= LONG_SENTENCE:
                out.append(sentence)
                continue
            for i in range(0, len(words) - WINDOW + WINDOW_STEP, WINDOW_STEP):
                out.append(" ".join(words[i:i + WINDOW]))
        return out

    @staticmethod
    def _following_verdict(
        frame: ClaimFrame, following: List[str], title_match: Optional[_SegmentMatch]
    ) -> Optional[bool]:
        """
        The judgement passed on a reported claim: by the next sentences when they
        refer back to it ("তবে যাচাই করে দেখা গেছে, এ খবর ভিত্তিহীন"), else by
        the headline when it is about the claim.
        """
        for sent in following:
            toks = [t for c in split_clauses(sent) for t in c]
            v = verdict(toks)
            if v is not None and refers_back(toks, frame.content):
                return v
        if title_match is not None and title_match.verdict is not None:
            return title_match.negated
        return None

    def _best_match(self, frame: ClaimFrame, title: str, snippet: str, content: str):
        """(best matching sentence, best matching headline sentence)."""
        titles: List[_SegmentMatch] = []
        for sent in split_sentences(title):
            m = self._match_segment(frame, sent, in_title=True)
            if m:
                titles.append(m)
        title_match = max(titles, key=lambda c: c.score) if titles else None

        candidates: List[_SegmentMatch] = list(titles)
        for block in (snippet, content[:5000]):
            sents = self._pieces(block)
            for k, sent in enumerate(sents):
                m = self._match_segment(frame, sent, in_title=False)
                if not m:
                    continue
                if m.reported and not m.negated:
                    m.context_verdict = self._following_verdict(
                        frame, sents[k + 1:k + 1 + VERDICT_LOOKAHEAD], title_match
                    )
                candidates.append(m)
        if not candidates:
            return None, title_match

        # A restated rumour with no verdict on it says nothing about its truth:
        # prefer a sentence that asserts something when one states the claim.
        # So does one about an earlier year, or one that only looks ahead.
        def unresolved(c: _SegmentMatch) -> bool:
            if c.prospective or c.old_year:
                return True
            return c.reported and not c.negated and c.context_verdict is None and not c.in_title

        asserting = [c for c in candidates if not unresolved(c) and c.score >= STANCE_MATCH_THRESHOLD]
        pool = asserting or candidates
        top = max(c.score for c in pool)
        # Prefer the headline when it is about as good as the best body sentence:
        # headlines state an article's position; body text also quotes what it rebuts.
        near = [c for c in pool if c.score >= top - 0.05]
        titled = [c for c in near if c.in_title]
        return max(titled or near, key=lambda c: c.score), title_match

    # -- what support must also get right ---------------------------------------

    @staticmethod
    def _missing_figure(frame: ClaimFrame, best: _SegmentMatch, title: str, snippet: str, content: str) -> Optional[float]:
        """The first figure in the claim that the article does not give for this subject."""
        figures = [q for q in quantities(frame.text) if q.kind == "figure"]
        wanted = [q.value for q in figures]
        dates = [q.value for q in quantities(frame.text) if q.kind == "date"]
        if not wanted and not dates:
            return None
        near = values_in(best.text) | values_in(title)
        missing = [v for v in wanted if not mentions(v, near)]
        # The matching sentence gives another number of the same thing
        here = [q for q in quantities(best.text) if q.kind == "figure" and q.unit]
        for q in figures:
            if q.value in missing and q.unit and any(stems_match(stem(q.unit), stem(h.unit)) for h in here):
                return q.value
        if missing:
            for sent in EvidenceMatchingService._pieces(f"{snippet}\n{content[:5000]}"):
                found = values_in(sent)
                if not any(mentions(v, found) for v in missing):
                    continue
                stems_ = [stem(t) if is_content(t) else "" for c in split_clauses(sent) for t in c]
                if EvidenceMatchingService._coverage(frame, stems_)[0] >= FIGURE_CONTEXT_COVERAGE:
                    missing = [v for v in missing if not mentions(v, found)]
        if missing:
            return missing[0]
        # A date may be left out, but not replaced by another one
        given = {q.value for q in quantities(best.text) if q.kind == "date"}
        return next((d for d in dates if given and d not in given), None)

    @staticmethod
    def _left_out(frame: ClaimFrame, text: str) -> bool:
        there = [stem(t) for t in tokens(text)]
        wanted = [stem(t) for t in tokens(frame.text) if is_content(t) and not is_light_verb(t)]
        return any(not any(stems_match(c, s) for s in there) for c in wanted)

    @staticmethod
    def _missing_name(frame: ClaimFrame, best: _SegmentMatch, title: str) -> Optional[str]:
        if not frame.names:
            return None
        there = [stem(t) for c in split_clauses(f"{title} {best.text}") for t in c]
        for group in frame.names:
            if not any(stems_match(stem(n), s) for n in group for s in there):
                return " ".join(group).title()
        return None

    # -- temporal --------------------------------------------------------------

    @staticmethod
    def _temporal(evidence_item: Dict[str, Any], scope: str, snippet: str, content: str):
        age_days = evidence_item.get("article_age_days")
        if age_days is None:
            _, age_days = resolve_article_publication_date(
                raw_date=evidence_item.get("published_date"),
                url=evidence_item.get("url"),
                snippet=snippet,
                content=content,
            )
        window = WINDOW_DAYS.get(scope)
        if window is None:
            # General claim: recency matters little
            if age_days is not None and age_days > 1800:
                return age_days, 50.0, True, False
            return age_days, 80.0, True, False
        if age_days is None:
            return age_days, 40.0, True, True       # date unknown: usable, down-weighted
        if age_days <= window:
            return age_days, 95.0, True, False
        return age_days, 0.0, False, False           # outside the claim's period

    # -- entry point ----------------------------------------------------------

    def analyze_evidence_item(self, claim_data: Dict[str, Any], evidence_item: Dict[str, Any]) -> Dict[str, Any]:
        frame = self._frame(claim_data)
        temporal_profile = claim_data.get("temporal_profile") or {}
        scope = temporal_profile.get("timeline_scope", "GENERAL")

        title = norm(evidence_item.get("title") or "")
        snippet = _article_text(evidence_item.get("snippet") or "")
        content = _article_text(evidence_item.get("content") or "")
        url_lower = (evidence_item.get("url") or "").lower()
        is_factcheck = any(p in url_lower for p in FACTCHECK_URL_PATTERNS) or is_factcheck_page(
            f"{evidence_item.get('title') or ''} {(evidence_item.get('content') or '')[:300]}"
        )

        best, title_match = self._best_match(frame, title, snippet, content)

        # An explicit verdict in the headline on what the claim asserts
        title_verdict = (
            title_match is not None
            and title_match.verdict is not None
            and title_match.focus_found
            and title_match.coverage >= TITLE_VERDICT_COVERAGE
            and title_match.score >= TITLE_VERDICT_SCORE
            and not title_match.is_question
            and not title_match.is_hedged
        )

        # Document-level relevance: coverage across headline + snippet + body
        doc_tokens = [t for c in split_clauses(f"{title} {snippet} {content[:5000]}") for t in c]
        doc_cov, _ = self._coverage(frame, [stem(t) if is_content(t) else "" for t in doc_tokens])
        best_score = best.score if best else 0.0
        if title_verdict:
            best_score = max(best_score, title_match.score)
        relevance = round(max(5.0, min(100.0, 100.0 * (0.6 * best_score + 0.4 * doc_cov))), 1)

        if best and best.in_title:
            directness = 60.0 + 38.0 * best.coverage
        elif best:
            directness = 40.0 + 45.0 * best.coverage
        else:
            directness = 15.0
        directness = round(directness, 1)

        age_days, temporal_match, in_window, date_unknown = self._temporal(evidence_item, scope, snippet, content)

        # -- stance ----------------------------------------------------------
        agrees: Optional[bool] = None
        if relevance < RELEVANCE_FLOOR or best is None:
            stance = "INSUFFICIENT"
            reason = "The article is not about this claim."
        elif not in_window:
            stance = "INSUFFICIENT"
            age_txt = f"{int(age_days)} days old" if age_days is not None else "undated"
            reason = (
                f"Published outside the claim's time period ({age_txt}); "
                f"it cannot speak to a '{scope.lower()}' claim."
            )
        elif title_verdict:
            # The headline judges the claim; body sentences restating the claim
            # are the article quoting what it judges.
            agrees = title_match.negated == frame.negated
            stance = "SUPPORTING" if agrees else "CONTRADICTING"
            if agrees and frame.negated:
                reason = "The article's headline also says this is not true."
            elif agrees:
                reason = "The article's headline confirms the claim."
            elif frame.negated:
                reason = "The article's headline affirms what the claim denies."
            else:
                reason = "The article's headline declares the claim false."
        elif best.score < STANCE_MATCH_THRESHOLD:
            stance = "NEUTRAL"
            reason = "Related coverage, but no sentence states the claim itself."
        elif best.is_question and not frame.is_question:
            stance = "NEUTRAL"
            reason = "The article raises the claim as a question without answering it."
        elif best.prospective:
            stance = "NEUTRAL"
            reason = "The article only says this was still to come; it does not report that it happened."
        elif best.old_year:
            stance = "NEUTRAL"
            reason = "The matching sentence is about an earlier year."
        elif best.is_hedged:
            stance = "NEUTRAL"
            reason = "The article only says this may be the case; it does not state it."
        elif best.reported and not best.negated and best.context_verdict is None and not best.in_title:
            stance = "NEUTRAL"
            reason = "The article reports the claim as circulating but does not say whether it is true."
        else:
            evidence_negated = best.negated
            reported_verdict = best.reported and not best.negated and best.context_verdict is not None
            if reported_verdict:
                # The sentence restates the rumour; the verdict that follows is the article's position
                evidence_negated = best.context_verdict
            if is_factcheck and best.in_title and not evidence_negated:
                # Fact-check headlines that restate a claim usually rate it false
                evidence_negated = any(is_refuter(t) for c in split_clauses(title) for t in c)
            agrees = evidence_negated == frame.negated
            stance = "SUPPORTING" if agrees else "CONTRADICTING"
            where = "headline" if best.in_title else "text"
            if reported_verdict:
                rated = "false" if best.context_verdict else "true"
                reason = f"The article quotes the claim as circulating and then rates it {rated}."
            elif agrees:
                reason = f"The article's {where} states the same thing as the claim."
            elif frame.negated:
                reason = f"The claim denies something the article's {where} affirms."
            else:
                reason = f"The article's {where} denies or refutes the claim."

        # Support must also agree on the figures and the people or places named.
        if stance == "SUPPORTING" and not frame.negated:
            figure = self._missing_figure(frame, best, title, snippet, content)
            name = self._missing_name(frame, best, title)
            elsewhere = belongs_elsewhere(tokens(frame.text), tokens(best.text), frame.content)
            if figure is not None:
                stance, agrees = "NEUTRAL", None
                reason = f"The article is about the same thing but does not give the claim's figure ({figure:g})."
            elif len(frame.content) <= SHORT_CLAIM and self._left_out(frame, f"{title} {best.text}"):
                stance, agrees = "NEUTRAL", None
                reason = "The article leaves out part of this short claim."
            elif best.other_negation:
                stance, agrees = "NEUTRAL", None
                reason = "The matching sentence says what did not happen; it does not state the claim."
            elif name:
                stance, agrees = "NEUTRAL", None
                reason = f"The article does not mention {name}."
            elif elsewhere or other_subject(frame, tokens(best.text)) or roles_swapped(tokens(frame.text), tokens(best.text), frame.content):
                stance, agrees = "NEUTRAL", None
                reason = "The matching sentence is about somebody or something else."

        # -- scores (0-100), consumed by the verdict gate --------------------
        temporal_factor = 0.6 if date_unknown else 1.0
        strength = 100.0 * best_score * temporal_factor
        if stance == "SUPPORTING":
            support_score, contradiction_score = round(min(100.0, strength), 1), 5.0
        elif stance == "CONTRADICTING":
            support_score, contradiction_score = 5.0, round(min(100.0, strength), 1)
        else:
            support_score = round(min(25.0, strength * 0.25), 1)
            contradiction_score = round(min(20.0, strength * 0.2), 1)

        return {
            "relevance_score": relevance,
            "directness_score": directness,
            "temporal_match_score": round(temporal_match, 1),
            "temporal_is_stale": not in_window,
            "date_unknown": date_unknown,
            "article_age_days": round(age_days, 1) if age_days is not None else None,
            "support_score": support_score,
            "contradiction_score": contradiction_score,
            "match_score": round(best_score * 100.0, 1),
            "matched_text": (title_match.text if title_verdict else best.text) if best else None,
            "polarity_agrees": agrees,
            "stance": stance,
            "reason": reason,
        }
