"""
ImageAuth runtime: one loaded model per process, bounded inference.

`image_model_provider.py` (copied verbatim from training, never edited) knows
how to load the model and predict. This module owns everything around it, the
same way scam-service's `providers/scamnet.py` does for ScamNet-BN:

* **Settings** come from `core.config.settings`. Temperature, threshold and
  band limits are read by the provider from `imageauth_config.json` only.
* **Lifetime.** Loaded once per process at worker start-up (or in the FastAPI
  lifespan when Celery runs eagerly) -- never inside a request.
* **Offline.** The backbone is loaded from a local folder only. If the folder
  is missing the model is unavailable; nothing is ever downloaded at runtime.
* **Timeout / busy.** Inference runs on its own daemon thread and the caller
  waits at most `IMAGEAUTH_TIMEOUT_SECONDS`. A timed-out inference cannot be
  interrupted; until it finishes, new scans get "busy" instead of queueing.
* **Rejected.** An image the model cannot take (too small, too large,
  unreadable) is REJECTED, which is a fact about the image, not a failure.

`predict()` never raises. Every outcome is a `ModelCall`.
"""

from __future__ import annotations

import io
import json
import logging
import os
import socket
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional

# Never reach the Hugging Face Hub from a worker. Set before transformers loads.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

logger = logging.getLogger("factlens.image.imageauth")

#: Written into model_runs.model_name.
MODEL_NAME = "imageauth"

#: model_runs.status values. Upper case, like the rows the other models write.
STATUS_OK = "OK"
STATUS_TIMEOUT = "TIMEOUT"
STATUS_ERROR = "ERROR"
STATUS_UNAVAILABLE = "UNAVAILABLE"
STATUS_REJECTED = "REJECTED"

REASON_UNAVAILABLE = "unavailable"
REASON_BUSY = "busy"
REASON_TIMEOUT = "timeout"
REASON_ERROR = "error"
REASON_REJECTED = "rejected"

#: Fields of a prediction that may reach end users. `views`, `threshold` and
#: `latency_ms` stay in model_runs.raw_output only, and so does `label`: its
#: "real" would claim more than the model can prove.
PUBLIC_FIELDS = ("band", "p_ai", "warnings", "model_version")

REDIS_STATUS_KEY = "factlens:model_status:imageauth"


