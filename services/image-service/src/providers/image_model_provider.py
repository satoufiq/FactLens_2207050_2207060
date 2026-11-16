import hashlib
import io
import json
import os
import threading
import time

import numpy as np
import torch
import torch.nn as nn
from PIL import Image

LABEL_REAL, LABEL_FAKE = 0, 1
MAX_PIXELS = 60_000_000
MIN_SIDE = 64


def round16(x):
    return max(16, int(x) - int(x) % 16)


def square_crop(img, size, rng=None, center=True, at=None):
    w, h = img.size
    s = round16(min(size, w, h))
    if at is not None:
        left, top = at
    elif center or rng is None:
        left, top = (w - s) // 2, (h - s) // 2
    else:
        left, top = rng.randint(0, w - s), rng.randint(0, h - s)
    return img.crop((left, top, left + s, top + s))


def crop_positions(w, h, s, n):
    c = ((w - s) // 2, (h - s) // 2)
    if n <= 1 or (w == s and h == s):
        return [c]
    return [c, (0, 0), (w - s, 0), (0, h - s), (w - s, h - s)][:n]


def to_tensor(img, mean, std):
    a = (np.asarray(img, dtype=np.float32) / 255.0 - mean) / std
    return torch.from_numpy(a.transpose(2, 0, 1).copy())


def sigmoid_np(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -60, 60)))


