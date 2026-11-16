"""
Measure ImageAuth on this machine. Run from anywhere:

    py services/image-service/scripts/measure_imageauth.py            load the real model, time three image sizes
    py services/image-service/scripts/measure_imageauth.py --workers  memory of the running scam and image workers

Use --workers while run_microservices.bat is up and after one scan of each kind,
so both models are loaded and have run.
"""

import io
import os
import sys
import time
from pathlib import Path

import psutil

SERVICE_ROOT = Path(__file__).resolve().parents[1]
GB = 2**30


def workers() -> int:
    total = 0.0
    found = set()
    for process in psutil.process_iter(["name", "cmdline"]):
        line = " ".join(process.info["cmdline"] or [])
        if "celery" not in line or "worker" not in line or not (process.info["name"] or "").startswith("python"):
            continue
        for queue in ("rumor", "scam", "image"):
            if f"--queues={queue}" in line:
                memory = process.memory_info()
                peak = getattr(memory, "peak_pagefile", memory.vms)
                print(f"{queue:6} worker: {memory.rss / GB:.2f} GB RAM, peak {peak / GB:.2f} GB committed")
                found.add(queue)
                if queue in ("scam", "image"):
                    total += peak
    if not {"scam", "image"} <= found:
        print("The scam and image workers are not both running: start run_microservices.bat first.")
        return 1
    print(f"ScamNet + ImageAuth, sum of peaks: {total / GB:.2f} GB committed")
    return 0


def measure() -> int:
    sys.path.insert(0, str(SERVICE_ROOT))
    sys.path.insert(0, str(SERVICE_ROOT.parent / "shared"))
    import numpy as np
    from PIL import Image

    from src.core.config import settings
    from src.providers.imageauth import get_imageauth_runtime

    runtime = get_imageauth_runtime()
    if not runtime.load():
        print("ImageAuth did not load:", runtime.last_error())
        return 1
    print(f"{runtime.version()} on {settings.IMAGEAUTH_DEVICE}, loaded in {runtime.report.load_ms / 1000:.1f}s")

    rng = np.random.default_rng(0)
    for width, height, fmt in ((300, 200, "PNG"), (1080, 1350, "JPEG"), (4000, 3000, "JPEG")):
        buffer = io.BytesIO()
        Image.fromarray(rng.integers(0, 255, (height, width, 3), dtype=np.uint8)).save(buffer, fmt)
        started = time.perf_counter()
        call = runtime.predict(buffer.getvalue())
        print(f"{width}x{height} {fmt}: {call.status} in {(time.perf_counter() - started) * 1000:.0f} ms")

    memory = psutil.Process(os.getpid()).memory_info()
    print(f"{memory.rss / GB:.2f} GB RAM, peak {getattr(memory, 'peak_pagefile', memory.vms) / GB:.2f} GB committed")
    return 0


if __name__ == "__main__":
    sys.exit(workers() if "--workers" in sys.argv else measure())
