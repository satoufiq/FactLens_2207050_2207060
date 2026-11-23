"""Unit tests, component: OCR (10). The reader is replaced; EasyOCR is not loaded."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from factlens_common.providers.ocr_provider import OCRProvider, OcrResult, extract_urls, normalize_ocr_text


def picture(size=(1000, 200), mode="RGB"):
    buffer = io.BytesIO()
    Image.new(mode, size).save(buffer, "PNG")
    return buffer.getvalue()


class FakeReader:
    def __init__(self, items=None, exc=None):
        self.items, self.exc = items or [], exc

    def readtext(self, image, **_):
        if self.exc:
            raise self.exc
        return self.items


BOX = [[0, 0], [10, 0], [10, 5], [0, 5]]


def provider(items=None, exc=None):
    p = OCRProvider()
    p._reader, p._engine, p._load_attempted = FakeReader(items, exc), "easyocr", True
    return p


def test_bangla_text_is_read_with_its_language_and_confidence():
    result = provider([(BOX, "আগামীকাল ছুটি", 0.9)]).extract(picture())
    assert result.success and result.language == "bn" and result.confidence == pytest.approx(0.9)


def test_english_text_is_detected():
    assert provider([(BOX, "Holiday tomorrow", 0.8)]).extract(picture()).language == "en"


def test_lines_are_kept_in_order():
    text = provider([(BOX, "first", 0.9), (BOX, "second", 0.7)]).extract(picture()).text
    assert text.index("first") < text.index("second")


def test_confidence_is_the_mean_of_the_lines():
    assert provider([(BOX, "a b c", 1.0), (BOX, "d e f", 0.5)]).extract(picture()).confidence == pytest.approx(0.75)


def test_links_in_a_screenshot_are_found():
    assert any("bkash-bonus.top" in u for u in provider([(BOX, "visit http://bkash-bonus.top now", 0.9)]).extract(picture()).urls)


def test_image_without_text_is_a_clean_failure():
    result = provider([]).extract(picture())
    assert result.success is False and "No readable text" in result.error


def test_a_crashing_engine_never_raises():
    result = provider(exc=RuntimeError("cuda")).extract(picture())
    assert result.success is False and "OCR failed" in result.error


def test_a_file_that_is_not_an_image_is_a_clean_failure():
    assert provider().extract(b"not an image").success is False


def test_small_and_transparent_screenshots_are_prepared():
    out = OCRProvider.preprocess(Image.new("RGBA", (300, 100)))
    assert out.mode == "RGB" and out.size[0] == 900


def test_text_helpers_and_serialisation():
    assert normalize_ocr_text("a   b\n\n\nc").count("  ") == 0
    assert extract_urls("no links here") == []
    assert OcrResult(success=False, error="x").to_dict()["success"] is False
