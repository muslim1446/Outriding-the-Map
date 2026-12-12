"""Build the book PDF with ReportLab.

Usage: python tools/build_book.py
Output: book/dist/Outriding-the-Map_proof.pdf
"""
from __future__ import annotations

from copy import deepcopy
import math
import re
import unicodedata
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import inch
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate, Flowable, Frame, KeepTogether, NextPageTemplate,
    PageBreak, PageTemplate, Paragraph, Preformatted, Spacer, TableStyle,
)
from reportlab.platypus.tableofcontents import TableOfContents
from reportlab.pdfgen import canvas as _canvas

if __package__:
    from .back_cover import draw_standalone_back_cover
else:
    from back_cover import draw_standalone_back_cover

ROOT = Path(__file__).resolve().parent.parent
BOOK = ROOT / "book"
DIST = BOOK / "dist"
DIST.mkdir(parents=True, exist_ok=True)

PAGE_W, PAGE_H = 6 * inch, 9 * inch
CREAM = colors.HexColor("#FBF5E6")
INK = colors.HexColor("#1F2A44")
TOMATO = colors.HexColor("#D9534F")
MUSTARD = colors.HexColor("#E3B23C")
GREEN = colors.HexColor("#3E7C59")
BLUE = colors.HexColor("#2F6FA3")
MUTED = colors.HexColor("#6B6250")
PAPER_LINE = colors.HexColor("#D8C9A8")

FONT_DIR = Path("C:/Windows/Fonts")


def _find_font_path(filename: str, fallbacks: tuple[str, ...] = ()) -> Path | None:
    primary = FONT_DIR / filename
    if primary.exists():
        return primary
    for candidate in fallbacks:
        p = Path(candidate)
        if p.exists():
            return p
    return None


