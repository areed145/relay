"""Makes a scan of a PDF, as an office copier does: a little askew, blurred, gray and speckled, with no text left in it.

For a synthetic site's ``documents/make.py``. Whoever changes one needs ``pip install pypdfium2 pillow numpy``. The same script
gives the same bytes with the same versions of those.
"""

from __future__ import annotations

import io
from pathlib import Path
from time import gmtime

import numpy as np
import pypdfium2
from PIL import Image, ImageFilter

THEN = gmtime(1764547200)  # December 1, 2025


def scan(path: Path, turn: float = 0.7, dpi: int = 200) -> None:
    """Put a scan in place of a PDF."""
    pages, chance = [], np.random.default_rng(7)
    for page in pypdfium2.PdfDocument(path.read_bytes()):
        im = page.render(scale=dpi / 72).to_pil().convert("L")
        im = im.rotate(turn, Image.Resampling.BICUBIC, fillcolor=255).filter(ImageFilter.GaussianBlur(0.7))
        gray = 250 - (255 - np.asarray(im).astype(float)) * 0.85
        gray += chance.normal(0, 5, gray.shape) - np.linspace(0, 14, gray.shape[1])
        jpeg = io.BytesIO()
        Image.fromarray(gray.clip(0, 255).astype("uint8")).save(jpeg, "JPEG", quality=55)
        pages.append(Image.open(jpeg))
    more = {"creationDate": THEN, "modDate": THEN, "producer": "Copier"}
    pages[0].save(path, "PDF", save_all=True, append_images=pages[1:], resolution=dpi, **more)
