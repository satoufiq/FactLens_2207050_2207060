"""
Numbers in claims and articles.

A report of 947 arrests does not support a claim of 702. Figures are read from
Bangla and English digits, scales ("১ হাজার ৮৭", "10 lakh") and, in articles,
small number words ("পাঁচ দিনের"), so that the same figure is recognised however
it is written.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Iterable, List, Set

_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def _canon(text: str) -> str:
    return unicodedata.normalize("NFC", text or "").lower().translate(_DIGITS)


_SCALES = {
    _canon(word): factor
    for words, factor in (
        ("হাজার thousand", 1e3), ("লাখ লক্ষ lakh lac", 1e5), ("মিলিয়ন million", 1e6), ("কোটি crore", 1e7), ("বিলিয়ন billion", 1e9),
    )
    for word in words.split()
}
_NUMBER_WORDS = {
    _canon(word): float(value)
    for value, words in enumerate((
        "শূন্য zero", "এক one", "দুই two", "তিন three", "চার four", "পাঁচ five", "ছয় six", "সাত seven", "আট eight",
        "নয় nine", "দশ ten", "এগারো eleven", "বারো twelve",
    ))
    for word in words.split()
}
_MONTHS = tuple(_canon(m) for m in (
    "জানুয়ারি ফেব্রুয়ারি মার্চ এপ্রিল মে জুন জুলাই আগস্ট সেপ্টেম্বর অক্টোবর নভেম্বর ডিসেম্বর "
    "january february march april may june july august september october november december"
).split())
_HOURS = tuple(_canon(h) for h in ("ঘণ্টা", "ঘন্টা", "hour"))
_SAL = _canon("সাল")

_NUM = r"\d+(?:,\d+)*(?:\.\d+)?"
_SCALE = "|".join(sorted(map(re.escape, _SCALES), key=len, reverse=True))
# "702", "1 হাজার 87", "2 কোটি 50 লাখ"
_FIGURE = re.compile(rf"((?:{_NUM}\s*(?:{_SCALE})\s*)*)({_NUM})\s*({_SCALE})?")
_PART = re.compile(rf"({_NUM})\s*({_SCALE})")
_WORD = re.compile(r"[ঀ-৿a-z]+")


@dataclass(frozen=True)
class Quantity:
    value: float
    #: figure | date | year | label (a constituency number, "24 hours")
    kind: str
    #: the word after it ("উইকেটে", "people")
    unit: str = ""


def _number(text: str) -> float:
    return float(text.replace(",", ""))


def quantities(text: str) -> List[Quantity]:
    """The figures written in digits, in order."""
    text = _canon(text)
    out: List[Quantity] = []
    for m in _FIGURE.finditer(text):
        value = _number(m.group(2)) * _SCALES.get(m.group(3) or "", 1.0)
        value += sum(_number(n) * _SCALES[s] for n, s in _PART.findall(m.group(1)))
        before, after = text[: m.start()], _WORD.match(text[m.end():].lstrip())
        unit = after.group() if after else ""
        previous = _WORD.findall(before[-14:])

        if re.search(r"[ঀ-৿a-z]-$", before):
            kind = "label"                                  # "কিশোরগঞ্জ-৪"
        elif re.fullmatch(r"(?:19|20)\d\d", m.group().strip()) and (
            not unit or unit.startswith(_SAL) or (previous and previous[-1] in (*_MONTHS, "in", "since"))
        ):
            kind = "year"
        elif unit in _MONTHS or (previous and previous[-1] in _MONTHS):
            kind = "date"
        elif value == 24 and unit.startswith(_HOURS):
            kind = "label"                                  # "in 24 hours" is also written "in a day"
        else:
            kind = "figure"
        out.append(Quantity(value, kind, unit))
    return out


def values_in(text: str) -> Set[float]:
    """Every value an article mentions, number words included."""
    found = {q.value for q in quantities(text)}
    found.update(_NUMBER_WORDS[w] for w in _WORD.findall(_canon(text)) if w in _NUMBER_WORDS)
    return found


def years_in(text: str) -> Set[int]:
    return {int(q.value) for q in quantities(text) if q.kind == "year"}


def same_value(a: float, b: float) -> bool:
    """Equal, or within 1% for figures of a hundred and more ("about 700" for 702)."""
    return a == b or (min(a, b) >= 100 and abs(a - b) / max(a, b) <= 0.01)


def mentions(value: float, values: Iterable[float]) -> bool:
    return any(same_value(value, v) for v in values)
