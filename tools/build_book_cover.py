"""Build the Oxford Heritage full-wrap softcover PDF (Back + Spine + Front + Bleed).

Usage:
    python tools/build_book_cover.py
    python tools/build_book_cover.py --spine-mm 39.2
    python tools/build_book_cover.py --paper kdp_cream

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
        ARABIC, BLUE, BODY, BOLD, CREAM, FONT_DIR, INK, ITALIC, MUSTARD,
        MUTED, PAGE_H, PAGE_W, PAPER_LINE, TOMATO, _bidi_line,
        _reshape_arabic, cream_page, draw_wheel,
    )
else:
    from back_cover import draw_standalone_back_cover
    from build_book_contents import (
        ARABIC, BLUE, BODY, BOLD, CREAM, FONT_DIR, INK, ITALIC, MUSTARD,
        MUTED, PAGE_H, PAGE_W, PAPER_LINE, TOMATO, _bidi_line,
        _reshape_arabic, cream_page, draw_wheel,
    )

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "book" / "dist"
DIST.mkdir(parents=True, exist_ok=True)
CONTENTS_PDF = DIST / "Outriding-the-Map_contents.pdf"
PORTRAIT = ROOT / "Confident Blond Schoolboy Portrait.png"
PARCHMENT = colors.HexColor("#F3E9D0")

SAFE_HARBOR_BLEED_MM = 0.125 * inch / mm  # 3.175 mm (satisfies US 0.125" + Metric >= 3.0 mm)
FALLBACK_PAGE_COUNT = 650
MIN_TEXT_SPINE_MM = 7.0

PAPER_PRESETS: dict[str, tuple[float, float]] = {
    "safe_harbor": (0.0595, 0.50),
    "kdp_cream":   (0.0635, 0.00),
    "kdp_white":   (0.0572, 0.00),
    "my_cream_80": (0.0675, 0.60),
    "my_white_80": (0.0515, 0.60),
}


def register_arabic_display() -> str:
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
    if not pdf_path.exists():
        return FALLBACK_PAGE_COUNT, f"fallback ({pdf_path.name} not found yet)"

    for lib_name in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(lib_name)
            count = len(mod.PdfReader(str(pdf_path)).pages)
            if count > 0:
                return count + (count % 2), f"{pdf_path.name} via {lib_name}"
        except Exception:
            pass

    try:
        import fitz  # type: ignore
        with fitz.open(str(pdf_path)) as doc:
            count = len(doc)
            if count > 0:
                return count + (count % 2), f"{pdf_path.name} via PyMuPDF"
    except Exception:
        pass

    data = pdf_path.read_bytes()
    counts = [
        int(m.group(1))
        for pat in (
            rb"<<(?:(?!>>).)*?/Type\s*/Pages\b(?:(?!>>).)*?/Count\s+(\d+)",
            rb"<<(?:(?!>>).)*?/Count\s+(\d+)(?:(?!>>).)*?/Type\s*/Pages\b",
        )
        for m in re.finditer(pat, data, re.S)
    ]
    count = max(counts) if counts else len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", data))
    if count <= 0:
        return FALLBACK_PAGE_COUNT, f"fallback (could not parse {pdf_path.name})"
    return count + (count % 2), f"{pdf_path.name} (auto-detected)"


def calculate_spine_mm(pages: int, preset: str = "safe_harbor") -> float:
    mm_per_page, allowance = PAPER_PRESETS.get(preset, PAPER_PRESETS["safe_harbor"])
    return round(pages * mm_per_page + allowance, 2)


def draw_soccer_ball(c: _canvas.Canvas, cx: float, cy: float, r: float) -> None:
    """3D stitched leather football rendered 100% opaque (zero PDF alpha)."""
    def _norm(v):
        l = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) or 1.0
        return (v[0] / l, v[1] / l, v[2] / l)

    def _dot(a, b):
        return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]

    def _cross(a, b):
        return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])

    phi = (1.0 + math.sqrt(5.0)) / 2.0
    a0 = math.atan2(1.0, phi)
    ca0, sa0 = math.cos(a0), math.sin(a0)
    rx, ry = -0.15, -0.20
    crx, srx, cry, sry = math.cos(rx), math.sin(rx), math.cos(ry), math.sin(ry)

    def _rot(v):
        x1 = -v[0]
        y1 = -(v[1] * ca0 - v[2] * sa0)
        z1 = v[1] * sa0 + v[2] * ca0
        y2 = y1 * crx - z1 * srx
        z2 = y1 * srx + z1 * crx
        return _norm((x1 * cry + z2 * sry, y2, -x1 * sry + z2 * cry))

    raw_ico = [
        (0.0, 1.0, phi), (0.0, -1.0, phi), (0.0, 1.0, -phi), (0.0, -1.0, -phi),
        (1.0, phi, 0.0), (-1.0, phi, 0.0), (1.0, -phi, 0.0), (-1.0, -phi, 0.0),
        (phi, 0.0, 1.0), (-phi, 0.0, 1.0), (phi, 0.0, -1.0), (-phi, 0.0, -1.0),
    ]
    ico = [_rot(_norm(p)) for p in raw_ico]
    nbrs = []
    for i in range(12):
        vi = ico[i]
        adj = [j for j in range(12) if j != i and _dot(vi, ico[j]) > 0.4]
        ref = (1.0, 0.0, 0.0) if abs(vi[0]) < 0.9 else (0.0, 1.0, 0.0)
        u = _norm(_cross(ref, vi))
        w = _cross(vi, u)
        adj.sort(key=lambda j: math.atan2(_dot(ico[j], w), _dot(ico[j], u)))
        nbrs.append(adj)

    seam_paths = []
    for i in range(12):
        vi = ico[i]
        for j in nbrs[i]:
            if i >= j:
                continue
            vj = ico[j]
            s0 = _norm((2.0 * vi[0] + vj[0], 2.0 * vi[1] + vj[1], 2.0 * vi[2] + vj[2]))
            s1 = _norm((vi[0] + 2.0 * vj[0], vi[1] + 2.0 * vj[1], vi[2] + 2.0 * vj[2]))
            pts3d = [_norm(((1 - s / 10) * s0[0] + (s / 10) * s1[0],
                            (1 - s / 10) * s0[1] + (s / 10) * s1[1],
                            (1 - s / 10) * s0[2] + (s / 10) * s1[2])) for s in range(11)]
            vis = []
            for k in range(10):
                p1, p2 = pts3d[k], pts3d[k + 1]
                if p1[2] < 0.0 and p2[2] < 0.0:
                    continue
                if p1[2] < 0.0:
                    t = p1[2] / (p1[2] - p2[2])
                    hx, hy = p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1])
                    hl = math.hypot(hx, hy) or 1.0
                    vis.extend([(cx + r * (hx / hl), cy + r * (hy / hl)), (cx + r * p2[0], cy + r * p2[1])])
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
    c.saveState()
    c.setFillColor(colors.white)
    c.circle(cx, cy, r, stroke=0, fill=1)

    c.saveState()
    clip = c.beginPath()
    clip.circle(cx, cy, r - 0.3)
    c.clipPath(clip, stroke=0, fill=0)

    c.setFillColor(colors.HexColor("#DCE3EC"))
    c.circle(cx, cy, r, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.circle(cx - r * 0.14, cy + r * 0.14, r * 0.98, stroke=0, fill=1)
    c.setStrokeColor(colors.HexColor("#CDD6E2"))
    c.setLineWidth(r * 0.24)
    c.setLineCap(1)
    sr = r * 0.95
    c.arc(cx - sr, cy - sr, cx + sr, cy + sr, startAng=-135, extent=175)

    groove = colors.HexColor("#94A3B8")
    for stroke_col, width in ((groove, max(1.1, r * 0.036)), (INK, max(0.55, r * 0.017))):
        c.setStrokeColor(stroke_col)
        c.setLineWidth(width)
        c.setLineCap(1)
        c.setLineJoin(1)
        for vis in seam_paths:
            sp = c.beginPath()
            sp.moveTo(*vis[0])
            for vx, vy in vis[1:]:
                sp.lineTo(vx, vy)
            c.drawPath(sp, stroke=1, fill=0)

    pentagon_paths = []
    for i in range(12):
        vi = ico[i]
        corners = [_norm((2 * vi[0] + ico[j][0], 2 * vi[1] + ico[j][1], 2 * vi[2] + ico[j][2])) for j in nbrs[i]]
        poly3d = []
        for k in range(5):
            c0, c1 = corners[k], corners[(k + 1) % 5]
            for s in range(10):
                t = s / 10.0
                poly3d.append(_norm(((1 - t) * c0[0] + t * c1[0], (1 - t) * c0[1] + t * c1[1], (1 - t) * c0[2] + t * c1[2])))

        clipped = []
        for idx in range(len(poly3d)):
            p1, p2 = poly3d[idx], poly3d[(idx + 1) % len(poly3d)]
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
                clipped.extend([(hx / hl, hy / hl, 0.0), p2])
        if len(clipped) < 3:
            continue

        final_2d = []
        for idx in range(len(clipped)):
            p1, p2 = clipped[idx], clipped[(idx + 1) % len(clipped)]
            final_2d.append((cx + r * p1[0], cy + r * p1[1]))
            if p1[2] == 0.0 and p2[2] == 0.0:
                a1, a2 = math.atan2(p1[1], p1[0]), math.atan2(p2[1], p2[0])
                da = (a2 - a1 + math.pi) % (2.0 * math.pi) - math.pi
                if abs(da) > 1e-4:
                    for arc_step in range(1, 5):
                        aa = a1 + da * (arc_step / 5.0)
                        final_2d.append((cx + r * 1.03 * math.cos(aa), cy + r * 1.03 * math.sin(aa)))

        path = c.beginPath()
        path.moveTo(*final_2d[0])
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

    hx, hy = cx - r * 0.26, cy + r * 0.28
    cth, sth = math.cos(math.radians(42.0)), math.sin(math.radians(42.0))
    erx, ery = r * 0.32, r * 0.15
    ep = c.beginPath()
    for s in range(24):
        ang = 2.0 * math.pi * s / 24.0
        lx, ly = erx * math.cos(ang), ery * math.sin(ang)
        px, py = hx + lx * cth - ly * sth, hy + lx * sth + ly * cth
        ep.moveTo(px, py) if s == 0 else ep.lineTo(px, py)
    ep.close()
    c.saveState()
    c.clipPath(ep, stroke=0, fill=0)
    c.setFillColor(colors.HexColor("#445069"))
    for path in pentagon_paths:
        c.drawPath(path, stroke=0, fill=1)
    c.restoreState()

    if len(c.state_stack) > base:
        c.restoreState()

    c.setStrokeColor(INK)
    c.setLineWidth(max(0.9, r * 0.042))
    c.circle(cx, cy, r, stroke=1, fill=0)
    while len(c.state_stack) > base:
        c.restoreState()


def draw_compass(c: _canvas.Canvas, cx: float, cy: float, r: float) -> None:
    """Oxford brass-bezel compass rose with degree ticks and crimson north needle."""
    c.saveState()
    # Brass outer bezel + degree ticks
    c.setStrokeColor(MUSTARD)
    c.setLineWidth(max(0.6, r * 0.065))
    c.circle(cx, cy, r * 1.14, stroke=1, fill=0)
    c.setStrokeColor(INK)
    c.setLineWidth(max(0.55, r * 0.045))
    c.circle(cx, cy, r, stroke=1, fill=0)
    c.setLineWidth(max(0.45, r * 0.03))
    for t in range(16):
        ang = t * math.pi / 8.0
        r0 = r * (0.98 if t % 2 == 0 else 1.03)
        c.line(cx + r0 * math.cos(ang), cy + r0 * math.sin(ang),
               cx + r * 1.12 * math.cos(ang), cy + r * 1.12 * math.sin(ang))

    for k in range(8):
        ang = math.pi / 2 - k * math.pi / 4
        long = r * (0.92 if k % 2 == 0 else 0.56)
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
    p.moveTo(cx, cy + r * 0.92)
    p.lineTo(cx + r * 0.13, cy)
    p.lineTo(cx, cy - r * 0.42)
    p.lineTo(cx - r * 0.13, cy)
    p.close()
    c.drawPath(p, stroke=0, fill=1)
    c.setFillColor(CREAM)
    c.circle(cx, cy, max(0.85, r * 0.055), stroke=0, fill=1)
    c.restoreState()


def _draw_sparkle(c: _canvas.Canvas, cx: float, cy: float, r: float, col) -> None:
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


def _draw_oxford_outer_frame(c: _canvas.Canvas, s: float) -> None:
    """Architectural Oxford double-rule front-cover frame with corner rosettes."""
    m = 0.38 * inch * s
    gap = 3.5 * s
    c.saveState()
    c.setStrokeColor(INK)
    c.setLineWidth(1.1)
    c.rect(m, m, PAGE_W - 2 * m, PAGE_H - 2 * m, stroke=1, fill=0)
    c.setStrokeColor(MUSTARD)
    c.setLineWidth(0.55)
    c.rect(m + gap, m + gap, PAGE_W - 2 * (m + gap), PAGE_H - 2 * (m + gap), stroke=1, fill=0)
    for cx in (m + gap, PAGE_W - m - gap):
        for cy in (m + gap, PAGE_H - m - gap):
            _draw_sparkle(c, cx, cy, 4.2 * s, TOMATO)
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
        im = im.crop((max(0, box[0] - margin), 0, min(im.size[0], box[2] + margin), im.size[1]))

    bg = Image.new("RGBA", im.size, (251, 245, 230, 255))
    flat = Image.alpha_composite(bg, im).convert("RGB")
    buf = BytesIO()
    flat.save(buf, format="PNG")
    buf.seek(0)
    return ImageReader(buf)


def draw_cover_portrait(c: _canvas.Canvas, cx: float, cy: float, h: float) -> float:
    """Illuminated Oxford triple-rule museum plate around the opaque portrait."""
    img = _portrait_image()
    iw, ih = img.getSize()
    w = h * iw / float(ih)
    x, y = cx - w / 2.0, cy - h / 2.0
    scale = h / (2.44 * inch)
    mat = 9.0 * scale
    gap1 = 3.2 * scale
    gap2 = 6.2 * scale

    c.saveState()
    c.setFillColor(PARCHMENT)
    c.rect(x - mat - gap2, y - mat - gap2, w + 2 * (mat + gap2), h + 2 * (mat + gap2), stroke=0, fill=1)
    c.setFillColor(CREAM)
    c.rect(x - mat, y - mat, w + 2 * mat, h + 2 * mat, stroke=0, fill=1)
    c.drawImage(img, x, y, width=w, height=h)

    # Triple rule: fine inner INK -> middle Brass Gold -> outer heavy INK
    c.setStrokeColor(INK)
    c.setLineWidth(0.5)
    c.rect(x - mat, y - mat, w + 2 * mat, h + 2 * mat, stroke=1, fill=0)
    c.setStrokeColor(MUSTARD)
    c.setLineWidth(0.55)
    c.rect(x - mat - gap1, y - mat - gap1, w + 2 * (mat + gap1), h + 2 * (mat + gap1), stroke=1, fill=0)
    c.setStrokeColor(INK)
    c.setLineWidth(1.2)
    c.rect(x - mat - gap2, y - mat - gap2, w + 2 * (mat + gap2), h + 2 * (mat + gap2), stroke=1, fill=0)

    for rx in (x - mat - gap1, x + w + mat + gap1):
        for ry in (y - mat - gap1, y + h + mat + gap1):
            _draw_sparkle(c, rx, ry, 2.8 * scale, TOMATO)
    c.restoreState()
    return ih / (h / inch)


def front_cover(c: _canvas.Canvas) -> float:
    """Oxford Heritage front cover in local [0..PAGE_W, 0..PAGE_H]."""
    cream_page(c)
    c.saveState()

    sx = PAGE_W / (6.0 * inch)
    sy = PAGE_H / (9.0 * inch)
    s = min(sx, sy)

    _draw_oxford_outer_frame(c, s)

    # Top heritage strip
    c.setFont(BOLD, 7.4 * s)
    c.setFillColor(MUTED)
    c.drawCentredString(PAGE_W / 2, 8.20 * inch * sy, "LONDON   ·   THIRTY-TWO BORDERS   ·   KUALA LUMPUR")

    # Title block
    c.setFillColor(INK)
    c.setFont(BOLD, 32 * s)
    c.drawCentredString(PAGE_W / 2, 7.58 * inch * sy, "OUTRIDING")
    c.drawCentredString(PAGE_W / 2, 7.12 * inch * sy, "THE MAP")
    c.setFont(ITALIC, 17.5 * s)
    c.setFillColor(BLUE)
    c.drawCentredString(PAGE_W / 2, 6.60 * inch * sy, "London to Kuala Lumpur")
    c.setFont(BOLD, 13.5 * s)
    c.setFillColor(INK)
    c.drawCentredString(PAGE_W / 2, 6.12 * inch * sy, "ETHELRED FERNSBY")
    _arabic_centered(c, "إثيلريد فيرنسبي", PAGE_W / 2, 5.85 * inch * sy, 11.5 * s, font=ARABIC, color=MUTED)

    # Centerpiece plate & companions
    portrait_dpi = draw_cover_portrait(c, PAGE_W / 2, 3.96 * inch * sy, 2.44 * inch * sy)
    draw_soccer_ball(c, 0.96 * inch * sx, 3.96 * inch * sy, 0.28 * inch * s)
    draw_compass(c, 5.04 * inch * sx, 3.96 * inch * sy, 0.20 * inch * s)

    # Divider rule
    div_y = 2.26 * inch * sy
    c.setStrokeColor(PAPER_LINE)
    c.setLineWidth(0.65)
    c.line(PAGE_W * 0.22, div_y, PAGE_W / 2 - 12 * s, div_y)
    c.line(PAGE_W / 2 + 12 * s, div_y, PAGE_W * 0.78, div_y)
    _draw_sparkle(c, PAGE_W / 2, div_y, 3.8 * s, TOMATO)

    # Bottom trilingual inscription & Fern & Spoke crest
    c.setFillColor(INK)
    c.setFont(ITALIC, 10.0 * s)
    c.drawCentredString(PAGE_W / 2, 1.98 * inch * sy, "English  ·  Bahasa Melayu  ·  Al-Arabiya")
    c.setFont(ITALIC, 9.0 * s)
    c.setFillColor(MUTED)
    c.drawCentredString(PAGE_W / 2, 1.74 * inch * sy, "Based on a true story")
    c.drawCentredString(PAGE_W / 2, 1.59 * inch * sy, "Berdasarkan kisah benar")
    _arabic_centered(c, "مستوحاة من قصة حقيقية", PAGE_W / 2, 1.34 * inch * sy, 10.5 * s, font=ARABIC, color=MUTED)

    draw_wheel(c, PAGE_W / 2, 1.07 * inch * sy, 0.12 * inch * s)

    c.setFillColor(INK)
    c.setFont(BOLD, 8.2 * s)
    c.drawCentredString(PAGE_W / 2, 0.78 * inch * sy, "FERN & SPOKE PRESS")
    c.setFont(BODY, 7.6 * s)
    c.setFillColor(MUTED)
    c.drawCentredString(PAGE_W / 2, 0.62 * inch * sy, "UNITED KINGDOM")
    c.restoreState()
    return portrait_dpi


def back_cover(c: _canvas.Canvas) -> None:
    draw_standalone_back_cover(c)


def draw_spine(c: _canvas.Canvas, spine_x: float, bleed: float, spine_w: float) -> None:
    """Oxford library-cloth Safe-Harbor spine (zero edge borders; strictly centered)."""
    if spine_w < MIN_TEXT_SPINE_MM * mm:
        return

    sy = PAGE_H / (9.0 * inch)
    s = min(PAGE_W / (6.0 * inch), sy)
    spine_cx = spine_x + spine_w / 2.0
    max_across = max(2.0 * mm, min(spine_w * 0.52, spine_w - 5.0 * mm))

    # Narrow centered head & tail Oxford fillets (never reach the spine hinges)
    band_half = min(spine_w * 0.26, (spine_w - 5.0 * mm) * 0.5)
    if band_half >= 2.0 * mm:
        c.saveState()
        for base_y in (bleed + PAGE_H - 0.36 * inch * sy, bleed + 0.34 * inch * sy):
            c.setStrokeColor(INK)
            c.setLineWidth(1.0)
            c.line(spine_cx - band_half, base_y, spine_cx + band_half, base_y)
            c.setStrokeColor(MUSTARD)
            c.setLineWidth(0.55)
            c.line(spine_cx - band_half, base_y - 2.6, spine_cx + band_half, base_y - 2.6)
        c.restoreState()

    # Upright brass-bezel tail compass rose
    comp_r = min(max_across * 0.36, 0.125 * inch * s)
    comp_cy = bleed + 0.60 * inch * sy
    draw_compass(c, spine_cx, comp_cy, comp_r)

    # Top-to-bottom spine typography
    c.saveState()
    c.translate(spine_cx, bleed + PAGE_H / 2.0)
    c.rotate(-90)

    pub_text = "FERN & SPOKE"
    pub_sz = min(7.0 * s, max_across * 0.50)
    pub_w = pdfmetrics.stringWidth(pub_text, BOLD, pub_sz)
    comp_top_x = (PAGE_H / 2.0) - (0.60 * inch * sy + comp_r * 1.15)
    pub_end_x = comp_top_x - 0.14 * inch * sy
    pub_start_x = pub_end_x - pub_w

    c.setFont(BOLD, pub_sz)
    c.setFillColor(MUTED)
    c.drawString(pub_start_x, -pub_sz * 0.35, pub_text)

    title_text = "OUTRIDING THE MAP"
    author_text = "ETHELRED FERNSBY"
    title_sz = min(11.2 * s, max_across * 0.70)
    author_sz = min(9.2 * s, max_across * 0.58)
    sparkle_r = min(3.4 * s, max_across * 0.24)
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
    _draw_sparkle(c, sparkle_cx, 0.0, sparkle_r, TOMATO)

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

    c.saveState()
    c.setFillColor(CREAM)
    c.rect(0, 0, wrap_w, wrap_h, stroke=0, fill=1)
    c.restoreState()

    c.saveState()
    c.translate(bleed, bleed)
    clip_back = c.beginPath()
    clip_back.rect(-bleed, -bleed, PAGE_W + bleed, PAGE_H + 2 * bleed)
    c.clipPath(clip_back, stroke=0, fill=0)
    back_cover(c)
    c.restoreState()

    c.saveState()
    c.translate(bleed + PAGE_W + spine_w, bleed)
    clip_front = c.beginPath()
    clip_front.rect(0, -bleed, PAGE_W + bleed, PAGE_H + 2 * bleed)
    c.clipPath(clip_front, stroke=0, fill=0)
    portrait_dpi = front_cover(c)
    c.restoreState()

    draw_spine(c, bleed + PAGE_W, bleed, spine_w)

    c.showPage()
    c.save()
    return wrap_w / mm, wrap_h / mm, portrait_dpi


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Safe-Harbor Oxford full-wrap softcover PDF.")
    parser.add_argument("--pages", type=int, default=None)
    parser.add_argument("--spine-mm", type=float, default=None)
    parser.add_argument("--bleed-mm", type=float, default=SAFE_HARBOR_BLEED_MM)
    parser.add_argument("--paper", choices=tuple(PAPER_PRESETS.keys()), default="safe_harbor")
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