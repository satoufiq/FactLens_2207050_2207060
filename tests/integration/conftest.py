"""
Starts the four services as separate processes, on free ports, against one
throwaway SQLite database. Nothing here touches your running stack or data.

    py -m pytest tests/integration -q
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

import requests
import pytest
from sqlalchemy import create_engine

RUNNER = Path(__file__).with_name("service_runner.py")
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "services" / "shared"))

from factlens_common.schema import Base  # noqa: E402
SERVICES = ("identity", "rumour", "scam", "image")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Stack:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.image_log = tmp / "image.sha"
        self.uploads = tmp / "uploads"
        self.urls = {s: f"http://127.0.0.1:{free_port()}" for s in SERVICES}
        env = {
            **os.environ,
            "DATABASE_URL": f"sqlite:///{(tmp / 'it.db').as_posix()}",
            "REDIS_URL": "redis://127.0.0.1:1/0",
            "CELERY_BROKER_URL": "redis://127.0.0.1:1/0",
            "JWT_SECRET": "integration-test-secret-long-enough-for-hs256",
            "BCRYPT_ROUNDS": "4",
            "IMAGE_UPLOAD_DIR": str(self.uploads),
            "AVATAR_UPLOAD_DIR": str(tmp / "avatars"),
            "STUB_IMAGE_LOG": str(self.image_log),
            "MODEL_REGISTRY_PATH": str(REPO / "models" / "registry.json"),
            "PYTHONIOENCODING": "utf-8",
        }
        # SQLite has no schema lock, so the tables exist before the services race to make them.
        Base.metadata.create_all(create_engine(env["DATABASE_URL"]))
        self.processes = {}
        for s, url in self.urls.items():
            log = open(tmp / f"{s}.log", "wb")
            # sys.executable, not the `py` launcher, so terminate() ends the service itself.
            self.processes[s] = subprocess.Popen([sys.executable, str(RUNNER), s, url.rsplit(":", 1)[1]], env=env, stdout=log, stderr=log)

    def wait(self, seconds: float = 120) -> None:
        deadline = time.time() + seconds
        for s, url in self.urls.items():
            while True:
                if self.processes[s].poll() is not None or time.time() > deadline:
                    raise RuntimeError(f"{s} did not start:\n{(self.tmp / f'{s}.log').read_text(errors='replace')[-2000:]}")
                try:
                    if requests.get(url + "/health", timeout=3).status_code == 200:
                        break
                except requests.RequestException:
                    pass
                time.sleep(0.5)

    def stop(self) -> None:
        for p in self.processes.values():
            p.terminate()
        for p in self.processes.values():
            p.wait(timeout=20)


class Person:
    """A signed-in user, or an anonymous one when `token` is None."""

    def __init__(self, stack: Stack, token=None, refresh=None, user=None) -> None:
        self.stack, self.token, self.refresh, self.user = stack, token, refresh, user

    def call(self, service: str, method: str, path: str, **kw) -> requests.Response:
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        return requests.request(method, self.stack.urls[service] + "/api/v1" + path, headers=headers, timeout=60, **kw)

    def scan(self, service: str, path: str, **kw) -> dict:
        accepted = self.call(service, "POST", path, **kw)
        assert accepted.status_code == 202, accepted.text
        for _ in range(60):
            body = self.call(service, "GET", f"{path}/{accepted.json()['scan_id']}").json()
            if body["is_terminal"]:
                return body
            time.sleep(0.2)
        raise AssertionError("scan did not finish")

    def rumour(self, claim: str) -> dict:
        return self.scan("rumour", "/rumours/scans", json={"claim": claim})

    def scam(self, message: str) -> dict:
        return self.scan("scam", "/scams/scans", json={"message": message})

    def image(self, data: bytes, name: str = "a.png") -> dict:
        return self.scan("image", "/images/scans", files={"file": (name, data)})


@pytest.fixture(scope="session")
def stack(tmp_path_factory):
    s = Stack(tmp_path_factory.mktemp("stack"))
    try:
        s.wait()
        yield s
    finally:
        s.stop()


@pytest.fixture()
def anyone(stack):
    return Person(stack)


@pytest.fixture()
def new_user(stack):
    def make() -> Person:
        body = {"email": f"{uuid.uuid4().hex[:10]}@example.com", "password": "secret-123", "full_name": "Test User"}
        r = Person(stack).call("identity", "POST", "/auth/register", json=body)
        assert r.status_code == 201, r.text
        d = r.json()
        return Person(stack, d["access_token"], d["refresh_token"], {**d["user"], "password": body["password"]})

    return make


@pytest.fixture()
def user(new_user):
    return new_user()
