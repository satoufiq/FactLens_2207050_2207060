"""
Service-level tests for Image Check, with ImageAuth mocked.

  (a) model available          -> its band is the result (COMPLETED)
  (b) model unavailable        -> PARTIAL, file checks only
  (c) timeout / busy / error   -> PARTIAL, without waiting for the inference
  (d) ValueError               -> clear message and a REJECTED run
  (e) warnings reach the API response
  (f) the provider gets exactly the uploaded bytes
  +   metadata never moves the band, and nothing is ever called authentic
"""

from __future__ import annotations

import io
import json
import time

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from factlens_common.lifecycle import ScanType
from factlens_common.scanflow import ScanLifecycle
from factlens_common.schema import Base, ImageAnalysis, ModelRun, Scan

from src.api.v1 import images
from src.providers import imageauth
from src.providers.imageauth import ImageAuthRuntime
from src.services.image_service import ImageCheckService

VERSION = "imageauth-dinov3l-test0001"


def prediction(band="Likely AI", p_ai=0.9376, warnings=()):
    return {
        "band": band,
        "label": "ai-generated" if p_ai >= 0.63 else "real",
        "p_ai": p_ai,
        "threshold": 0.63,
        "warnings": list(warnings),
        "metadata": {"format": "JPEG", "width": 640, "height": 480, "camera": None,
                     "software": None, "jpeg_quality": 72},
        "views": 2,
        "latency_ms": 2400,
        "model_version": VERSION,
    }


class FakeProvider:
    def __init__(self, result=None, exc=None, delay=0.0, loads=True):
        self.result, self.exc, self.delay, self.loads = result, exc, delay, loads
        self.seen = []

    def load(self):
        return self.loads

    def is_available(self):
        return self.loads

    def version(self):
        return VERSION if self.loads else None

    def last_error(self):
        return None if self.loads else "FileNotFoundError: weights not found"

    def predict(self, image):
        self.seen.append(image)
        time.sleep(self.delay)
        if self.exc:
            raise self.exc
        return self.result


def runtime(provider, timeout_s=5.0):
    rt = ImageAuthRuntime("unused", "unused", timeout_s=timeout_s, provider_factory=lambda: provider)
    rt.load(warm_up=False)
    return rt


def image_bytes(w=640, h=480, fmt="JPEG", software=None, camera=None):
    rng = np.random.default_rng(1)
    img = Image.fromarray(rng.integers(0, 255, (h, w, 3), dtype=np.uint8))
    buffer = io.BytesIO()
    kwargs = {"quality": 80} if fmt == "JPEG" else {}
    if camera or (software and fmt == "JPEG"):
        exif = Image.Exif()
        if camera:
            exif[271], exif[272] = camera
        if software:
            exif[305] = software
        kwargs["exif"] = exif
    if software and fmt == "PNG":
        info = PngImagePlugin.PngInfo()
        info.add_text("Software", software)
        kwargs["pnginfo"] = info
    img.save(buffer, fmt, **kwargs)
    return buffer.getvalue()


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    yield session
    session.close()


def run(db, rt, data=None):
    """Exactly what workers/tasks.py does with a scan."""
    lifecycle = ScanLifecycle(db)
    scan = lifecycle.accept(ScanType.IMAGE, input_text=None)
    lifecycle.begin(scan.id)
    outcome, degradation = ImageCheckService(db, model_runtime=rt).analyze(
        scan_id=scan.id,
        raw_bytes=data if data is not None else image_bytes(),
        file_name="photo.jpg",
        stored_name="2026-11-24/x.jpg",
        mime_type="image/jpeg",
    )
    scan = lifecycle.settle(scan.id, outcome, degradation)
    return scan, outcome


def api_body(db, scan):
    row = db.query(Scan).filter_by(id=scan.id).one()
    return images._build_response(db, row).model_dump(mode="json")


def model_run(db, scan):
    return db.query(ModelRun).filter_by(scan_id=scan.id).one()


# -- (a) model available -------------------------------------------------------

@pytest.mark.parametrize("band, p_ai, assessment, headline", [
    ("Likely AI", 0.9376, "LIKELY_AI_GENERATED", "Likely AI-generated"),
    ("Uncertain", 0.55, "UNCERTAIN", "Can't tell with confidence"),
    ("Likely real", 0.08, "NO_AI_SIGNS", "No signs of AI generation found"),
])
def test_band_is_the_result(db, band, p_ai, assessment, headline):
    scan, outcome = run(db, runtime(FakeProvider(prediction(band, p_ai))))
    assert scan.status == "COMPLETED"
    assert outcome.result == assessment
    assert outcome.explanation["headline"] == headline

    body = api_body(db, scan)
    assert body["band"] == band
    assert body["p_ai"] == p_ai
    assert body["model_version"] == VERSION
    assert body["analysis"]["ai_probability"] == p_ai