class ImageAuthNet(nn.Module):
    def __init__(self, backbone, lora_cfg, head_dropout):
        super().__init__()
        from peft import LoraConfig, get_peft_model
        cfg = backbone.config
        self.n_prefix = 1 + int(getattr(cfg, "num_register_tokens", 0) or 0)
        C = cfg.hidden_size
        lora = LoraConfig(r=lora_cfg["r"], lora_alpha=lora_cfg["alpha"], lora_dropout=lora_cfg["dropout"],
                          target_modules=lora_cfg["targets"], bias="none")
        self.backbone = get_peft_model(backbone, lora)
        d = head_dropout
        self.head = nn.Sequential(
            nn.LayerNorm(2 * C),
            nn.Linear(2 * C, C), nn.GELU(), nn.Dropout(d),
            nn.Linear(C, C // 2), nn.GELU(), nn.Dropout(d),
            nn.Linear(C // 2, C // 4), nn.GELU(), nn.Dropout(d),
            nn.Linear(C // 4, 1),
        )

    def forward(self, pixel_values):
        h = self.backbone(pixel_values=pixel_values).last_hidden_state
        cls = h[:, 0]
        patch = h[:, self.n_prefix:].mean(dim=1)
        return self.head(torch.cat([cls, patch], dim=-1).float()).squeeze(-1)


def jpeg_quality_estimate(img):
    tables = getattr(img, "quantization", None)
    if not tables:
        return None
    luma = tables.get(0)
    if not luma:
        return None
    mean = float(np.mean(luma))
    scale = mean / 57.625 * 100.0
    q = (200.0 - scale) / 2.0 if scale <= 100 else 5000.0 / scale
    return int(round(min(100.0, max(1.0, q))))


def read_metadata(img):
    meta = {"format": (img.format or "").upper(), "width": img.size[0], "height": img.size[1],
            "camera": None, "software": None, "jpeg_quality": None}
    try:
        exif = img.getexif()
        make, model, software = exif.get(271), exif.get(272), exif.get(305)
        cam = " ".join(str(x).strip() for x in (make, model) if x and str(x).strip())
        meta["camera"] = cam or None
        meta["software"] = str(software).strip() or None if software else None
    except Exception:
        pass
    if meta["format"] == "JPEG":
        meta["jpeg_quality"] = jpeg_quality_estimate(img)
    return meta


class ImageModelProvider:
    def __init__(self, model_dir, backbone=None, device=None, crops=None, num_threads=None, hf_token=None):
        self.model_dir = model_dir
        self.backbone_source = backbone
        self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        self.crops = crops
        self.num_threads = num_threads
        self.hf_token = hf_token or os.environ.get("HF_TOKEN")
        self.net = None
        self.cfg = None
        self._version = None
        self._error = None
        self._lock = threading.Lock()

    def load(self):
        try:
            with open(os.path.join(self.model_dir, "imageauth_config.json"), encoding="utf-8") as f:
                cfg = json.load(f)
            weights_path = os.path.join(self.model_dir, cfg["weights"])
            if not os.path.exists(weights_path):
                raise FileNotFoundError(f"weights not found: {weights_path}")
            if self.num_threads:
                torch.set_num_threads(int(self.num_threads))
            from transformers import AutoModel
            source = self.backbone_source or cfg["model_id"]
            kwargs = {"token": self.hf_token} if self.hf_token and not os.path.isdir(str(source)) else {}
            backbone = AutoModel.from_pretrained(source, **kwargs)
            net = ImageAuthNet(backbone, cfg["lora"], cfg["head_dropout"])
            state = torch.load(weights_path, map_location="cpu", weights_only=True)
            missing, unexpected = net.load_state_dict(state, strict=False)
            if unexpected:
                raise RuntimeError(f"weights do not match the model: unexpected keys {unexpected[:3]}")
            bad_missing = [k for k in missing if "lora_" in k or k.startswith("head.")]
            if bad_missing:
                raise RuntimeError(f"weights do not match the model: missing keys {bad_missing[:3]}")
            net.backbone = net.backbone.merge_and_unload()
            net.eval().to(self.device)
            self.cfg = cfg
            self.mean = np.array(cfg["mean"], dtype=np.float32)
            self.std = np.array(cfg["std"], dtype=np.float32)
            if self.crops is None:
                self.crops = int(cfg.get("infer_crops", 5)) if self.device.type == "cuda" else 1
            h = hashlib.sha256()
            with open(weights_path, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            self._version = f"imageauth-dinov3l-{h.hexdigest()[:8]}"
            self.net = net
            self._error = None
            return True
        except Exception as e:
            self.net = None
            self._error = f"{type(e).__name__}: {e}"
            return False

    def is_available(self):
        return self.net is not None

    def version(self):
        return self._version

    def last_error(self):
        return self._error

    def _open(self, image):
        if isinstance(image, (bytes, bytearray)):
            img = Image.open(io.BytesIO(image))
        elif isinstance(image, str):
            img = Image.open(image)
        elif isinstance(image, Image.Image):
            img = image
        else:
            raise ValueError("image must be bytes, a file path or a PIL image")
        w, h = img.size
        if w * h > MAX_PIXELS:
            raise ValueError(f"image too large ({w}x{h})")
        if min(w, h) < MIN_SIDE:
            raise ValueError(f"image too small ({w}x{h}); at least {MIN_SIDE}px per side is needed")
        return img

    def band(self, p):
        b = self.cfg.get("bands") or {}
        hi = b.get("likely_ai_from", self.cfg["threshold"])
        lo = b.get("likely_real_below", self.cfg["threshold"])
        if p >= hi:
            return "Likely AI"
        if p < lo:
            return "Likely real"
        return "Uncertain"

    @torch.no_grad()
    def predict(self, image):
        if self.net is None:
            raise RuntimeError(f"model not loaded: {self._error}")
        t0 = time.time()
        img = self._open(image)
        meta = read_metadata(img)
        img = img.convert("RGB")
        w, h = img.size
        s = round16(min(self.cfg["img_size"], w, h))
        views = [square_crop(img, s, at=pos) for pos in crop_positions(w, h, s, self.crops)]
        views += [v.transpose(Image.FLIP_LEFT_RIGHT) for v in views]
        x = torch.stack([to_tensor(v, self.mean, self.std) for v in views]).to(self.device)
        with self._lock:
            if self.device.type == "cuda":
                with torch.autocast(device_type="cuda", dtype=torch.float16):
                    z = self.net(x).float().cpu().numpy()
            else:
                z = self.net(x).float().cpu().numpy()
        p = float(sigmoid_np(z.mean() / self.cfg["temperature"]))
        warnings = []
        if min(w, h) < self.cfg["img_size"]:
            warnings.append("small_image")
        q = meta.get("jpeg_quality")
        if q is not None and q < 70:
            warnings.append("heavily_compressed")
        return {
            "band": self.band(p),
            "label": "ai-generated" if p >= self.cfg["threshold"] else "real",
            "p_ai": round(p, 4),
            "threshold": round(float(self.cfg["threshold"]), 4),
            "warnings": warnings,
            "metadata": meta,
            "views": len(views),
            "latency_ms": int((time.time() - t0) * 1000),
            "model_version": self._version,
        }
