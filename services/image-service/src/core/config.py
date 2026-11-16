import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
REPO_ROOT = BASE_DIR.parent.parent


def _default_imageauth_dir() -> str:
    """`models/imageauth` at the repository root; Docker sets the variable."""
    return str(REPO_ROOT / "models" / "imageauth")


def _cuda_available() -> bool:
    # Defensive: settings must import even where torch is missing, so the
    # service can start and report the model as unavailable.
    try:
        import torch

        return bool(torch.cuda.is_available())
    except Exception:  # noqa: BLE001
        return False


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    return int(raw) if raw not in (None, "") else default


class Settings:
    PROJECT_NAME: str = "FactLens Image Check Service"
    VERSION: str = "3.0.0"
    API_V1_PREFIX: str = "/api/v1"
    SERVICE_NAME: str = "image-service"
    QUEUE_NAME: str = "image"
    PORT: int = int(os.environ.get("PORT", "8004"))

    DATABASE_URL: str = os.environ.get(
        "DATABASE_URL",
        "postgresql+psycopg2://factlens_admin:factlens_secure_password_2026"
        "@localhost:5432/factlens_db",
    )
    FALLBACK_SQLITE_URL: str = f"sqlite:///{BASE_DIR / 'factlens_image.db'}"

    JWT_SECRET: str = os.environ.get(
        "JWT_SECRET", "factlens-enterprise-sha-jwt-secret-key-2026-production"
    )
    JWT_ALGORITHM: str = os.environ.get("JWT_ALGORITHM", "HS256")

    REDIS_URL: str = os.environ.get("REDIS_URL", "redis://localhost:6379/0")

    RATE_LIMIT_PER_USER: int = int(os.environ.get("IMAGE_RATE_LIMIT_USER", "40"))
    RATE_LIMIT_PER_IP: int = int(os.environ.get("IMAGE_RATE_LIMIT_IP", "20"))
    RATE_LIMIT_WINDOW_S: int = int(os.environ.get("RATE_LIMIT_WINDOW_S", "3600"))

    TIME_LIMIT_S: int = int(os.environ.get("IMAGE_TIME_LIMIT_S", "90"))

    # -- ImageAuth ---------------------------------------------------------
    # Temperature and threshold are NOT settings: they come only from
    # imageauth_config.json beside the weights.
    #
    # The result bands are. "Can't tell" was 0.384-0.794 in the trained config and
    # covered 18.5% of held-out images; 0.55-0.75 leaves about 10% (2026-11-25, see
    # models/registry.json for the cost). Below the first: "No signs of AI
    # generation". From the second: "Likely AI-generated".
    IMAGEAUTH_LIKELY_REAL_BELOW: float = float(os.environ.get("IMAGEAUTH_LIKELY_REAL_BELOW") or 0.55)
    IMAGEAUTH_LIKELY_AI_FROM: float = float(os.environ.get("IMAGEAUTH_LIKELY_AI_FROM") or 0.75)
    IMAGEAUTH_MODEL_DIR: str = os.environ.get("IMAGEAUTH_MODEL_DIR") or _default_imageauth_dir()
    IMAGEAUTH_BACKBONE_DIR: str = os.environ.get("IMAGEAUTH_BACKBONE_DIR") or os.path.join(
        IMAGEAUTH_MODEL_DIR, "backbone"
    )
    IMAGEAUTH_DEVICE: str = os.environ.get("IMAGEAUTH_DEVICE") or (
        "cuda" if _cuda_available() else "cpu"
    )
    # Each crop is also flipped, so 1 crop = 2 views.
    IMAGEAUTH_CROPS: int = _int_env(
        "IMAGEAUTH_CROPS", 5 if IMAGEAUTH_DEVICE.startswith("cuda") else 1
    )
    # Optional cap on torch CPU threads; 0 means torch's default.
    IMAGEAUTH_NUM_THREADS: int = _int_env("IMAGEAUTH_NUM_THREADS", 0)
    IMAGEAUTH_TIMEOUT_SECONDS: float = float(os.environ.get("IMAGEAUTH_TIMEOUT_SECONDS") or 30)

    # Storage outside anything the web layer serves.
    UPLOAD_DIR: Path = Path(
        os.environ.get("IMAGE_UPLOAD_DIR", str(BASE_DIR / "var" / "uploads"))
    )
    RETENTION_HOURS: int = int(os.environ.get("IMAGE_RETENTION_HOURS", "24"))
    MAX_UPLOAD_BYTES: int = int(
        os.environ.get("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024))
    )


settings = Settings()
