"""
System tests: the real services with the real models.

    py -m pytest tests/system -q -rs

By default each module's service is started on its own, one model at a time, on
a free port with a throwaway database, and stopped afterwards. Nothing touches
your running stack. A module is skipped when its weights are missing or when the
machine does not have enough free memory to load the model safely.

    FACTLENS_RUNNING=1     use the stack already running on ports 8001-8004,
                           which tests Redis, PostgreSQL and the Celery workers too
    FACTLENS_AI_SAMPLES    folder of AI-generated images (default data/system_samples/ai)
"""

from __future__ import annotations

import ctypes
import os
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest
import requests
from sqlalchemy import create_engine

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "services" / "shared"))

from factlens_common.schema import Base  # noqa: E402

RUNNING = os.environ.get("FACTLENS_RUNNING") == "1"
PORTS = {"identity": 8001, "rumour": 8002, "scam": 8003, "image": 8004}
MODELS = REPO / "models"

#: service -> (files that must exist, free memory in GB needed to load the model)
NEEDS = {
    "identity": ([], 0.5),
    "rumour": ([MODELS / "banglaverify" / "banglaverify_v2_config.json"], 2.5),
    "scam": ([MODELS / "scamnet" / "scamnet_config.json"], 6.0),
    "image": ([MODELS / "imageauth" / "imageauth_config.json", MODELS / "imageauth" / "backbone" / "config.json"], 4.0),
}
MODEL_ENV = {
    "SCAMNET_MODEL_DIR": str(MODELS / "scamnet"), "SCAMNET_MAX_MODELS": "1", "SCAMNET_DEVICE": "cpu",
    "BANGLAVERIFY_MODEL_DIR": str(MODELS / "banglaverify"), "BANGLAVERIFY_DEVICE": "cpu",
    "IMAGEAUTH_MODEL_DIR": str(MODELS / "imageauth"), "IMAGEAUTH_DEVICE": "cpu",
    "MODEL_REGISTRY_PATH": str(MODELS / "registry.json"),
    "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "PYTHONIOENCODING": "utf-8",
}


def free_commit_gb() -> float:
    """Memory that can still be allocated. On Windows that is commit, not RAM."""
    if sys.platform != "win32":
        import psutil

        return (psutil.virtual_memory().available + psutil.swap_memory().free) / 2**30

    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (n, ctypes.c_ulonglong) for n in ("phys", "phys_free", "commit", "commit_free", "virt", "virt_free", "ext")
        ]

    s = Status()
    s.length = ctypes.sizeof(Status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
    return s.commit_free / 2**30


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Service:
    """One running service, real model included."""

    def __init__(self, name: str, tmp: Path, port: int | None = None) -> None:
        self.name, self.process = name, None
        self.log = tmp / f"{name}.log"
        if RUNNING:
            self.url = f"http://127.0.0.1:{PORTS[name]}"
            try:
                self.health()
            except requests.RequestException:
                pytest.skip(f"FACTLENS_RUNNING=1 but {name} is not running")
            return

        files, needed = NEEDS[name]
        missing = [str(f) for f in files if not f.exists()]
        if missing:
            pytest.skip(f"model files missing: {missing}")
        if free_commit_gb() < needed:
            pytest.skip(f"{name} needs {needed} GB free to load safely; {free_commit_gb():.1f} GB free. Close other apps.")

        port = port or free_port()
        self.url = f"http://127.0.0.1:{port}"
        env = {**os.environ, **MODEL_ENV, "DATABASE_URL": f"sqlite:///{(tmp / 'system.db').as_posix()}",
               "REDIS_URL": "redis://127.0.0.1:1/0", "CELERY_BROKER_URL": "redis://127.0.0.1:1/0",
               "IMAGE_UPLOAD_DIR": str(tmp / "uploads"), "AVATAR_UPLOAD_DIR": str(tmp / "avatars"),
               "JWT_SECRET": "system-test-secret-long-enough-for-hs256",
               "PYTHONPATH": str(REPO / "services" / "shared")}
        Base.metadata.create_all(create_engine(env["DATABASE_URL"]))
        self.process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "src.main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=REPO / "services" / f"{name}-service", env=env, stdout=open(self.log, "wb"), stderr=subprocess.STDOUT)
        deadline = time.time() + 600
        while True:
            try:
                self.health()
                return
            except requests.RequestException:
                if self.process.poll() is not None or time.time() > deadline:
                    self.stop()
                    raise RuntimeError(f"{name} did not start:\n{self.log.read_text(errors='replace')[-3000:]}") from None
                time.sleep(1)

    def health(self) -> dict:
        r = requests.get(self.url + "/health", timeout=10)
        r.raise_for_status()
        return r.json()

    def stop(self) -> None:
        if self.process is not None:
            self.process.terminate()
            self.process.wait(timeout=30)

    def scan(self, path: str, timeout: float = 240, **body) -> dict:
        """Submit, poll to the end, and add the wall-clock seconds as `_seconds`."""
        started = time.perf_counter()
        r = requests.post(self.url + "/api/v1" + path, timeout=timeout, **body)
        assert r.status_code == 202, r.text
        scan_id = r.json()["scan_id"]
        while True:
            result = requests.get(f"{self.url}/api/v1{path}/{scan_id}", timeout=30).json()
            if result["is_terminal"]:
                result["_seconds"] = time.perf_counter() - started
                return result
            assert time.perf_counter() - started < timeout, f"scan still {result['status']}"
            time.sleep(0.3)


def service_fixture(name: str):
    @pytest.fixture(scope="module")
    def fixture(tmp_path_factory):
        service = Service(name, tmp_path_factory.mktemp(f"{name}-{uuid.uuid4().hex[:6]}"))
        yield service
        service.stop()

    return fixture


identity = service_fixture("identity")
rumour = service_fixture("rumour")
scam = service_fixture("scam")
image = service_fixture("image")
