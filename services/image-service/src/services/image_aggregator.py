"""
Result aggregation and explanation for Image Check.

With ImageAuth
--------------
The model's band *is* the result. Metadata and technical signals are shown
beside it as separate evidence and never move it: camera EXIF can be faked and
is stripped by most platforms, so it must not lower a "Likely AI" result, and
its absence is not evidence of AI generation.

    Likely AI   -> LIKELY_AI_GENERATED  "Likely AI-generated"
    Uncertain   -> UNCERTAIN            "Can't tell with confidence"
    Likely real -> NO_AI_SIGNS          "No signs of AI generation found"

Nothing is ever called "real" or "authentic": the model cannot prove that.

Without ImageAuth (unavailable, timed out, failed, or image rejected)
---------------------------------------------------------------------
The file checks alone are weighed (technical 60% | metadata 40%) and the scan
is PARTIAL. They may flag possible editing, and a generator's own Software tag
is a checkable fact that names AI generation. When they flag nothing, the
result is UNABLE_TO_ANALYZE -- without the detector, finding nothing says
nothing about whether an image is AI-generated.

Confidence
----------
ImageAuth's probability was calibrated on generators held out of training
(imageauth_config.json, `calibration_source`), so the distance of `p_ai` from
0.5 is shown as it is. File checks alone are capped at 0.6.

Every result carries the standing caveat the proposal requires.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from factlens_common.lifecycle import ImageAssessment

from ..providers.imageauth import ModelCall

logger = logging.getLogger("factlens.image.aggregate")

BAND_TO_ASSESSMENT = {
    "Likely AI": ImageAssessment.LIKELY_AI_GENERATED.value,
    "Uncertain": ImageAssessment.UNCERTAIN.value,
    "Likely real": ImageAssessment.NO_AI_SIGNS.value,
}

#: Provider warning code -> (English, Bangla) reliability note.
RELIABILITY_NOTES = {
    "small_image": (
        "Small image: the result is less reliable",
        "ছোট ছবি: ফলাফল কম নির্ভরযোগ্য",
    ),
    "heavily_compressed": (
        "Heavily compressed (for example forwarded on social media): the result is "
        "less reliable",
        "ছবিটি অনেক বেশি কম্প্রেস করা (যেমন সোশ্যাল মিডিয়ায় ফরোয়ার্ড করা): ফলাফল কম নির্ভরযোগ্য",
    ),
}

ABOUT_CHECK = (
    "Trained on 32,000 images from 2,503 image generators. On 18 generators it never "
    "saw during training, it correctly identified 87.6% of images (84.9% of real "
    "photos, 90.4% of AI images). Accuracy is lower for heavily compressed images."
)
ABOUT_CHECK_BN = (
    "২,৫০৩টি ইমেজ জেনারেটরের ৩২,০০০ ছবি দিয়ে প্রশিক্ষিত। প্রশিক্ষণে কখনো না দেখা ১৮টি "
    "জেনারেটরের ক্ষেত্রে এটি ৮৭.৬% ছবি সঠিকভাবে শনাক্ত করেছে (আসল ছবির ৮৪.৯%, এআই ছবির "
    "৯০.৪%)। অনেক বেশি কম্প্রেস করা ছবিতে নির্ভুলতা কম।"
)

WEIGHTS_NO_MODEL = {"technical": 0.60, "metadata": 0.40}

#: Score bands on 0-100 for the file checks, where 50 means "no information
#: either way". An image with no evidence against it must not land in a
#: suspicious category, so the band sits above neutral.
BAND_AI_GENERATED = 70.0
BAND_POSSIBLE_MANIPULATION = 58.0

#: Without ImageAuth, heuristics may flag an image for a closer look but may
#: never call it AI-generated on their own. Only a checkable fact -- a
#: generator's own Software tag -- can reach that band without a model.
NO_MODEL_SCORE_CEILING = BAND_AI_GENERATED - 0.1

STANDING_CAVEAT = (
    "Detecting AI-generated imagery is an unsolved problem. A negative result is "
    "not proof that an image is authentic, and this assessment should not be used "
    "as evidence of fraud on its own."
)
STANDING_CAVEAT_BN = (
    "এআই-নির্মিত ছবি শনাক্ত করা এখনও একটি অমীমাংসিত সমস্যা। নেতিবাচক ফলাফল ছবিটি আসল "
    "হওয়ার প্রমাণ নয়, এবং এই মূল্যায়ন একা প্রতারণার প্রমাণ হিসেবে ব্যবহার করা উচিত নয়।"
)


@dataclass
class ImageVerdict:
    assessment: str
    score: float
    confidence: float
    ai_probability: Optional[float] = None
    #: ImageAuth has no manipulation head; kept for the image_analysis column.
    manipulation_probability: Optional[float] = None
    model_available: bool = False
    band: Optional[str] = None
    warnings: List[str] = field(default_factory=list)
    weights_used: Dict[str, float] = field(default_factory=dict)
    components: Dict[str, Any] = field(default_factory=dict)
    override_applied: Optional[str] = None

    def as_dict(self) -> Dict[str, Any]:
        return {
            "assessment": self.assessment,
            "score": round(self.score, 2),
            "confidence": round(self.confidence, 4),
            "ai_probability": self.ai_probability,
            "manipulation_probability": self.manipulation_probability,
            "model_available": self.model_available,
            "decided_by": "imageauth" if self.model_available else "file_checks",
            "weights_used": self.weights_used,
            "components": self.components,
            "override_applied": self.override_applied,
        }


def _signal_score(signals: List[Any]) -> Optional[float]:
    """
    Collapse a signal list to 0-100, with 50 meaning "no information".

    Evidence accumulates as the sum of direction * strength and is squashed
    with tanh, so one weak signal moves the score only slightly and several
    agreeing strong signals approach, but never exceed, the ends.
    """
    if not signals:
        return None
    evidence = sum(s.direction * s.strength for s in signals)
    return 50.0 + 50.0 * math.tanh(evidence)


def _generator_signal(metadata) -> Optional[Any]:
    for signal in metadata.signals:
        if signal.code == "generator_software_tag":
            return signal
    return None


class ImageResultAggregator:
    """The model's band decides; without it, the file checks are weighed."""

    def aggregate(self, metadata, technical, call: Optional[ModelCall] = None) -> ImageVerdict:
        if call is not None and call.ok:
            return self._from_model(call)
        return self._from_file_checks(metadata, technical)

    @staticmethod
    def _from_model(call: ModelCall) -> ImageVerdict:
        prediction = call.prediction or {}
        p_ai = float(prediction["p_ai"])
        return ImageVerdict(
            assessment=BAND_TO_ASSESSMENT[prediction["band"]],
            score=p_ai * 100.0,
            confidence=round(max(p_ai, 1.0 - p_ai), 4),
            ai_probability=p_ai,
            model_available=True,
            band=prediction["band"],
            warnings=list(prediction.get("warnings") or []),
            weights_used={"model": 1.0},
            components={"model_version": call.version, "bands": call.bands},
        )

    @staticmethod
    def _from_file_checks(metadata, technical) -> ImageVerdict:
        metadata_score = _signal_score(metadata.signals) if metadata.available else None
        technical_score = _signal_score(technical.signals) if technical.available else None

        contributions: Dict[str, float] = {}
        if technical_score is not None:
            contributions["technical"] = technical_score
        if metadata_score is not None:
            contributions["metadata"] = metadata_score

        if not contributions:
            return ImageVerdict(
                assessment=ImageAssessment.UNABLE_TO_ANALYZE.value,
                score=0.0,
                confidence=0.0,
                components={"reason": "No analysis component produced a usable signal."},
            )

        total = sum(WEIGHTS_NO_MODEL[k] for k in contributions)
        weights = {k: WEIGHTS_NO_MODEL[k] / total for k in contributions}
        score = sum(contributions[k] * weights[k] for k in contributions)

        override = None
        if _generator_signal(metadata) is not None:
            # A generator software tag is a fact, not an inference.
            score = max(score, 88.0)
            override = "generator_software_tag"
        elif score > NO_MODEL_SCORE_CEILING:
            score = NO_MODEL_SCORE_CEILING
            override = "no_model_ceiling"

        if score >= BAND_AI_GENERATED:
            assessment = ImageAssessment.LIKELY_AI_GENERATED.value
            confidence = 0.9
        elif score >= BAND_POSSIBLE_MANIPULATION:
            assessment = ImageAssessment.POSSIBLE_MANIPULATION.value
            confidence = round(min(0.6, 0.35 + 0.45 * (abs(score - 50.0) / 50.0)), 4)
        else:
            # Nothing flagged and no detector: not a finding in either direction.
            assessment = ImageAssessment.UNABLE_TO_ANALYZE.value
            confidence = 0.0

        return ImageVerdict(
            assessment=assessment,
            score=score,
            confidence=confidence,
            weights_used=weights,
            components={
                "metadata_score": round(metadata_score, 2) if metadata_score is not None else None,
                "technical_score": round(technical_score, 2) if technical_score is not None else None,
                "metadata_signal_count": len(metadata.signals),
                "technical_signal_count": len(technical.signals),
            },
            override_applied=override,
        )


