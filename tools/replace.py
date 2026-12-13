"""Bulletproof patcher for build_book_contents.py and build_book_cover.py.

Usage:
    python replace.py          # patches both scripts safely (creates .py.bak backups)
    python replace.py --run    # patches both scripts AND builds both final PDFs
"""
from __future__ import annotations

import argparse
from pathlib import Path
import py_compile
import re
import subprocess
import sys


NEW_BUILD_BOOK_COVER = r'''"""Build the print-ready full-wrap book cover (Back + Spine + Front + Bleed) with ReportLab.

Usage:
    python tools/build_book_cover.py
    python tools/build_book_cover.py --spine-mm 39.2      # optional override if printer specifies exact spine
    python tools/build_book_cover.py --pages 650          # optional page count override
    python tools/build_book_cover.py --paper kdp_cream    # safe_harbor (default), kdp_cream, kdp_white, my_cream_80, my_white_80

Output:
    book/dist/Outriding-the-Map_cover_wrap.pdf
"""
from __future__ import annotations

import argparse
import math
import re
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import inch
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as _canvas

if __package__:
    from .back_cover import draw_standalone_back_cover
    from .build_book_contents import (
        ARABIC, BODY, BOLD, CREAM, FONT_DIR, INK, ITALIC, MUTED, PAGE_H,
        PAGE_W, TOMATO, _bidi_line, _reshape_arabic, cream_page,
    )
else:
    from back_cover import draw_standalone_back_cover
    from build_book_contents import (
        ARABIC, BODY, BOLD, CREAM, FONT_DIR, INK, ITALIC, MUTED, PAGE_H,
        PAGE_W, TOMATO, _bidi_line, _reshape_arabic, cream_page,
    )

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "book" / "dist"
DIST.mkdir(parents=True, exist_ok=True)
CONTENTS_PDF = DIST / "Outriding-the-Map_contents.pdf"
PORTRAIT = ROOT / "Confident Blond Schoolboy Portrait.png"

# Safe Harbor global print tolerances:
# - 0.125 inch (3.175 mm) bleed satisfies BOTH US/POD (0.125") and MY/UK/EU (>= 3.0 mm).
# - 0.0595 mm/page + 0.50 mm cover/glue allowance sits dead-center across MY 80gsm white,
#   KDP White, Ingram Cream, KDP Cream, and UK/MY bulky cream at 600-699 pages.
SAFE_HARBOR_BLEED_MM = 0.125 * inch / mm  # 3.175 mm
FALLBACK_PAGE_COUNT = 650
MIN_TEXT_SPINE_MM = 7.0  # Global printers disallow spine text under ~6.5-7 mm

PAPER_PRESETS: dict[str, tuple[float, float]] = {
    # preset_name: (mm_per_page, cover_and_glue_allowance_mm)
    "safe_harbor": (0.0595, 0.50),
    "kdp_cream":   (0.0635, 0.00),
    "kdp_white":   (0.0572, 0.00),
    "my_cream_80": (0.0675, 0.60),
    "my_white_80": (0.0515, 0.60),
}


def register_arabic_display() -> str:
    """A calligraphic Arabic face for the cover, falling back to the body font."""
    for filename in ("tradbdo.ttf", "trado.ttf", "arabtype.ttf", "majalla.ttf"):
        path = FONT_DIR / filename
        if path.exists():
            pdfmetrics.registerFont(TTFont("ArabicDisplay", str(path)))
            return "ArabicDisplay"
    return ARABIC


ARABIC_DISPLAY = register_arabic_display()


def _arabic_centered(c: _canvas.Canvas, text: str, x: float, y: float,
                     size: float, font: str | None = None, color=INK) -> None:
    c.setFont(font or ARABIC_DISPLAY, size)
    c.setFillColor(color)
    c.drawCentredString(x, y, _bidi_line(_reshape_arabic(text)))


def detect_interior_page_count(pdf_path: Path) -> tuple[int, str]:
    """Read exact page count from the built interior PDF, zero-dependency fallback."""
    if not pdf_path.exists():
        return FALLBACK_PAGE_COUNT, f"fallback ({pdf_path.name} not found yet)"

    for lib_name in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(lib_name)
            reader = mod.PdfReader(str(pdf_path))
            count = len(reader.pages)
            if count > 0:
                if count % 2 == 1:
                    count += 1
                return count, f"{pdf_path.name} via {lib_name}"
        except Exception:
            pass

    try:
        import fitz  # type: ignore
        with fitz.open(str(pdf_path)) as doc:
            count = len(doc)
            if count > 0:
                if count % 2 == 1:
                    count += 1
                return count, f"{pdf_path.name} via PyMuPDF"
    except Exception:
        pass

    data = pdf_path.read_bytes()
    counts: list[int] = []
    for pat in (
        rb"<<(?:(?!>>).)*?/Type\s*/Pages\b(?:(?!>>).)*?/Count\s+(\d+)",
        rb"<<(?:(?!>>).)*?/Count\s+(\d+)(?:(?!>>).)*?/Type\s*/Pages\b",
    ):
        for m in re.finditer(pat, data, re.S):
            counts.append(int(m.group(1)))

    if counts:
        count = max(counts)
    else:
        count = len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", data))

    if count <= 0:
        return FALLBACK_PAGE_COUNT, f"fallback (could not parse {pdf_path.name})"
    if count % 2 == 1:
        count += 1
    return count, f"{pdf_path.name} (auto-detected)"


def calculate_spine_mm(pages: int, preset: str = "safe_harbor") -> float:
    mm_per_page, allowance = PAPER_PRESETS.get(preset, PAPER_PRESETS["safe_harbor"])
    return round(pages * mm_per_page + allowance, 2)


def draw_soccer_ball(c: _canvas.Canvas, cx: float, cy: float, r: float) -> None:
    """3D soccer ball rendered 100% opaque (zero PDF alpha / ExtGState)."""
    def _norm(v: tuple[float, float, float]) -> tuple[float, float, float]:
        l = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) or 1.0
        return (v[0] / l, v[1] / l, v[2] / l)

    def _dot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
        return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]

    def _cross(
        a: tuple[float, float, float], b: tuple[float, float, float]
    ) -> tuple[float, float, float]:
        return (
            a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0],
        )

    phi = (1.0 + math.sqrt(5.0)) / 2.0
    a0 = math.atan2(1.0, phi)
    ca0, sa0 = math.cos(a0), math.sin(a0)
    rx, ry = -0.15, -0.20
    crx, srx = math.cos(rx), math.sin(rx)
    cry, sry = math.cos(ry), math.sin(ry)

    def _rot(v: tuple[float, float, float]) -> tuple[float, float, float]:
        x1 = -v[0]
        y1 = -(v[1] * ca0 - v[2] * sa0)
        z1 = v[1] * sa0 + v[2] * ca0
        y2 = y1 * crx - z1 * srx
        z2 = y1 * srx + z1 * crx
        x3 = x1 * cry + z2 * sry
        z3 = -x1 * sry + z2 * cry
        return _norm((x3, y2, z3))

    raw_ico = [
        (0.0, 1.0, phi), (0.0, -1.0, phi), (0.0, 1.0, -phi), (0.0, -1.0, -phi),
        (1.0, phi, 0.0), (-1.0, phi, 0.0), (1.0, -phi, 0.0), (-1.0, -phi, 0.0),
        (phi, 0.0, 1.0), (-phi, 0.0, 1.0), (phi, 0.0, -1.0), (-phi, 0.0, -1.0),
    ]
    ico = [_rot(_norm(p)) for p in raw_ico]

    nbrs: list[list[int]] = []
    for i in range(12):
        vi = ico[i]
        adj = [j for j in range(12) if j != i and _dot(vi, ico[j]) > 0.4]
        ref = (1.0, 0.0, 0.0) if abs(vi[0]) < 0.9 else (0.0, 1.0, 0.0)
        u = _norm(_cross(ref, vi))
        w = _cross(vi, u)
        adj.sort(key=lambda j: math.atan2(_dot(ico[j], w), _dot(ico[j], u)))
        nbrs.append(adj)

    seam_paths: list[list[tuple[float, float]]] = []
    for i in range(12):
        vi = ico[i]
        for j in nbrs[i]:
            if i >= j:
                continue
            vj = ico[j]
            s0 = _norm((2.0 * vi[0] + vj[0], 2.0 * vi[1] + vj[1], 2.0 * vi[2] + vj[2]))
            s1 = _norm((vi[0] + 2.0 * vj[0], vi[1] + 2.0 * vj[1], vi[2] + 2.0 * vj[2]))
            steps = 10
            pts3d = [
                _norm((
                    (1.0 - s / steps) * s0[0] + (s / steps) * s1[0],
                    (1.0 - s / steps) * s0[1] + (s / steps) * s1[1],
                    (1.0 - s / steps) * s0[2] + (s / steps) * s1[2],
                ))
                for s in range(steps + 1)
            ]
            vis: list[tuple[float, float]] = []
            for k in range(steps):
                p1, p2 = pts3d[k], pts3d[k + 1]
                if p1[2] < 0.0 and p2[2] < 0.0:
                    continue
                if p1[2] < 0.0:
                    t = p1[2] / (p1[2] - p2[2])
                    hx, hy = p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1])
                    hl = math.hypot(hx, hy) or 1.0
                    vis.append((cx + r * (hx / hl), cy + r * (hy / hl)))
                    vis.append((cx + r * p2[0], cy + r * p2[1]))
                elif p2[2] < 0.0:
                    if not vis:
                        vis.append((cx + r * p1[0], cy + r * p1[1]))
                    t = p1[2] / (p1[2] - p2[2])
                    hx, hy = p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1])
                    hl = math.hypot(hx, hy) or 1.0
                    vis.append((cx + r * (hx / hl), cy + r * (hy / hl)))
                else:
                    if not vis:
                        vis.append((cx + r * p1[0], cy + r * p1[1]))
                    vis.append((cx + r * p2[0], cy + r * p2[1]))
            if len(vis) >= 2:
                seam_paths.append(vis)

    base = len(c.state_stack)
    c.saveState()  # save #1: caller state
    c.setFillColor(colors.white)
    c.circle(cx, cy, r, stroke=0, fill=1)

    c.saveState()  # save #2: clip interior
    clip = c.beginPath()
    clip.circle(cx, cy, r - 0.3)
    c.clipPath(clip, stroke=0, fill=0)

    c.setFillColor(colors.HexColor("#DCE3EC"))
    c.circle(cx, cy, r, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.circle(cx - r * 0.14, cy + r * 0.14, r * 0.98, stroke=0, fill=1)

    # Opaque 3D rim shade before pentagons (safe for PDF/X-1a and all press RIPs).
    c.setStrokeColor(colors.HexColor("#CDD6E2"))
    c.setLineWidth(r * 0.24)
    c.setLineCap(1)
    sr = r * 0.95
    c.arc(cx - sr, cy - sr, cx + sr, cy + sr, startAng=-135, extent=175)

    groove = colors.HexColor("#94A3B8")
    for stroke_col, width in (
        (groove, max(1.1, r * 0.036)),
        (INK, max(0.55, r * 0.017)),
    ):
        c.setStrokeColor(stroke_col)
        c.setLineWidth(width)
        c.setLineCap(1)
        c.setLineJoin(1)
        for vis in seam_paths:
            sp = c.beginPath()
            sp.moveTo(vis[0][0], vis[0][1])
            for vx, vy in vis[1:]:
                sp.lineTo(vx, vy)
            c.drawPath(sp, stroke=1, fill=0)

    pentagon_paths = []
    for i in range(12):
        vi = ico[i]
        corners = [
            _norm((2.0 * vi[0] + ico[j][0], 2.0 * vi[1] + ico[j][1], 2.0 * vi[2] + ico[j][2]))
            for j in nbrs[i]
        ]
        poly3d = []
        steps = 10
        for k in range(5):
            c0, c1 = corners[k], corners[(k + 1) % 5]
            for s in range(steps):
                t = s / steps
                poly3d.append(_norm((
                    (1.0 - t) * c0[0] + t * c1[0],
                    (1.0 - t) * c0[1] + t * c1[1],
                    (1.0 - t) * c0[2] + t * c1[2],
                )))

        clipped = []
        n_pts = len(poly3d)
        for idx in range(n_pts):
            p1 = poly3d[idx]
            p2 = poly3d[(idx + 1) % n_pts]
            in1, in2 = p1[2] >= 0.0, p2[2] >= 0.0
            if in1 and in2:
                clipped.append(p2)
            elif in1 and not in2:
                t = p1[2] / (p1[2] - p2[2])
                hx, hy = p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1])
                hl = math.hypot(hx, hy) or 1.0
                clipped.append((hx / hl, hy / hl, 0.0))
            elif (not in1) and in2:
                t = p1[2] / (p1[2] - p2[2])
                hx, hy = p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1])
                hl = math.hypot(hx, hy) or 1.0
                clipped.append((hx / hl, hy / hl, 0.0))
                clipped.append(p2)
        if len(clipped) < 3:
            continue

        final_2d = []
        m_pts = len(clipped)
        for idx in range(m_pts):
            p1 = clipped[idx]
            p2 = clipped[(idx + 1) % m_pts]
            final_2d.append((cx + r * p1[0], cy + r * p1[1]))
            if p1[2] == 0.0 and p2[2] == 0.0:
                a1 = math.atan2(p1[1], p1[0])
                a2 = math.atan2(p2[1], p2[0])
                da = (a2 - a1 + math.pi) % (2.0 * math.pi) - math.pi
                if abs(da) > 1e-4:
                    for arc_step in range(1, 5):
                        aa = a1 + da * (arc_step / 5.0)
                        final_2d.append((cx + r * 1.03 * math.cos(aa), cy + r * 1.03 * math.sin(aa)))

        path = c.beginPath()
        path.moveTo(final_2d[0][0], final_2d[0][1])
        for px, py in final_2d[1:]:
            path.lineTo(px, py)
        path.close()
        pentagon_paths.append(path)

        c.setStrokeColor(groove)
        c.setLineWidth(max(0.8, r * 0.024))
        c.setLineJoin(1)
        c.drawPath(path, stroke=1, fill=0)
        c.setFillColor(INK)
        c.drawPath(path, stroke=0, fill=1)

    # Opaque upper-left leather sheen over pentagons (zero live alpha).
    hx, hy = cx - r * 0.26, cy + r * 0.28
    th = math.radians(42.0)
    cth, sth = math.cos(th), math.sin(th)
    erx, ery = r * 0.32, r * 0.15
    ep = c.beginPath()
    for s in range(24):
        ang = 2.0 * math.pi * s / 24.0
        lx, ly = erx * math.cos(ang), ery * math.sin(ang)
        px = hx + lx * cth - ly * sth
        py = hy + lx * sth + ly * cth
        if s == 0:
            ep.moveTo(px, py)
        else:
            ep.lineTo(px, py)
    ep.close()
    c.saveState()
    c.clipPath(ep, stroke=0, fill=0)
    c.setFillColor(colors.HexColor("#445069"))
    for path in pentagon_paths:
        c.drawPath(path, stroke=0, fill=1)
    c.restoreState()

    if len(c.state_stack) > base:
        c.restoreState()  # restore #2: end clip

    c.setStrokeColor(INK)
    c.setLineWidth(max(0.9, r * 0.042))
    c.circle(cx, cy, r, stroke=1, fill=0)
    while len(c.state_stack) > base:
        c.restoreState()  # restore #1: caller state


def draw_compass(c: _canvas.Canvas, cx: float, cy: float, r: float) -> None:
    c.saveState()
    c.setStrokeColor(INK)
    c.setLineWidth(max(0.65, r * 0.048))
    c.circle(cx, cy, r, stroke=1, fill=0)
    for k in range(8):
        ang = math.pi / 2 - k * math.pi / 4
        long = r * (0.94 if k % 2 == 0 else 0.58)
        half = r * (0.15 if k % 2 == 0 else 0.10)
        tip = (cx + long * math.cos(ang), cy + long * math.sin(ang))
        side = ang + math.pi / 2
        c.setFillColor(INK if k % 2 == 0 else MUTED)
        p = c.beginPath()
        p.moveTo(*tip)
        p.lineTo(cx + half * math.cos(side), cy + half * math.sin(side))
        p.lineTo(cx, cy)
        p.lineTo(cx - half * math.cos(side), cy - half * math.sin(side))
        p.close()
        c.drawPath(p, stroke=0, fill=1)
    c.setFillColor(TOMATO)
    p = c.beginPath()
    p.moveTo(cx, cy + r * 0.94)
    p.lineTo(cx + r * 0.13, cy)
    p.lineTo(cx, cy - r * 0.42)
    p.lineTo(cx - r * 0.13, cy)
    p.close()
    c.drawPath(p, stroke=0, fill=1)
    c.setFillColor(CREAM)
    c.circle(cx, cy, max(0.85, r * 0.055), stroke=0, fill=1)
    c.restoreState()


def _draw_spine_sparkle(c: _canvas.Canvas, cx: float, cy: float, r: float, col) -> None:
    """Crisp 4-point star separator matching the interior ornaments."""
    c.saveState()
    c.setFillColor(col)
    p = c.beginPath()
    p.moveTo(cx, cy + r)
    p.lineTo(cx + r * 0.24, cy + r * 0.24)
    p.lineTo(cx + r, cy)
    p.lineTo(cx + r * 0.24, cy - r * 0.24)
    p.lineTo(cx, cy - r)
    p.lineTo(cx - r * 0.24, cy - r * 0.24)
    p.lineTo(cx - r, cy)
    p.lineTo(cx - r * 0.24, cy + r * 0.24)
    p.close()
    c.drawPath(p, stroke=0, fill=1)
    c.restoreState()


def _portrait_image():
    """Portrait trimmed and flattened onto opaque #FBF5E6 CREAM RGB (zero PDF SMask)."""
    from io import BytesIO

    from PIL import Image
    from reportlab.lib.utils import ImageReader

    im = Image.open(PORTRAIT)
    if im.mode != "RGBA":
        im = im.convert("RGBA")
    alpha = im.getchannel("A").point(lambda v: 255 if v > 32 else 0)
    box = alpha.getbbox()
    if box:
        margin = 12
        left = max(0, box[0] - margin)
        right = min(im.size[0], box[2] + margin)
        im = im.crop((left, 0, right, im.size[1]))

    # Composite onto exact CREAM (#FBF5E6 -> 251, 245, 230) opaque RGB so
    # strict PDF/X-1a and older press RIPs never hit transparency artifacts.
    bg = Image.new("RGBA", im.size, (251, 245, 230, 255))
    flat = Image.alpha_composite(bg, im).convert("RGB")
    buf = BytesIO()
    flat.save(buf, format="PNG")
    buf.seek(0)
    return ImageReader(buf)


def draw_cover_portrait(c: _canvas.Canvas, cx: float, cy: float, h: float) -> float:
    """The cover plate: opaque portrait matted and ruled; returns effective DPI."""
    img = _portrait_image()
    iw, ih = img.getSize()
    w = h * iw / float(ih)
    x, y = cx - w / 2.0, cy - h / 2.0
    mat = 10.0 * (h / (2.7 * inch))
    gap = 4.0 * (h / (2.7 * inch))

    c.saveState()
    c.setFillColor(CREAM)
    c.rect(x - mat - gap, y - mat - gap, w + 2 * (mat + gap), h + 2 * (mat + gap),
           stroke=0, fill=1)
    c.drawImage(img, x, y, width=w, height=h)
    c.setStrokeColor(INK)
    c.setLineWidth(0.5)
    c.rect(x - mat, y - mat, w + 2 * mat, h + 2 * mat, stroke=1, fill=0)
    c.setLineWidth(1.2)
    c.rect(x - mat - gap, y - mat - gap, w + 2 * (mat + gap), h + 2 * (mat + gap),
           stroke=1, fill=0)
    c.restoreState()
    return ih / (h / inch)


def front_cover(c: _canvas.Canvas) -> float:
    """Front cover in local [0..PAGE_W, 0..PAGE_H], scaled cleanly to any trim size."""
    cream_page(c)
    c.saveState()

    sx = PAGE_W / (6.0 * inch)
    sy = PAGE_H / (9.0 * inch)
    s = min(sx, sy)

    # Title block, top.
    c.setFillColor(INK)
    c.setFont(BOLD, 33 * s)
    c.drawCentredString(PAGE_W / 2, 7.62 * inch * sy, "OUTRIDING")
    c.drawCentredString(PAGE_W / 2, 7.14 * inch * sy, "THE MAP")
    c.setFont(BODY, 19 * s)
    c.drawCentredString(PAGE_W / 2, 6.58 * inch * sy, "London to Kuala Lumpur")
    c.setFont(BOLD, 14.5 * s)
    c.drawCentredString(PAGE_W / 2, 6.02 * inch * sy, "ETHELRED FERNSBY")
    _arabic_centered(c, "إثيلريد فيرنسبي", PAGE_W / 2, 5.75 * inch * sy,
                     12 * s, font=ARABIC)

    # The plate and its two companions.
    portrait_dpi = draw_cover_portrait(c, PAGE_W / 2, 3.95 * inch * sy, 2.7 * inch * sy)
    draw_soccer_ball(c, 0.95 * inch * sx, 3.95 * inch * sy, 0.30 * inch * s)
    draw_compass(c, 5.05 * inch * sx, 3.95 * inch * sy, 0.18 * inch * s)

    # Bottom trilingual stack.
    c.setFillColor(INK)
    c.setFont(ITALIC, 10.5 * s)
    c.drawCentredString(PAGE_W / 2, 1.95 * inch * sy,
                        "English · Bahasa Melayu · Al-Arabiya")
    c.setFont(ITALIC, 9.5 * s)
    c.drawCentredString(PAGE_W / 2, 1.68 * inch * sy, "Based on a true story")
    c.drawCentredString(PAGE_W / 2, 1.52 * inch * sy, "Berdasarkan kisah benar")
    _arabic_centered(c, "مستوحاة من قصة حقيقية",
                     PAGE_W / 2, 1.25 * inch * sy, 11 * s, font=ARABIC)

    c.setFont(BODY, 9 * s)
    c.drawCentredString(PAGE_W / 2, 0.92 * inch * sy, "FERN & SPOKE PRESS")
    c.drawCentredString(PAGE_W / 2, 0.75 * inch * sy, "UNITED KINGDOM")
    c.restoreState()
    return portrait_dpi


def back_cover(c: _canvas.Canvas) -> None:
    """The outside back cover, drawn in local [0..PAGE_W, 0..PAGE_H]."""
    draw_standalone_back_cover(c)


def draw_spine(c: _canvas.Canvas, spine_x: float, bleed: float, spine_w: float) -> None:
    """Editorial Safe-Harbor spine matching Fern & Spoke Press front/back covers."""
    if spine_w < MIN_TEXT_SPINE_MM * mm:
        return

    sy = PAGE_H / (9.0 * inch)
    s = min(PAGE_W / (6.0 * inch), sy)
    spine_cx = spine_x + spine_w / 2.0

    # Strict safe cross-spine budget so text stays dead-center even across
    # thinner or thicker paper stocks.
    max_across = max(2.0 * mm, min(spine_w * 0.52, spine_w - 5.0 * mm))

    # 1. Upright tail compass rose (North points straight UP toward top of book).
    comp_r = min(max_across * 0.38, 0.13 * inch * s)
    comp_cy = bleed + 0.58 * inch * sy
    draw_compass(c, spine_cx, comp_cy, comp_r)

    # 2. Rotated (-90 deg) top-to-bottom spine typography.
    c.saveState()
    c.translate(spine_cx, bleed + PAGE_H / 2.0)
    c.rotate(-90)

    pub_text = "FERN & SPOKE"
    pub_sz = min(7.2 * s, max_across * 0.52)
    pub_w = pdfmetrics.stringWidth(pub_text, BOLD, pub_sz)
    comp_top_x = (PAGE_H / 2.0) - (0.58 * inch * sy + comp_r)
    pub_end_x = comp_top_x - 0.14 * inch * sy
    pub_start_x = pub_end_x - pub_w

    c.setFont(BOLD, pub_sz)
    c.setFillColor(MUTED)
    c.drawString(pub_start_x, -pub_sz * 0.35, pub_text)

    title_text = "OUTRIDING THE MAP"
    author_text = "ETHELRED FERNSBY"

    title_sz = min(11.5 * s, max_across * 0.72)
    author_sz = min(9.5 * s, max_across * 0.60)
    sparkle_r = min(3.4 * s, max_across * 0.25)
    gap = 0.24 * inch * sy

    top_safe = -PAGE_H / 2.0 + 0.65 * inch * sy
    bot_safe = pub_start_x - 0.45 * inch * sy
    avail_len = max(1.0 * inch, bot_safe - top_safe)

    title_w = pdfmetrics.stringWidth(title_text, BOLD, title_sz)
    author_w = pdfmetrics.stringWidth(author_text, BODY, author_sz)
    block_len = title_w + gap + (2 * sparkle_r) + gap + author_w

    if block_len > avail_len:
        scale_len = (avail_len * 0.92) / block_len
        title_sz *= scale_len
        author_sz *= scale_len
        sparkle_r *= scale_len
        gap *= scale_len
        title_w = pdfmetrics.stringWidth(title_text, BOLD, title_sz)
        author_w = pdfmetrics.stringWidth(author_text, BODY, author_sz)
        block_len = title_w + gap + (2 * sparkle_r) + gap + author_w

    start_x = top_safe + min(0.25 * inch * sy, max(0.0, (avail_len - block_len) * 0.22))

    c.setFont(BOLD, title_sz)
    c.setFillColor(INK)
    c.drawString(start_x, -title_sz * 0.35, title_text)

    sparkle_cx = start_x + title_w + gap + sparkle_r
    _draw_spine_sparkle(c, sparkle_cx, 0.0, sparkle_r, TOMATO)

    author_x = sparkle_cx + sparkle_r + gap
    c.setFont(BODY, author_sz)
    c.setFillColor(INK)
    c.drawString(author_x, -author_sz * 0.35, author_text)

    c.restoreState()


def build_full_wrap_cover(
    out_path: Path,
    spine_mm: float,
    bleed_mm: float = SAFE_HARBOR_BLEED_MM,
) -> tuple[float, float, float]:
    """Render 1-page print-ready wraparound PDF: [Bleed + Back + Spine + Front + Bleed]."""
    bleed = bleed_mm * mm
    spine_w = spine_mm * mm
    wrap_w = bleed + PAGE_W + spine_w + PAGE_W + bleed
    wrap_h = bleed + PAGE_H + bleed

    c = _canvas.Canvas(
        str(out_path),
        pagesize=(wrap_w, wrap_h),
        initialFontName=BODY,
        initialFontSize=10,
        initialLeading=12,
        bleedBox=(0, 0, wrap_w, wrap_h),
        trimBox=(bleed, bleed, wrap_w - bleed, wrap_h - bleed),
        cropBox=(0, 0, wrap_w, wrap_h),
        pageCompression=1,
    )
    c.setTitle("Outriding the Map - Full Wrap Cover")
    c.setAuthor("Fern & Spoke Press")
    c.setSubject(f"Softcover wrap cover (spine {spine_mm:.2f} mm, bleed {bleed_mm:.3f} mm)")

    # 1. Seamless CREAM base across entire sheet including all 4 bleed edges & spine.
    c.saveState()
    c.setFillColor(CREAM)
    c.rect(0, 0, wrap_w, wrap_h, stroke=0, fill=1)
    c.restoreState()

    # 2. Back Cover on the LEFT (clipped at spine edge, outer bleeds allowed).
    c.saveState()
    c.translate(bleed, bleed)
    clip_back = c.beginPath()
    clip_back.rect(-bleed, -bleed, PAGE_W + bleed, PAGE_H + 2 * bleed)
    c.clipPath(clip_back, stroke=0, fill=0)
    back_cover(c)
    c.restoreState()

    # 3. Front Cover on the RIGHT (clipped at spine edge, outer bleeds allowed).
    c.saveState()
    c.translate(bleed + PAGE_W + spine_w, bleed)
    clip_front = c.beginPath()
    clip_front.rect(0, -bleed, PAGE_W + bleed, PAGE_H + 2 * bleed)
    c.clipPath(clip_front, stroke=0, fill=0)
    portrait_dpi = front_cover(c)
    c.restoreState()

    # 4. Spine in the CENTER.
    draw_spine(c, bleed + PAGE_W, bleed, spine_w)

    c.showPage()
    c.save()
    return wrap_w / mm, wrap_h / mm, portrait_dpi


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Safe-Harbor full-wrap softcover PDF.")
    parser.add_argument("--pages", type=int, default=None,
                        help="Override interior page count (default: auto-read contents PDF).")
    parser.add_argument("--spine-mm", type=float, default=None,
                        help="Override exact spine width in mm (skips formula).")
    parser.add_argument("--bleed-mm", type=float, default=SAFE_HARBOR_BLEED_MM,
                        help="Bleed in mm (default: 3.175 mm = 0.125 in, satisfies US + Metric).")
    parser.add_argument("--paper", choices=tuple(PAPER_PRESETS.keys()), default="safe_harbor",
                        help="Paper thickness preset (default: safe_harbor).")
    args = parser.parse_args()

    if args.pages is not None:
        pages = args.pages + (args.pages % 2)
        page_src = "CLI --pages override"
    else:
        pages, page_src = detect_interior_page_count(CONTENTS_PDF)

    if args.spine_mm is not None:
        spine_mm = args.spine_mm
        spine_src = "CLI --spine-mm override"
    else:
        spine_mm = calculate_spine_mm(pages, args.paper)
        spine_src = f"preset '{args.paper}'"

    out = DIST / "Outriding-the-Map_cover_wrap.pdf"
    wrap_w_mm, wrap_h_mm, portrait_dpi = build_full_wrap_cover(
        out, spine_mm=spine_mm, bleed_mm=args.bleed_mm,
    )

    print(f"Built {out}")
    print(f"  Trim size      : {PAGE_W / mm:.2f} x {PAGE_H / mm:.2f} mm ({PAGE_W / inch:.2f} x {PAGE_H / inch:.2f} in)")
    print(f"  Interior pages : {pages} ({page_src})")
    print(f"  Spine width    : {spine_mm:.2f} mm ({spine_mm / 25.4:.4f} in) [{spine_src}]")
    print(f"  Bleed (all 4)  : {args.bleed_mm:.3f} mm ({args.bleed_mm / 25.4:.3f} in)")
    print(f"  Full wrap PDF  : {wrap_w_mm:.2f} x {wrap_h_mm:.2f} mm ({wrap_w_mm / 25.4:.3f} x {wrap_h_mm / 25.4:.3f} in)")
    print(f"  Portrait DPI   : {portrait_dpi:.0f} DPI ({'OK >= 300' if portrait_dpi >= 300 else 'LOW < 300 DPI'})")
    if "not found" in page_src:
        print("  WARNING: Run build_book_contents.py first, then re-run this script so spine matches exact pages!")


if __name__ == "__main__":
    main()
'''


