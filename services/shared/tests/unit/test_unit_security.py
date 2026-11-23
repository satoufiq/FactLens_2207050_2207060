"""Unit tests, component: passwords and upload validation (10)."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from factlens_common import security
from factlens_common.security import (
    hash_password,
    hash_password_pbkdf2,
    safe_stored_name,
    sanitize_filename,
    sniff_mime,
    validate_image_upload,
    verify_password,
)


def picture(fmt="PNG", size=(32, 32)):
    buffer = io.BytesIO()
    Image.new("RGB", size, (10, 20, 30)).save(buffer, fmt)
    return buffer.getvalue()


def test_bcrypt_hash_verifies_and_salts_every_time():
    a, b = hash_password("pässword"), hash_password("pässword")
    assert a != b and verify_password("pässword", a) == (True, False)


def test_wrong_password_fails():
    assert verify_password("nope", hash_password("right"))[0] is False


def test_passwords_longer_than_bcrypts_72_bytes_still_differ():
    base = "x" * 80
    assert verify_password(base + "A", hash_password(base + "B"))[0] is False


def test_old_pbkdf2_hash_verifies_and_asks_for_an_upgrade():
    assert verify_password("pw", hash_password_pbkdf2("pw", "salt"), "salt") == (True, True)


def test_empty_stored_hash_never_verifies():
    assert verify_password("", "") == (False, False)


@pytest.mark.parametrize("fmt, mime", [("PNG", "image/png"), ("JPEG", "image/jpeg"), ("WEBP", "image/webp")])
def test_real_images_are_accepted_by_content(fmt, mime):
    verdict = validate_image_upload(picture(fmt), "anything.txt")
    assert verdict.valid and verdict.mime_type == mime


@pytest.mark.parametrize("data", [b"MZ\x90\x00" + b"0" * 100, b"%PDF-1.7", b"PK\x03\x04zip", b"<?php echo 1;"])
def test_renamed_executables_and_documents_are_refused(data):
    assert validate_image_upload(data, "photo.jpg").valid is False


def test_truncated_and_oversized_images_are_refused():
    assert validate_image_upload(picture()[:40], "a.png").valid is False
    assert "limit" in validate_image_upload(picture(), "a.png", max_bytes=10).reason
    assert validate_image_upload(b"", "a.png").valid is False


def test_mime_is_unknown_for_plain_text():
    assert sniff_mime(b"just some text") == (None, None)


def test_user_file_names_never_reach_the_disk():
    stored = safe_stored_name("../../etc/passwd.png", "png")
    assert "/" not in stored and "passwd" not in stored and stored.endswith(".png")
    assert "/" not in sanitize_filename("../../etc/passwd") and security._SAFE_NAME.search(sanitize_filename("a b?.png")) is None
