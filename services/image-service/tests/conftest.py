"""
Test setup for the Image Check service.

    py -m pytest services/image-service/tests -q
"""

import os
import sys
from pathlib import Path

SERVICE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = SERVICE_ROOT.parents[1]

for path in (SERVICE_ROOT, REPO_ROOT / "services" / "shared"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

# test_image_model_provider.py reads these at import time and skips its
# trained-model test when the backbone is absent.
os.environ.setdefault("IMAGEAUTH_MODEL_DIR", str(REPO_ROOT / "models" / "imageauth"))
os.environ.setdefault("IMAGEAUTH_BACKBONE_DIR", str(REPO_ROOT / "models" / "imageauth" / "backbone"))
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

# Keep tests off any real infrastructure.
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:1/0")