def find_script(filename: str) -> Path:
    here = Path(__file__).resolve().parent
    candidates = (
        here / filename,
        here / "tools" / filename,
        here.parent / "tools" / filename,
        Path.cwd() / filename,
        Path.cwd() / "tools" / filename,
    )
    for p in candidates:
        if p.is_file():
            return p.resolve()
    raise FileNotFoundError(
        f"Could not find {filename}. Put replace.py in the project root or tools/ folder."
    )


def _read_normalized(path: Path) -> tuple[bytes, bool, bool, str]:
    raw = path.read_bytes()
    has_bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    uses_crlf = "\r\n" in text
    norm = re.sub(r"\r+\n?", "\n", text)
    return raw, has_bom, uses_crlf, norm


def _write_back(path: Path, raw: bytes, has_bom: bool, uses_crlf: bool, work: str) -> None:
    bak = path.with_suffix(".py.bak")
    if not bak.exists():
        bak.write_bytes(raw)
        print(f"  Backup saved -> {bak.name}")
    out_text = work.replace("\n", "\r\n") if uses_crlf else work
    out_bytes = out_text.encode("utf-8")
    if has_bom:
        out_bytes = b"\xef\xbb\xbf" + out_bytes
    path.write_bytes(out_bytes)


def patch_contents(path: Path) -> None:
    raw, has_bom, uses_crlf, work = _read_normalized(path)
    changed = False
    print(f"\nPatching {path}:")

    font_rules = (
        (
            "Linux body fallback (LiberationSerif/DejaVuSerif)",
            "LiberationSerif-Regular.ttf",
            r'^([ \t]*)"/System/Library/Fonts/Supplemental/Georgia\.ttf",[ \t]*$',
            lambda m: (
                f'{m.group(0).rstrip()}\n'
                f'{m.group(1)}"/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",\n'
                f'{m.group(1)}"/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",'
            ),
        ),
        (
            "Linux bold fallback",
            "LiberationSerif-Bold.ttf",
            r'^([ \t]*)"/System/Library/Fonts/Supplemental/Georgia Bold\.ttf",[ \t]*$',
            lambda m: (
                f'{m.group(0).rstrip()}\n'
                f'{m.group(1)}"/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",\n'
                f'{m.group(1)}"/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",'
            ),
        ),
        (
            "Linux italic fallback",
            "LiberationSerif-Italic.ttf",
            r'^([ \t]*)"/System/Library/Fonts/Supplemental/Georgia Italic\.ttf",[ \t]*$',
            lambda m: (
                f'{m.group(0).rstrip()}\n'
                f'{m.group(1)}"/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf",\n'
                f'{m.group(1)}"/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf",'
            ),
        ),
        (
            "Linux bolditalic fallback",
            "LiberationSerif-BoldItalic.ttf",
            r'^([ \t]*)"/System/Library/Fonts/Supplemental/Georgia Bold Italic\.ttf",[ \t]*$',
            lambda m: (
                f'{m.group(0).rstrip()}\n'
                f'{m.group(1)}"/usr/share/fonts/truetype/liberation/LiberationSerif-BoldItalic.ttf",\n'
                f'{m.group(1)}"/usr/share/fonts/truetype/dejavu/DejaVuSerif-BoldItalic.ttf",'
            ),
        ),
        (
            "Linux mono fallback (LiberationMono)",
            "LiberationMono-Regular.ttf",
            r'^([ \t]*)"/usr/share/fonts/truetype/dejavu/DejaVuSansMono\.ttf",[ \t]*$',
            lambda m: (
                f'{m.group(1)}"/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",\n'
                f'{m.group(0).rstrip()}'
            ),
        ),
    )

    for label, marker, pattern, repl in font_rules:
        if marker in work:
            print(f"  [ALREADY OK] {label}")
            continue
        new_work, n = re.subn(pattern, repl, work, count=1, flags=re.M)
        if n != 1:
            raise RuntimeError(f"Could not find anchor in {path.name}: {label}")
        work = new_work
        changed = True
        print(f"  [PATCHED]    {label}")

    if "initialFontName=BODY" in work:
        print("  [ALREADY OK] BookDoc initialFontName + trimBox/cropBox + compression")
    else:
        pat_doc = r'^([ \t]*)subject="A ten-year bicycle journey from London to Kuala Lumpur",[ \t]*\n([ \t]*)\)[ \t]*$'
        new_work, n = re.subn(
            pat_doc,
            lambda m: (
                f'{m.group(1)}subject="A ten-year bicycle journey from London to Kuala Lumpur",\n'
                f'{m.group(1)}initialFontName=BODY, initialFontSize=9.5, initialLeading=12.5,\n'
                f'{m.group(1)}trimBox=(0, 0, PAGE_W, PAGE_H), cropBox=(0, 0, PAGE_W, PAGE_H),\n'
                f'{m.group(1)}pageCompression=1,\n'
                f'{m.group(2)})'
            ),
            work,
            count=1,
            flags=re.M,
        )
        if n != 1:
            raise RuntimeError(f"Could not find BookDoc(...) closing line in {path.name}")
        work = new_work
        changed = True
        print("  [PATCHED]    BookDoc initialFontName + trimBox/cropBox + compression")

    if 'if BODY == "Times-Roman":' in work:
        print("  [ALREADY OK] Embedded TrueType font preflight warning")
    else:
        pat_warn = r'^([ \t]*)print\(f"Built \{out\} \(\{total_pages\} pages .*? \{status\}\)"\)[ \t]*$'
        new_work, n = re.subn(
            pat_warn,
            lambda m: (
                f'{m.group(0).rstrip()}\n'
                f'{m.group(1)}if BODY == "Times-Roman":\n'
                f'{m.group(1)}    print("  WARNING: TrueType body font not found; install Georgia/LiberationSerif for embedded fonts.")'
            ),
            work,
            count=1,
            flags=re.M,
        )
        if n != 1:
            raise RuntimeError(f"Could not find final print(...) line in {path.name}")
        work = new_work
        changed = True
        print("  [PATCHED]    Embedded TrueType font preflight warning")

    if changed:
        _write_back(path, raw, has_bom, uses_crlf, work)

    py_compile.compile(str(path), doraise=True)
    print(f"  [SYNTAX OK]  {path.name}")


