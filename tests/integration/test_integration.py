"""
Integration tests (15): the four services working together over HTTP, sharing
one database and one login.
"""

from __future__ import annotations

import hashlib
import io

import pytest
from PIL import Image

UNSURE_CLAIM = "দেশের সব বিশ্ববিদ্যালয় বন্ধ ঘোষণা করা হয়েছে"
SCAM = "Apnar bKash account block hoye jabe. Ekhoni OTP 4821 pathan."


def picture(width=400, height=300, fmt="PNG"):
    buffer = io.BytesIO()
    Image.effect_noise((width, height), 80).convert("RGB").save(buffer, fmt)
    return buffer.getvalue()


# -- identity with the other services ------------------------------------------

def test_01_register_login_and_me(user, anyone):
    login = anyone.call("identity", "POST", "/auth/login", json={"email": user.user["email"], "password": user.user["password"]})
    assert login.status_code == 200
    assert user.call("identity", "GET", "/auth/me").json()["email"] == user.user["email"]
    assert anyone.call("identity", "GET", "/auth/me").status_code in (401, 403)


def test_02_refresh_token_rotates_and_the_old_one_stops_working(user, anyone):
    first = anyone.call("identity", "POST", "/auth/refresh", json={"refresh_token": user.refresh})
    assert first.status_code == 200
    again = anyone.call("identity", "POST", "/auth/refresh", json={"refresh_token": user.refresh})
    assert again.status_code == 401


def test_03_an_identity_login_is_accepted_by_every_analysis_service(user):
    ids = {user.rumour("bridge opened")["user_id"], user.scam("hello there")["user_id"], user.image(picture())["user_id"]}
    assert ids == {user.user["id"]}


def test_04_a_refresh_token_is_not_accepted_as_a_login(user):
    user.token = user.refresh
    assert user.scam("hello there")["user_id"] is None
    assert user.call("identity", "GET", "/profile/me").status_code == 401


def test_05_a_scan_is_private_to_its_owner(new_user, anyone):
    owner, other = new_user(), new_user()
    paths = [("rumour", f"/rumours/scans/{owner.rumour('bridge opened')['scan_id']}"),
             ("scam", f"/scams/scans/{owner.scam('hello there')['scan_id']}"),
             ("image", f"/images/scans/{owner.image(picture())['scan_id']}")]
    for service, path in paths:
        assert owner.call(service, "GET", path).status_code == 200
        assert other.call(service, "GET", path).status_code == 403
        assert anyone.call(service, "GET", path).status_code == 403
        assert other.call(service, "DELETE", path).status_code == 403


# -- rumour ----------------------------------------------------------------------

@pytest.mark.parametrize("claim, verdict, confidence", [("All bank branches closed", "CONTRADICTED", 0.95), ("The bridge opened", "SUPPORTED", 0.96)])
def test_06_a_confident_banglaverify_decides_and_is_recorded(user, claim, verdict, confidence):
    r = user.rumour(claim)
    assert (r["status"], r["verdict"]) == ("COMPLETED", verdict)
    assert r["confidence"] == pytest.approx(confidence)
    assert r["detail"]["precedence"]["decided_by"] == "model"
    assert [(m["model_name"], m["model_version"], m["status"]) for m in r["model_runs"]] == [("BanglaVerify", "banglaverify-stub", "OK")]


def test_07_below_the_bar_the_retrieved_article_decides(user):
    r = user.rumour(UNSURE_CLAIM)
    assert r["verdict"] == "CONTRADICTED" and "evidence" in r["detail"]["precedence"]["decided_by"]
    assert r["evidence"][0]["stance"] == "CONTRADICTING" and "prothomalo" in r["evidence"][0]["url"]


def test_08_a_crashed_model_gives_a_partial_scan_that_says_so(user):
    r = user.rumour("crash please, something happened")
    assert r["status"] == "PARTIAL" and r["verdict"] == "UNVERIFIED"
    assert r["degraded_reason"][0]["component"] == "BanglaVerify" and r["model_runs"][0]["status"] == "ERROR"


