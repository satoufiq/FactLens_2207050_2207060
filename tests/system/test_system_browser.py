"""
System test: a person using the website, in a real browser, with the real
ImageAuth. Needs Playwright and Microsoft Edge or Chrome, and free ports (or
FACTLENS_RUNNING=1 with the website on 5173).
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import time
import uuid

import pytest
import requests

from conftest import PORTS, REPO, RUNNING, Service

sync_api = pytest.importorskip("playwright.sync_api")
SITE = "http://127.0.0.1:5173"


def in_use(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    if RUNNING:
        if not in_use(5173):
            pytest.skip("the website is not running on 5173")
        yield SITE
        return
    busy = [p for p in (PORTS["identity"], PORTS["image"], 5173) if in_use(p)]
    if busy:
        pytest.skip(f"ports {busy} are in use; close FactLens or set FACTLENS_RUNNING=1")
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    tmp = tmp_path_factory.mktemp("site")
    started = []
    try:
        started.append(Service("identity", tmp, PORTS["identity"]))
        started.append(Service("image", tmp, PORTS["image"]))
        vite = subprocess.Popen([node, str(REPO / "node_modules" / "vite" / "bin" / "vite.js"), "--host", "127.0.0.1", "--port", "5173", "--strictPort"],
                                cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(60):
                if in_use(5173):
                    break
                time.sleep(0.5)
            yield SITE
        finally:
            vite.terminate()
            vite.wait(timeout=20)
    finally:
        for s in started:
            s.stop()


@pytest.fixture(scope="module")
def page(site):
    with sync_api.sync_playwright() as p:
        browser = None
        for channel in ("msedge", "chrome"):
            try:
                browser = p.chromium.launch(channel=channel)
                break
            except sync_api.Error:
                continue
        if browser is None:
            pytest.skip("neither Edge nor Chrome is installed")
        page = browser.new_page()
        page.set_default_navigation_timeout(90_000)
        page.problems = []
        page.on("pageerror", lambda e: page.problems.append(str(e)))
        yield page
        browser.close()


def test_the_workspace_needs_a_login(page, site):
    page.goto(f"{site}/app/image", wait_until="domcontentloaded")
    page.wait_for_url("**/login", timeout=20000)


def test_a_user_can_sign_in(page, site):
    body = {"email": f"{uuid.uuid4().hex[:10]}@example.com", "password": "secret-123", "full_name": "System Tester"}
    assert requests.post(f"http://127.0.0.1:{PORTS['identity']}/api/v1/auth/register", json=body, timeout=30).status_code == 201
    page.goto(f"{site}/login", wait_until="domcontentloaded")
    page.fill("input[type=email]", body["email"])
    page.fill("input[type=password]", body["password"])
    page.click("button[type=submit]")
    page.wait_for_url("**/app**", timeout=30000)


@pytest.mark.parametrize("path, text", [
    ("/app/rumor", "Rumor"), ("/app/scam", "Scam Alert"), ("/app/image", "Image Check"), ("/app/history", "History"),
    ("/app/saved", "Saved"), ("/app/profile", "Profile"), ("/app/settings", "Settings"), ("/app/help", "Help"),
    ("/app/architecture", "System architecture"), ("/", "FactLens"), ("/how-it-works", "How it works"),
])
def test_every_page_opens_without_an_error(page, site, path, text):
    page.evaluate("localStorage.setItem('factlens_lang', 'en')")
    page.goto(site + path, wait_until="domcontentloaded")
    page.wait_for_timeout(1200)
    assert text.lower() in page.inner_text("body").lower()
    assert page.problems == []


def test_an_uploaded_photo_gets_the_models_answer_and_stays_in_history(page, site):
    skimage = pytest.importorskip("skimage")
    photo = os.path.join(os.path.dirname(skimage.__file__), "data", "chelsea.png")
    page.goto(f"{site}/app/image", wait_until="domcontentloaded")
    page.set_input_files("input[type=file]", photo)
    page.get_by_role("button", name="Analyze Image").click(timeout=20000)
    page.wait_for_url("**/result/deepfake/**", timeout=120000)
    page.wait_for_selector("text=AI likelihood")
    heading = page.inner_text("h1")
    assert heading in ("Likely AI-generated", "Can't tell with confidence", "No signs of AI generation found")

    page.reload(wait_until="domcontentloaded")                                   # the address alone is enough
    page.wait_for_selector("text=AI likelihood")
    assert page.inner_text("h1") == heading
    page.goto(f"{site}/app/history", wait_until="domcontentloaded")
    page.wait_for_selector("text=chelsea.png")
    assert page.problems == []
