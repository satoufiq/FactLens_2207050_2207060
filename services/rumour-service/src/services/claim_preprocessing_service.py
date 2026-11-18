import datetime
import re
from typing import Any, Dict

from ..utils.text_normalizer import normalize_bengali_text, detect_language

# Granular Temporal Markers & Categories
# The search is restricted to a period ONLY when the claim uses a relative time
# word (আজকে, গতকাল, আগামীকাল, পরশু, এই মাসে, আগামী বছর ...). A calendar date
# ("১৫ নভেম্বর") or a year number ("২০২৬") does not restrict it: such claims
# are searched without a date limit.
#
# Bangla words are matched as whole words: "কাল" must not fire inside "সকাল" or
# "বিকাল", nor "আজ" inside a name like "আজাদ". Python's \b does not work around
# Bangla vowel signs, so explicit look-arounds are used.
_BN_L = r'(?<![ঀ-৿\w])'
_BN_R = r'(?![ঀ-৿\w])'


def _bn_words(*words: str) -> str:
    # "আগামী" is often typed "আগামি"; accept both spellings
    variants = set()
    for w in words:
        variants.add(w)
        if "আগামী" in w:
            variants.add(w.replace("আগামী", "আগামি"))
    alts = "|".join(sorted((w.replace(" ", r"\s*") for w in variants), key=len, reverse=True))
    return _BN_L + "(" + alts + ")" + _BN_R


# 1. Immediate / Day-Level (window: about 3 days)
DAY_LEVEL_PATTERNS = [
    _bn_words("আজ", "আজকে", "আজকের", "আজই", "আজও", "আগামীকাল", "আগামীকালের", "আগামী কাল",
              "কাল", "কালকে", "কালকের", "গতকাল", "গতকালের", "গত কাল", "পরশু", "আগামী পরশু",
              "গত পরশু", "আজ রাতে", "গত রাতে", "কাল রাতে", "এইমাত্র"),
    # Banglish
    r'\b(aj|aaj|ajke|aajke|ajker|aajker|kal|kaal|kalke|kaalke|kalker|agamikal|agamikaal|'
    r'agami\s*kal|gotokal|gotokaal|gotokalker|goto\s*kal|gatokal|porshu|porsu)\b',
    r'\b(tomorrow|today|yesterday|day\s*after\s*tomorrow|day\s*before\s*yesterday|tonight|just\s*now)\b',
]

# 2. Month / Week-Level (window: about 35 days)
MONTH_LEVEL_PATTERNS = [
    _bn_words("এই মাস", "এই মাসে", "এই মাসের", "এ মাসে", "চলতি মাস", "চলতি মাসে", "চলতি মাসের",
              "গত মাস", "গত মাসে", "গত মাসের", "আগামী মাস", "আগামী মাসে", "আগামী মাসের",
              "এ সপ্তাহে", "এই সপ্তাহ", "এই সপ্তাহে", "চলতি সপ্তাহে", "গত সপ্তাহে", "আগামী সপ্তাহে"),
    # Banglish
    r'\b(ei\s*mash|ei\s*mashe|ei\s*mase|ei\s*mas\s*e|ei\s*mash\s*e|e\s*mashe|cholti\s*mash|'
    r'cholti\s*mashe|goto\s*mash|goto\s*mashe|agami\s*mash|agami\s*mashe|ei\s*shoptah|'
    r'ei\s*shoptahe|ei\s*saptahe|ei\s*soptahe|ei\s*week)\b',
    r'\b(this\s*month|current\s*month|last\s*month|next\s*month|this\s*week|last\s*week|next\s*week)\b',
]

# 3. Year-level (window: about a year)
YEAR_LEVEL_PATTERNS = [
    _bn_words("এই বছর", "এই বছরে", "এই বছরের", "চলতি বছর", "চলতি বছরে", "চলতি বছরের",
              "গত বছর", "গত বছরে", "গত বছরের", "আগামী বছর", "আগামী বছরে", "আগামী বছরের"),
    r'\b(ei\s*bochor|ei\s*bochore|cholti\s*bochor|cholti\s*bochore|goto\s*bochor|'
    r'agami\s*bochor|agami\s*bochore)\b',
    r'\b(this\s*year|current\s*year|last\s*year|next\s*year)\b',
]

class ClaimPreprocessingService:
    """
    Cleans a claim and finds its time reference, without altering its meaning.
    """

    def process_claim(self, claim_text: str) -> Dict[str, Any]:
        raw_text = claim_text.strip() if claim_text else ""
        normalized_text = normalize_bengali_text(raw_text)
        language = detect_language(normalized_text)

        # 1. Granular Temporal Anchoring
        day_matches = []
        for pat in DAY_LEVEL_PATTERNS:
            found = re.findall(pat, normalized_text, flags=re.IGNORECASE)
            for f in found:
                if isinstance(f, tuple):
                    day_matches.extend([x for x in f if x])
                elif f:
                    day_matches.append(f)

        month_matches = []
        for pat in MONTH_LEVEL_PATTERNS:
            found = re.findall(pat, normalized_text, flags=re.IGNORECASE)
            for f in found:
                if isinstance(f, tuple):
                    month_matches.extend([x for x in f if x])
                elif f:
                    month_matches.append(f)

        year_matches = []
        for pat in YEAR_LEVEL_PATTERNS:
            found = re.findall(pat, normalized_text, flags=re.IGNORECASE)
            for f in found:
                if isinstance(f, tuple):
                    year_matches.extend([x for x in f if x])
                elif f:
                    year_matches.append(f)

        day_matches = list(dict.fromkeys(day_matches))
        month_matches = list(dict.fromkeys(month_matches))
        year_matches = list(dict.fromkeys(year_matches))

        # Determine Primary Temporal Scope
        current_year = datetime.datetime.now().year
        if day_matches:
            timeline_scope = "DAY"
            max_age_days = 3.0  # At most 72 hours old for day-level notices
            # Search the past week, then keep only articles dated inside the
            # 3-day window (matching uses each article's publication metadata).
            timelimit_param = "w"
            strict_date_filtering = True
            display_scope = "Immediate / Day-Level (আজ/কাল/পরশু)"
        elif month_matches:
            timeline_scope = "MONTH"
            max_age_days = 35.0  # Within a month
            timelimit_param = "m"
            strict_date_filtering = True
            display_scope = "Monthly Timeline (চলতি/এই মাস)"
        elif year_matches:
            timeline_scope = "YEAR"
            max_age_days = 365.0
            timelimit_param = "y"
            strict_date_filtering = True
            display_scope = "Annual Timeline (চলতি/এই বছর)"
        else:
            timeline_scope = "GENERAL"
            max_age_days = 3650.0  # General historical/policy claims
            timelimit_param = None
            strict_date_filtering = False
            display_scope = "General Policy / Timeless Claim"

        temporal_profile = {
            "has_temporal_anchor": timeline_scope != "GENERAL",
            "timeline_scope": timeline_scope,
            "display_scope": display_scope,
            "day_markers": day_matches,
            "month_markers": month_matches,
            "year_markers": year_matches,
            "all_markers": day_matches + month_matches + year_matches,
            "timelimit_param": timelimit_param,
            "max_acceptable_age_days": max_age_days,
            "strict_date_filtering": strict_date_filtering,
            "current_year": current_year
        }

        return {
            "raw_text": raw_text,
            "normalized_text": normalized_text,
            "language": language,
            "temporal_expressions": temporal_profile["all_markers"],
            "temporal_profile": temporal_profile,
            "claim_length": len(normalized_text)
        }