def update_cover(path: Path) -> None:
    raw, has_bom, uses_crlf, work = _read_normalized(path)
    target = NEW_BUILD_BOOK_COVER.lstrip("\n")
    print(f"\nUpdating {path}:")
    if work == target:
        print("  [ALREADY OK] Hardened zero-transparency full-wrap build_book_cover.py")
    else:
        _write_back(path, raw, has_bom, uses_crlf, target)
        print("  [UPDATED]    Hardened zero-transparency full-wrap build_book_cover.py")

    py_compile.compile(str(path), doraise=True)
    print(f"  [SYNTAX OK]  {path.name}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Patch build_book_contents.py and build_book_cover.py.")
    parser.add_argument("--run", action="store_true",
                        help="Also run both scripts after patching to build final PDFs.")
    args = parser.parse_args()

    contents_path = find_script("build_book_contents.py")
    cover_path = find_script("build_book_cover.py")

    patch_contents(contents_path)
    update_cover(cover_path)

    if args.run:
        print("\nRunning build_book_contents.py...")
        subprocess.run([sys.executable, str(contents_path)], check=True)
        print("\nRunning build_book_cover.py...")
        subprocess.run([sys.executable, str(cover_path)], check=True)
    else:
        print("\nAll done! Now run:")
        print(f"  python {contents_path}")
        print(f"  python {cover_path}")


if __name__ == "__main__":
    main()