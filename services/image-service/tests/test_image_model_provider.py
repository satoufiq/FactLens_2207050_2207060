import io
import json
import os

import numpy as np
import pytest
from PIL import Image

from src.providers.image_model_provider import ImageModelProvider, crop_positions, round16

MODEL_DIR = os.environ.get("IMAGEAUTH_MODEL_DIR", "models/imageauth")
BACKBONE_DIR = os.environ.get("IMAGEAUTH_BACKBONE_DIR", os.path.join(MODEL_DIR, "backbone"))


def make_image(w, h, fmt="PNG", quality=90):
    rng = np.random.default_rng(0)
    img = Image.fromarray(rng.integers(0, 255, (h, w, 3), dtype=np.uint8))
    buf = io.BytesIO()
    img.save(buf, fmt, **({"quality": quality} if fmt == "JPEG" else {}))
    return buf.getvalue()


def test_round16():
    assert round16(448) == 448
    assert round16(457) == 448
    assert round16(150) == 144
    assert round16(5) == 16


def test_crop_positions():
    assert len(crop_positions(900, 700, 448, 5)) == 5
    assert len(crop_positions(900, 700, 448, 1)) == 1
    assert crop_positions(448, 448, 448, 5) == [(0, 0)]


def test_missing_model_does_not_raise(tmp_path):
    p = ImageModelProvider(str(tmp_path))
    assert p.load() is False
    assert not p.is_available()
    assert p.last_error()
    with pytest.raises(RuntimeError):
        p.predict(make_image(500, 500))


def test_bands():
    p = ImageModelProvider("unused")
    p.cfg = {"threshold": 0.63, "bands": {"likely_real_below": 0.384, "likely_ai_from": 0.794}}
    assert p.band(0.95) == "Likely AI"
    assert p.band(0.794) == "Likely AI"
    assert p.band(0.6) == "Uncertain"
    assert p.band(0.384) == "Uncertain"
    assert p.band(0.1) == "Likely real"


def test_rejects_tiny_image():
    p = ImageModelProvider("unused")
    with pytest.raises(ValueError):
        p._open(make_image(40, 40))


@pytest.mark.skipif(not (os.path.exists(os.path.join(MODEL_DIR, "imageauth_config.json"))
                         and os.path.isdir(BACKBONE_DIR)),
                    reason="trained ImageAuth model or backbone not present")
def test_trained_model():
    p = ImageModelProvider(MODEL_DIR, backbone=BACKBONE_DIR, device="cpu")
    assert p.load(), p.last_error()
    with open(os.path.join(MODEL_DIR, "imageauth_config.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    out = p.predict(make_image(900, 700, "JPEG", quality=50))
    assert out["band"] in ("Likely AI", "Uncertain", "Likely real")
    assert 0.0 <= out["p_ai"] <= 1.0
    assert out["threshold"] == round(cfg["threshold"], 4)
    assert out["views"] == 2
    assert "heavily_compressed" in out["warnings"]
    assert out["model_version"].startswith("imageauth-dinov3l-")
    small = p.predict(make_image(200, 150))
    assert "small_image" in small["warnings"]
