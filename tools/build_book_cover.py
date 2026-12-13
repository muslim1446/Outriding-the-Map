"""Build the book covers (front and back) with ReportLab.

Usage: python tools/build_book_cover.py
Output: book/dist/Outriding-the-Map_covers.pdf
"""
from __future__ import annotations

import math
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import inch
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
PORTRAIT = ROOT / "Confident Blond Schoolboy Portrait.png"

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


def draw_soccer_ball(c: _canvas.Canvas, cx: float, cy: float, r: float) -> None:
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

    # Soft 3D shading on white hexagon panels
    c.setFillColor(colors.HexColor("#DCE3EC"))
    c.circle(cx, cy, r, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.circle(cx - r * 0.14, cy + r * 0.14, r * 0.98, stroke=0, fill=1)

    # Stitched panel grooves + crisp inner seam lines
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

    # 12 spherical black pentagons clipped at z >= 0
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

        c.setStrokeColor(groove)
        c.setLineWidth(max(0.8, r * 0.024))
        c.setLineJoin(1)
        c.drawPath(path, stroke=1, fill=0)
        c.setFillColor(INK)
        c.drawPath(path, stroke=0, fill=1)

    # Full-sphere 3D rim shadow & upper-left leather sheen
    c.setStrokeColor(colors.Color(0.04, 0.07, 0.14, alpha=0.16))
    c.setLineWidth(r * 0.24)
    c.setLineCap(1)
    sr = r * 0.95
    c.arc(cx - sr, cy - sr, cx + sr, cy + sr, startAng=-135, extent=175)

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
    c.setFillColor(colors.Color(1.0, 1.0, 1.0, alpha=0.18))
    c.drawPath(ep, stroke=0, fill=1)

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
    c.setLineWidth(max(0.8, r * 0.045))
    c.circle(cx, cy, r, stroke=1, fill=0)
    # Eight-point rose: four long cardinal points, four short diagonals.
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
    # Red north needle.
    c.setFillColor(TOMATO)
    p = c.beginPath()
    p.moveTo(cx, cy + r * 0.94)
    p.lineTo(cx + r * 0.13, cy)
    p.lineTo(cx, cy - r * 0.42)
    p.lineTo(cx - r * 0.13, cy)
    p.close()
    c.drawPath(p, stroke=0, fill=1)
    c.setFillColor(CREAM)
    c.circle(cx, cy, max(1.1, r * 0.055), stroke=0, fill=1)
    c.restoreState()


def _portrait_image():
    """The portrait, trimmed of its transparent side margins (kept in memory)."""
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
    buf = BytesIO()
    im.save(buf, format="PNG")
    buf.seek(0)
    return ImageReader(buf)


def draw_cover_portrait(c: _canvas.Canvas, cx: float, cy: float, h: float) -> None:
    """The cover plate: the portrait, matted and ruled like a book illustration."""
    img = _portrait_image()
    iw, ih = img.getSize()
    w = h * iw / float(ih)
    x, y = cx - w / 2.0, cy - h / 2.0
    mat = 10.0
    gap = 4.0

    c.saveState()
    # Cream mat first, so the portrait's soft cut-out edges blend into paper.
    c.setFillColor(CREAM)
    c.rect(x - mat - gap, y - mat - gap, w + 2 * (mat + gap), h + 2 * (mat + gap),
           stroke=0, fill=1)
    c.drawImage(img, x, y, width=w, height=h, mask="auto")
    # Double rule: a thin inner line inside a heavier outer one.
    c.setStrokeColor(INK)
    c.setLineWidth(0.5)
    c.rect(x - mat, y - mat, w + 2 * mat, h + 2 * mat, stroke=1, fill=0)
    c.setLineWidth(1.2)
    c.rect(x - mat - gap, y - mat - gap, w + 2 * (mat + gap), h + 2 * (mat + gap),
           stroke=1, fill=0)
    c.restoreState()


def front_cover(c: _canvas.Canvas) -> None:
    cream_page(c)
    c.saveState()

    # Title block, top.
    c.setFillColor(INK)
    c.setFont(BOLD, 33)
    c.drawCentredString(PAGE_W / 2, 7.62 * inch, "OUTRIDING")
    c.drawCentredString(PAGE_W / 2, 7.14 * inch, "THE MAP")
    c.setFont(BODY, 19)
    c.drawCentredString(PAGE_W / 2, 6.58 * inch, "London to Kuala Lumpur")
    c.setFont(BOLD, 14.5)
    c.drawCentredString(PAGE_W / 2, 6.02 * inch, "ETHELRED FERNSBY")
    _arabic_centered(c, "إثيلريد فيرنسبي", PAGE_W / 2, 5.75 * inch, 12,
                     font=ARABIC)

    # The plate and its two companions.
    draw_cover_portrait(c, PAGE_W / 2, 3.95 * inch, 2.7 * inch)
    draw_soccer_ball(c, 0.95 * inch, 3.95 * inch, 0.30 * inch)
    draw_compass(c, 5.05 * inch, 3.95 * inch, 0.18 * inch)

    # Bottom trilingual stack.
    c.setFillColor(INK)
    c.setFont(ITALIC, 10.5)
    c.drawCentredString(PAGE_W / 2, 1.95 * inch,
                        "English · Bahasa Melayu · Al-Arabiya")
    c.setFont(ITALIC, 9.5)
    c.drawCentredString(PAGE_W / 2, 1.68 * inch, "Based on a true story")
    c.drawCentredString(PAGE_W / 2, 1.52 * inch, "Berdasarkan kisah benar")
    _arabic_centered(c, "مستوحاة من قصة حقيقية",
                     PAGE_W / 2, 1.25 * inch, 11, font=ARABIC)

    c.setFont(BODY, 9)
    c.drawCentredString(PAGE_W / 2, 0.92 * inch, "FERN & SPOKE PRESS")
    c.drawCentredString(PAGE_W / 2, 0.75 * inch, "UNITED KINGDOM")
    c.restoreState()


def back_cover(c: _canvas.Canvas) -> None:
    """The outside back cover, drawn full-bleed on the final leaf."""
    draw_standalone_back_cover(c)


def main() -> None:
    out = DIST / "Outriding-the-Map_covers.pdf"
    c = _canvas.Canvas(str(out), pagesize=(PAGE_W, PAGE_H))
    c.setTitle("Outriding the Map - covers")
    c.setAuthor("Fern & Spoke Press")
    front_cover(c)
    c.showPage()
    back_cover(c)
    c.showPage()
    c.save()
    print(f"Built {out}")


if __name__ == "__main__":
    main()
