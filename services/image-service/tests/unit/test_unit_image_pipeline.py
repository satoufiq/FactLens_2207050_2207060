"""Unit tests, component: image assessment, file checks and storage (10)."""

from __future__ import annotations

import io
import os
import time

import numpy as np
import pytest
from PIL import Image

from src.providers.imageauth import ModelCall
from src.services.forensics import MetadataExtractor, TechnicalAnalyzer
from src.services.image_aggregator import ImageExplanationBuilder, ImageResultAggregator
from src.services.image_service import no_verdict_message
from src.services.image_storage import ImageStore

AGG, EXPLAIN = ImageResultAggregator(), ImageExplanationBuilder()


def files(software=None, camera=None, size=(256, 256)):
    rng = np.random.default_rng(0)
    img = Image.fromarray(rng.integers(0, 255, (*size, 3), dtype=np.uint8))
    exif = Image.Exif()
    if software:
        exif[305] = software
    if camera:
        exif[271], exif[272] = camera
    buffer = io.BytesIO()
    img.save(buffer, "JPEG", quality=90, exif=exif)
    opened = Image.open(io.BytesIO(buffer.getvalue()))
    opened.load()
    return MetadataExtractor().extract(opened, buffer.getvalue()), TechnicalAnalyzer().analyze(opened)


def call(band, p):
    return ModelCall("OK", "v", prediction={"band": band, "p_ai": p, "warnings": ["small_image"]})


DOWN = ModelCall("UNAVAILABLE", "unloaded", reason="unavailable", error="x")


@pytest.mark.parametrize("band, p, expected", [("Likely AI", 0.9, "LIKELY_AI_GENERATED"), ("Uncertain", 0.5, "UNCERTAIN"), ("Likely real", 0.1, "NO_AI_SIGNS")])
def test_the_band_is_the_assessment(band, p, expected):
    v = AGG.aggregate(*files(), call(band, p))
    assert v.assessment == expected and v.ai_probability == p


@pytest.mark.parametrize("kw", [{}, {"software": "Midjourney"}, {"camera": ("Canon", "R5")}, {"software": "Adobe Photoshop"}])
def test_no_metadata_changes_the_models_result(kw):
    assert AGG.aggregate(*files(**kw), call("Uncertain", 0.55)).as_dict() == AGG.aggregate(*files(), call("Uncertain", 0.55)).as_dict()


def test_without_the_model_ordinary_files_are_unable_to_analyze():
    v = AGG.aggregate(*files(camera=("Canon", "R5")), DOWN)
    assert v.assessment == "UNABLE_TO_ANALYZE" and v.confidence == 0


def test_without_the_model_only_a_generator_tag_can_name_ai():
    assert AGG.aggregate(*files(software="Midjourney v7"), DOWN).assessment == "LIKELY_AI_GENERATED"
    assert AGG.aggregate(*files(software="Adobe Photoshop"), DOWN).assessment != "LIKELY_AI_GENERATED"


def test_camera_and_software_tags_are_read():
    m, _ = files(software="GIMP 2.10", camera=("Nikon", "D750"))
    assert m.software == "GIMP 2.10" and m.exif["Model"] == "D750" and "camera_exif_present" in {s.code for s in m.signals}


def test_missing_exif_points_nowhere():
    buffer = io.BytesIO()
    Image.new("RGB", (64, 64)).save(buffer, "PNG")
    img = Image.open(io.BytesIO(buffer.getvalue()))
    signals = MetadataExtractor().extract(img, buffer.getvalue()).signals
    assert [s.direction for s in signals if s.code == "no_exif"] == [0.0]


def test_explanation_covers_every_assessment_in_both_languages_without_claiming_real():
    for band, p in (("Likely AI", 0.9), ("Uncertain", 0.5), ("Likely real", 0.1)):
        m, t = files()
        e = EXPLAIN.build(AGG.aggregate(m, t, call(band, p)), m, t)
        assert e["headline"] and e["headline_bn"] and e["summary_bn"] and e["reliability_notes"]
        assert "authentic" not in e["headline"].lower() and "likely real" not in e["summary"].lower()
    near = call("Uncertain", 0.7825)  # just under the cut-off: say so, not "close to the middle"
    near.bands = {"likely_real_below": 0.3844, "likely_ai_from": 0.7939}
    e = EXPLAIN.build(AGG.aggregate(m, t, near), m, t)
    for text in (e["summary"], e["summary_bn"]):
        assert all(x in text for x in ("78.2%", "79.4%", "38.4%"))
    assert "middle" not in e["summary"]


def test_every_failure_has_a_message_in_both_languages():
    for reason, error in (("unavailable", ""), ("busy", ""), ("timeout", ""), ("error", ""), ("rejected", "image too small"), ("rejected", "image too large"), ("rejected", "?")):
        en, bn = no_verdict_message(ModelCall("X", "v", reason=reason, error=error))
        assert en and bn and en != bn


def test_stored_files_are_private_and_path_traversal_is_refused(tmp_path):
    store = ImageStore(tmp_path / "up")
    saved = store.save(b"bytes", "../../evil.png", "png")
    assert store.read(saved.stored_name) == b"bytes" and "evil" not in saved.stored_name
    (tmp_path / "secret.txt").write_text("s")
    assert store.read("../secret.txt") is None and store.delete("../secret.txt") is False


def test_old_uploads_are_swept_and_recent_ones_kept(tmp_path):
    store = ImageStore(tmp_path, retention_hours=24)
    old, new = store.save(b"old", "a.png", "png"), store.save(b"new", "b.png", "png")
    past = time.time() - 25 * 3600
    os.utime(old.path, (past, past))
    assert store.sweep()[0] == 1
    assert store.read(old.stored_name) is None and store.read(new.stored_name) == b"new"