def public_view(prediction: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The subset of a prediction that the API and the UI are allowed to see."""
    if not prediction:
        return None
    return {k: prediction.get(k) for k in PUBLIC_FIELDS}


@dataclass
class ModelCall:
    """Outcome of one predict() call."""

    status: str
    version: str
    latency_ms: float = 0.0
    prediction: Optional[Dict[str, Any]] = None
    reason: Optional[str] = None  # one of the REASON_* codes when not OK
    error: Optional[str] = None
    #: The cut-offs in use, so the result can state them.
    bands: Optional[Dict[str, float]] = None

    @property
    def ok(self) -> bool:
        return self.status == STATUS_OK and self.prediction is not None


@dataclass
class LoadReport:
    available: bool = False
    version: str = "unloaded"
    error: Optional[str] = None
    load_ms: Optional[float] = None
    warmup_ms: Optional[float] = None
    device: Optional[str] = None
    pid: int = field(default_factory=os.getpid)
    host: str = field(default_factory=socket.gethostname)
    loaded_at: Optional[float] = None

    def as_dict(self) -> Dict[str, Any]:
        return dict(self.__dict__)


def files_present(model_dir: str, backbone_dir: str) -> Dict[str, Any]:
    """Which model files exist on disk -- checkable without loading anything."""
    config_path = os.path.join(model_dir, "imageauth_config.json")
    result: Dict[str, Any] = {
        "model_dir": model_dir,
        "backbone_dir": backbone_dir,
        "config": os.path.isfile(config_path),
        "weights": False,
        "backbone": os.path.isfile(os.path.join(backbone_dir, "config.json")),
    }
    if result["config"]:
        try:
            with open(config_path, encoding="utf-8") as handle:
                result["weights"] = os.path.isfile(
                    os.path.join(model_dir, json.load(handle)["weights"])
                )
        except Exception as exc:  # noqa: BLE001
            result["error"] = f"imageauth_config.json unreadable: {exc}"
    result["complete"] = bool(result["config"] and result["weights"] and result["backbone"])
    return result


def _warm_up_image() -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (448, 448), (127, 127, 127)).save(buffer, "PNG")
    return buffer.getvalue()


def _is_rejection(exc: BaseException) -> bool:
    """
    The provider raises ValueError for images it cannot take. Pillow reports an
    unreadable file or a decompression bomb with its own exception types, which
    are the same fact about the image.
    """
    if isinstance(exc, ValueError):
        return True
    try:
        from PIL import Image, UnidentifiedImageError

        return isinstance(exc, (UnidentifiedImageError, Image.DecompressionBombError))
    except Exception:  # noqa: BLE001
        return False


class ImageAuthRuntime:
    """Process-wide owner of the ImageAuth provider."""

    def __init__(
        self,
        model_dir: str,
        backbone_dir: str,
        device: Optional[str] = None,
        crops: Optional[int] = None,
        timeout_s: float = 30.0,
        num_threads: Optional[int] = None,
        provider_factory: Optional[Callable[[], Any]] = None,
        bands: Optional[Dict[str, float]] = None,
    ) -> None:
        # Serving bands; None keeps the ones in imageauth_config.json.
        self.bands = bands
        self.model_dir = model_dir
        self.backbone_dir = backbone_dir
        self.device = device
        self.crops = crops
        self.timeout_s = float(timeout_s)
        self.num_threads = num_threads or None
        self._provider_factory = provider_factory
        self.provider: Any = None
        self.report = LoadReport(device=device)
        self._load_lock = threading.Lock()
        self._loaded_once = False
        # Held for the whole life of one inference, including after the caller
        # has given up on it. Acquired non-blocking: a busy model never queues.
        self._inference_lock = threading.Lock()

    # -- loading -----------------------------------------------------------

    def _make_provider(self):
        if self._provider_factory is not None:
            return self._provider_factory()
        if not files_present(self.model_dir, self.backbone_dir)["backbone"]:
            # Without this check transformers would treat the missing folder's
            # path as a Hub repository name.
            raise FileNotFoundError(
                f"DINOv3 backbone not found in {self.backbone_dir}. Run "
                "services/image-service/scripts/download_backbone.py once."
            )
        from .image_model_provider import ImageModelProvider

        return ImageModelProvider(
            self.model_dir,
            backbone=self.backbone_dir,
            device=self.device,
            crops=self.crops,
            num_threads=self.num_threads,
        )

    def _apply_bands(self) -> None:
        """Set the serving bands on the loaded provider (in memory; the file is untouched)."""
        if not self.bands:
            return
        low, high = self.bands["likely_real_below"], self.bands["likely_ai_from"]
        if not 0.0 < low <= high < 1.0:
            logger.error("Ignoring invalid ImageAuth bands %s; using the model's own.", self.bands)
            return
        self.provider.cfg = {**(getattr(self.provider, "cfg", None) or {}), "bands": dict(self.bands)}

    def load(self, warm_up: bool = True) -> bool:
        """Load once for this process, then run one warm-up. Never raises."""
        with self._load_lock:
            if self._loaded_once:
                return self.is_available()
            self._loaded_once = True

            started = time.perf_counter()
            try:
                self.provider = self._make_provider()
                ok = bool(self.provider.load())
                error = None if ok else self.provider.last_error()
                if ok:
                    self._apply_bands()
            except Exception as exc:  # noqa: BLE001 -- includes a missing torch install
                ok, error = False, f"{type(exc).__name__}: {exc}"
                self.provider = None
            self.report.load_ms = round((time.perf_counter() - started) * 1000.0, 1)
            self.report.available = ok
            self.report.error = error
            self.report.version = self.version()
            self.report.loaded_at = time.time()

            if not ok:
                logger.error(
                    "ImageAuth failed to load from %s: %s. Image scans will use the "
                    "file checks only and be marked PARTIAL.",
                    self.model_dir,
                    error,
                )
                self._publish()
                return False

            logger.info(
                "ImageAuth %s loaded on %s in %.1fs",
                self.version(),
                self.device,
                self.report.load_ms / 1000.0,
            )
            if warm_up:
                warm_started = time.perf_counter()
                try:
                    self.provider.predict(_warm_up_image())
                    self.report.warmup_ms = round(
                        (time.perf_counter() - warm_started) * 1000.0, 1
                    )
                    logger.info(
                        "ImageAuth warm-up prediction took %.0f ms", self.report.warmup_ms
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.error("ImageAuth warm-up prediction failed: %s", exc)
                    self.report.error = f"warm-up failed: {type(exc).__name__}: {exc}"

            self._publish()
            return True

    def is_available(self) -> bool:
        try:
            return bool(self.provider is not None and self.provider.is_available())
        except Exception:  # noqa: BLE001
            return False

    def version(self) -> str:
        try:
            return (self.provider.version() if self.provider is not None else None) or "unloaded"
        except Exception:  # noqa: BLE001
            return "unloaded"

    def last_error(self) -> Optional[str]:
        if self.report.error:
            return self.report.error
        if self.provider is not None:
            try:
                return self.provider.last_error()
            except Exception:  # noqa: BLE001
                return None
        return "ImageAuth has not been loaded in this process."

    @property
    def busy(self) -> bool:
        return self._inference_lock.locked()

    # -- inference ---------------------------------------------------------

    def predict(self, image_bytes: bytes) -> ModelCall:
        """One prediction on the original bytes, bounded by the timeout."""
        version = self.version()

        if not self.is_available():
            return ModelCall(
                status=STATUS_UNAVAILABLE,
                version=version,
                reason=REASON_UNAVAILABLE,
                error=self.last_error() or "ImageAuth is not loaded.",
            )

        if not self._inference_lock.acquire(blocking=False):
            return ModelCall(
                status=STATUS_UNAVAILABLE,
                version=version,
                reason=REASON_BUSY,
                error="model busy",
            )

        box: Dict[str, Any] = {}
        done = threading.Event()
        started = time.perf_counter()

        def run() -> None:
            try:
                box["prediction"] = self.provider.predict(image_bytes)
            except BaseException as exc:  # noqa: BLE001
                box["error"] = exc
            finally:
                box["finished"] = time.perf_counter()
                self._inference_lock.release()
                done.set()

        try:
            threading.Thread(target=run, name="imageauth-inference", daemon=True).start()
        except Exception as exc:  # noqa: BLE001
            self._inference_lock.release()
            return ModelCall(
                status=STATUS_ERROR,
                version=version,
                reason=REASON_ERROR,
                error=f"could not start inference thread: {exc}",
            )

        if not done.wait(self.timeout_s):
            elapsed = (time.perf_counter() - started) * 1000.0
            logger.warning(
                "ImageAuth inference exceeded %.1fs; continuing without it. The model "
                "reports busy until that inference finishes.",
                self.timeout_s,
            )
            return ModelCall(
                status=STATUS_TIMEOUT,
                version=version,
                latency_ms=elapsed,
                reason=REASON_TIMEOUT,
                error=f"no answer within {self.timeout_s:g}s",
            )

        latency = (box["finished"] - started) * 1000.0
        if "error" in box:
            exc = box["error"]
            if _is_rejection(exc):
                return ModelCall(
                    status=STATUS_REJECTED,
                    version=version,
                    latency_ms=latency,
                    reason=REASON_REJECTED,
                    error=str(exc),
                )
            logger.error("ImageAuth inference failed: %s", exc)
            return ModelCall(
                status=STATUS_ERROR,
                version=version,
                latency_ms=latency,
                reason=REASON_ERROR,
                error=f"{type(exc).__name__}: {exc}",
            )

        return ModelCall(
            status=STATUS_OK,
            version=box["prediction"].get("model_version") or version,
            latency_ms=latency,
            prediction=box["prediction"],
            bands=(getattr(self.provider, "cfg", None) or {}).get("bands"),
        )

    # -- status ------------------------------------------------------------

    def _publish(self) -> None:
        """Share this process's load result with the API via Redis."""
        try:
            from factlens_common.cache import get_cache

            client = get_cache().client
            if client is not None:
                client.set(REDIS_STATUS_KEY, json.dumps(self.report.as_dict()))
        except Exception as exc:  # noqa: BLE001
            logger.debug("Could not publish ImageAuth status: %s", exc)

    def health(self) -> Dict[str, Any]:
        worker_status = None
        try:
            from factlens_common.cache import get_cache

            client = get_cache().client
            raw = client.get(REDIS_STATUS_KEY) if client is not None else None
            worker_status = json.loads(raw) if raw else None
        except Exception:  # noqa: BLE001
            worker_status = None

        return {
            "model": MODEL_NAME,
            "loaded_in_this_process": self.is_available(),
            "version": self.version(),
            "busy": self.busy,
            "device": self.device,
            "crops": self.crops,
            "timeout_s": self.timeout_s,
            "last_error": None if self.is_available() else self.last_error(),
            "files": files_present(self.model_dir, self.backbone_dir),
            # The worker loads the model; the API process does not. This is
            # the worker's own report of its last load.
            "worker_status": worker_status,
        }


_runtime: Optional[ImageAuthRuntime] = None
_runtime_lock = threading.Lock()


def get_imageauth_runtime() -> ImageAuthRuntime:
    """The process-wide runtime. Construction is cheap; `load()` is not."""
    global _runtime
    if _runtime is None:
        with _runtime_lock:
            if _runtime is None:
                from ..core.config import settings

                _runtime = ImageAuthRuntime(
                    model_dir=settings.IMAGEAUTH_MODEL_DIR,
                    backbone_dir=settings.IMAGEAUTH_BACKBONE_DIR,
                    device=settings.IMAGEAUTH_DEVICE,
                    crops=settings.IMAGEAUTH_CROPS,
                    timeout_s=settings.IMAGEAUTH_TIMEOUT_SECONDS,
                    num_threads=settings.IMAGEAUTH_NUM_THREADS,
                    bands={
                        "likely_real_below": settings.IMAGEAUTH_LIKELY_REAL_BELOW,
                        "likely_ai_from": settings.IMAGEAUTH_LIKELY_AI_FROM,
                    },
                )
    return _runtime