def test_one_model_run_with_the_full_prediction(db):
    scan, _ = run(db, runtime(FakeProvider(prediction())))
    row = model_run(db, scan)
    assert (row.model_name, row.model_version, row.status) == ("imageauth", VERSION, "OK")
    assert row.raw_output == prediction()
    assert row.latency_ms is not None


def test_internal_fields_stay_out_of_the_api(db):
    scan, _ = run(db, runtime(FakeProvider(prediction("Likely real", 0.1))))
    body = api_body(db, scan)
    assert set(body["detail"]["imageauth"]) == {"band", "p_ai", "warnings", "model_version"}
    for key in ("views", "threshold", "latency_ms", "label"):
        assert key not in body["detail"] and key not in body


def test_a_negative_result_never_claims_the_photo_is_real(db):
    _, outcome = run(db, runtime(FakeProvider(prediction("Likely real", 0.02))))
    shown = [outcome.summary, outcome.explanation["headline"]]
    for text in shown:
        assert "authentic" not in text.lower()
        assert "likely real" not in text.lower()
    assert "does not prove" in outcome.summary


# -- metadata is separate evidence -----------------------------------------------

def test_camera_exif_never_lowers_a_likely_ai_band(db):
    data = image_bytes(camera=("Canon", "EOS R5"))
    _, outcome = run(db, runtime(FakeProvider(prediction("Likely AI", 0.97))), data)
    assert outcome.result == "LIKELY_AI_GENERATED"
    codes = {f["code"] for f in outcome.explanation["findings"]}
    assert "camera_exif_present" in codes, "still shown as evidence"


def test_missing_exif_is_not_evidence_of_ai(db):
    _, outcome = run(db, runtime(FakeProvider(prediction("Likely real", 0.1))), image_bytes(fmt="PNG"))
    no_exif = [f for f in outcome.explanation["findings"] if f["code"] == "no_exif"]
    assert all(f["points_to"] == "neutral" for f in no_exif)


def test_generator_tag_does_not_change_the_band_but_is_shown_beside_it(db):
    data = image_bytes(software="Midjourney v7")
    _, outcome = run(db, runtime(FakeProvider(prediction("Likely real", 0.1))), data)
    assert outcome.result == "NO_AI_SIGNS"
    assert "Midjourney" in outcome.explanation["metadata_note"]


# -- (b) (c) no answer from the model ----------------------------------------------

def test_unavailable_model_gives_partial_with_file_checks_only(db):
    scan, outcome = run(db, runtime(FakeProvider(loads=False)))
    assert scan.status == "PARTIAL"
    assert outcome.result == "UNABLE_TO_ANALYZE", "file checks finding nothing is not a verdict"
    assert outcome.detail["metadata"]["available"]
    assert scan.degraded_reason[0]["component"] == "ImageAuth"
    body = api_body(db, scan)
    assert body["is_degraded"] is True
    assert body["band"] is None and body["p_ai"] is None and body["warnings"] == []
    row = model_run(db, scan)
    assert row.status == "UNAVAILABLE" and row.raw_output is None


def test_generator_tag_alone_still_names_ai_generation_without_the_model(db):
    scan, outcome = run(db, runtime(FakeProvider(loads=False)), image_bytes(software="Midjourney v7"))
    assert scan.status == "PARTIAL"
    assert outcome.result == "LIKELY_AI_GENERATED"


def test_timeout_gives_partial_without_waiting(db):
    rt = runtime(FakeProvider(prediction(), delay=1.5), timeout_s=0.2)
    started = time.perf_counter()
    scan, outcome = run(db, rt)
    assert time.perf_counter() - started < 1.4, "must not wait for a timed-out inference"
    assert scan.status == "PARTIAL"
    assert model_run(db, scan).status == "TIMEOUT"
    assert "did not answer in time" in outcome.summary


