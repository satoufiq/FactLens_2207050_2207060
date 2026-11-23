"""
Run one real FactLens service with only two things replaced: the neural network
and the internet. Everything else is the production code.

    py service_runner.py <identity|rumour|scam|image> <port>
"""

from __future__ import annotations

import hashlib
import io
import os
import sys
import unicodedata
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


class Stub:
    """A loaded model. Subclasses answer from what they are given."""

    def load(self):
        return True

    def is_available(self):
        return True

    def last_error(self):
        return None


class BanglaVerifyStub(Stub):
    def version(self):
        return "banglaverify-stub"

    def predict(self, text=None, headline=None, content=None):
        t = unicodedata.normalize("NFC", text or headline or "").lower()
        if "crash" in t:
            raise RuntimeError("stub crash")
        p_fake = 0.95 if "bank" in t else 0.04 if "bridge" in t else 0.55
        return {"label": "fake" if p_fake >= 0.485 else "real", "p_fake": p_fake, "mode": "short",
                "threshold": 0.485, "n_tokens": 9, "model_version": self.version()}


class ScamNetStub(Stub):
    def version(self):
        return "scamnet-stub"

    def predict(self, text):
        t = text.lower()
        if "crash" in t:
            raise RuntimeError("stub crash")
        smish = 0.9731 if "lottery" in t else 0.02
        cls = "smish" if smish > 0.5 else "promo" if "offer" in t else "normal"
        rest = round(1 - smish, 4)
        return {"risk": "High" if smish > 0.9 else "Low", "class": cls, "indicators": ["url"] if "http" in t else [],
                "probabilities": {"normal": rest if cls != "promo" else 0.0, "promo": rest if cls == "promo" else 0.0, "smish": smish},
                "branch_weights": {"text": 1}, "normalized_text": "SECRET", "model_version": self.version()}


class ImageAuthStub(Stub):
    def version(self):
        return "imageauth-stub"

    def predict(self, data):
        from PIL import Image

        Path(os.environ["STUB_IMAGE_LOG"]).write_text(hashlib.sha256(data).hexdigest())
        width, height = Image.open(io.BytesIO(data)).size
        if min(width, height) < 64:
            raise ValueError(f"image too small ({width}x{height}); at least 64px per side is needed")
        p_ai = 0.95 if width == 300 else 0.05
        return {"band": "Likely AI" if p_ai > 0.5 else "Likely real", "label": "x", "p_ai": p_ai, "threshold": 0.63,
                "warnings": ["small_image"], "metadata": {}, "views": 2, "latency_ms": 1, "model_version": self.version()}


def fake_search(self, queries, timelimit=None):
    """One news article that calls the university-closure claim false; nothing for other claims."""
    results = []
    if any("বিশ্ববিদ্যালয়" in unicodedata.normalize("NFD", q) or "বিশ্ববিদ্যাল" in q for q in queries):
        results = [{"title": "দেশের সব বিশ্ববিদ্যালয় বন্ধ ঘোষণার খবরটি ভুয়া", "url": "https://www.prothomalo.com/fact",
                    "snippet": "", "published_date": None}]
    return {"performed": True, "queries_executed": queries, "total_results": len(results), "results": results}


def main() -> None:
    service, port = sys.argv[1], int(sys.argv[2])
    sys.path[:0] = [str(REPO / "services" / f"{service}-service"), str(REPO / "services" / "shared")]

    if service == "rumour":
        from src.providers import banglaverify_runtime as rt
        from src.services.evidence_extraction_service import EvidenceExtractionService
        from src.services.web_search_service import WebSearchService

        rt._runtime = rt.BanglaVerifyRuntime("unused", model_factory=BanglaVerifyStub)
        WebSearchService.search_queries = fake_search
        EvidenceExtractionService.extract_evidence = lambda self, item: {"content": item.get("snippet", "")}
    elif service == "scam":
        from factlens_common.urlanalysis import UrlAnalyzer
        from src.providers import scamnet as rt

        rt._runtime = rt.ScamNetRuntime("unused", provider_factory=ScamNetStub)
        UrlAnalyzer._trace_redirects = lambda self, result, url: None
    elif service == "image":
        from src.providers import imageauth as rt

        rt._runtime = rt.ImageAuthRuntime("unused", "unused", provider_factory=ImageAuthStub)

    import uvicorn
    from src.main import app

    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
