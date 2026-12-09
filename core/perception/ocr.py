"""OCR adapter (RapidOCR / PP-OCR ONNX, fully offline).

Output is cache-backed raw lines: `{text, bbox_px, score}` in reading order.
The cache key is (image_sha256, adapter version, engine version) — rule versions
are deliberately absent because facts are shared between rule versions; the
version-scoped cache lives at the decision layer (see core/decision_cache.py).
"""

import hashlib
import json
import threading
from dataclasses import dataclass
from pathlib import Path

from core import files
from core.perception.image import ImageFacts

ADAPTER_VERSION = "ocr-rapidocr-1.0"
MIN_SCORE = 0.35  # below this a line is treated as unreadable noise


@dataclass
class OcrLine:
    text: str
    bbox_px: list
    score: float

    def as_dict(self) -> dict:
        # exact floats on purpose: a cache hit must reproduce the first run bit for bit
        return {"text": self.text, "bbox_px": list(self.bbox_px), "score": self.score}


_lock = threading.Lock()
_engine = None


def _get_engine():
    global _engine
    with _lock:
        if _engine is None:
            from rapidocr_onnxruntime import RapidOCR
            _engine = RapidOCR()
        return _engine


def _engine_version() -> str:
    try:
        import rapidocr_onnxruntime as pkg
        return getattr(pkg, "__version__", "unknown")
    except ImportError:
        return "missing"


def _cache_path(cache_dir: Path, image_sha: str) -> Path:
    key = hashlib.sha256(
        f"{image_sha}|{ADAPTER_VERSION}|{_engine_version()}".encode("utf-8")).hexdigest()[:32]
    return cache_dir / "ocr" / f"{key}.json"


def ocr_lines(image: ImageFacts, cache_dir: Path = None) -> list:
    if cache_dir is not None:
        path = _cache_path(Path(cache_dir), image.sha256)
        if path.exists():
            data = files.read_json(path)
            return [OcrLine(line["text"], line["bbox_px"], line["score"]) for line in data["lines"]]
    result, _elapsed = _get_engine()(image.rgb)
    lines = []
    for box, text, score in (result or []):
        xs = [float(p[0]) for p in box]
        ys = [float(p[1]) for p in box]
        lines.append(OcrLine(text=str(text), bbox_px=[min(xs), min(ys), max(xs), max(ys)],
                             score=float(score)))
    if cache_dir is not None:
        path = _cache_path(Path(cache_dir), image.sha256)
        files.write_json(path, {"adapter": ADAPTER_VERSION, "engine_version": _engine_version(),
                                "image_sha256": image.sha256,
                                "lines": [line.as_dict() for line in lines]})
    return lines
