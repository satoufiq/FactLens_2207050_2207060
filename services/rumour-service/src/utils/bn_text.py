"""
Bangla / English text helpers for claim-evidence matching.

Everything here is generic language handling -- normalisation, a light
inflection stemmer, negation and refutation detection, clause splitting. No
rule refers to any particular news story.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Iterable, List, Optional, Sequence, Set

from rapidfuzz import fuzz

from .text_normalizer import normalize_bengali_text

_ZW = re.compile(r"[​‌‍﻿]")
_TOKEN = re.compile(r"[ঀ-৿a-z0-9]+")
# Sentence boundaries: danda, ! ?, newline, the "|" before a site name, and ". "
_SENTENCE_SPLIT = re.compile(r"([।!?\n|]+|\.\s+|\.$)")
# Clause boundaries inside a sentence (the colon separates a quote from its speaker)
_CLAUSE_SPLIT = re.compile(r"[,;:–—]|\s-\s|\(|\)")


def norm(text: Optional[str]) -> str:
    """Canonical form used on both the claim and the evidence."""
    if not text:
        return ""
    text = normalize_bengali_text(text)  # NFC, strips quotes/URLs/emoji
    text = _ZW.sub("", text)
    text = unicodedata.normalize("NFC", text).lower()
    # Khanda-ta and ta-hasanta are the same letter in practice (বিদ্যুৎ / বিদ্যুত)
    text = text.replace("ৎ", "ত")
    return text


def _n(words: Iterable[str]) -> Set[str]:
    return {norm(w) for w in words}


# Grammatical negators (standalone tokens)
NEGATORS: Set[str] = _n([
    "না", "নয়", "নই", "নও", "নন", "নেই", "নাই", "নি", "নহে", "নহ", "নয়কো",
    "not", "no", "never", "nor", "neither", "without", "cannot",
    "didnt", "doesnt", "isnt", "wasnt", "werent", "hasnt", "havent", "hadnt",
    "cant", "wont", "arent", "couldnt", "shouldnt", "wouldnt",
])
# Past-tense negative verb endings: লাগেনি, ঘটেনি, হয়নি, দেয়নি, যাননি, করেননি
NEG_SUFFIXES: List[str] = sorted(_n(["েনি", "য়নি", "ননি", "ায়নি", "ইনি"]), key=len, reverse=True)

# Words that declare a statement false (they negate what they describe)
REFUTERS: Set[str] = _n([
    "গুজব", "মিথ্যা", "ভিত্তিহীন", "ভুয়া", "ভুয়া", "অসত্য", "অপপ্রচার", "বানোয়াট",
    "মনগড়া", "ভুল", "বিভ্রান্তিকর",
    "fake", "false", "hoax", "rumour", "rumor", "baseless", "debunked", "debunk",
    "misleading", "fabricated", "untrue", "unfounded", "misinformation", "disinformation",
])

# Hedges: the statement is a possibility, not an assertion
HEDGES: Set[str] = _n([
    "সম্ভবত", "সম্ভাব্য", "সম্ভাবনা", "আশঙ্কা", "শঙ্কা", "ধারণা", "সন্দেহ", "হয়তো", "অনিশ্চয়তা", "অনিশ্চিত",
    "uncertain", "uncertainty", "may", "might", "could", "possibly", "probably", "likely", "suspected", "perhaps",
])
_PARE = norm("পারে")
_HOTE = norm("হতে")


def is_hedged(clause: Sequence[str], anchor_positions: Sequence[int], window: int = 4) -> bool:
    """True when the clause only says the matched statement *may* be so."""
    if not anchor_positions:
        return False
    for i, tok in enumerate(clause):
        hedge = tok in HEDGES or (tok == _PARE and i > 0 and clause[i - 1] == _HOTE)
        if hedge and min(abs(i - p) for p in anchor_positions) <= window:
            return True
    return False


# Function words and news boilerplate that carry no claim content
STOPWORDS: Set[str] = _n([
    "এই", "এ", "সেই", "সে", "ও", "এবং", "বা", "কিন্তু", "তবে", "যে", "যা", "যার", "যিনি", "এক", "একটি",
    "থেকে", "জন্য", "করে", "করা", "করেন", "করেছেন", "করেছে", "হয়", "হয়ে", "হয়েছে", "হবে", "ছিল",
    "ছিলেন", "আছে", "আছেন", "দিয়ে", "নিয়ে", "পর", "পরে", "আগে", "মধ্যে", "সঙ্গে", "সাথে", "তার",
    "তাদের", "তিনি", "তারা", "কি", "কী", "কার", "কেন", "কিভাবে", "কীভাবে", "কোনো", "কোন", "বলে", "বলেন", "বলেছেন", "জানান",
    "জানিয়েছেন", "জানা", "গেছে", "যায়", "হলো", "হল", "এখন", "সব", "সকল", "আর", "অনেক", "প্রতি",
    "থাকবে", "থাকবেন", "থাকছে", "থাকছেন", "থাকে", "হচ্ছে", "হলেন", "হয়েছেন", "যাচ্ছে", "গেলেন",
    "প্রকাশ", "প্রকাশিত", "আপডেট", "অনলাইন", "ডেস্ক", "প্রতিবেদক", "সংবাদদাতা", "ছবি", "সংগৃহীত",
    "ঘণ্টা", "মিনিট", "আগে", "বৃহস্পতিবার", "বুধবার", "মঙ্গলবার", "সোমবার", "রবিবার", "শনিবার", "শুক্রবার",
    "the", "a", "an", "of", "in", "on", "at", "to", "for", "and", "or", "is", "are", "was", "were",
    "be", "been", "by", "with", "from", "that", "this", "it", "as", "has", "have", "had", "said", "says",
    "do", "does", "did", "will", "would", "shall", "should", "can", "could", "may", "might", "there",
    "he", "she", "they", "we", "you", "his", "her", "its", "their", "our", "my", "your",
])

# Light verbs: they carry tense, not meaning ("আগুন লাগা", "ঘোষণা দেওয়া", "পদত্যাগ করা")
LIGHT_VERB_PREFIXES: List[str] = sorted(_n([
    "লাগ", "লেগ", "কর", "দে", "দিয়", "দিল", "দিচ্", "হয়", "হল", "হচ্", "হব", "নে", "নিয়", "নিল",
    "পড়", "গেছ", "গেল", "ঘট",
]), key=len, reverse=True)

# What may follow such a prefix. Without this "দেশত্যাগ" and "নেতারা" look like দে- and নে-.
_LIGHT_ENDINGS: Set[str] = _n([
    "া", "ার", "ায়", "াই", "ে", "েন", "েছে", "েছেন", "েছি", "েছিল", "েছিলেন", "ছে", "ছেন", "ছিল", "ছিলেন",
    "চ্ছে", "চ্ছেন", "চ্ছিল", "ব", "বে", "বেন", "ল", "লে", "লেন", "লো", "ত", "তে", "তেন", "ওয়া", "ওয়ার", "ওয়ায়", "য়া", "য়ার", "য়ে",
    "য়েছে", "য়েছেন", "য়েছিল", "য়েছিলেন", "়ে", "়েছে", "়েছেন", "়েছিল", "়েছিলেন", "িয়ে", "িয়েছে", "িয়েছেন", "য়", "়া", "়ার", "়ল",
    "়ছে", "়বে", "়লেন", "ানো", "ানোর", "িত", "ি", "েনি", "েননি", "য়নি", "য়েনি", "ননি",
]) | {""}


def is_light_verb(tok: str) -> bool:
    return any(tok.startswith(p) and norm(tok[len(p):]) in _LIGHT_ENDINGS for p in LIGHT_VERB_PREFIXES)


# Finite verbs. Past and perfect forms are recognised by their ending; the
# future shares its ending with ordinary nouns (তবে, অভাবে), so it is listed.
_PAST_ENDINGS = tuple(_n(["েছে", "েছেন", "েছিল", "েছিলেন", "য়েছে", "য়েছেন", "লেন", "ছিল", "ছিলেন", "ল না", "েনি", "েননি", "য়নি"]))
_PAST_WORDS: Set[str] = _n(["হলো", "হল", "গেল", "দিল", "নিল", "করল", "করলো", "দিলো", "নিলো", "গেলো", "পেল", "উঠল", "হারল", "জিতল"])
_PRESENT_ENDINGS = tuple(_n(["চ্ছে", "চ্ছেন", "ছেন"]))
_FUTURE_WORDS: Set[str] = _n([
    "হবে", "হবেন", "থাকবে", "থাকবেন", "করবে", "করবেন", "যাবে", "যাবেন", "দেবে", "দেবেন", "দিবে", "নেবে", "নেবেন", "আসবে", "আসবেন",
    "পাবে", "পাবেন", "উঠবে", "খেলবে", "খেলবেন", "নামবে", "নামবেন", "বসবে", "বসবেন", "বাড়বে", "কমবে", "চলবে", "লড়বে", "মিলবে",
])
_NOT_VERBS: Set[str] = _n(["কাছে", "গাছে", "মাছে", "পাছে", "পিছে", "আছে", "আছেন", "ছিল", "ছিলেন"])
# "বলেছেন", "জানিয়েছেন": who said it, not what happened
_SPEECH_STEMS = tuple(_n(["বলেছে", "বলেন", "বললেন", "জানিয়েছে", "জানান", "জানাল"]))
# Nouns that only promise the event: a contest, a chance, a wait
_PROSPECT_STEMS = tuple(_n(["লড়াই", "হাতছানি", "অপেক্ষা", "লক্ষ্য", "প্রস্তুতি", "মিশন"]))
_GENERIC_OBJECTS: Set[str] = _n(["কথা"])


def is_finite_verb(tok: str) -> bool:
    if tok in _NOT_VERBS:
        return False
    return tok in _PAST_WORDS or tok in _FUTURE_WORDS or (len(tok) > 3 and tok.endswith(_PAST_ENDINGS + _PRESENT_ENDINGS))


def is_past_verb(tok: str) -> bool:
    return tok not in _NOT_VERBS and (tok in _PAST_WORDS or (len(tok) > 3 and tok.endswith(_PAST_ENDINGS)))


def is_completed(clause: Sequence[str]) -> bool:
    """The clause states something that has happened."""
    if not clause:
        return False
    if all(t.isascii() for t in clause):
        return not any(t in ("will", "shall", "may", "might", "would", "to") for t in clause)
    return any(is_past_verb(t) for t in clause)


def is_prospective(clause: Sequence[str]) -> bool:
    """The clause only says the thing is still to come ("বসতে যাচ্ছেন", "set to begin", "ওঠার লড়াই")."""
    if not clause:
        return False
    joined = " ".join(clause)
    if all(t.isascii() for t in clause):
        return "will" in clause or any(p in joined for p in (" set to ", " going to ", " expected to ", " scheduled to ", " due to begin", " would attend"))
    if any(is_past_verb(t) for t in clause):
        return False
    if any(t in _FUTURE_WORDS for t in clause) or any(t.startswith(_PROSPECT_STEMS) for t in clause):
        return True
    return any(b.startswith(norm("যাচ্ছে")) and a.endswith(norm("তে")) for a, b in zip(clause, clause[1:]))


def verb_root(tok: str) -> str:
    """উঠেছে -> উঠ, হেরেছেন -> হের; "" when the token is not a past or present verb."""
    if tok in _NOT_VERBS:
        return ""
    for end in sorted(_PAST_ENDINGS + _PRESENT_ENDINGS, key=len, reverse=True):
        if tok.endswith(end) and len(tok) - len(end) >= 2:
            return tok[: -len(end)]
    return ""


# Relative time words: timing is enforced through the article's publication
# date, and an article written a day later says "আজ" where the claim said "কাল".
TIME_WORDS: Set[str] = _n([
    "আজ", "আজকে", "আজকের", "আজই", "কাল", "কালকে", "কালকের", "আগামীকাল", "আগামীকালের", "গতকাল",
    "গতকালের", "পরশু", "আগামী", "চলতি", "গত", "মাস", "মাসে", "মাসের", "সপ্তাহ", "সপ্তাহে", "বছর", "বছরে",
    "রাতে", "সকালে", "বিকেলে", "এইমাত্র",
    "today", "tomorrow", "yesterday", "tonight", "week", "month", "year",
    "aj", "aaj", "ajke", "aajke", "ajker", "kal", "kalke", "kalker", "agamikal", "gotokal", "porshu",
    "mash", "mashe", "mase", "shoptahe", "bochor",
])

# Clause-initial conjunctions that start a new proposition
CLAUSE_CONJUNCTIONS: Set[str] = _n(["কিন্তু", "তবে", "যদিও", "বরং", "অথচ", "but", "however", "although", "though", "whereas"])

# Inflectional suffixes, longest first. Only one is removed, and only when a
# reasonable stem remains, so the stemmer cannot collapse unrelated words.
_SUFFIXES: List[str] = sorted(_n([
    "গুলোর", "গুলোতে", "গুলোকে", "গুলো", "গুলি", "দেরকে", "দের", "েরা", "রা",
    "কেও", "কেই", "কে", "তেই", "তেও", "তে", "টির", "টিতে", "টিকে", "টি", "টার", "টাকে", "টা",
    "খানা", "য়ের", "য়েরও", "য়ে", "েরও", "েরই", "ের", "এর", "েই", "য়ও", "ও", "ই", "ে",
    "'s", "s",
]), key=len, reverse=True)


def stem(token: str) -> str:
    if token.isascii():
        if len(token) > 4 and token.endswith("s") and not token.endswith("ss"):
            return token[:-1]
        return token
    for suf in _SUFFIXES:
        if suf and token.endswith(suf) and len(token) - len(suf) >= 3:
            return token[: -len(suf)]
    return token


def tokens(text: str) -> List[str]:
    return _TOKEN.findall(text)


def is_negator(tok: str) -> bool:
    if tok in NEGATORS:
        return True
    return len(tok) > 3 and any(tok.endswith(s) for s in NEG_SUFFIXES)


def is_refuter(tok: str) -> bool:
    return tok in REFUTERS or stem(tok) in REFUTERS


def is_content(tok: str) -> bool:
    return (
        len(tok) >= 2
        and tok not in STOPWORDS
        and tok not in TIME_WORDS
        and not is_negator(tok)
        and not tok.isdigit()
    )


_RANK_PREFIXES = tuple(norm(p) for p in ("সেমি", "কোয়ার্টার", "প্রাক", "উপ", "সহ", "যুগ্ম", "semi", "quarter", "vice"))
_GENITIVE_ENDINGS = tuple(norm(e) for e in ("ের", "ীর", "ির", "ার", "োর"))
_NOT_GENITIVE: Set[str] = _n(["সরকার", "এবার", "বারবার", "দরকার", "অধিকার", "ব্যবহার", "রবিবার", "সোমবার", "শুক্রবার", "শনিবার", "বুধবার"])


def is_genitive(tok: str) -> bool:
    """"নাহিদের", "মন্ত্রীর": whose"""
    return len(tok) >= 4 and tok.endswith(_GENITIVE_ENDINGS) and tok not in _NOT_GENITIVE


def belongs_elsewhere(claim: Sequence[str], sentence: Sequence[str], claim_stems: Sequence[str]) -> Optional[str]:
    """
    The claim says whose thing it is about ("নাহিদ ইসলামের বাড়িতে") and the
    sentence is about somebody else's ("নুসরাত তাবাসসুমের বাড়িতে … বলেন নাহিদ
    ইসলাম"). Returns the thing, or None.
    """
    for owner, thing in zip(claim, claim[1:]):
        if not (is_genitive(owner) and is_content(owner) and is_content(thing)):
            continue
        places = [i for i, t in enumerate(sentence) if i and stems_match(stem(t), stem(thing))]
        if not places:
            continue
        for i in places:
            before = list(sentence[max(0, i - 3):i])
            # "নাহিদ ইসলাম বলেন, গ্রামের বাড়িতে": the name before the verb is the speaker
            for k in range(len(before) - 1, -1, -1):
                if is_finite_verb(before[k]) or before[k].startswith(_SPEECH_STEMS):
                    before = before[k + 1:]
                    break
            if not is_genitive(sentence[i - 1]) or any(is_content(t) and any(stems_match(stem(t), c) for c in claim_stems) for t in before):
                break
        else:
            return stem(thing)
    return None


_KE, _KACHHE = norm("কে"), norm("কাছে")
# Verbs whose two sides must not be swapped
_BEAT = ("beat", "defeat", "thrash")


def other_subject(frame: "ClaimFrame", sentence: Sequence[str]) -> bool:
    """
    The claim and the sentence both name who did it after the verb, and it is
    not the same one: "উঠেছে বাংলাদেশ" / "উঠেছে পাকিস্তান".
    """
    if not frame.subject or not frame.focus_roots or frame.subject in sentence:
        return False
    for i, t in enumerate(sentence):
        if is_finite_verb(t) and any(t.startswith(r) for r in frame.focus_roots):
            after = next((x for x in sentence[i + 1:i + 3] if is_content(x)), None)
            if after and not stems_match(stem(after), stem(frame.subject)):
                return True
    return False


def roles_swapped(claim: Sequence[str], sentence: Sequence[str], claim_stems: Sequence[str]) -> bool:
    """
    The sentence names the same two sides as the claim but the other way round:
    "পাকিস্তানকে হারিয়েছে" / "বাংলাদেশকে হারিয়েছে", "X-এর কাছে হেরেছে" /
    "Y-এর কাছে হেরেছে", "A beat B" / "B beat A".
    """
    def in_claim(tok: str) -> bool:
        return is_content(tok) and any(stems_match(stem(tok), c) for c in claim_stems)

    # Object marker -কে
    objects = [t for t in claim if t.endswith(_KE) and len(t) > 4 and is_content(t)]
    marked = [t for t in sentence if t.endswith(_KE) and len(t) > 4 and in_claim(t)]
    if objects and marked and not any(stems_match(stem(o), stem(m)) for o in objects for m in marked):
        if any(stems_match(stem(o), stem(t)) for o in objects for t in sentence):
            return True
    # "… কাছে": to whom
    for a, b in zip(claim, claim[1:]):
        if b != _KACHHE or not is_content(a):
            continue
        givers = [x for x, y in zip(sentence, sentence[1:]) if y == _KACHHE and in_claim(x)]
        if givers and not any(stems_match(stem(a), stem(g)) for g in givers):
            return True
    # English: who beat whom must be stated, and in the claim's order
    verb = next((i for i, t in enumerate(claim) if t.startswith(_BEAT)), None)
    if verb is None or not all(t.isascii() for t in claim):
        return False
    left = [stem(t) for t in claim[:verb] if is_content(t)]
    right = [stem(t) for t in claim[verb + 1:verb + 4] if is_content(t)]
    if not left or not right:
        return False
    winner, loser = left[0], right[0]
    for i, t in enumerate(sentence):
        if not t.startswith(_BEAT):
            continue
        before = [stem(x) for x in sentence[:i] if stem(x) in (winner, loser)]
        after = [stem(x) for x in sentence[i + 1:] if stem(x) in (winner, loser)]
        passive = list(sentence[i + 1:i + 2]) == ["by"] or (i > 0 and sentence[i - 1] in ("was", "were", "been", "being", "is", "are"))
        if before and after and before[-1] != after[0]:
            if (before[-1] == winner) != passive:
                return False
    return True


def stems_match(a: str, b: str) -> bool:
    """Same word allowing for inflection and minor spelling variation."""
    if a == b:
        return True
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    if len(shorter) >= 3 and longer.startswith(shorter) and len(longer) - len(shorter) <= 3:
        return True
    # Compounds written as one word ("শর্টসার্কিট" for "শর্ট সার্কিট")
    if len(shorter) >= 4 and shorter in longer:
        # a semi-final is not a final, nor a deputy minister a minister
        return not any(longer.startswith(p) and not shorter.startswith(p) for p in _RANK_PREFIXES)
    if len(shorter) >= 5 and fuzz.ratio(a, b) >= 88:
        return True
    return False


# General antonym pairs: a predicate replaced by its opposite is a contradiction
# even without a negation word ("বন্ধ থাকবে" vs "খোলা থাকবে").
_ANTONYM_PAIRS = [
    ("বন্ধ", "খোলা"), ("বন্ধ", "চালু"), ("স্থগিত", "চালু"), ("বাতিল", "বহাল"),
    ("বাড়বে", "কমবে"), ("বাড়ছে", "কমছে"), ("বেড়েছে", "কমেছে"), ("বৃদ্ধি", "হ্রাস"),
    ("জীবিত", "মৃত"), ("জীবিত", "নিহত"), ("বেঁচে", "মারা"), ("পাস", "ফেল"), ("জয়", "পরাজয়"),
    ("জিতেছে", "হেরেছে"), ("সত্য", "মিথ্যা"), ("গ্রেপ্তার", "মুক্ত"), ("অনুমোদন", "বাতিল"),
    ("open", "closed"), ("open", "shut"), ("increase", "decrease"), ("rise", "fall"),
    ("alive", "dead"), ("won", "lost"), ("approved", "rejected"), ("arrested", "released"),
]
ANTONYMS: dict = {}
for _a, _b in _ANTONYM_PAIRS:
    _a, _b = stem(norm(_a)), stem(norm(_b))
    ANTONYMS.setdefault(_a, set()).add(_b)
    ANTONYMS.setdefault(_b, set()).add(_a)


def has_antonym_of(focus: Sequence[str], clause_stems: Sequence[str]) -> bool:
    """True when the clause uses the opposite of a focus word instead of the word."""
    for f in focus:
        opposites = ANTONYMS.get(f) or next((v for k, v in ANTONYMS.items() if stems_match(f, k)), None)
        if not opposites:
            continue
        if any(s and stems_match(f, s) for s in clause_stems):
            continue  # the word itself is there; negation logic decides
        if any(s and any(stems_match(o, s) for o in opposites) for s in clause_stems):
            return True
    return False



# -- reported claims and verdicts ---------------------------------------------
#
# Fact-check articles restate the rumour they debunk ("ফেসবুকে একটি খবর
# ছড়িয়েছে যে …", "a viral post claims …"). Such a sentence reports what is
# circulating; it is not the outlet's own assertion, and the article's position
# is given by a verdict nearby ("এ খবর ভিত্তিহীন", "সত্যতা পাওয়া যায়নি").

# Verbs of circulation: something is being spread / shared / claimed
CIRCULATION_STEMS: List[str] = _n([
    "ছড়িয়", "ছড়া", "ছড়ান", "রটে", "রটা", "রটন", "রটছ", "গুঞ্জন", "ভাইরাল", "শেয়ার",
    "viral", "circulat", "spread", "shared", "claim", "alleg", "purport",
])
# What circulates: a message, post or piece of news
MESSAGE_STEMS: List[str] = _n([
    "খবর", "সংবাদ", "দাবি", "তথ্য", "ভিডিও", "পোস্ট", "ছবি", "বার্তা", "ফটোকার্ড", "স্ক্রিনশট",
    "স্ট্যাটাস", "ক্যাপশন", "ভিডিওচিত্র",
    "news", "claim", "post", "video", "photo", "image", "message", "screenshot", "rumour", "rumor",
])
# Where it circulates
PLATFORM_STEMS: List[str] = _n([
    "ফেসবুক", "টিকটক", "ইউটিউব", "টুইটার", "হোয়াটসঅ্যাপ", "মেসেঞ্জার", "যোগাযোগমাধ্যম", "সোশ্যাল",
    "নেটদুনিয়া",
    "facebook", "tiktok", "youtube", "twitter", "whatsapp", "messenger", "social", "telegram",
])
# Impersonal claim: "দাবি করা হচ্ছে", "দাবি করে", "বলে দাবি"
_DABI = norm("দাবি")
# light-verb forms of করা / তোলা (not "কর্মবিরতি", which merely starts with কর)
_CLAIM_VERBS = tuple(norm(v) for v in ("করা", "করে", "করছ", "করল", "করেন", "করি", "তুল", "তোল"))
_BOLE = norm("বলে")

# Words about truth itself: negated, they declare the statement false
# ("সত্যতা পাওয়া যায়নি", "কোনো প্রমাণ নেই", "not true", "no evidence")
VERACITY: Set[str] = _n([
    "সত্যতা", "সত্য", "প্রমাণ", "ভিত্তি", "সঠিক",
    "true", "truth", "evidence", "basis", "accurate", "correct",
])
# Words that confirm the statement ("এ খবর সত্য", "confirmed")
CONFIRMERS: Set[str] = _n(["সত্য", "সঠিক", "নিশ্চিত", "true", "accurate", "correct", "confirmed", "confirms"])

# Back-references to something already said ("এ খবর", "এই দাবি", "this claim")
ANAPHORS: Set[str] = _n([
    "এ", "এই", "ওই", "সেই", "এমন", "এসব", "এগুলো", "এটি", "এটা", "তা", "উক্ত",
    "this", "that", "these", "those", "such", "it",
])
# Pages that label themselves as a fact-check
FACTCHECK_LABELS: List[str] = [norm(s) for s in ("ফ্যাক্ট চেক", "ফ্যাক্টচেক", "fact check", "fact-check", "factcheck")]


def _has_stem(toks: Sequence[str], stems_: Sequence[str], exclude: Sequence[str] = ()) -> bool:
    for t in toks:
        if any(t.startswith(s) for s in stems_) and not any(stems_match(stem(t), e) for e in exclude):
            return True
    return False


def is_reported_claim(toks: Sequence[str], exclude: Sequence[str] = ()) -> bool:
    """
    True when the sentence reports a claim as circulating rather than stating it:
    a verb of circulation with what circulates or where ("ফেসবুকে একটি খবর
    ছড়িয়েছে যে …", "a viral post claims …"), or an impersonal claim verb
    ("দাবি করা হচ্ছে", "… বলে দাবি"). Words that are part of the claim itself
    (`exclude`) do not count, so a claim about spreading is not mistaken for one.
    """
    if _has_stem(toks, CIRCULATION_STEMS, exclude) and (
        _has_stem(toks, MESSAGE_STEMS, exclude) or _has_stem(toks, PLATFORM_STEMS, exclude)
    ):
        return True
    if any(stems_match(_DABI, e) for e in exclude):
        return False
    for i, t in enumerate(toks):
        if t == _DABI:
            nxt = toks[i + 1] if i + 1 < len(toks) else ""
            prev = toks[i - 1] if i > 0 else ""
            if nxt.startswith(_CLAIM_VERBS) or prev == _BOLE:
                return True
    return False


def verdict(toks: Sequence[str]) -> Optional[bool]:
    """
    The truth judgement a sentence passes on what it talks about:
    True = declared false ("ভুয়া", "গুজব", "সত্যতা পাওয়া যায়নি", "not true"),
    False = declared true ("গুজব নয়", "এ খবর সত্য"), None = no judgement.
    """
    if any(is_refuter(t) for t in toks):
        return negation_analysis(toks, [])[0]
    for i, t in enumerate(toks):
        if t not in VERACITY and stem(t) not in VERACITY:
            continue
        after = toks[i + 1:i + 4]
        before = toks[max(0, i - 2):i]
        if any(is_negator(x) for x in after) or (t.isascii() and any(is_negator(x) for x in before)):
            return True
    if any(t in CONFIRMERS for t in toks) and not any(is_negator(t) for t in toks):
        return False
    return None


def refers_back(toks: Sequence[str], claim_stems: Sequence[str]) -> bool:
    """The sentence points at something already mentioned, or names part of the claim."""
    if any(t in ANAPHORS for t in toks):
        return True
    if _has_stem(toks, MESSAGE_STEMS):
        return True
    return any(is_content(t) and any(stems_match(stem(t), c) for c in claim_stems) for t in toks)


def is_factcheck_page(text: str) -> bool:
    head = norm(text)[:400]
    return any(label in head for label in FACTCHECK_LABELS)


def split_sentences(text: str) -> List[str]:
    """Sentences, each keeping a trailing '?' so a question is still recognisable."""
    parts = _SENTENCE_SPLIT.split(text or "")
    out: List[str] = []
    for i in range(0, len(parts), 2):
        body = parts[i].strip()
        end = parts[i + 1] if i + 1 < len(parts) else ""
        if len(body) > 3:
            out.append(body + ("?" if "?" in end else ""))
    return out


def split_clauses(sentence: str) -> List[List[str]]:
    """Clauses as token lists. Conjunctions and concessive '-লেও' start a new clause."""
    clauses: List[List[str]] = []
    for part in _CLAUSE_SPLIT.split(sentence):
        current: List[str] = []
        for tok in tokens(part):
            if tok in CLAUSE_CONJUNCTIONS and current:
                clauses.append(current)
                current = []
                continue
            current.append(tok)
            if tok.endswith(norm("লেও")) and len(tok) > 4:
                clauses.append(current)
                current = []
        if current:
            clauses.append(current)
    return [c for c in clauses if c]


@dataclass
class ClaimFrame:
    """The claim reduced to what evidence must match."""

    text: str
    content: List[str] = field(default_factory=list)      # stems the evidence must cover
    weights: List[float] = field(default_factory=list)
    speaker: List[str] = field(default_factory=list)      # quoted speaker, not required
    negated: bool = False
    is_question: bool = False
    focus: List[str] = field(default_factory=list)          # what the claim asserts
    focus_roots: List[str] = field(default_factory=list)    # its verb, so "উঠল" matches "উঠেছে"
    subject: str = ""                                       # named after the verb ("উঠেছে বাংলাদেশ")
    focus_needed: int = 1                                   # how many focus words a sentence must name
    names: List[List[str]] = field(default_factory=list)    # English proper names, one list per name
    completed: bool = False                                 # says it has happened
    # The main statement on its own, when the claim adds further details in
    # other clauses ("X উদ্ধার, চিরকুটে লেখা ছিল ..."). Reports often carry only
    # the main statement; matching it is partial but real support.
    core: List[str] = field(default_factory=list)
    core_weights: List[float] = field(default_factory=list)
    core_text: str = ""


def _weight(stem_: str) -> float:
    # Longer stems are more specific (names, places, technical terms)
    return 1.0 + 0.12 * min(len(stem_), 10)


def polarity(clause: Sequence[str], anchor_positions: Sequence[int], window: int = 3) -> bool:
    """
    True when the clause negates the proposition it shares with the claim.

    A negator or refuting word counts only near a matched content word, so a
    negation about something else in the same clause ("…কেউ আহত হয়নি") does
    not flip the meaning. Two negations cancel ("গুজব নয়" = not a rumour).
    """
    if not anchor_positions:
        return False
    return negation_analysis(clause, anchor_positions, window)[0]


def negation_analysis(clause: Sequence[str], anchor_positions: Sequence[int], window: int = 3):
    """(negated, positions of the claim words the negation attaches to)."""
    anchors = set(anchor_positions)

    def neighbour(i: int, step: int) -> Optional[int]:
        j = i + step
        while 0 <= j < len(clause) and abs(j - i) <= window:
            if is_content(clause[j]):
                return j
            j += step
        return None

    counted: List[int] = []
    targets: List[int] = []
    for i, tok in enumerate(clause):
        if is_refuter(tok):
            # "…এর খবর গুজব", "claim that … is fake": labels the whole statement
            counted.append(i)
        elif is_negator(tok):
            # A negator belongs to the content word next to it (Bangla negates the
            # word before; English "no/not" the word after). It only negates the
            # claim if that word is one of the claim's own words.
            before, after = neighbour(i, -1), neighbour(i, +1)
            if before in anchors:
                counted.append(i)
                targets.append(before)
            elif after in anchors and tok.isascii():
                counted.append(i)
                targets.append(after)
            elif any(i - c == 1 for c in counted):
                counted.append(i)          # chained: "গুজব নয়"
    return len(counted) % 2 == 1, targets


def build_claim_frame(claim_text: str) -> ClaimFrame:
    text = norm(claim_text)
    frame = ClaimFrame(text=text, is_question="?" in text)

    clauses: List[List[str]] = []
    speaker: List[str] = []
    for sent in split_sentences(text) or [text]:
        sent_clauses = split_clauses(sent)
        # "<statement>: <speaker>" -- a short trailing clause after a colon is attribution
        if ":" in sent and len(sent_clauses) >= 2 and len(sent_clauses[-1]) <= 4:
            speaker.extend(sent_clauses[-1])
            sent_clauses = sent_clauses[:-1]
        clauses.extend(sent_clauses)

    seen: List[str] = []
    for clause in clauses:
        for tok in clause:
            if is_content(tok):
                s = stem(tok)
                if not any(stems_match(s, x) for x in seen):
                    seen.append(s)
    frame.content = seen
    frame.weights = [_weight(s) for s in seen]
    frame.speaker = [stem(t) for t in speaker if is_content(t)]

    # Polarity of the main clause (the one carrying most of the claim)
    main = max(clauses, key=lambda c: sum(1 for t in c if is_content(t)), default=[])
    anchors = [i for i, t in enumerate(main) if is_content(t)]
    frame.negated, targets = negation_analysis(main, anchors)

    core: List[str] = []
    for tok in main:
        if is_content(tok):
            s = stem(tok)
            if not any(stems_match(s, x) for x in core):
                core.append(s)
    if len(core) >= 3 and len(core) < len(seen):
        frame.core = core
        frame.core_weights = [_weight(s) for s in core]
        frame.core_text = " ".join(main)

    # Focus: what the claim is actually asserting about its subject. For a
    # negated claim, the words the negation attaches to; otherwise the final
    # predicate words of a Bangla clause (SOV), or the whole clause in English.
    content_positions = [i for i, t in enumerate(main) if is_content(t)]
    if targets:
        focus_tokens = [main[i] for i in targets]
    elif main and all(t.isascii() for t in main):
        # English: the names say whom it is about, the other words what is said.
        frame.names = _english_names(claim_text)
        named = {stem(t) for group in frame.names for t in group}
        focus_tokens = [main[i] for i in content_positions]
        rest = [t for t in focus_tokens if stem(t) not in named]
        if len(rest) >= 2:
            focus_tokens = rest
            frame.focus_needed = (len(rest) + 1) // 2
    elif content_positions:
        # Bangla is verb-final: the predicate is the last content word, unless it
        # is a light verb ("আগুন লেগেছে", "ঘোষণা দিয়েছে"), whose noun carries the meaning.
        # Headlines often put the subject after the verb ("ফাইনালে উঠেছে বাংলাদেশ");
        # what follows the verb is then not the predicate.
        verbs = [i for i, t in enumerate(main) if is_finite_verb(t)]
        before_verb = [p for p in content_positions if verbs and p <= verbs[-1]]
        usable = before_verb or list(content_positions)
        while len(usable) >= 2 and (
            is_light_verb(main[usable[-1]]) or main[usable[-1]] in _GENERIC_OBJECTS or main[usable[-1]].startswith(_SPEECH_STEMS)
        ):
            usable.pop()
        focus_tokens = [main[usable[-1]]]
        if len(usable) >= 2 and verb_root(focus_tokens[0]):
            # A verb with a meaning of its own needs its object: "ফাইনালে উঠেছে" is not "সেমিফাইনালে উঠেছে"
            focus_tokens = [main[usable[-2]], focus_tokens[0]]
            frame.focus_needed = 2
        after_verb = [p for p in content_positions if verbs and p > verbs[-1]]
        if before_verb and after_verb:
            frame.subject = main[after_verb[0]]
    else:
        focus_tokens = []
    frame.focus = [stem(t) for t in focus_tokens]
    frame.focus_roots = [r for r in (verb_root(t) for t in focus_tokens) if r]
    frame.completed = is_completed(main)
    return frame


_CAPITALISED = re.compile(r"[A-Z][a-z]+|[A-Z]{2,}")


def _english_names(claim_text: str) -> List[List[str]]:
    """Proper names in a sentence-case English claim: runs of capitalised words."""
    words = re.findall(r"[A-Za-z]+", claim_text or "")
    if not words or sum(w[0].isupper() for w in words) > 0.7 * len(words):
        return []                               # a title-case headline: capitals mean nothing
    groups: List[List[str]] = []
    run: List[str] = []
    for i, w in enumerate(words + ["."]):
        if _CAPITALISED.fullmatch(w) and is_content(w.lower()):
            run.append(w.lower())
            continue
        # A lone capital at the start of the sentence is only the start of the sentence
        if run and not (len(run) == 1 and i == 1):
            groups.append(run)
        run = []
    return groups