def test_busy_model_does_not_queue(db):
    provider = FakeProvider(prediction(), delay=1.0)
    rt = runtime(provider, timeout_s=0.1)
    assert rt.predict(b"first").status == "TIMEOUT"
    scan, _ = run(db, rt)
    assert scan.status == "PARTIAL"
    row = model_run(db, scan)
    assert row.status == "UNAVAILABLE" and row.error_message == "model busy"
    assert len(provider.seen) == 1


def test_model_exception_gives_partial_not_a_crash(db):
    scan, _ = run(db, runtime(FakeProvider(exc=RuntimeError("out of memory"))))
    assert scan.status == "PARTIAL"
    row = model_run(db, scan)
    assert row.status == "ERROR" and "out of memory" in row.error_message


def test_missing_backbone_is_unavailable_and_never_downloads(tmp_path):
    (tmp_path / "imageauth_config.json").write_text('{"weights": "w.pt"}')
    rt = ImageAuthRuntime(str(tmp_path), str(tmp_path / "backbone"))
    assert rt.load() is False
    assert "download_backbone.py" in rt.last_error()
    assert rt.predict(b"x").status == "UNAVAILABLE"


# -- (d) rejected images -------------------------------------------------------------

@pytest.mark.parametrize("error, shown", [
    ("image too small (40x40); at least 64px per side is needed", "Image too small to analyse"),
    ("image too large (9000x9000)", "Image too large to analyse"),
])
def test_rejected_image_gets_a_clear_message(db, error, shown):
    scan, outcome = run(db, runtime(FakeProvider(exc=ValueError(error))))
    assert scan.status == "PARTIAL"
    assert outcome.summary.startswith(shown)
    assert scan.degraded_reason[0]["user_message"].startswith(shown)
    assert scan.degraded_reason[0]["user_message_bn"]
    row = model_run(db, scan)
    assert row.status == "REJECTED" and row.error_message == error


def test_unreadable_image_is_rejected_not_an_error():
    from PIL import UnidentifiedImageError

    rt = runtime(FakeProvider(exc=UnidentifiedImageError("cannot identify image file")))
    assert rt.predict(b"x").status == "REJECTED"


# -- (e) warnings ---------------------------------------------------------------------

def test_warnings_reach_the_api_with_reliability_notes(db):
    rt = runtime(FakeProvider(prediction(warnings=["small_image", "heavily_compressed"])))
    scan, _ = run(db, rt)
    body = api_body(db, scan)
    assert body["warnings"] == ["small_image", "heavily_compressed"]
    notes = [n["text"] for n in body["explanation"]["reliability_notes"]]
    assert notes[0].startswith("Small image") and notes[1].startswith("Heavily compressed")


# -- (f) the bytes are untouched, from upload to provider --------------------------------

def test_provider_gets_exactly_the_uploaded_bytes(db, tmp_path, monkeypatch):
    from src.services.image_storage import ImageStore
    from src.workers import tasks

    store = ImageStore(root=tmp_path, retention_hours=24)
    monkeypatch.setattr(images, "image_store", store)
    monkeypatch.setattr(tasks, "image_store", store)
    provider = FakeProvider(prediction())
    rt = runtime(provider)
    monkeypatch.setattr("src.services.image_service.get_imageauth_runtime", lambda: rt)
    monkeypatch.setattr(tasks.database, "session", lambda: db)
    monkeypatch.setattr(db, "close", lambda: None)
    monkeypatch.setattr(tasks.analyze_image_scan, "delay", lambda *a: tasks.analyze_image_scan.run(*a))

    app = FastAPI()
    app.include_router(images.router, prefix="/api/v1")
    app.dependency_overrides[images.get_db] = lambda: db
    app.dependency_overrides[images.enforce_rate_limit] = lambda: None
    app.dependency_overrides[images.get_optional_current_user] = lambda: None

    uploaded = image_bytes(camera=("Canon", "EOS R5"))
    with TestClient(app) as client:
        accepted = client.post("/api/v1/images/scans", files={"file": ("a.jpg", uploaded, "image/jpeg")})
        assert accepted.status_code == 202, accepted.text
        body = client.get(f"/api/v1/images/scans/{accepted.json()['scan_id']}").json()

    assert provider.seen == [uploaded]
    assert body["status"] == "COMPLETED" and body["band"] == "Likely AI"
    assert db.query(ImageAnalysis).count() == 1


def test_health_vocabulary(monkeypatch):
    assert imageauth.PUBLIC_FIELDS == ("band", "p_ai", "warnings", "model_version")
    json.dumps(runtime(FakeProvider(prediction())).health())
