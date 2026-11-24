"""
Unit tests, component: ImageAuth (10).

The model's own cropping, bands and input checks, and the runtime around it.
The network is not loaded.
"""

from __future__ import annotations

import io
import json
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from src.providers.image_model_provider import ImageModelProvider, crop_positions, jpeg_quality_estimate, round16, sigmoid_np, square_crop, to_tensor
from src.providers.imageauth import PUBLIC_FIELDS, ImageAuthRuntime, files_present, public_view

CONFIG = Path(__file__).resolve().parents[4] / "models" / "imageauth" / "imageauth_config.json"


def picture(w=100, h=80, fmt="PNG", **kw):
    buffer = io.BytesIO()
    Image.new("RGB", (w, h), (200, 100, 50)).save(buffer, fmt, **kw)
    return buffer.getvalue()


class Provider:
    def __init__(self, delay=0.0, exc=None, loads=True):
        self.delay, self.exc, self.loads, self.seen = delay, exc, loads, []

    def load(self):
        return self.loads

    def is_available(self):
        return self.loads

    def version(self):
        return "imageauth-test"

    def last_error(self):
        return "weights missing"

    def predict(self, data):
        self.seen.append(data)
        time.sleep(self.delay)
        if self.exc:
            raise self.exc
        return {"band": "Likely AI", "label": "ai-generated", "p_ai": 0.91, "threshold": 0.63, "warnings": [],
                "metadata": {}, "views": 2, "latency_ms": 1, "model_version": "imageauth-test"}


def runtime(provider, timeout_s=2.0):
    rt = ImageAuthRuntime("unused", "unused", timeout_s=timeout_s, provider_factory=lambda: provider)
    rt.load(warm_up=False)
    return rt


def test_crops_are_multiples_of_the_patch_size_and_stay_inside():
    assert [round16(x) for x in (448, 457, 150, 5)] == [448, 448, 144, 16]
    for left, top in crop_positions(900, 700, 448, 5):
        assert 0 <= left <= 900 - 448 and 0 <= top <= 700 - 448


def test_the_image_is_cropped_never_resized():
    img = Image.fromarray(np.arange(600 * 500 * 3, dtype=np.uint8).reshape(500, 600, 3))
    crop = square_crop(img, 448)
    assert crop.size == (448, 448) and np.array_equal(np.asarray(crop), np.asarray(img)[26:474, 76:524])


def test_normalisation_matches_the_training_statistics():
    mean, std = np.array([0.5] * 3, np.float32), np.array([0.25] * 3, np.float32)
    t = to_tensor(Image.new("RGB", (16, 16), (255, 255, 255)), mean, std)
    assert tuple(t.shape) == (3, 16, 16) and float(t.max()) == pytest.approx(2.0)


def test_bands_come_from_the_config_file_unless_the_service_sets_valid_ones():
    p = ImageModelProvider("unused")
    p.cfg = json.loads(CONFIG.read_text()) if CONFIG.exists() else {"threshold": 0.63, "bands": {"likely_real_below": 0.38, "likely_ai_from": 0.79}}
    b = p.cfg["bands"]
    assert p.band(b["likely_ai_from"]) == "Likely AI"
    assert p.band(b["likely_real_below"] - 1e-6) == "Likely real"
    assert p.band((b["likely_ai_from"] + b["likely_real_below"]) / 2) == "Uncertain"
    p.load, p.net = (lambda: True), object()
    for low, high, expected in ((0.60, 0.70, ["Likely real", "Uncertain", "Likely AI"]), (0.9, 0.2, ["Uncertain"] * 3)):
        p.cfg = {"threshold": 0.63, "bands": dict(b)}
        rt = ImageAuthRuntime("unused", "unused", provider_factory=lambda: p, bands={"likely_real_below": low, "likely_ai_from": high})
        rt.load(warm_up=False)
        assert [p.band(x) for x in (0.59, 0.65, 0.7825)] == expected


@pytest.mark.parametrize("size", [(63, 200), (200, 63), (1, 1)])
def test_images_under_64_pixels_are_refused(size):
    with pytest.raises(ValueError, match="too small"):
        ImageModelProvider("unused")._open(picture(*size))


def test_compression_is_estimated_from_the_jpeg_tables():
    low, high = (jpeg_quality_estimate(Image.open(io.BytesIO(picture(64, 64, "JPEG", quality=q)))) for q in (30, 90))
    assert low < 70 < high and jpeg_quality_estimate(Image.open(io.BytesIO(picture()))) is None
    assert 0 < float(sigmoid_np(np.array(-1000.0))) < 1e-20


def test_bytes_reach_the_model_exactly_as_uploaded():
    p, data = Provider(), picture(fmt="JPEG", quality=41)
    runtime(p).predict(data)
    assert p.seen == [data]


def test_internal_fields_are_never_public():
    view = public_view(runtime(Provider()).predict(b"x").prediction)
    assert set(view) == set(PUBLIC_FIELDS) and not {"label", "threshold", "views", "latency_ms"} & set(view)


def test_timeout_busy_crash_and_rejection_are_told_apart():
    rt = runtime(Provider(delay=0.6), timeout_s=0.1)
    assert rt.predict(b"a").status == "TIMEOUT" and rt.predict(b"b").reason == "busy"
    assert runtime(Provider(exc=RuntimeError("x"))).predict(b"a").status == "ERROR"
    assert runtime(Provider(exc=ValueError("image too small"))).predict(b"a").status == "REJECTED"


def test_missing_files_are_unavailable_and_nothing_is_downloaded(tmp_path):
    rt = ImageAuthRuntime(str(tmp_path), str(tmp_path / "backbone"))
    assert rt.load() is False and rt.predict(b"x").status == "UNAVAILABLE"
    assert files_present(str(tmp_path), str(tmp_path / "backbone"))["complete"] is False
    assert list(tmp_path.iterdir()) == []