def register_fonts() -> tuple[str, str, str, str, str, str]:
    """Return (body, bold, italic, bolditalic, mono, arabic)."""
    wanted = {
        "body": ("georgia.ttf", "Georgia", (
            "/Library/Fonts/Georgia.ttf",
            "/System/Library/Fonts/Supplemental/Georgia.ttf",
        )),
        "bold": ("georgiab.ttf", "Georgia-Bold", (
            "/Library/Fonts/Georgia Bold.ttf",
            "/System/Library/Fonts/Supplemental/Georgia Bold.ttf",
        )),
        "italic": ("georgiai.ttf", "Georgia-Italic", (
            "/Library/Fonts/Georgia Italic.ttf",
            "/System/Library/Fonts/Supplemental/Georgia Italic.ttf",
        )),
        "bolditalic": ("georgiaz.ttf", "Georgia-BoldItalic", (
            "/Library/Fonts/Georgia Bold Italic.ttf",
            "/System/Library/Fonts/Supplemental/Georgia Bold Italic.ttf",
        )),
        "mono": ("consola.ttf", "Consolas", (
            "/System/Library/Fonts/Supplemental/Courier New.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        )),
        "arabic": ("majalla.ttf", "Arabic", (
            "C:/Windows/Fonts/arial.ttf",
            "/Library/Fonts/Arial.ttf",
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        )),
    }
    defaults = {
        "body": "Times-Roman", "bold": "Times-Bold",
        "italic": "Times-Italic", "bolditalic": "Times-BoldItalic",
        "mono": "Courier", "arabic": "Times-Roman",
    }
    out = {}
    for key, (filename, name, fallbacks) in wanted.items():
        path = _find_font_path(filename, fallbacks)
        if path is not None:
            pdfmetrics.registerFont(TTFont(name, str(path)))
            out[key] = name
        else:
            out[key] = defaults[key]

    if out["body"] != "Times-Roman":
        pdfmetrics.registerFontFamily(
            out["body"],
            normal=out["body"],
            bold=out["bold"] if out["bold"] != "Times-Bold" else out["body"],
            italic=out["italic"] if out["italic"] != "Times-Italic" else out["body"],
            boldItalic=out["bolditalic"] if out["bolditalic"] != "Times-BoldItalic" else out["body"],
        )
    return out["body"], out["bold"], out["italic"], out["bolditalic"], out["mono"], out["arabic"]


BODY, BOLD, ITALIC, BOLDITALIC, MONO, ARABIC = register_fonts()


def register_arabic_display() -> str:
    """A calligraphic Arabic face for the cover, falling back to the body font."""
    for filename in ("tradbdo.ttf", "trado.ttf", "arabtype.ttf", "majalla.ttf"):
        path = FONT_DIR / filename
        if path.exists():
            pdfmetrics.registerFont(TTFont("ArabicDisplay", str(path)))
            return "ArabicDisplay"
    return ARABIC


ARABIC_DISPLAY = register_arabic_display()


# ---------------------------------------------------------------- countries & flags
#
# Flags are drawn as vectors (Windows has no flag emoji), so they print sharply at
# the tiny sizes used in the running footer. Each painter takes (canvas, x, y, w, h).

FLAG_RED = colors.HexColor("#D52B1E")
FLAG_BLUE = colors.HexColor("#00309A")
FLAG_NAVY = colors.HexColor("#012169")
FLAG_GREEN = colors.HexColor("#007A3D")
FLAG_YELLOW = colors.HexColor("#F9D616")
FLAG_GOLD = colors.HexColor("#FFC90C")
FLAG_BLACK = colors.HexColor("#141414")
FLAG_WHITE = colors.white


def _rect(c, x, y, w, h, col):
    c.setFillColor(col)
    c.rect(x, y, w, h, stroke=0, fill=1)


def _poly(c, points, col):
    c.setFillColor(col)
    p = c.beginPath()
    p.moveTo(*points[0])
    for pt in points[1:]:
        p.lineTo(*pt)
    p.close()
    c.drawPath(p, stroke=0, fill=1)


def _circle(c, cx, cy, r, col):
    c.setFillColor(col)
    c.circle(cx, cy, r, stroke=0, fill=1)


def _star(c, cx, cy, r, col, points=5, rot=math.pi / 2):
    c.setFillColor(col)
    p = c.beginPath()
    for k in range(points * 2):
        ang = rot + k * math.pi / points
        rad = r if k % 2 == 0 else r * 0.4
        px, py = cx + rad * math.cos(ang), cy + rad * math.sin(ang)
        if k == 0:
            p.moveTo(px, py)
        else:
            p.lineTo(px, py)
    p.close()
    c.drawPath(p, stroke=0, fill=1)


def _bands_h(c, x, y, w, h, cols, weights=None):
    """Horizontal bands, colours given top to bottom."""
    weights = weights or [1] * len(cols)
    total = float(sum(weights))
    cursor = y + h
    for col, weight in zip(cols, weights):
        bh = h * weight / total
        cursor -= bh
        _rect(c, x, cursor, w, bh, col)


def _bands_v(c, x, y, w, h, cols):
    """Vertical bands, colours given left to right."""
    bw = w / float(len(cols))
    for i, col in enumerate(cols):
        _rect(c, x + i * bw, y, bw, h, col)


def _flag_gb(c, x, y, w, h):
    _rect(c, x, y, w, h, FLAG_NAVY)
    c.setStrokeColor(FLAG_WHITE)
    c.setLineWidth(h * 0.24)
    c.line(x, y, x + w, y + h)
    c.line(x, y + h, x + w, y)
    c.setStrokeColor(FLAG_RED)
    c.setLineWidth(h * 0.09)
    c.line(x, y, x + w, y + h)
    c.line(x, y + h, x + w, y)
    c.setStrokeColor(FLAG_WHITE)
    c.setLineWidth(h * 0.34)
    c.line(x, y + h / 2, x + w, y + h / 2)
    c.setLineWidth(w * 0.20)
    c.line(x + w / 2, y, x + w / 2, y + h)
    c.setStrokeColor(FLAG_RED)
    c.setLineWidth(h * 0.18)
    c.line(x, y + h / 2, x + w, y + h / 2)
    c.setLineWidth(w * 0.11)
    c.line(x + w / 2, y, x + w / 2, y + h)


def _flag_fr(c, x, y, w, h):
    _bands_v(c, x, y, w, h, [FLAG_BLUE, FLAG_WHITE, FLAG_RED])


def _flag_be(c, x, y, w, h):
    _bands_v(c, x, y, w, h, [FLAG_BLACK, FLAG_YELLOW, FLAG_RED])


def _flag_nl(c, x, y, w, h):
    _bands_h(c, x, y, w, h, [FLAG_RED, FLAG_WHITE, FLAG_BLUE])


def _flag_de(c, x, y, w, h):
    _bands_h(c, x, y, w, h, [FLAG_BLACK, FLAG_RED, FLAG_GOLD])


def _flag_ch(c, x, y, w, h):
    _rect(c, x, y, w, h, FLAG_RED)
    cw, ch = w * 0.20, h * 0.62
    _rect(c, x + (w - cw) / 2, y + (h - ch) / 2, cw, ch, FLAG_WHITE)
    _rect(c, x + (w - ch) / 2, y + (h - cw) / 2, ch, cw, FLAG_WHITE)


def _flag_it(c, x, y, w, h):
    _bands_v(c, x, y, w, h, [FLAG_GREEN, FLAG_WHITE, FLAG_RED])


def _flag_at(c, x, y, w, h):
    _bands_h(c, x, y, w, h, [FLAG_RED, FLAG_WHITE, FLAG_RED])


def _flag_si(c, x, y, w, h):
    _bands_h(c, x, y, w, h, [FLAG_WHITE, FLAG_BLUE, FLAG_RED])
    sx, sy, sw, sh = x + w * 0.26, y + h * 0.40, w * 0.22, h * 0.30
    _rect(c, sx, sy, sw, sh, FLAG_BLUE)
    _poly(c, [(sx + sw * 0.5, sy + sh), (sx, sy), (sx + sw, sy)], FLAG_WHITE)


def _flag_hr(c, x, y, w, h):
    _bands_h(c, x, y, w, h, [FLAG_RED, FLAG_WHITE, FLAG_BLUE])
    sx, sy, sw, sh = x + w * 0.30, y + h * 0.42, w * 0.20, h * 0.28
    _rect(c, sx, sy, sw, sh, FLAG_WHITE)
    for row in range(2):
        for col in range(2):
            if (row + col) % 2 == 0:
                _rect(c, sx + col * sw / 2, sy + row * sh / 2, sw / 2, sh / 2, FLAG_RED)


def _flag_ba(c, x, y, w, h):
    _rect(c, x, y, w, h, FLAG_BLUE)
    _poly(c, [(x, y + h), (x + w, y + h), (x + w, y)], FLAG_YELLOW)
    for k in range(5):
        t = (k + 0.5) / 5
        _circle(c, x + w * t, y + h * (1 - t), max(0.6, h * 0.07), FLAG_WHITE)


def _flag_me(c, x, y, w, h):
    _rect(c, x, y, w, h, FLAG_RED)
    c.setStrokeColor(FLAG_GOLD)
    c.setLineWidth(max(0.5, h * 0.07))
    c.rect(x + h * 0.06, y + h * 0.06, w - h * 0.12, h - h * 0.12, stroke=1, fill=0)
    _circle(c, x + w / 2, y + h / 2, h * 0.16, FLAG_GOLD)
    _poly(c, [(x + w * 0.32, y + h * 0.55), (x + w * 0.68, y + h * 0.55),
              (x + w * 0.5, y + h * 0.30)], FLAG_GOLD)


def _flag_al(c, x, y, w, h):
    _rect(c, x, y, w, h, FLAG_RED)
    cx, cy = x + w / 2, y + h * 0.52
    _poly(c, [(cx, cy), (x + w * 0.10, y + h * 0.82), (x + w * 0.30, y + h * 0.40)], FLAG_BLACK)
    _poly(c, [(cx, cy), (x + w * 0.90, y + h * 0.82), (x + w * 0.70, y + h * 0.40)], FLAG_BLACK)
    _poly(c, [(cx, cy), (cx - w * 0.08, y + h * 0.18), (cx + w * 0.08, y + h * 0.18)], FLAG_BLACK)
    _circle(c, cx, y + h * 0.72, max(0.7, h * 0.07), FLAG_BLACK)


def _flag_mk(c, x, y, w, h):
    _rect(c, x, y, w, h, FLAG_RED)
    cx, cy = x + w / 2, y + h / 2
    _circle(c, cx, cy, h * 0.16, FLAG_YELLOW)
    c.setStrokeColor(FLAG_YELLOW)
    c.setLineWidth(max(0.8, h * 0.09))
    for k in range(8):
        ang = k * math.pi / 4
        c.line(cx, cy, cx + math.cos(ang) * w * 0.62, cy + math.sin(ang) * h * 0.62)


def _flag_gr(c, x, y, w, h):
    stripe = h / 9.0
    for k in range(9):
        col = FLAG_BLUE if k % 2 == 0 else FLAG_WHITE
        _rect(c, x, y + h - (k + 1) * stripe, w, stripe, col)
    cw, ch = w * 0.37, stripe * 5
    _rect(c, x, y + h - ch, cw, ch, FLAG_BLUE)
    _rect(c, x, y + h - ch / 2 - stripe * 0.5, cw, stripe, FLAG_WHITE)
    _rect(c, x + cw / 2 - stripe * 0.5, y + h - ch, stripe, ch, FLAG_WHITE)


def _flag_tr(c, x, y, w, h):
    _rect(c, x, y, w, h, FLAG_RED)
    _circle(c, x + w * 0.36, y + h / 2, h * 0.27, FLAG_WHITE)
    _circle(c, x + w * 0.42, y + h / 2, h * 0.22, FLAG_RED)
    _star(c, x + w * 0.59, y + h / 2, h * 0.12, FLAG_WHITE, rot=0)


def _flag_ge(c, x, y, w, h):
    _rect(c, x, y, w, h, FLAG_WHITE)
    cw = h * 0.16
    _rect(c, x + (w - cw) / 2, y, cw, h, FLAG_RED)
    _rect(c, x, y + (h - cw) / 2, w, cw, FLAG_RED)
    for fx in (0.22, 0.78):
        for fy in (0.22, 0.78):
            sx, sy, s = x + w * fx, y + h * fy, h * 0.10
            _rect(c, sx - s / 2, sy - s * 1.6, s, s * 3.2, FLAG_RED)
            _rect(c, sx - s * 1.6, sy - s / 2, s * 3.2, s, FLAG_RED)


def _flag_am(c, x, y, w, h):
    _bands_h(c, x, y, w, h, [FLAG_RED, FLAG_BLUE, colors.HexColor("#F2A800")])


def _flag_ir(c, x, y, w, h):
    _bands_h(c, x, y, w, h, [FLAG_GREEN, FLAG_WHITE, FLAG_RED])
    cx, cy = x + w / 2, y + h / 2
    _poly(c, [(cx, cy + h * 0.15), (cx - w * 0.05, cy - h * 0.10),
              (cx + w * 0.05, cy - h * 0.10)], FLAG_RED)
    _circle(c, cx, cy, max(0.5, h * 0.05), FLAG_RED)


def _flag_tm(c, x, y, w, h):
    _rect(c, x, y, w, h, FLAG_GREEN)
    bx = x + w * 0.30
    _rect(c, bx, y, w * 0.14, h, FLAG_RED)
    for k in range(5):
        gy = y + h * (0.12 + k * 0.19)
        _poly(c, [(bx + w * 0.07, gy + h * 0.08), (bx, gy), (bx + w * 0.07, gy - h * 0.08),
                  (bx + w * 0.14, gy)], FLAG_GOLD)
    _circle(c, x + w * 0.14, y + h * 0.74, h * 0.10, FLAG_WHITE)
    _circle(c, x + w * 0.17, y + h * 0.74, h * 0.09, FLAG_GREEN)
    for k in range(3):
        _star(c, x + w * (0.10 + k * 0.06), y + h * (0.58 - k * 0.08), max(0.4, h * 0.035), FLAG_WHITE)


def _flag_uz(c, x, y, w, h):
    _bands_h(c, x, y, w, h, [FLAG_BLUE, FLAG_WHITE, FLAG_GREEN], weights=[1.6, 0.6, 1.6])
    _rect(c, x, y + h * 0.58, w, max(0.5, h * 0.05), FLAG_RED)
    _rect(c, x, y + h * 0.36, w, max(0.5, h * 0.05), FLAG_RED)
    _circle(c, x + w * 0.15, y + h * 0.78, h * 0.11, FLAG_WHITE)
    _circle(c, x + w * 0.185, y + h * 0.78, h * 0.10, FLAG_BLUE)
    for k in range(3):
        _star(c, x + w * (0.28 + k * 0.07), y + h * 0.72, max(0.4, h * 0.035), FLAG_WHITE)


def _flag_tj(c, x, y, w, h):
    _bands_h(c, x, y, w, h, [FLAG_RED, FLAG_WHITE, FLAG_GREEN])
    cx, cy = x + w / 2, y + h / 2
    c.setStrokeColor(FLAG_GOLD)
    c.setLineWidth(max(0.6, h * 0.055))
    c.arc(cx - h * 0.16, cy - h * 0.05, cx + h * 0.16, cy + h * 0.12, 0, 180)
    for k in range(4):
        _star(c, cx - h * 0.22 + k * h * 0.11, cy + h * 0.16, max(0.4, h * 0.04), FLAG_GOLD)


def _flag_kg(c, x, y, w, h):
    _rect(c, x, y, w, h, FLAG_RED)
    cx, cy = x + w / 2, y + h / 2
    _circle(c, cx, cy, h * 0.17, FLAG_YELLOW)
    c.setStrokeColor(FLAG_YELLOW)
    c.setLineWidth(max(0.5, h * 0.035))
    for k in range(16):
        ang = k * math.pi / 8
        c.line(cx + math.cos(ang) * h * 0.21, cy + math.sin(ang) * h * 0.21,
               cx + math.cos(ang) * h * 0.32, cy + math.sin(ang) * h * 0.32)


def _flag_kz(c, x, y, w, h):
    _rect(c, x, y, w, h, colors.HexColor("#00ABC2"))
    _circle(c, x + w * 0.44, y + h * 0.56, h * 0.14, FLAG_GOLD)
    c.setStrokeColor(FLAG_GOLD)
    c.setLineWidth(max(0.5, h * 0.035))
    for k in range(12):
        ang = k * math.pi / 6
        c.line(x + w * 0.44 + math.cos(ang) * h * 0.17, y + h * 0.56 + math.sin(ang) * h * 0.17,
               x + w * 0.44 + math.cos(ang) * h * 0.23, y + h * 0.56 + math.sin(ang) * h * 0.23)
    _poly(c, [(x + w * 0.32, y + h * 0.28), (x + w * 0.44, y + h * 0.34),
              (x + w * 0.56, y + h * 0.28), (x + w * 0.52, y + h * 0.20),
              (x + w * 0.44, y + h * 0.24), (x + w * 0.36, y + h * 0.20)], FLAG_GOLD)


def _flag_ru(c, x, y, w, h):
    _bands_h(c, x, y, w, h, [FLAG_WHITE, FLAG_BLUE, FLAG_RED])


def _flag_mn(c, x, y, w, h):
    _bands_v(c, x, y, w, h, [FLAG_RED, FLAG_BLUE, FLAG_RED])
    cx = x + w / 6
    _rect(c, cx - w * 0.012, y + h * 0.22, w * 0.024, h * 0.56, FLAG_GOLD)
    _circle(c, cx, y + h * 0.72, h * 0.07, FLAG_GOLD)
    _poly(c, [(cx, y + h * 0.62), (cx - w * 0.05, y + h * 0.50),
              (cx + w * 0.05, y + h * 0.50)], FLAG_GOLD)


def _flag_cn(c, x, y, w, h):
    _rect(c, x, y, w, h, FLAG_RED)
    _star(c, x + w * 0.17, y + h * 0.70, h * 0.16, FLAG_YELLOW)
    for k, (fx, fy) in enumerate(((0.32, 0.82), (0.38, 0.72), (0.38, 0.58), (0.32, 0.48))):
        _star(c, x + w * fx, y + h * fy, max(0.5, h * 0.055), FLAG_YELLOW)


def _flag_la(c, x, y, w, h):
    _bands_h(c, x, y, w, h, [FLAG_RED, FLAG_BLUE, FLAG_RED], weights=[1, 2, 1])
    _circle(c, x + w / 2, y + h / 2, h * 0.23, FLAG_WHITE)


def _flag_vn(c, x, y, w, h):
    _rect(c, x, y, w, h, FLAG_RED)
    _star(c, x + w / 2, y + h / 2, h * 0.24, FLAG_YELLOW)


def _flag_kh(c, x, y, w, h):
    _bands_h(c, x, y, w, h, [FLAG_BLUE, FLAG_RED, FLAG_BLUE], weights=[1, 2, 1])
    cx, cy = x + w / 2, y + h * 0.28
    c.setFillColor(FLAG_WHITE)
    for dx, height in ((-w * 0.10, h * 0.26), (0, h * 0.34), (w * 0.10, h * 0.26)):
        c.rect(cx + dx - w * 0.025, cy, w * 0.05, height, stroke=0, fill=1)
    c.rect(cx - w * 0.14, cy, w * 0.28, h * 0.06, stroke=0, fill=1)


def _flag_th(c, x, y, w, h):
    _bands_h(c, x, y, w, h, [FLAG_RED, FLAG_WHITE, FLAG_BLUE, FLAG_WHITE, FLAG_RED],
             weights=[1, 1, 2, 1, 1])


def _flag_my(c, x, y, w, h):
    stripe = h / 14.0
    _rect(c, x, y, w, h, FLAG_WHITE)
    for k in range(0, 14, 2):
        _rect(c, x, y + h - (k + 1) * stripe, w, stripe, FLAG_RED)
    cw, ch = w * 0.5, h * 0.5
    _rect(c, x, y + h - ch, cw, ch, FLAG_BLUE)
    _circle(c, x + cw * 0.42, y + h - ch / 2, h * 0.14, FLAG_YELLOW)
    _circle(c, x + cw * 0.48, y + h - ch / 2, h * 0.12, FLAG_BLUE)
    _star(c, x + cw * 0.62, y + h - ch / 2, h * 0.10, FLAG_YELLOW, points=14, rot=0)


FLAGS = {
    "gb": _flag_gb, "fr": _flag_fr, "be": _flag_be, "nl": _flag_nl,
    "de": _flag_de, "ch": _flag_ch, "it": _flag_it, "at": _flag_at,
    "si": _flag_si, "hr": _flag_hr, "ba": _flag_ba, "me": _flag_me,
    "al": _flag_al, "mk": _flag_mk, "gr": _flag_gr, "tr": _flag_tr,
    "ge": _flag_ge, "am": _flag_am, "ir": _flag_ir, "tm": _flag_tm,
    "uz": _flag_uz, "tj": _flag_tj, "kg": _flag_kg, "kz": _flag_kz,
    "ru": _flag_ru, "mn": _flag_mn, "cn": _flag_cn, "la": _flag_la,
    "vn": _flag_vn, "kh": _flag_kh, "th": _flag_th, "my": _flag_my,
}

# code -> (full name, short name for running pages)
COUNTRIES = {
    "gb": ("United Kingdom", "UK"), "fr": ("France", "France"),
    "be": ("Belgium", "Belgium"), "nl": ("Netherlands", "Netherlands"),
    "de": ("Germany", "Germany"), "ch": ("Switzerland", "Switzerland"),
    "it": ("Italy", "Italy"), "at": ("Austria", "Austria"),
    "si": ("Slovenia", "Slovenia"), "hr": ("Croatia", "Croatia"),
    "ba": ("Bosnia and Herzegovina", "Bosnia"), "me": ("Montenegro", "Montenegro"),
    "al": ("Albania", "Albania"), "mk": ("North Macedonia", "N. Macedonia"),
    "gr": ("Greece", "Greece"), "tr": ("Turkey", "Turkey"),
    "ge": ("Georgia", "Georgia"), "am": ("Armenia", "Armenia"),
    "ir": ("Iran", "Iran"), "tm": ("Turkmenistan", "Turkmenistan"),
    "uz": ("Uzbekistan", "Uzbekistan"), "tj": ("Tajikistan", "Tajikistan"),
    "kg": ("Kyrgyzstan", "Kyrgyzstan"), "kz": ("Kazakhstan", "Kazakhstan"),
    "ru": ("Russia", "Russia"), "mn": ("Mongolia", "Mongolia"),
    "cn": ("China", "China"), "la": ("Laos", "Laos"),
    "vn": ("Vietnam", "Vietnam"), "kh": ("Cambodia", "Cambodia"),
    "th": ("Thailand", "Thailand"), "my": ("Malaysia", "Malaysia"),
}

# Countries touched by each chapter, in travel order. Edit here if a chapter
# moves across a border.
CHAPTER_COUNTRIES = {
    1: ("gb",), 2: ("gb",), 3: ("gb",), 4: ("gb", "fr", "be"),
    5: ("be", "nl"), 6: ("nl", "de"), 7: ("de",), 8: ("de", "ch"),
    9: ("ch",), 10: ("ch", "it"), 11: ("it",), 12: ("it", "at"),
    13: ("at", "si"), 14: ("si", "hr"), 15: ("hr", "ba"),
    16: ("ba", "me"), 17: ("me", "al"), 18: ("al", "mk"),
    19: ("mk", "gr"), 20: ("gr", "tr"), 21: ("tr",), 22: ("tr",),
    23: ("tr", "ge"), 24: ("ge", "am"), 25: ("am", "ir"),
    26: ("ir",), 27: ("ir",), 28: ("ir", "tm"), 29: ("tm", "uz"),
    30: ("uz", "tj"), 31: ("tj", "kg"), 32: ("kg",), 33: ("kg",),
    34: ("kg", "kz"), 35: ("kz", "ru"), 36: ("ru", "mn"),
    37: ("mn",), 38: ("mn", "cn"), 39: ("cn",), 40: ("cn", "la"),
    41: ("la",), 42: ("la", "vn"), 43: ("vn",), 44: ("vn", "kh"),
    45: ("kh", "th"), 46: ("th", "my"), 47: ("my",), 48: ("my",),
    49: ("my",), 50: ("my",), 51: ("my",), 52: ("my",), 53: ("my",),
}

JOURNEY = (
    "gb", "fr", "be", "nl", "de", "ch", "it", "at", "si", "hr", "ba", "me",
    "al", "mk", "gr", "tr", "ge", "am", "ir", "tm", "uz", "tj", "kg", "kz",
    "ru", "mn", "cn", "la", "vn", "kh", "th", "my",
)


def draw_flag(c, code, x, y, w, h, frame=True):
    painter = FLAGS.get(code)
    if painter is None:
        return
    c.saveState()
    painter(c, x, y, w, h)
    if frame:
        c.setStrokeColor(colors.HexColor("#8C8064"))
        c.setLineWidth(0.45)
        c.rect(x, y, w, h, stroke=1, fill=0)
    c.restoreState()


def draw_bunting(c, x0, x1, y, sag, codes, flag_w, flag_h):
    """A sagging string of little flags."""
    c.saveState()
    mid = (x0 + x1) / 2.0
    c.setStrokeColor(MUTED)
    c.setLineWidth(0.7)
    path = c.beginPath()
    path.moveTo(x0, y)
    path.curveTo(x0 + (x1 - x0) * 0.3, y - sag * 2.0,
                x0 + (x1 - x0) * 0.7, y - sag * 2.0, x1, y)
    c.drawPath(path, stroke=1, fill=0)
    n = len(codes)
    for i, code in enumerate(codes):
        t = (i + 0.5) / n
        px = (1 - t) ** 2 * x0 + 2 * (1 - t) * t * mid + t ** 2 * x1
        py = (1 - t) ** 2 * y + 2 * (1 - t) * t * (y - sag * 2.0) + t ** 2 * y
        dx = 2 * (1 - t) * (mid - x0) + 2 * t * (x1 - mid)
        dy = 4 * sag * (2 * t - 1)
        angle = math.degrees(math.atan2(dy, dx))
        c.saveState()
        c.translate(px, py)
        c.rotate(angle)
        draw_flag(c, code, -flag_w / 2.0, -flag_h - 1.2, flag_w, flag_h, frame=False)
        c.restoreState()
    c.restoreState()


def country_row_width(codes, size, flag_w, gap=4.0, sep="  ·  ", short=True):
    total = 0.0
    for i, code in enumerate(codes):
        name = COUNTRIES[code][1 if short else 0]
        total += flag_w + gap + pdfmetrics.stringWidth(name, BODY, size)
        if i < len(codes) - 1:
            total += pdfmetrics.stringWidth(sep, BODY, size)
    return total


def draw_country_row(c, codes, x, y, size=6.4, flag_w=12.0, flag_h=8.0,
                     color=MUTED, gap=4.0, sep="  ·  ", short=True):
    """Draw flags with their country names in a row; returns the right edge."""
    c.saveState()
    for i, code in enumerate(codes):
        draw_flag(c, code, x, y, flag_w, flag_h)
        x += flag_w + gap
        name = COUNTRIES[code][1 if short else 0]
        c.setFont(BODY, size)
        c.setFillColor(color)
        baseline = y + (flag_h - size) / 2.0 + 0.8
        c.drawString(x, baseline, name)
        x += pdfmetrics.stringWidth(name, BODY, size)
        if i < len(codes) - 1:
            c.setFillColor(MUTED)
            c.drawString(x, baseline, sep)
            x += pdfmetrics.stringWidth(sep, BODY, size)
    c.restoreState()
    return x


class JourneyLine(Flowable):
    """A centred row of flags and country names for a chapter opening."""

    def __init__(self, codes, size=8.0, flag_w=16.0, flag_h=10.5):
        super().__init__()
        self.codes = tuple(codes)
        self.size = size
        self.flag_w = flag_w
        self.flag_h = flag_h
        self._countries = self.codes

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        self.height = max(self.flag_h, self.size) + 8
        return self.width, self.height

    def draw(self):
        if not self.codes:
            return
        total = country_row_width(self.codes, self.size, self.flag_w,
                                  sep="  ·  ", short=False)
        x = (self.width - total) / 2.0
        draw_country_row(self.canv, self.codes, x, 3, size=self.size,
                         flag_w=self.flag_w, flag_h=self.flag_h,
                         color=INK, sep="  ·  ", short=False)

styles = {
    "body": ParagraphStyle(
        "body", fontName=BODY, fontSize=10, leading=14,
        alignment=TA_LEFT, firstLineIndent=0, spaceAfter=6.5,
        textColor=INK,
    ),
    "first": ParagraphStyle(
        "first", parent=None, fontName=BODY, fontSize=10, leading=14,
        autoLeading="max", alignment=TA_LEFT, spaceAfter=8.5, textColor=INK,
    ),
    "quote": ParagraphStyle(
        "quote", fontName=ITALIC, fontSize=9.8, leading=13.5,
        leftIndent=18, rightIndent=18, textColor=INK, spaceBefore=4, spaceAfter=8,
    ),
    "malay": ParagraphStyle(
        "malay", fontName=ITALIC, fontSize=9.4, leading=12.8,
        leftIndent=12, rightIndent=12, textColor=INK, spaceAfter=2,
    ),
    "arabic": ParagraphStyle(
        "arabic", fontName=ARABIC, fontSize=11, leading=16.8,
        alignment=TA_RIGHT, rightIndent=12, leftIndent=12, textColor=INK,
        spaceAfter=2,
    ),
    "arabic_title_sub": ParagraphStyle(
        "ats", fontName=ARABIC, fontSize=14.5, leading=22,
        alignment=TA_CENTER, textColor=INK, spaceAfter=8,
    ),
    "arabic_copyright": ParagraphStyle(
        "acr", fontName=ARABIC, fontSize=9, leading=12.6,
        alignment=TA_RIGHT, textColor=INK, spaceAfter=4,
    ),
    "arabic_epigraph": ParagraphStyle(
        "aep", fontName=ARABIC, fontSize=12, leading=19,
        alignment=TA_CENTER, textColor=INK, leftIndent=30, rightIndent=30,
        spaceAfter=8,
    ),
    "arabic_epigraph_attr": ParagraphStyle(
        "aea", fontName=ARABIC, fontSize=9.5, leading=14,
        alignment=TA_CENTER, textColor=INK,
    ),
    "map": ParagraphStyle(
        "map", fontName=MONO, fontSize=7.6, leading=9.6, textColor=INK,
        backColor=colors.HexColor("#F3EAD3"), borderPadding=10,
        borderColor=colors.HexColor("#D8C9A8"), borderWidth=0.6,
        spaceBefore=8, spaceAfter=12,
    ),
    "prologue_title": ParagraphStyle(
        "pt", fontName=BOLD, fontSize=22, leading=26, alignment=TA_CENTER,
        textColor=INK, spaceAfter=6, keepWithNext=True,
    ),
    "prologue_date": ParagraphStyle(
        "pd", fontName=ITALIC, fontSize=9.5, leading=14, alignment=TA_CENTER,
        textColor=INK, spaceAfter=22, keepWithNext=True,
    ),
    "part": ParagraphStyle(
        "part", fontName=BOLD, fontSize=8, leading=10, alignment=TA_CENTER,
        textColor=TOMATO, spaceAfter=14, keepWithNext=True,
    ),
    "chapter_num": ParagraphStyle(
        "cn", fontName=BOLD, fontSize=13, leading=16, alignment=TA_CENTER,
        textColor=INK, spaceAfter=6, keepWithNext=True,
    ),
    "chapter_title": ParagraphStyle(
        "ct", fontName=BOLD, fontSize=21, leading=25, alignment=TA_CENTER,
        textColor=INK, spaceAfter=14, keepWithNext=True,
    ),
    "section_title": ParagraphStyle(
        "st", fontName=BOLD, fontSize=19, leading=23, alignment=TA_CENTER,
        textColor=INK, spaceAfter=8, keepWithNext=True,
    ),
    "ornament": ParagraphStyle(
        "orn", fontName=BODY, fontSize=12, leading=16, alignment=TA_CENTER,
        textColor=TOMATO, spaceAfter=12, keepWithNext=True,
    ),
    "half": ParagraphStyle(
        "half", fontName=BOLD, fontSize=20, leading=24, alignment=TA_CENTER,
        textColor=INK,
    ),
    "title_big": ParagraphStyle(
        "tb", fontName=BOLD, fontSize=34, leading=38, alignment=TA_CENTER,
        textColor=INK, spaceAfter=8,
    ),
    "title_sub": ParagraphStyle(
        "ts", fontName=ITALIC, fontSize=12, leading=16, alignment=TA_CENTER,
        textColor=INK, spaceAfter=8,
    ),
    "title_author": ParagraphStyle(
        "ta", fontName=BOLD, fontSize=13, leading=17, alignment=TA_CENTER,
        textColor=INK, spaceAfter=28,
    ),
    "imprint": ParagraphStyle(
        "imp", fontName=BODY, fontSize=8.5, leading=12, alignment=TA_CENTER,
        textColor=INK,
    ),
    "copyright": ParagraphStyle(
        "cr", fontName=BODY, fontSize=7.9, leading=11, alignment=TA_LEFT,
        textColor=INK, spaceAfter=3,
    ),
    "epigraph": ParagraphStyle(
        "ep", fontName=ITALIC, fontSize=11.5, leading=17, alignment=TA_CENTER,
        textColor=INK, leftIndent=30, rightIndent=30, spaceAfter=8,
    ),
    "epigraph_attr": ParagraphStyle(
        "ea", fontName=BODY, fontSize=8.3, leading=11.5, alignment=TA_CENTER,
        textColor=INK,
    ),
}


# ---------------------------------------------------------------- markdown

_BIDI_STRIP_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


def parse_front_matter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    raw = text[3:end].strip()
    body = text[end + 4:].lstrip("\n")
    data = {}
    for line in raw.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            data[key.strip()] = value.strip()
    return data, body


def smart(text: str) -> str:
    text = re.sub(r'(^|[\s—–(\[{*“‘])"', r"\1“", text)
    text = text.replace('"', "”")
    text = re.sub(r"(^|[\s—–(\[{*“‘])'", r"\1‘", text)
    text = text.replace("'", "’")
    return text


def inline(text: str) -> str:
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"\*(.+?)\*", r"<i>\1</i>", text)
    return text


def prose(text: str) -> str:
    return inline(smart(text))


def _reshape_arabic(text: str) -> str:
    import arabic_reshaper
    normalized = unicodedata.normalize("NFC", text)
    return arabic_reshaper.reshape(normalized)


def _bidi_line(reshaped_line: str) -> str:
    from bidi.algorithm import get_display
    # The bundled python-bidi predates Unicode isolate support (it rejects
    # LRI/PDI), so degrade our source isolates to LRM marks: the embedded
    # phrase stays left-to-right and the surrounding Arabic is unaffected.
    prepared = reshaped_line.replace("\u2066", "\u200e").replace("\u2069", "\u200e")
    visual = get_display(prepared, base_dir="R")
    cleaned = _BIDI_STRIP_RE.sub("", visual)
    return re.sub(r" {2,}", " ", cleaned).strip(" ")


def arabic_text(text: str) -> str:
    """Shape Arabic for ReportLab and return it in visual (RTL) order."""
    if not text:
        return ""
    lines = text.splitlines()
    return "\n".join(
        _bidi_line(_reshape_arabic(line)) if line.strip() else ""
        for line in lines
    )


def _wrap_arabic_lines(
    text: str,
    style: ParagraphStyle,
    avail_width: float,
) -> tuple[list[str], list[tuple[str, bool]]]:
    """Wrap Arabic in logical word order, then apply BiDi per visual line."""
    if not text or not text.strip():
        return [], []

    font_name = style.fontName
    font_size = style.fontSize
    first_max_w = max(1.0, avail_width - style.leftIndent - style.rightIndent - style.firstLineIndent)
    later_max_w = max(1.0, avail_width - style.leftIndent - style.rightIndent)

    visual_lines: list[str] = []
    logical_lines: list[tuple[str, bool]] = []

    raw_paragraphs = text.splitlines()
    for raw_para in raw_paragraphs:
        clean = re.sub(r"[ \t]+", " ", raw_para.strip(" \t\r\n"))
        if not clean:
            visual_lines.append("")
            logical_lines.append(("", True))
            continue

        reshaped = _reshape_arabic(clean)
        words = [w for w in reshaped.split(" ") if w]
        if not words:
            visual_lines.append("")
            logical_lines.append(("", True))
            continue

        current_words: list[str] = []
        for word in words:
            max_w = first_max_w if not visual_lines else later_max_w
            candidate = current_words + [word]
            cand_logical = " ".join(candidate)
            cand_visual = _bidi_line(cand_logical)
            if pdfmetrics.stringWidth(cand_visual, font_name, font_size) <= max_w:
                current_words = candidate
                continue

            if current_words:
                cur_logical = " ".join(current_words)
                visual_lines.append(_bidi_line(cur_logical))
                logical_lines.append((cur_logical, False))
                current_words = []
                max_w = later_max_w

            if pdfmetrics.stringWidth(_bidi_line(word), font_name, font_size) <= max_w:
                current_words = [word]
            else:
                chunk = ""
                for ch in word:
                    test = chunk + ch
                    if chunk and pdfmetrics.stringWidth(_bidi_line(test), font_name, font_size) > max_w:
                        visual_lines.append(_bidi_line(chunk))
                        logical_lines.append((chunk, False))
                        max_w = later_max_w
                        chunk = ch
                    else:
                        chunk = test
                if chunk:
                    current_words = [chunk]

        if current_words:
            cur_logical = " ".join(current_words)
            visual_lines.append(_bidi_line(cur_logical))
            logical_lines.append((cur_logical, True))

    return visual_lines, logical_lines


def _join_logical_chunks(chunks: list[tuple[str, bool]]) -> str:
    if not chunks:
        return ""
    parts: list[str] = []
    for idx, (chunk, hard_break) in enumerate(chunks):
        parts.append(chunk)
        if idx < len(chunks) - 1:
            parts.append("\n" if hard_break else " ")
    return "".join(parts)


class ArabicParagraph(Flowable):
    """RTL Arabic paragraph wrapped in logical order before per-line BiDi."""

    def __init__(
        self,
        text: str,
        style: ParagraphStyle,
        *,
        _lines: list[str] | None = None,
        _logical_lines: list[tuple[str, bool]] | None = None,
        _wrapped_width: float | None = None,
    ):
        super().__init__()
        self.text = text
        self.style = style
        self._fixed_lines = _lines is not None
        self._lines: list[str] = list(_lines) if _lines is not None else []
        self._logical_lines: list[tuple[str, bool]] = list(_logical_lines) if _logical_lines is not None else []
        self._wrapped_width: float | None = _wrapped_width

    def wrap(self, availWidth: float, availHeight: float) -> tuple[float, float]:
        if not self._fixed_lines or self._wrapped_width != availWidth:
            self._lines, self._logical_lines = _wrap_arabic_lines(
                self.text, self.style, availWidth,
            )
            self._wrapped_width = availWidth
        self.width = availWidth
        self.height = len(self._lines) * self.style.leading
        return self.width, self.height

    def split(self, availWidth: float, availHeight: float) -> list[Flowable]:
        if not self.text or not self.text.strip():
            return []
        if self._wrapped_width != availWidth or not self._lines:
            self.wrap(availWidth, availHeight)
        lines = self._lines
        n = len(lines)
        if n == 0:
            return []
        leading = self.style.leading
        s = int(availHeight / float(leading)) if leading > 0 else n
        allow_orphans = getattr(self.style, "allowOrphans", 0)
        allow_widows = getattr(self.style, "allowWidows", 1)
        if (not allow_orphans and s <= 1) or s <= 0:
            return []
        if n <= s:
            return [self]
        if not allow_widows and n == s + 1:
            if (allow_orphans and n == 3) or n > 3:
                s -= 1
            else:
                return []

        p1 = ArabicParagraph(
            _join_logical_chunks(self._logical_lines[:s]) or self.text,
            self.style,
            _lines=lines[:s],
            _logical_lines=self._logical_lines[:s],
            _wrapped_width=self.width,
        )
        p1.width = self.width
        p1.height = s * leading

        style2 = self.style
        if style2.firstLineIndent != 0:
            style2 = deepcopy(style2)
            style2.firstLineIndent = 0
        rem_text = _join_logical_chunks(self._logical_lines[s:])
        p2 = ArabicParagraph(
            rem_text,
            style2,
            _lines=lines[s:],
            _logical_lines=self._logical_lines[s:],
            _wrapped_width=self.width,
        )
        p2.width = self.width
        p2.height = (n - s) * leading
        return [p1, p2]

    def draw(self) -> None:
        if not self._lines:
            return
        c = self.canv
        style = self.style
        c.saveState()
        c.setFont(style.fontName, style.fontSize)
        c.setFillColor(style.textColor)
        cur_y = self.height - style.fontSize
        left_x = style.leftIndent
        right_x = self.width - style.rightIndent
        center_x = left_x + (right_x - left_x) / 2.0
        n_lines = len(self._lines)

        for idx, line in enumerate(self._lines):
            if line:
                indent = style.firstLineIndent if idx == 0 else 0
                line_right = right_x - indent
                line_left = left_x + indent
                if style.alignment == TA_RIGHT:
                    c.drawRightString(line_right, cur_y, line)
                elif style.alignment == TA_CENTER:
                    c.drawCentredString(center_x, cur_y, line)
                elif style.alignment == TA_LEFT:
                    c.drawString(line_left, cur_y, line)
                elif style.alignment == TA_JUSTIFY and idx < n_lines - 1 and " " in line:
                    avail = line_right - line_left
                    n_spaces = line.count(" ")
                    line_w = pdfmetrics.stringWidth(line, style.fontName, style.fontSize)
                    extra = avail - line_w
                    if extra > 0 and n_spaces > 0:
                        tx = c.beginText(line_left, cur_y)
                        tx.setFont(style.fontName, style.fontSize)
                        tx.setWordSpace(extra / float(n_spaces))
                        tx.textOut(line)
                        tx.setWordSpace(0)
                        c.drawText(tx)
                    else:
                        c.drawRightString(line_right, cur_y, line)
                else:
                    c.drawRightString(line_right, cur_y, line)
            cur_y -= style.leading
        c.restoreState()


def markdown_blocks(body: str) -> list:
    """Turn a markdown body into a list of (kind, payload) blocks."""
    blocks = []
    lines = body.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.startswith("```"):
            code = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1
            blocks.append(("code", "\n".join(code)))
            continue
        if line.startswith(":::tri"):
            items = []
            i += 1
            while i < len(lines) and not lines[i].startswith(":::"):
                stripped = lines[i].strip()
                if stripped:
                    m = re.match(r"^(EN|MS|AR):?\s+(.*)$", stripped)
                    if m:
                        items.append((m.group(1), m.group(2)))
                    elif items:
                        prev_lang, prev_text = items[-1]
                        items[-1] = (prev_lang, f"{prev_text} {stripped}")
                i += 1
            i += 1
            blocks.append(("tri", items))
            continue
        if line.startswith("# "):
            blocks.append(("h1", line[2:].strip()))
            i += 1
            continue
        if line.startswith("> ") or line.rstrip() == ">":
            quote = []
            while i < len(lines) and (lines[i].startswith("> ") or lines[i].rstrip() == ">"):
                if lines[i].startswith("> "):
                    quote.append(lines[i][2:])
                i += 1
            blocks.append(("quote", " ".join(quote)))
            continue
        if line.startswith("- "):
            items = []
            while i < len(lines) and lines[i].startswith("- "):
                items.append(lines[i][2:])
                i += 1
            blocks.append(("list", items))
            continue
        para = [line]
        i += 1
        while (
            i < len(lines)
            and lines[i].strip()
            and not lines[i].startswith(("#", "```", "> ", "- ", ":::"))
            and lines[i].rstrip() != ">"
        ):
            para.append(lines[i])
            i += 1
        blocks.append(("p", " ".join(para)))
    return blocks


# ---------------------------------------------------------------- page furniture

def cream_page(c: _canvas.Canvas) -> None:
    c.saveState()
    c.setFillColor(CREAM)
    c.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
    c.restoreState()


def page_background(c: _canvas.Canvas, doc) -> None:
    cream_page(c)


def page_furniture(c: _canvas.Canvas, doc) -> None:
    """Page number plus the country marker, drawn once the page is laid out."""
    if doc.page > 1 and getattr(doc, "print_folio", False):
        c.saveState()
        c.setFont(BODY, 8.5)
        c.setFillColor(INK)
        c.drawCentredString(PAGE_W / 2, 0.42 * inch, str(doc.page))
        c.restoreState()
    codes = getattr(doc, "current_countries", ())
    if codes:
        draw_country_row(c, codes, 0.65 * inch, 0.40 * inch,
                         size=6.3, flag_w=12.5, flag_h=8.2, sep="  ·  ")


def back_cover_page(c: _canvas.Canvas, doc) -> None:
    """The outside back cover, drawn full-bleed on the final leaf."""
    draw_standalone_back_cover(c)


def draw_wheel(c: _canvas.Canvas, cx: float, cy: float, r: float) -> None:
    c.saveState()
    c.setLineWidth(2.4)
    c.setStrokeColor(INK)
    c.circle(cx, cy, r, stroke=1, fill=0)
    c.setLineWidth(0.9)
    for k in range(12):
        a = math.pi * 2 * k / 12
        c.line(cx, cy, cx + r * math.cos(a), cy + r * math.sin(a))
    c.setFillColor(TOMATO)
    c.circle(cx, cy, r * 0.11, stroke=0, fill=1)
    c.setFillColor(MUSTARD)
    c.setLineWidth(0)
    for k in range(4):
        a = math.pi * 2 * (k + 0.5) / 4
        c.circle(cx + r * 0.72 * math.cos(a), cy + r * 0.72 * math.sin(a), 4.2, stroke=0, fill=1)
    c.restoreState()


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


def draw_notebook_stack(c: _canvas.Canvas, x: float, y: float, w: float) -> None:
    book_h = w * 0.20
    for i, col in enumerate((TOMATO, BLUE, MUSTARD)):
        bx = x + i * w * 0.035
        by = y + i * book_h * 0.92
        c.saveState()
        c.translate(bx, by)
        c.rotate(-3 + i * 2.5)
        c.setFillColor(col)
        c.setStrokeColor(INK)
        c.setLineWidth(0.7)
        c.rect(0, 0, w, book_h, stroke=1, fill=1)
        c.setFillColor(CREAM)
        c.rect(w * 0.08, book_h * 0.18, w * 0.86, book_h * 0.64, stroke=0, fill=1)
        c.setStrokeColor(col)
        c.setLineWidth(0.5)
        for k in range(3):
            yy = book_h * (0.32 + k * 0.16)
            c.line(w * 0.14, yy, w * 0.88, yy)
        c.restoreState()


def draw_goat(c: _canvas.Canvas, x: float, y: float, s: float) -> None:
    """A small goat silhouette, for the goat that ate a notebook in Albania."""
    c.saveState()
    c.setFillColor(INK)
    body = c.beginPath()
    body.moveTo(x, y)
    body.lineTo(x + s * 0.9, y)
    body.lineTo(x + s * 0.9, y + s * 0.28)
    body.lineTo(x + s * 0.55, y + s * 0.34)
    body.lineTo(x + s * 0.18, y + s * 0.28)
    body.lineTo(x, y + s * 0.22)
    body.close()
    c.drawPath(body, stroke=0, fill=1)
    # head and horn
    c.rect(x + s * 0.84, y + s * 0.24, s * 0.16, s * 0.16, stroke=0, fill=1)
    horn = c.beginPath()
    horn.moveTo(x + s * 0.94, y + s * 0.40)
    horn.curveTo(x + s * 1.05, y + s * 0.50, x + s * 1.06, y + s * 0.62, x + s * 0.96, y + s * 0.66)
    horn.lineTo(x + s * 0.94, y + s * 0.56)
    horn.curveTo(x + s * 0.99, y + s * 0.52, x + s * 0.97, y + s * 0.46, x + s * 0.90, y + s * 0.42)
    horn.close()
    c.drawPath(horn, stroke=0, fill=1)
    # legs
    for dx in (0.18, 0.34, 0.60, 0.76):
        c.rect(x + s * dx, y - s * 0.30, s * 0.06, s * 0.32, stroke=0, fill=1)
    # tail
    c.setStrokeColor(INK)
    c.setLineWidth(max(0.8, s * 0.035))
    c.line(x + s * 0.02, y + s * 0.22, x - s * 0.08, y + s * 0.40)
    c.restoreState()


def draw_chicken_footprint(c: _canvas.Canvas, x: float, y: float, s: float) -> None:
    c.saveState()
    c.setStrokeColor(TOMATO)
    c.setLineWidth(max(1.0, s * 0.10))
    c.setLineCap(1)
    c.line(x, y, x - s * 0.35, y + s * 0.55)
    c.line(x, y, x, y + s * 0.62)
    c.line(x, y, x + s * 0.35, y + s * 0.55)
    c.setFillColor(TOMATO)
    c.circle(x, y - s * 0.05, s * 0.08, stroke=0, fill=1)
    c.restoreState()


def draw_sparkle(c: _canvas.Canvas, cx: float, cy: float, s: float, col) -> None:
    c.saveState()
    c.setFillColor(col)
    p = c.beginPath()
    p.moveTo(cx, cy + s)
    p.lineTo(cx + s * 0.22, cy + s * 0.22)
    p.lineTo(cx + s, cy)
    p.lineTo(cx + s * 0.22, cy - s * 0.22)
    p.lineTo(cx, cy - s)
    p.lineTo(cx - s * 0.22, cy - s * 0.22)
    p.lineTo(cx - s, cy)
    p.lineTo(cx - s * 0.22, cy + s * 0.22)
    p.close()
    c.drawPath(p, stroke=0, fill=1)
    c.restoreState()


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


def cover(c: _canvas.Canvas, doc) -> None:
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

    # The two inhabitants of the cover.
    draw_soccer_ball(c, 1.7 * inch, 3.75 * inch, 0.78 * inch)
    draw_compass(c, 4.35 * inch, 3.85 * inch, 0.45 * inch)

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


# ---------------------------------------------------------------- flowables

class Ornament(Paragraph):
    pass


class StartFolios(Flowable):
    """Zero-size marker: printed page numbers begin from this page."""

    _start_folios = True

    def wrap(self, availWidth, availHeight):
        return (0, 0)

    def draw(self):
        pass


def ornament() -> Paragraph:
    return Paragraph("·  ·  ·", styles["ornament"])


NUM_WORDS = {1: "ONE", 2: "TWO", 3: "THREE", 4: "FOUR", 5: "FIVE", 6: "SIX", 7: "SEVEN", 8: "EIGHT"}


def chapter_heading(num: int, title: str, part: str, countries: tuple = ()) -> list:
    num_p = Paragraph(NUM_WORDS.get(num, str(num)), styles["chapter_num"])
    num_p._toc_entry = (0, prose(f"{num}. {title}"))
    part_p = Paragraph(prose(part.upper()), styles["part"]) if part else Spacer(1, 0)
    title_p = Paragraph(prose(title), styles["chapter_title"])
    journey = JourneyLine(tuple(countries) or CHAPTER_COUNTRIES.get(num, ()))
    return [Spacer(1, 0.55 * inch), part_p, num_p, title_p, journey, ornament()]


def render_blocks(blocks: list, first_paragraph: bool = True) -> list:
    out = []
    for kind, payload in blocks:
        if kind == "p":
            style = styles["first"] if first_paragraph else styles["body"]
            text = prose(payload)
            if first_paragraph:
                # simple drop cap
                m = re.match(r"^((?:<(?:b|i)>)*)([A-Za-z])(.*)$", text, re.S)
                if m:
                    text = f'{m.group(1)}<font size="30">{m.group(2)}</font>{m.group(3)}'
                first_paragraph = False
            out.append(Paragraph(text, style))
        elif kind == "h1":
            p = Paragraph(prose(payload), styles["section_title"])
            p._toc_entry = (0, prose(payload))
            out.append(p)
        elif kind == "quote":
            out.append(Paragraph(prose(payload), styles["quote"]))
        elif kind == "list":
            for item in payload:
                out.append(Paragraph(prose(item), styles["body"], bulletText="•"))
        elif kind == "code":
            out.append(KeepTogether(Preformatted(payload, styles["map"])))
        elif kind == "tri":
            for lang, text in payload:
                if lang == "EN":
                    out.append(Paragraph(prose(text), styles["body"]))
                elif lang == "MS":
                    out.append(Paragraph(prose(text), styles["malay"]))
                else:
                    out.append(ArabicParagraph(text, styles["arabic"]))
                out.append(Spacer(1, 3))
            out.append(Spacer(1, 6))
    return out


# ---------------------------------------------------------------- document

class BookDoc(BaseDocTemplate):
    current_countries: tuple = ()
    print_folio: bool = False

    def beforeDocument(self):
        # multiBuild runs the document more than once; start each pass clean.
        self.current_countries = ()
        self.print_folio = False

    def afterFlowable(self, flowable):
        if hasattr(flowable, "_toc_entry"):
            level, text = flowable._toc_entry
            self.notify("TOCEntry", (level, text, self.page))
        if hasattr(flowable, "_countries"):
            self.current_countries = tuple(flowable._countries)
        if getattr(flowable, "_start_folios", False):
            self.print_folio = True


def _natural_key(path: Path) -> tuple:
    parts = re.split(r"(\d+)", path.name)
    return tuple(int(p) if p.isdigit() else p for p in parts)


def story() -> list:
    s = []
    s.append(NextPageTemplate("plain"))
    s.append(PageBreak())

    # half title
    s += [Spacer(1, 2.6 * inch), Paragraph("OUTRIDING THE MAP", styles["half"]), PageBreak()]
    # title page
    s += [
        Spacer(1, 1.6 * inch),
        Paragraph("OUTRIDING<br/>THE MAP", styles["title_big"]),
        Paragraph("The Ten-Year Bicycle Ride from London to Kuala Lumpur", styles["title_sub"]),
        Paragraph("Kembara Berbasikal: Sepuluh Tahun dari London ke Kuala Lumpur", styles["title_sub"]),
        ArabicParagraph("رحلة الدراجة: عشر سنوات من لندن إلى كوالالمبور", styles["arabic_title_sub"]),
        Paragraph("ETHELRED FERNSBY", styles["title_author"]),
        Spacer(1, 2.3 * inch),
        Paragraph("FERN &amp; SPOKE PRESS", styles["imprint"]),
        Paragraph("UNITED KINGDOM", styles["imprint"]),
        PageBreak(),
    ]
    # copyright
    copyright_groups = [
        ("First proof edition, December 2026.",
         "Edisi Pruf Pertama, Disember 2026.",
         "الطبعة التجريبية الأولى، ديسمبر 2026."),
        ("Text © Ethelred Fernsby, 2026. Cover and interior design © Fern & Spoke Press.",
         "Teks © Ethelred Fernsby, 2026. Reka bentuk kulit dan dalaman © Fern & Spoke Press.",
         "النص © إيثيلريد فيرنزبي، 2026. تصميم الغلاف والتصميم الداخلي © دار فيرن آند سبوك للنشر"),
        ("All places named in this book are real. Most of the people are. Some names have been changed to protect the innocent, the guilty, and the goat.",
         "Semua tempat dalam buku ni memang wujud. Kebanyakan orangnya pun wujud. Ada beberapa nama terpaksa ditukar demi menjaga hati yang tak bersalah, yang bersalah, dan juga kambing tu.",
         "كل الأماكن المذكورة هون حقيقية، وأغلب الناس كمان. بس غيرنا شوية أسماء عشان نحمي البريء، والمذنب، والعنزة."),
        ("Set in Georgia. Printed on the road, which is why the pages smell faintly of chain oil.",
         "Ditaip menggunakan fon Georgia. Dicetak tepi jalan, sebab tu muka surat dia ada bau-bau minyak rantai basikal sikit.",
         "مكتوب بخط جورجيا، وانطبع عالطريق، عشان هيك ريحة الصفحات شوية زيت جنزير."),
        ("A catalogue record for this book is available from the British Library under a name that is not this one, because the librarian laughed.",
         "Rekod katalog buku ni ada dekat British Library bawah nama lain, sebab pustakawan dia tergelak masa daftar.",
         "سجل الفهرسة تبع هالكتاب موجود بالمكتبة البريطانية بس تحت اسم ثاني، لإنه أمين المكتبة فرط من الضحك."),
    ]
    s.append(Spacer(1, 1.7 * inch))
    for en, ms, ar in copyright_groups:
        s.append(Paragraph(prose(en), styles["copyright"]))
        s.append(Paragraph(prose(ms), styles["copyright"]))
        s.append(ArabicParagraph(ar, styles["arabic_copyright"]))
        s.append(Spacer(1, 5))
    s.append(PageBreak())

    # epigraph
    s += [
        Spacer(1, 2.6 * inch),
        Paragraph("A map is a promise.<br/>A road is what happens next.", styles["epigraph"]),
        Paragraph("Peta tu cuma janji.<br/>Jalan kat depan tu lah cerita sebenar.", styles["epigraph"]),
        ArabicParagraph("الخريطة مجرد وعد.\nوالطريق هو اللي بصير بعدين.", styles["arabic_epigraph"]),
        Paragraph("— Crispin Fernsby, in a kitchen, with cake on his hands", styles["epigraph_attr"]),
        Paragraph("— Crispin Fernsby, dekat dapur, dengan tangan penuh kek", styles["epigraph_attr"]),
        ArabicParagraph("— كريسبين فيرنزبي، بالمطبخ، وإيديه ملزّقة كيك", styles["arabic_epigraph_attr"]),
        PageBreak(),
    ]


    # contents
    toc = TableOfContents(tableStyle=TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    toc.levelStyles = [ParagraphStyle(
        name="TOC", fontName=BODY, fontSize=9.2, leading=12, textColor=INK,
        leftIndent=10, rightIndent=10,
    )]
    toc.dotsMinLevel = 0
    s += [Spacer(1, 0.9 * inch), Paragraph("CONTENTS", styles["chapter_num"]),
          Spacer(1, 22), toc, PageBreak()]

    # prologue
    pro = BOOK / "front-matter.md"
    if pro.exists():
        _, body = parse_front_matter(pro.read_text(encoding="utf-8-sig"))
        blocks = markdown_blocks(body)
        heading = Paragraph("Before We Start", styles["prologue_title"])
        heading._toc_entry = (0, "Before We Start")
        s.append(StartFolios())
        s.append(heading)
        if blocks and blocks[0][0] == "p":
            s.append(Paragraph(prose(blocks[0][1]), styles["prologue_date"]))
            blocks = blocks[1:]
        s += render_blocks(blocks)
        s.append(PageBreak())

    # chapters
    chapters = sorted(
        (p for p in (BOOK / "chapters").glob("ch*.md") if ".tmp" not in p.name),
        key=_natural_key,
    )
    for index, path in enumerate(chapters):
        meta, body = parse_front_matter(path.read_text(encoding="utf-8-sig"))
        num = int(meta.get("number", 1))
        title = meta.get("title", path.stem)
        part = meta.get("part", "")
        heading = chapter_heading(num, title, part)
        blocks = markdown_blocks(body)
        s += heading + render_blocks(blocks)
        if index < len(chapters) - 1:
            s.append(PageBreak())

    # Two blank pages close the book block (keeping the interior a multiple
    # of four pages for signatures), then the outside back cover.
    s.append(NextPageTemplate("blank"))
    s.append(PageBreak())
    s.append(PageBreak())
    s.append(NextPageTemplate("backcover"))
    s.append(PageBreak())
    s.append(Spacer(1, 1))
    return s


def main() -> None:
    out = DIST / "Outriding-the-Map_proof.pdf"
    doc = BookDoc(
        str(out), pagesize=(PAGE_W, PAGE_H),
        leftMargin=0.65 * inch, rightMargin=0.65 * inch,
        topMargin=0.65 * inch, bottomMargin=0.65 * inch,
        title="Outriding the Map", author="Ethelred Fernsby",
        subject="A ten-year bicycle journey from London to Kuala Lumpur",
    )
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="main")
    doc.addPageTemplates([
        PageTemplate(id="cover", frames=[frame], onPage=cover),
        PageTemplate(id="plain", frames=[frame], onPage=page_background, onPageEnd=page_furniture),
        PageTemplate(id="body", frames=[frame], onPage=page_background, onPageEnd=page_furniture),
        PageTemplate(id="blank", frames=[frame], onPage=page_background),
        PageTemplate(id="backcover", frames=[frame], onPage=back_cover_page),
    ])
    doc.multiBuild(story())
    print(f"Built {out}")


if __name__ == "__main__":
    main()