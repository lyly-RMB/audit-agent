"""Load one material page as pixels + a content hash.

Nothing here knows a rule. The hash is the identity used by every downstream
cache key (B-BUILD-03: the cache must never swap materials between versions).
"""

import hashlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

SUPPORTED_IMAGE = ("image/png", "image/jpeg")


class MaterialError(RuntimeError):
    """Material cannot be read at all -> unit execution_status=error."""

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


@dataclass
class ImageFacts:
    sha256: str
    width: int
    height: int
    rgb: np.ndarray      # HxWx3 uint8
    gray: np.ndarray     # HxW uint8

    def norm_bbox(self, pixels) -> list:
        x1, y1, x2, y2 = (float(v) for v in pixels)
        w, h = self.width, self.height
        return [round(max(0.0, x1 / w), 6), round(max(0.0, y1 / h), 6),
                round(min(1.0, x2 / w), 6), round(min(1.0, y2 / h), 6)]


def load_image(path: Path, media_type: str, page_index: int = 1) -> ImageFacts:
    path = Path(path)
    if not path.exists():
        raise MaterialError("material_missing", f"material file not found: {path.name}")
    if media_type not in SUPPORTED_IMAGE + ("application/pdf",):
        raise MaterialError("unsupported_media_type", f"media_type={media_type}")
    if media_type == "application/pdf":
        return _load_pdf_page(path, page_index)
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise MaterialError("material_read_failed", str(exc)) from exc
    sha = hashlib.sha256(data).hexdigest()
    try:
        with Image.open(path) as img:
            rgb = np.asarray(img.convert("RGB"), dtype=np.uint8)
    except Exception as exc:  # truncated/corrupt image
        raise MaterialError("material_decode_failed", f"{path.name}: {exc}") from exc
    return _facts(sha, rgb)


def _load_pdf_page(path: Path, page_index: int) -> ImageFacts:
    try:
        import pypdfium2 as pdfium
    except ImportError as exc:
        raise MaterialError(
            "pdf_engine_unavailable",
            "PDF materials need pypdfium2; install it or submit images for this rule") from exc
    data = path.read_bytes()
    sha = hashlib.sha256(data).hexdigest() + f":p{page_index}"
    try:
        pdf = pdfium.PdfDocument(data)
        page = pdf[page_index - 1]
        bitmap = page.render(scale=2.0)
        rgb = np.asarray(bitmap.to_pil().convert("RGB"), dtype=np.uint8)
    except Exception as exc:
        raise MaterialError("material_decode_failed", f"{path.name} p{page_index}: {exc}") from exc
    return _facts(sha, rgb)


def _facts(sha: str, rgb: np.ndarray) -> ImageFacts:
    gray = np.asarray(Image.fromarray(rgb).convert("L"), dtype=np.uint8)
    return ImageFacts(sha256=sha, width=rgb.shape[1], height=rgb.shape[0], rgb=rgb, gray=gray)


def image_sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