class ImageExplanationBuilder:
    """Turns the verdict and its signals into what the user reads."""

    HEADLINES = {
        ImageAssessment.LIKELY_AI_GENERATED.value: (
            "Likely AI-generated",
            "সম্ভবত এআই দিয়ে তৈরি",
        ),
        ImageAssessment.UNCERTAIN.value: (
            "Can't tell with confidence",
            "নিশ্চিতভাবে বলা যাচ্ছে না",
        ),
        ImageAssessment.NO_AI_SIGNS.value: (
            "No signs of AI generation found",
            "এআই দিয়ে তৈরির কোনো লক্ষণ পাওয়া যায়নি",
        ),
        ImageAssessment.POSSIBLE_MANIPULATION.value: (
            "Possible editing — some file checks suggest the image may have been edited",
            "সম্ভাব্য সম্পাদনা — ফাইলের কিছু লক্ষণ ইঙ্গিত দেয় ছবিটি সম্পাদনা করা হতে পারে",
        ),
        ImageAssessment.UNABLE_TO_ANALYZE.value: (
            "Unable to analyze — not checked for AI generation",
            "বিশ্লেষণ করা যায়নি — এআই যাচাই করা সম্ভব হয়নি",
        ),
    }

    def build(
        self,
        verdict: ImageVerdict,
        metadata,
        technical,
        degraded_messages: Optional[List[str]] = None,
        no_model_message: Optional[tuple] = None,
    ) -> Dict[str, Any]:
        headline, headline_bn = self.HEADLINES[verdict.assessment]

        findings: List[Dict[str, Any]] = []
        for signal in list(metadata.signals) + list(technical.signals):
            findings.append(
                {
                    "source": signal.category,
                    "code": signal.code,
                    "points_to": (
                        "synthetic"
                        if signal.direction > 0.1
                        else "camera"
                        if signal.direction < -0.1
                        else "neutral"
                    ),
                    "weight": round(signal.strength, 2),
                    "text": signal.finding,
                    "text_bn": signal.finding_bn,
                    "caveat": signal.caveat,
                }
            )

        notes = [
            {"code": code, "text": RELIABILITY_NOTES[code][0], "text_bn": RELIABILITY_NOTES[code][1]}
            for code in verdict.warnings
            if code in RELIABILITY_NOTES
        ]

        # The band stands, but a tag that contradicts it must be seen next to it.
        metadata_note = metadata_note_bn = None
        generator = _generator_signal(metadata)
        if (
            generator is not None
            and verdict.model_available
            and verdict.assessment != ImageAssessment.LIKELY_AI_GENERATED.value
        ):
            name = (generator.detail or {}).get("generator") or "an AI image generator"
            metadata_note = (
                f"However, this file's own metadata names {name}, an AI image generator. "
                f"That is separate evidence that it is AI-generated."
            )
            metadata_note_bn = (
                f"তবে ফাইলটির নিজস্ব মেটাডেটায় {name} নামের একটি এআই ইমেজ জেনারেটরের নাম রয়েছে। "
                f"এটি ছবিটি এআই দিয়ে তৈরি হওয়ার আলাদা প্রমাণ।"
            )

        summary, summary_bn = self._summary(verdict, no_model_message)

        return {
            "headline": headline,
            "headline_bn": headline_bn,
            "summary": summary,
            "summary_bn": summary_bn,
            "findings": findings,
            "reliability_notes": notes,
            "metadata_note": metadata_note,
            "metadata_note_bn": metadata_note_bn,
            "about": ABOUT_CHECK,
            "about_bn": ABOUT_CHECK_BN,
            "standing_caveat": STANDING_CAVEAT,
            "standing_caveat_bn": STANDING_CAVEAT_BN,
            "degraded": degraded_messages or [],
            "scoring": {
                "score": round(verdict.score, 2),
                "decided_by": "imageauth" if verdict.model_available else "file_checks",
                "weights": verdict.weights_used,
                "components": verdict.components,
                "override_applied": verdict.override_applied,
            },
        }

    @staticmethod
    def _summary(verdict: ImageVerdict, no_model_message: Optional[tuple]) -> tuple:
        if verdict.model_available:
            pct = f"{verdict.ai_probability:.0%}"
            # One decimal when uncertain: 78.3% against a 79.4% cut-off must not
            # round to the same number.
            exact = f"{verdict.ai_probability:.1%}"
            bands = verdict.components.get("bands") or {}
            low, high = bands.get("likely_real_below"), bands.get("likely_ai_from")
            cutoffs = cutoffs_bn = ""
            if low is not None and high is not None:
                cutoffs = (
                    f" It says \"Likely AI-generated\" only from {high:.1%}, and \"No signs "
                    f"of AI generation\" only below {low:.1%}."
                )
                cutoffs_bn = (
                    f" {high:.1%} বা তার বেশি হলেই কেবল \"সম্ভবত এআই দিয়ে তৈরি\" এবং {low:.1%}-এর কম "
                    f"হলেই কেবল \"এআই-এর লক্ষণ নেই\" বলা হয়।"
                )
            text = {
                ImageAssessment.LIKELY_AI_GENERATED.value: (
                    f"ImageAuth put the AI likelihood of this image at {pct}.",
                    f"ImageAuth-এর মতে ছবিটি এআই দিয়ে তৈরি হওয়ার সম্ভাবনা {pct}।",
                ),
                ImageAssessment.UNCERTAIN.value: (
                    f"ImageAuth put the AI likelihood at {exact}, which is inside the range "
                    f"where it does not decide.{cutoffs}",
                    f"ImageAuth-এর মতে এআই সম্ভাবনা {exact}, যা কোনো দিকে সিদ্ধান্ত নেওয়ার জন্য যথেষ্ট "
                    f"নয়।{cutoffs_bn}",
                ),
                ImageAssessment.NO_AI_SIGNS.value: (
                    f"ImageAuth put the AI likelihood at {pct} and found no signs of AI "
                    f"generation. This does not prove the image is a genuine photo.",
                    f"ImageAuth-এর মতে এআই সম্ভাবনা {pct}; এআই দিয়ে তৈরির লক্ষণ পাওয়া যায়নি। এটি ছবিটি "
                    f"আসল হওয়ার প্রমাণ নয়।",
                ),
            }[verdict.assessment]
            return text

        message, message_bn = no_model_message or (
            "The ImageAuth detector gave no answer for this scan.",
            "এই স্ক্যানে ImageAuth ডিটেক্টর উত্তর দেয়নি।",
        )
        if verdict.override_applied == "generator_software_tag":
            extra = (
                " This file's own metadata names an AI image generator as the software "
                "that produced it.",
                " ফাইলটির নিজস্ব মেটাডেটায় নির্মাতা সফটওয়্যার হিসেবে একটি এআই ইমেজ জেনারেটরের নাম রয়েছে।",
            )
        elif verdict.assessment == ImageAssessment.POSSIBLE_MANIPULATION.value:
            extra = (
                " Some of the file checks below suggest the image may have been edited.",
                " নিচের ফাইল যাচাইয়ের কিছু লক্ষণ ইঙ্গিত দেয় ছবিটি সম্পাদনা করা হতে পারে।",
            )
        else:
            extra = (
                " Only the file checks below were run, and they cannot tell whether an "
                "image is AI-generated.",
                " কেবল নিচের ফাইল যাচাইগুলো করা হয়েছে; এগুলো দিয়ে ছবিটি এআই-নির্মিত কি না বলা যায় না।",
            )
        return message + extra[0], message_bn + extra[1]
