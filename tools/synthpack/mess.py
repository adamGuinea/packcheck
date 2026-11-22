"""Make the synthetic pack messy, like a real supplier's pack (#8).

Applied by build.py after the digital documents are built:

- scans:  a PDF re-made as an image-only "print and scan": grey, slightly
          rotated, grainy, with toner specks and an edge shadow. No text
          layer, so its text is only reachable through OCR.
- photos: a page photographed on a desk with a phone, saved as a JPEG:
          perspective tilt, uneven light, warm cast. Added alongside the
          original, as a duplicate.
- copies: a byte-identical duplicate under another name.

Every effect is seeded from the file name, so rebuilds are reproducible.
"""

from __future__ import annotations

import hashlib
import random
import shutil
import time
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageOps

FIXED = time.gmtime(1767225600)  # 2026-01-01: fixed PDF metadata date, so outputs are reproducible


def _rng(name: str) -> random.Random:
    return random.Random(int(hashlib.sha256(name.encode()).hexdigest()[:16], 16))


def render_pages(pdf: Path, dpi: int) -> list[Image.Image]:
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(pdf))
    try:
        return [page.render(scale=dpi / 72).to_pil().convert("RGB") for page in doc]
    finally:
        doc.close()


def _noise(size: tuple[int, int], sigma: float, rng: random.Random) -> Image.Image:
    """Grey noise centred on 128, seeded."""
    w, h = size
    small = Image.new("L", (max(1, w // 2), max(1, h // 2)))
    small.putdata([max(0, min(255, int(rng.gauss(128, sigma)))) for _ in range(small.width * small.height)])
    return small.resize(size, Image.Resampling.BILINEAR)


def scan_page(page: Image.Image, rng: random.Random, rotate: float, darkness: float) -> Image.Image:
    img = ImageOps.grayscale(page)
    # Toner and scanner response: lift the paper a little off pure white, deepen the ink.
    img = ImageEnhance.Contrast(img).enhance(1.15 + darkness)
    img = img.point(lambda v: int(18 + v * (225 - 18 - darkness * 60) / 255))
    # Slight misfeed: rotation plus a touch of horizontal shift, on a scanner-bed grey.
    img = img.rotate(
        rotate,
        resample=Image.Resampling.BICUBIC,
        expand=False,
        fillcolor=232,
        translate=(rng.randint(-12, 12), rng.randint(-8, 8)),
    )
    # Grain.
    img = ImageChops.add(img, _noise(img.size, 9 + darkness * 20, rng), scale=1.0, offset=-128)
    # Toner specks.
    draw = ImageDraw.Draw(img)
    for _ in range(rng.randint(40, 120)):
        x, y, r = rng.randrange(img.width), rng.randrange(img.height), rng.choice((1, 1, 1, 2))
        draw.ellipse((x, y, x + r, y + r), fill=rng.randint(40, 120))
    # Shadow along the edge where the page lifted off the glass.
    shadow = Image.linear_gradient("L").rotate(90, expand=True).resize((img.width // 18, img.height))
    shadow = shadow.point(lambda v: int(255 - (255 - v) * 0.35))
    edge = Image.new("L", img.size, 255)
    edge.paste(shadow, (0, 0))
    img = ImageChops.multiply(img, edge)
    return img.filter(ImageFilter.GaussianBlur(0.6))


def scan_pdf(src: Path, out: Path, rotate: float, darkness: float = 0.0, dpi: int = 150) -> None:
    rng = _rng(out.name)
    pages = []
    for n, page in enumerate(render_pages(src, dpi)):
        jitter = rng.uniform(-0.4, 0.4) if n else 0.0
        pages.append(scan_page(page, rng, rotate + jitter, darkness))
    pages[0].save(
        out,
        "PDF",
        save_all=True,
        append_images=pages[1:],
        resolution=dpi,
        title="",
        author="",
        creator="Sample MFP scanner",
        producer="Sample MFP scanner",
        creationDate=FIXED,
        modDate=FIXED,
    )


def photo_page(src: Path, page_no: int, out: Path, tilt: float) -> None:
    rng = _rng(out.name)
    page = render_pages(src, 110)[page_no - 1]
    pw, ph = page.size
    # Desk: warm brown, grainy.
    bw, bh = int(pw * 1.35), int(ph * 1.3)
    desk = Image.new("RGB", (bw, bh), (118, 92, 66))
    grain = _noise((bw, bh), 14, rng)
    desk = Image.composite(desk, Image.new("RGB", (bw, bh), (96, 72, 50)), grain)
    # Page placed slightly off centre and rotated in plane.
    paper = page.rotate(tilt, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=(0, 0, 0))
    mask = Image.new("L", page.size, 255).rotate(tilt, resample=Image.Resampling.BICUBIC, expand=True)
    x = (bw - paper.width) // 2 + rng.randint(-20, 20)
    y = (bh - paper.height) // 2 + rng.randint(-20, 20)
    desk.paste(paper, (x, y), mask)
    # Perspective: phone held a little below and to one side of the page.
    d = int(bw * 0.06)
    quad = (
        rng.randint(0, d),
        rng.randint(0, d),
        rng.randint(0, d // 3),
        bh - rng.randint(0, d),
        bw - rng.randint(0, d // 3),
        bh - rng.randint(0, d),
        bw - rng.randint(0, d),
        rng.randint(0, d),
    )
    img = desk.transform((bw, bh), Image.Transform.QUAD, quad, resample=Image.Resampling.BICUBIC)
    # Uneven light: brighter towards one corner, warm cast, soft focus.
    light = Image.radial_gradient("L").resize((bw * 2, bh * 2))
    ox, oy = rng.randint(0, bw), rng.randint(0, bh)
    light = light.crop((ox, oy, ox + bw, oy + bh)).point(lambda v: int(255 - v * 0.45))
    img = ImageChops.multiply(img, Image.merge("RGB", (light, light, light)))
    r, g, b = img.split()
    img = Image.merge("RGB", (r.point(lambda v: min(255, int(v * 1.04))), g, b.point(lambda v: int(v * 0.9))))
    img = img.filter(ImageFilter.GaussianBlur(0.8))
    img.save(out, "JPEG", quality=82, optimize=True)


def copy_file(src: Path, out: Path) -> None:
    shutil.copyfile(src, out)
