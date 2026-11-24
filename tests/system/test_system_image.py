"""
System test: Image Check with the real ImageAuth.

Real photos come from scikit-image. AI images come from FACTLENS_AI_SAMPLES
(default data/system_samples/ai); without any, those checks are skipped. One
wrong answer per group is allowed: the model is about 88% accurate, not perfect.
"""

from __future__ import annotations

import io
import os
from pathlib import Path

import pytest
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
AI_DIR = Path(os.environ.get("FACTLENS_AI_SAMPLES") or REPO / "data" / "system_samples" / "ai")
AI = sorted(p for p in AI_DIR.glob("*") if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")) if AI_DIR.exists() else []


def photos():
    skimage = pytest.importorskip("skimage")
    folder = Path(skimage.__file__).parent / "data"
    return [folder / n for n in ("astronaut.png", "chelsea.png", "coffee.png", "rocket.jpg", "motorcycle_left.png") if (folder / n).exists()]


def check(image, path: Path):
    return image.scan("/images/scans", files={"file": (path.name, path.read_bytes())})


@pytest.fixture(scope="module")
def real_results(image):
    return [check(image, p) for p in photos()]


@pytest.fixture(scope="module")
def ai_results(image):
    if not AI:
        pytest.skip(f"no AI samples in {AI_DIR}")
    return [check(image, p) for p in AI]


def test_the_real_model_is_loaded(image):
    model = image.health()["model"]
    assert model["available"] and model["version"].startswith("imageauth-dinov3l-")


def test_real_photos_are_not_called_ai(real_results):
    assert sum(r["assessment"] == "LIKELY_AI_GENERATED" for r in real_results) <= 1


def test_ai_images_are_caught(ai_results):
    assert sum(r["band"] == "Likely AI" for r in ai_results) >= len(ai_results) - 1


def test_the_result_is_always_the_models_band(real_results):
    expected = {"Likely AI": "LIKELY_AI_GENERATED", "Uncertain": "UNCERTAIN", "Likely real": "NO_AI_SIGNS"}
    for r in real_results:
        assert r["assessment"] == expected[r["band"]] and r["status"] == "COMPLETED"
        assert r["analysis"]["ai_probability"] == r["p_ai"]


def test_nothing_is_ever_called_authentic(real_results):
    for r in real_results:
        assert "authentic" not in r["explanation"]["headline"].lower()
        assert r["explanation"]["standing_caveat"]


def test_a_heavily_compressed_copy_gets_a_reliability_note(image):
    source = Image.open(photos()[0]).convert("RGB")
    buffer = io.BytesIO()
    source.save(buffer, "JPEG", quality=25)
    r = image.scan("/images/scans", files={"file": ("forwarded.jpg", buffer.getvalue())})
    assert "heavily_compressed" in r["warnings"] and r["explanation"]["reliability_notes"]


def test_a_tiny_image_is_refused_with_a_reason(image):
    buffer = io.BytesIO()
    Image.new("RGB", (40, 40), (9, 9, 9)).save(buffer, "PNG")
    r = image.scan("/images/scans", files={"file": ("tiny.png", buffer.getvalue())})
    assert r["status"] == "PARTIAL" and r["summary"].startswith("Image too small")


def test_checks_finish_within_the_target(real_results):
    assert sorted(r["_seconds"] for r in real_results)[-2] < 10, "proposal target: 10 s"