def test_09_the_pdf_report_of_a_scan_downloads(user):
    scan = user.rumour("All bank branches closed")["scan_id"]
    pdf = user.call("rumour", "GET", f"/rumours/scans/{scan}/report.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


# -- scam --------------------------------------------------------------------------

def test_10_scamnets_answer_reaches_the_user_unchanged(user):
    r = user.scam("You won the lottery, visit http://bkash-bonus.top")
    assert (r["status"], r["risk"], r["class"]) == ("COMPLETED", "High", "smish")
    assert r["probabilities"]["smish"] == 0.9731 and r["confidence"] == pytest.approx(0.9731)
    low = user.scam("Big offer at http://bkash-bonus.top")
    assert (low["risk"], low["risk_label"]) == ("Low", "Promotional message")
    assert any(u["flags"] for u in low["url_analyses"]), "the suspicious link is shown"
    assert "SECRET" not in str(r) + str(low)


def test_11_without_scamnet_no_risk_is_guessed(user):
    for message in ("crash " + SCAM, "crash, meeting at 4pm"):
        r = user.scam(message)
        assert (r["status"], r["risk"], r["indicator_details"]) == ("FAILED", "Unable to Analyze", [])


# -- image ----------------------------------------------------------------------------

def test_12_imageauth_gets_the_exact_upload_and_its_band_is_the_result(user, stack):
    data = picture(300, 200, "JPEG")
    r = user.image(data, "photo.jpg")
    assert stack.image_log.read_text() == hashlib.sha256(data).hexdigest()
    assert (r["status"], r["assessment"], r["band"], r["p_ai"]) == ("COMPLETED", "LIKELY_AI_GENERATED", "Likely AI", 0.95)
    assert r["warnings"] == ["small_image"] and r["model_version"] == "imageauth-stub"
    assert user.image(picture())["assessment"] == "NO_AI_SIGNS"


def test_13_bad_images_are_refused_clearly(user):
    tiny = user.image(picture(40, 40))
    assert tiny["status"] == "PARTIAL" and tiny["summary"].startswith("Image too small")
    assert tiny["model_runs"][0]["status"] == "REJECTED"
    for data in (b"MZ" + b"0" * 200, b"plain text", picture()[:60]):
        assert user.call("image", "POST", "/images/scans", files={"file": ("photo.png", data)}).status_code == 400


# -- across services --------------------------------------------------------------------

def test_14_history_lists_every_module_and_delete_removes_the_scan_and_its_file(user, stack):
    made = {"rumour": ("/rumours/scans", user.rumour("bridge opened")["scan_id"]),
            "scam": ("/scams/scans", user.scam("hello there")["scan_id"]),
            "image": ("/images/scans", user.image(picture())["scan_id"])}
    stored_before = sum(1 for p in stack.uploads.rglob("*.png"))
    for service, (path, scan_id) in made.items():
        assert [s["scan_id"] for s in user.call(service, "GET", path).json()] == [scan_id]
        assert user.call(service, "DELETE", f"{path}/{scan_id}").status_code == 204
        assert user.call(service, "GET", f"{path}/{scan_id}").status_code == 404
    assert sum(1 for p in stack.uploads.rglob("*.png")) == stored_before - 1


def test_15_a_saved_scan_follows_the_account_and_outlives_the_scan(new_user):
    owner, other = new_user(), new_user()
    scan = owner.scam("You won the lottery")
    item = {"client_key": f"ev-{scan['scan_id']}", "scan_id": scan["scan_id"], "item_type": "SCAM_SIGNAL",
            "title": "lottery", "description": scan["summary"], "collection": "Scams"}
    assert owner.call("identity", "POST", "/profile/me/evidence", json=item).status_code == 201
    owner.call("scam", "DELETE", f"/scams/scans/{scan['scan_id']}")
    saved = owner.call("identity", "GET", "/profile/me/evidence").json()
    assert [s["description"] for s in saved] == [scan["summary"]]
    assert owner.call("identity", "GET", "/profile/me/collections").json()[0]["count"] == 1
    assert other.call("identity", "GET", "/profile/me/evidence").json() == []
