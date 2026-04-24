from __future__ import annotations

from io import BytesIO
import re
from typing import Optional

try:
    from PIL import Image, ImageFilter, ImageOps
    import pytesseract
except ImportError:
    Image = None
    ImageFilter = None
    ImageOps = None
    pytesseract = None

OCR_AVAILABLE = Image is not None and pytesseract is not None
_OCR_TOKEN_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9]{3,}")
_OCR_LETTER_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]")


def _ocr_score(text: str) -> int:
    cleaned = (text or "").strip()
    if not cleaned:
        return 0
    tokens = _OCR_TOKEN_RE.findall(cleaned)
    letters = len(_OCR_LETTER_RE.findall(cleaned))
    if letters == 0:
        return 0
    non_word = len(re.findall(r"[^A-Za-zÀ-ÖØ-öø-ÿ0-9\s]", cleaned))
    return letters + (len(tokens) * 18) - (non_word * 2)


def _prepare_variants(img: Image.Image) -> list[Image.Image]:
    base = ImageOps.exif_transpose(img).convert("L")
    if max(base.size) < 1400:
        scale = 2
        base = base.resize((base.width * scale, base.height * scale))
    base = ImageOps.autocontrast(base)
    regions = [base]
    if base.height >= 240:
        regions.extend(
            [
                base.crop((0, 0, base.width, max(120, int(base.height * 0.45)))),
                base.crop(
                    (
                        0,
                        max(0, int(base.height * 0.2)),
                        base.width,
                        min(base.height, max(int(base.height * 0.8), int(base.height * 0.2) + 120)),
                    )
                ),
                base.crop((0, max(0, int(base.height * 0.55)), base.width, base.height)),
            ]
        )
    variants: list[Image.Image] = []
    for region in regions:
        prepared = ImageOps.autocontrast(region)
        sharpened = prepared.filter(ImageFilter.SHARPEN)
        median = sharpened.filter(ImageFilter.MedianFilter(size=3))
        binary = median.point(lambda value: 255 if value > 170 else 0)
        adaptive = median.point(lambda value: 255 if value > 145 else 0)
        variants.extend([sharpened, median, binary, adaptive])
    return variants


def extract_ocr_text(image_bytes: bytes) -> Optional[str]:
    if not image_bytes:
        return None
    if not OCR_AVAILABLE:
        return None
    try:
        with Image.open(BytesIO(image_bytes)) as img:
            best_text = ""
            best_score = 0
            for variant in _prepare_variants(img):
                for config in ("--psm 6", "--psm 11"):
                    text = pytesseract.image_to_string(variant, config=config)
                    cleaned = text.strip()
                    score = _ocr_score(cleaned)
                    if score > best_score:
                        best_score = score
                        best_text = cleaned
        return best_text if best_text else None
    except Exception:
        return None
