"""Build the Oxford Heritage Edition interior PDF with ReportLab.

Usage: python tools/build_book_contents.py
Output: book/dist/Outriding-the-Map_contents.pdf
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
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

ROOT = Path(__file__).resolve().parent.parent
BOOK = ROOT / "book"
DIST = BOOK / "dist"
DIST.mkdir(parents=True, exist_ok=True)

PAGE_W, PAGE_H = 6 * inch, 9 * inch
CREAM = colors.HexColor("#FBF5E6")
PARCHMENT = colors.HexColor("#F4ECD6")
INK = colors.HexColor("#14223D")       # Deep Oxford Navy
TOMATO = colors.HexColor("#B5332E")    # Oxford Oxblood Crimson
MUSTARD = colors.HexColor("#C79222")   # Antique Brass Gold
GREEN = colors.HexColor("#2B5E42")     # Bodleian Forest Green
BLUE = colors.HexColor("#27588A")      # Oxford Cerulean
MUTED = colors.HexColor("#635846")     # Archival Warm Stone
PAPER_LINE = colors.HexColor("#D5C5A3")

FONT_DIR = Path("C:/Windows/Fonts")
_DROP_CAP_SIZE = 24
_DROP_CAP_COLOR = "#B5332E"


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
            "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        )),
        "bold": ("georgiab.ttf", "Georgia-Bold", (
            "/Library/Fonts/Georgia Bold.ttf",
            "/System/Library/Fonts/Supplemental/Georgia Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        )),
        "italic": ("georgiai.ttf", "Georgia-Italic", (
            "/Library/Fonts/Georgia Italic.ttf",
            "/System/Library/Fonts/Supplemental/Georgia Italic.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf",
        )),
        "bolditalic": ("georgiaz.ttf", "Georgia-BoldItalic", (
            "/Library/Fonts/Georgia Bold Italic.ttf",
            "/System/Library/Fonts/Supplemental/Georgia Bold Italic.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSerif-BoldItalic.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-BoldItalic.ttf",
        )),
        "mono": ("consola.ttf", "Consolas", (
            "/Library/Fonts/Supplemental/Courier New.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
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

from reportlab import rl_config as _rl_config
_rl_config.canvas_basefontname = BODY
if hasattr(_rl_config, "_SAVED"):
    _rl_config._SAVED["canvas_basefontname"] = BODY

from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (
    BaseDocTemplate, Flowable, Frame, KeepTogether, NextPageTemplate,
    PageBreak, PageTemplate, Paragraph, Preformatted, Spacer, TableStyle,
)
from reportlab.platypus.tableofcontents import TableOfContents
from reportlab.pdfgen import canvas as _canvas

ParagraphStyle.defaults["fontName"] = BODY
ParagraphStyle.defaults["bulletFontName"] = BODY


# ---------------------------------------------------------------- countries & flags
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
    weights = weights or [1] * len(cols)
    total = float(sum(weights))
    cursor = y + h
    for col, weight in zip(cols, weights):
        bh = h * weight / total
        cursor -= bh
        _rect(c, x, cursor, w, bh, col)


def _bands_v(c, x, y, w, h, cols):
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


def _flag_fr(c, x, y, w, h): _bands_v(c, x, y, w, h, [FLAG_BLUE, FLAG_WHITE, FLAG_RED])
def _flag_be(c, x, y, w, h): _bands_v(c, x, y, w, h, [FLAG_BLACK, FLAG_YELLOW, FLAG_RED])
def _flag_nl(c, x, y, w, h): _bands_h(c, x, y, w, h, [FLAG_RED, FLAG_WHITE, FLAG_BLUE])
def _flag_de(c, x, y, w, h): _bands_h(c, x, y, w, h, [FLAG_BLACK, FLAG_RED, FLAG_GOLD])
def _flag_it(c, x, y, w, h): _bands_v(c, x, y, w, h, [FLAG_GREEN, FLAG_WHITE, FLAG_RED])
def _flag_at(c, x, y, w, h): _bands_h(c, x, y, w, h, [FLAG_RED, FLAG_WHITE, FLAG_RED])
def _flag_am(c, x, y, w, h): _bands_h(c, x, y, w, h, [FLAG_RED, FLAG_BLUE, colors.HexColor("#F2A800")])
def _flag_ru(c, x, y, w, h): _bands_h(c, x, y, w, h, [FLAG_WHITE, FLAG_BLUE, FLAG_RED])


def _flag_ch(c, x, y, w, h):
    _rect(c, x, y, w, h, FLAG_RED)
    cw, ch = w * 0.20, h * 0.62
    _rect(c, x + (w - cw) / 2, y + (h - ch) / 2, cw, ch, FLAG_WHITE)
    _rect(c, x + (w - ch) / 2, y + (h - cw) / 2, ch, cw, FLAG_WHITE)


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
        _rect(c, x, y + h - (k + 1) * stripe, w, stripe, FLAG_BLUE if k % 2 == 0 else FLAG_WHITE)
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
    for fx, fy in ((0.32, 0.82), (0.38, 0.72), (0.38, 0.58), (0.32, 0.48)):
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
    c.setLineWidth(0.65)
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

    def __init__(self, codes, size=7.6, flag_w=14.5, flag_h=9.5):
        super().__init__()
        self.codes = tuple(codes)
        self.size = size
        self.flag_w = flag_w
        self.flag_h = flag_h
        self._countries = self.codes

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        self.height = max(self.flag_h, self.size) + 4
        return self.width, self.height

    def draw(self):
        if not self.codes:
            return
        total = country_row_width(self.codes, self.size, self.flag_w,
                                  sep="  ·  ", short=False)
        x = (self.width - total) / 2.0
        draw_country_row(self.canv, self.codes, x, 2, size=self.size,
                         flag_w=self.flag_w, flag_h=self.flag_h,
                         color=INK, sep="  ·  ", short=False)


# ---------------------------------------------------------------- styles & auto-budget profiles
styles = {
    "body": ParagraphStyle(
        "body", fontName=BODY, fontSize=9.5, leading=12.5,
        alignment=TA_LEFT, firstLineIndent=0, spaceAfter=4.0, textColor=INK, bulletFontName=BODY,
    ),
    "first": ParagraphStyle(
        "first", parent=None, fontName=BODY, fontSize=9.5, leading=12.5,
        autoLeading="max", alignment=TA_LEFT, spaceAfter=5.0, textColor=INK,
    ),
    "quote": ParagraphStyle(
        "quote", fontName=ITALIC, fontSize=9.1, leading=12.1,
        leftIndent=18, rightIndent=18, textColor=MUTED, spaceBefore=3.5, spaceAfter=5.5,
    ),
    "malay": ParagraphStyle(
        "malay", fontName=ITALIC, fontSize=9.0, leading=11.8,
        leftIndent=12, rightIndent=10, textColor=colors.HexColor("#2C3E58"), spaceAfter=1.5,
    ),
    "arabic": ParagraphStyle(
        "arabic", fontName=ARABIC, fontSize=10.2, leading=15.0,
        alignment=TA_RIGHT, rightIndent=12, leftIndent=10, textColor=INK, spaceAfter=1.5,
    ),
    "arabic_title_sub": ParagraphStyle(
        "ats", fontName=ARABIC, fontSize=14.0, leading=21,
        alignment=TA_CENTER, textColor=INK, spaceAfter=8,
    ),
    "arabic_copyright": ParagraphStyle(
        "acr", fontName=ARABIC, fontSize=8.6, leading=12.0,
        alignment=TA_RIGHT, textColor=INK, spaceAfter=3.5,
    ),
    "arabic_epigraph": ParagraphStyle(
        "aep", fontName=ARABIC, fontSize=12, leading=19,
        alignment=TA_CENTER, textColor=INK, leftIndent=28, rightIndent=28, spaceAfter=8,
    ),
    "arabic_epigraph_attr": ParagraphStyle(
        "aea", fontName=ARABIC, fontSize=9.5, leading=14,
        alignment=TA_CENTER, textColor=MUTED,
    ),
    "map": ParagraphStyle(
        "map", fontName=MONO, fontSize=7.2, leading=8.9, textColor=INK,
        backColor=PARCHMENT, borderPadding=8,
        borderColor=INK, borderWidth=0.65,
        spaceBefore=5, spaceAfter=8,
    ),
    "prologue_title": ParagraphStyle(
        "pt", fontName=BOLD, fontSize=19, leading=23, alignment=TA_CENTER,
        textColor=INK, spaceAfter=4, keepWithNext=True,
    ),
    "prologue_date": ParagraphStyle(
        "pd", fontName=ITALIC, fontSize=9.2, leading=13, alignment=TA_CENTER,
        textColor=MUTED, spaceAfter=12, keepWithNext=True,
    ),
    "part": ParagraphStyle(
        "part", fontName=BOLD, fontSize=7.4, leading=9.5, alignment=TA_CENTER,
        textColor=TOMATO, spaceAfter=6, keepWithNext=True,
    ),
    "chapter_num": ParagraphStyle(
        "cn", fontName=BOLD, fontSize=9.8, leading=13, alignment=TA_CENTER,
        textColor=MUTED, spaceAfter=4, keepWithNext=True,
    ),
    "chapter_title": ParagraphStyle(
        "ct", fontName=BOLD, fontSize=18, leading=22, alignment=TA_CENTER,
        textColor=INK, spaceAfter=6, keepWithNext=True,
    ),
    "section_title": ParagraphStyle(
        "st", fontName=BOLD, fontSize=16.5, leading=20.5, alignment=TA_CENTER,
        textColor=INK, spaceAfter=6, keepWithNext=True,
    ),
    "ornament": ParagraphStyle(
        "orn", fontName=BODY, fontSize=10.5, leading=13, alignment=TA_CENTER,
        textColor=TOMATO, spaceAfter=6, keepWithNext=True,
    ),
    "half": ParagraphStyle(
        "half", fontName=BOLD, fontSize=20, leading=24, alignment=TA_CENTER, textColor=INK,
    ),
    "title_kicker": ParagraphStyle(
        "tk", fontName=BOLD, fontSize=7.5, leading=10, alignment=TA_CENTER,
        textColor=MUTED, spaceAfter=10,
    ),
    "title_big": ParagraphStyle(
        "tb", fontName=BOLD, fontSize=32, leading=36, alignment=TA_CENTER,
        textColor=INK, spaceAfter=8,
    ),
    "title_sub": ParagraphStyle(
        "ts", fontName=ITALIC, fontSize=11.5, leading=15.5, alignment=TA_CENTER,
        textColor=BLUE, spaceAfter=6,
    ),
    "title_author": ParagraphStyle(
        "ta", fontName=BOLD, fontSize=12.5, leading=16.5, alignment=TA_CENTER,
        textColor=INK, spaceAfter=20,
    ),
    "imprint": ParagraphStyle(
        "imp", fontName=BODY, fontSize=8.3, leading=11.5, alignment=TA_CENTER, textColor=INK,
    ),
    "copyright": ParagraphStyle(
        "cr", fontName=BODY, fontSize=7.7, leading=10.6, alignment=TA_LEFT,
        textColor=INK, spaceAfter=2.5,
    ),
    "epigraph": ParagraphStyle(
        "ep", fontName=ITALIC, fontSize=11.2, leading=16.5, alignment=TA_CENTER,
        textColor=INK, leftIndent=28, rightIndent=28, spaceAfter=8,
    ),
    "epigraph_attr": ParagraphStyle(
        "ea", fontName=BODY, fontSize=8.2, leading=11.5, alignment=TA_CENTER, textColor=MUTED,
    ),
}

# Guaranteed <= 699 page step-down profiles (zero deleted text).
TYPOGRAPHY_PROFILES = (
    # (name, body_sz, body_lead, body_gap, first_gap, malay_sz, malay_lead, ar_sz, ar_lead, drop_sz)
    ("Oxford Trade",   9.5, 12.5, 4.0, 5.0, 9.0, 11.8, 10.2, 15.0, 24),
    ("Oxford Compact", 9.2, 12.0, 3.4, 4.4, 8.7, 11.4,  9.8, 14.2, 22),
    ("Oxford Pocket",  8.9, 11.6, 2.9, 3.8, 8.4, 11.0,  9.4, 13.6, 21),
    ("Oxford Ultra",   8.6, 11.2, 2.4, 3.2, 8.1, 10.6,  9.0, 13.0, 20),
)


def apply_typography_profile(profile: tuple) -> str:
    global _DROP_CAP_SIZE
    name, b_sz, b_lead, b_gap, f_gap, m_sz, m_lead, a_sz, a_lead, drop_sz = profile
    styles["body"].fontSize = b_sz
    styles["body"].leading = b_lead
    styles["body"].spaceAfter = b_gap
    styles["first"].fontSize = b_sz
    styles["first"].leading = b_lead
    styles["first"].spaceAfter = f_gap
    styles["malay"].fontSize = m_sz
    styles["malay"].leading = m_lead
    styles["arabic"].fontSize = a_sz
    styles["arabic"].leading = a_lead
    styles["quote"].fontSize = max(8.3, b_sz - 0.3)
    styles["quote"].leading = max(11.0, b_lead - 0.4)
    _DROP_CAP_SIZE = drop_sz
    return name


# ---------------------------------------------------------------- markdown & Arabic BiDi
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
    return arabic_reshaper.reshape(unicodedata.normalize("NFC", text))


def _bidi_line(reshaped_line: str) -> str:
    from bidi.algorithm import get_display
    prepared = reshaped_line.replace("\u2066", "\u200e").replace("\u2069", "\u200e")
    visual = get_display(prepared, base_dir="R")
    cleaned = _BIDI_STRIP_RE.sub("", visual)
    return re.sub(r" {2,}", " ", cleaned).strip(" ")


def arabic_text(text: str) -> str:
    if not text:
        return ""
    return "\n".join(
        _bidi_line(_reshape_arabic(line)) if line.strip() else ""
        for line in text.splitlines()
    )


def _wrap_arabic_lines(
    text: str, style: ParagraphStyle, avail_width: float,
) -> tuple[list[str], list[tuple[str, bool]]]:
    if not text or not text.strip():
        return [], []
    font_name, font_size = style.fontName, style.fontSize
    first_max_w = max(1.0, avail_width - style.leftIndent - style.rightIndent - style.firstLineIndent)
    later_max_w = max(1.0, avail_width - style.leftIndent - style.rightIndent)
    visual_lines: list[str] = []
    logical_lines: list[tuple[str, bool]] = []

    for raw_para in text.splitlines():
        clean = re.sub(r"[ \t]+", " ", raw_para.strip(" \t\r\n"))
        if not clean:
            visual_lines.append("")
            logical_lines.append(("", True))
            continue
        words = [w for w in _reshape_arabic(clean).split(" ") if w]
        if not words:
            visual_lines.append("")
            logical_lines.append(("", True))
            continue
        current_words: list[str] = []
        for word in words:
            max_w = first_max_w if not visual_lines else later_max_w
            candidate = current_words + [word]
            cand_logical = " ".join(candidate)
            if pdfmetrics.stringWidth(_bidi_line(cand_logical), font_name, font_size) <= max_w:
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
    def __init__(self, text: str, style: ParagraphStyle, *,
                 _lines: list[str] | None = None,
                 _logical_lines: list[tuple[str, bool]] | None = None,
                 _wrapped_width: float | None = None):
        super().__init__()
        self.text = text
        self.style = style
        self._fixed_lines = _lines is not None
        self._lines = list(_lines) if _lines is not None else []
        self._logical_lines = list(_logical_lines) if _logical_lines is not None else []
        self._wrapped_width = _wrapped_width

    def wrap(self, availWidth: float, availHeight: float) -> tuple[float, float]:
        if not self._fixed_lines or self._wrapped_width != availWidth:
            self._lines, self._logical_lines = _wrap_arabic_lines(self.text, self.style, availWidth)
            self._wrapped_width = availWidth
        self.width = availWidth
        self.height = len(self._lines) * self.style.leading
        return self.width, self.height

    def split(self, availWidth: float, availHeight: float) -> list[Flowable]:
        if not self.text or not self.text.strip():
            return []
        if self._wrapped_width != availWidth or not self._lines:
            self.wrap(availWidth, availHeight)
        lines, n = self._lines, len(self._lines)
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
            _join_logical_chunks(self._logical_lines[:s]) or self.text, self.style,
            _lines=lines[:s], _logical_lines=self._logical_lines[:s], _wrapped_width=self.width,
        )
        p1.width, p1.height = self.width, s * leading
        style2 = deepcopy(self.style) if self.style.firstLineIndent != 0 else self.style
        if style2 is not self.style:
            style2.firstLineIndent = 0
        p2 = ArabicParagraph(
            _join_logical_chunks(self._logical_lines[s:]), style2,
            _lines=lines[s:], _logical_lines=self._logical_lines[s:], _wrapped_width=self.width,
        )
        p2.width, p2.height = self.width, (n - s) * leading
        return [p1, p2]

    def draw(self) -> None:
        if not self._lines:
            return
        c, style = self.canv, self.style
        c.saveState()
        c.setFont(style.fontName, style.fontSize)
        c.setFillColor(style.textColor)
        cur_y = self.height - style.fontSize
        left_x, right_x = style.leftIndent, self.width - style.rightIndent
        center_x = left_x + (right_x - left_x) / 2.0
        n_lines = len(self._lines)
        for idx, line in enumerate(self._lines):
            if line:
                indent = style.firstLineIndent if idx == 0 else 0
                line_right, line_left = right_x - indent, left_x + indent
                if style.alignment == TA_RIGHT:
                    c.drawRightString(line_right, cur_y, line)
                elif style.alignment == TA_CENTER:
                    c.drawCentredString(center_x, cur_y, line)
                elif style.alignment == TA_LEFT:
                    c.drawString(line_left, cur_y, line)
                elif style.alignment == TA_JUSTIFY and idx < n_lines - 1 and " " in line:
                    avail, n_spaces = line_right - line_left, line.count(" ")
                    extra = avail - pdfmetrics.stringWidth(line, style.fontName, style.fontSize)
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


# ---------------------------------------------------------------- Oxford page furniture & illustrations
def cream_page(c: _canvas.Canvas) -> None:
    """Kept for build_book_cover.py to import; interior stays transparent for print."""
    c.saveState()
    c.setFillColor(CREAM)
    c.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
    c.restoreState()


def page_background(c: _canvas.Canvas, doc) -> None:
    pass


def page_oxford_title_border(c: _canvas.Canvas, doc) -> None:
    """Architectural double-rule Oxford border with corner sparkles for Title Page."""
    c.saveState()
    m = 0.48 * inch
    gap = 3.5
    c.setStrokeColor(INK)
    c.setLineWidth(1.0)
    c.rect(m, m, PAGE_W - 2 * m, PAGE_H - 2 * m, stroke=1, fill=0)
    c.setStrokeColor(MUSTARD)
    c.setLineWidth(0.5)
    c.rect(m + gap, m + gap, PAGE_W - 2 * (m + gap), PAGE_H - 2 * (m + gap), stroke=1, fill=0)
    for cx in (m + gap, PAGE_W - m - gap):
        for cy in (m + gap, PAGE_H - m - gap):
            draw_sparkle(c, cx, cy, 4.0, TOMATO)
    c.restoreState()


def _truncate_text(text: str, font: str, size: float, max_w: float) -> str:
    if pdfmetrics.stringWidth(text, font, size) <= max_w:
        return text
    while len(text) > 4 and pdfmetrics.stringWidth(text + "…", font, size) > max_w:
        text = text[:-1]
    return text.rstrip() + "…"


def page_furniture(c: _canvas.Canvas, doc) -> None:
    """Oxford running header, centered classic folio, and outer-edge flags."""
    print_folio = getattr(doc, "print_folio", False)
    if doc.page > 1 and print_folio:
        c.saveState()
        # Running header suppressed on chapter/prologue opening pages.
        chap = getattr(doc, "current_chapter", "")
        if chap and doc.page != getattr(doc, "suppress_header_on_page", -1):
            hdr_y = PAGE_H - 0.42 * inch
            rule_y = PAGE_H - 0.49 * inch
            c.setStrokeColor(PAPER_LINE)
            c.setLineWidth(0.45)
            c.line(doc.leftMargin, rule_y, PAGE_W - doc.rightMargin, rule_y)
            c.setFont(ITALIC, 7.4)
            c.setFillColor(MUTED)
            if doc.page % 2 == 0:
                c.drawString(doc.leftMargin, hdr_y, "Outriding the Map")
            else:
                txt = _truncate_text(chap, ITALIC, 7.4, doc.width * 0.88)
                c.drawRightString(PAGE_W - doc.rightMargin, hdr_y, txt)

        # Classic centered folio
        c.setFont(BODY, 8.3)
        c.setFillColor(INK)
        c.drawCentredString(PAGE_W / 2, 0.43 * inch, f"·  {doc.page}  ·")
        c.restoreState()

    codes = getattr(doc, "current_countries", ())
    if codes:
        if doc.page % 2 == 1:
            row_w = country_row_width(codes, 6.2, 12.0, sep="  ·  ")
            x = PAGE_W - doc.rightMargin - row_w
        else:
            x = doc.leftMargin
        draw_country_row(c, codes, x, 0.41 * inch,
                         size=6.2, flag_w=12.0, flag_h=8.0, sep="  ·  ")


def draw_wheel(c: _canvas.Canvas, cx: float, cy: float, r: float) -> None:
    """Proportionally scaled British roadster bicycle wheel & brass studs."""
    c.saveState()
    c.setLineWidth(max(0.85, r * 0.085))
    c.setStrokeColor(INK)
    c.circle(cx, cy, r, stroke=1, fill=0)
    c.setLineWidth(max(0.45, r * 0.032))
    c.setStrokeColor(MUSTARD)
    c.circle(cx, cy, r * 0.88, stroke=1, fill=0)
    c.setStrokeColor(INK)
    c.setLineWidth(max(0.40, r * 0.028))
    for k in range(16):
        a = math.pi * 2 * k / 16
        c.line(cx, cy, cx + r * 0.88 * math.cos(a), cy + r * 0.88 * math.sin(a))
    c.setFillColor(TOMATO)
    c.circle(cx, cy, max(1.2, r * 0.14), stroke=0, fill=1)
    c.setFillColor(CREAM)
    c.circle(cx, cy, max(0.5, r * 0.05), stroke=0, fill=1)
    c.setFillColor(MUSTARD)
    for k in range(4):
        a = math.pi * 2 * (k + 0.5) / 4
        c.circle(cx + r * 0.68 * math.cos(a), cy + r * 0.68 * math.sin(a),
                 max(0.9, r * 0.068), stroke=0, fill=1)
    c.restoreState()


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
    c.rect(x + s * 0.84, y + s * 0.24, s * 0.16, s * 0.16, stroke=0, fill=1)
    horn = c.beginPath()
    horn.moveTo(x + s * 0.94, y + s * 0.40)
    horn.curveTo(x + s * 1.05, y + s * 0.50, x + s * 1.06, y + s * 0.62, x + s * 0.96, y + s * 0.66)
    horn.lineTo(x + s * 0.94, y + s * 0.56)
    horn.curveTo(x + s * 0.99, y + s * 0.52, x + s * 0.97, y + s * 0.46, x + s * 0.90, y + s * 0.42)
    horn.close()
    c.drawPath(horn, stroke=0, fill=1)
    for dx in (0.18, 0.34, 0.60, 0.76):
        c.rect(x + s * dx, y - s * 0.30, s * 0.06, s * 0.32, stroke=0, fill=1)
    c.setStrokeColor(INK)
    c.setLineWidth(max(0.8, s * 0.035))
    c.line(x + s * 0.02, y + s * 0.22, x - s * 0.08, y + s * 0.40)
    c.restoreState()


def draw_chicken_footprint(c: _canvas.Canvas, x: float, y: float, s: float) -> None:
    c.saveState()
    c.setStrokeColor(TOMATO)
    c.setLineWidth(max(0.8, s * 0.10))
    c.setLineCap(1)
    c.line(x, y, x - s * 0.35, y + s * 0.55)
    c.line(x, y, x, y + s * 0.62)
    c.line(x, y, x + s * 0.35, y + s * 0.55)
    c.setFillColor(TOMATO)
    c.circle(x, y - s * 0.05, max(0.7, s * 0.08), stroke=0, fill=1)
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


# ---------------------------------------------------------------- Oxford flowables
class WheelMark(Flowable):
    def __init__(self, r: float = 13.0):
        super().__init__()
        self.r = r

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        self.height = self.r * 2 + 8
        return self.width, self.height

    def draw(self):
        draw_wheel(self.canv, self.width / 2.0, self.height / 2.0, self.r)


class OxfordChapterRule(Flowable):
    """Centered archival rule with Oxford crimson 4-point star & brass pips."""

    def __init__(self, span: float = 126.0):
        super().__init__()
        self.span = span

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        self.height = 14.0
        return self.width, self.height

    def draw(self):
        c = self.canv
        cx, cy = self.width / 2.0, self.height / 2.0 + 1.0
        half = min(self.span, self.width * 0.7) / 2.0
        c.saveState()
        c.setStrokeColor(PAPER_LINE)
        c.setLineWidth(0.65)
        c.line(cx - half, cy, cx - 10, cy)
        c.line(cx + 10, cy, cx + half, cy)
        c.setFillColor(MUSTARD)
        c.circle(cx - half, cy, 1.3, stroke=0, fill=1)
        c.circle(cx + half, cy, 1.3, stroke=0, fill=1)
        draw_sparkle(c, cx, cy, 4.2, TOMATO)
        c.restoreState()


class OxfordFrontispiece(Flowable):
    """Framed Oxford Junior Classics Frontispiece plate (facing Title Page)."""

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        self.box_w = min(availWidth, 4.10 * inch)
        self.box_h = 6.10 * inch
        return self.width, self.box_h

    def draw(self):
        c = self.canv
        x0 = (self.width - self.box_w) / 2.0
        y0 = 0.0
        bw, bh = self.box_w, self.box_h
        cx = x0 + bw / 2.0

        c.saveState()
        # Double-rule plate border
        c.setStrokeColor(INK)
        c.setLineWidth(0.9)
        c.rect(x0, y0, bw, bh, stroke=1, fill=0)
        c.setStrokeColor(MUSTARD)
        c.setLineWidth(0.45)
        c.rect(x0 + 3.5, y0 + 3.5, bw - 7.0, bh - 7.0, stroke=1, fill=0)
        for rx in (x0 + 3.5, x0 + bw - 3.5):
            for ry in (y0 + 3.5, y0 + bh - 3.5):
                draw_sparkle(c, rx, ry, 3.2, TOMATO)

        # Header
        c.setFont(BOLD, 7.6)
        c.setFillColor(MUTED)
        c.drawCentredString(cx, y0 + bh - 0.42 * inch, "THIRTY-TWO BORDERS BY BICYCLE")

        # 32-Flag Bunting arc
        draw_bunting(c, x0 + 0.28 * inch, x0 + bw - 0.28 * inch,
                     y0 + bh - 0.72 * inch, 0.22 * inch, JOURNEY,
                     flag_w=6.6, flag_h=4.4)

        # Centerpiece Bicycle Wheel with subtle N/E/S/W compass ticks
        wy = y0 + bh * 0.54
        wr = 0.72 * inch
        draw_wheel(c, cx, wy, wr)
        c.setFont(BOLD, 6.5)
        c.setFillColor(MUTED)
        c.drawCentredString(cx, wy + wr + 8, "N")
        c.drawCentredString(cx, wy - wr - 13, "S")
        c.drawRightString(cx - wr - 8, wy - 2.5, "W")
        c.drawString(cx + wr + 8, wy - 2.5, "E")

        # Lower vignettes: Notebooks, Chicken Footprints, Albanian Goat
        vy = y0 + 1.24 * inch
        draw_notebook_stack(c, x0 + 0.55 * inch, vy - 4, 0.62 * inch)
        for step in range(4):
            draw_chicken_footprint(c, cx - 0.28 * inch + step * 0.20 * inch,
                                   vy + (step % 2) * 0.08 * inch, 0.14 * inch)
        draw_goat(c, x0 + bw - 1.10 * inch, vy + 4, 0.44 * inch)

        # Plate Caption
        c.setStrokeColor(PAPER_LINE)
        c.setLineWidth(0.5)
        c.line(x0 + 0.65 * inch, y0 + 0.74 * inch, x0 + bw - 0.65 * inch, y0 + 0.74 * inch)
        c.setFont(ITALIC, 10.5)
        c.setFillColor(INK)
        c.drawCentredString(cx, y0 + 0.46 * inch, "London to Kuala Lumpur  ·  Ten Years on Two Wheels")
        c.setFont(BODY, 7.6)
        c.setFillColor(MUTED)
        c.drawCentredString(cx, y0 + 0.24 * inch, "Ethelred Fernsby  ·  Fern & Spoke Press")
        c.restoreState()


class StartFolios(Flowable):
    _start_folios = True

    def wrap(self, availWidth, availHeight):
        return (0, 0)

    def draw(self):
        pass


_ONES = ("", "ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE",
         "TEN", "ELEVEN", "TWELVE", "THIRTEEN", "FOURTEEN", "FIFTEEN", "SIXTEEN",
         "SEVENTEEN", "EIGHTEEN", "NINETEEN")
_TENS = ("", "", "TWENTY", "THIRTY", "FORTY", "FIFTY", "SIXTY", "SEVENTY", "EIGHTY", "NINETY")


def number_to_words(n: int) -> str:
    if 1 <= n < 20:
        return _ONES[n]
    if 20 <= n < 100:
        return f"{_TENS[n // 10]}-{_ONES[n % 10]}" if n % 10 else _TENS[n // 10]
    return str(n)


def chapter_heading(num: int, title: str, part: str, countries: tuple = ()) -> list:
    label = f"CHAPTER {number_to_words(num)}"
    num_p = Paragraph(label, styles["chapter_num"])
    num_p._toc_entry = (0, prose(f"{num}. {title}"))
    num_p._chapter_header = prose(f"{num}. {title}")
    part_p = Paragraph(prose(part.upper()), styles["part"]) if part else Spacer(1, 0)
    title_p = Paragraph(prose(title), styles["chapter_title"])
    journey = JourneyLine(tuple(countries) or CHAPTER_COUNTRIES.get(num, ()))
    return [Spacer(1, 0.26 * inch), part_p, num_p, title_p, journey, OxfordChapterRule()]


def render_blocks(blocks: list, first_paragraph: bool = True) -> list:
    out = []
    for kind, payload in blocks:
        if kind == "p":
            style = styles["first"] if first_paragraph else styles["body"]
            text = prose(payload)
            if first_paragraph:
                m = re.match(r"^((?:<(?:b|i)>)*)([A-Za-z])(.*)$", text, re.S)
                if m:
                    text = (
                        f'{m.group(1)}<font name="{BOLD}" size="{_DROP_CAP_SIZE}" '
                        f'color="{_DROP_CAP_COLOR}">{m.group(2)}</font>{m.group(3)}'
                    )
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
                out.append(Spacer(1, 1.5))
            out.append(Spacer(1, 3.5))
    return out


# ---------------------------------------------------------------- document
class BookDoc(BaseDocTemplate):
    current_countries: tuple = ()
    current_chapter: str = ""
    suppress_header_on_page: int = -1
    print_folio: bool = False

    def beforeDocument(self):
        self.current_countries = ()
        self.current_chapter = ""
        self.suppress_header_on_page = -1
        self.print_folio = False

    def afterFlowable(self, flowable):
        if hasattr(flowable, "_toc_entry"):
            level, text = flowable._toc_entry
            self.notify("TOCEntry", (level, text, self.page))
        if hasattr(flowable, "_chapter_header"):
            self.current_chapter = flowable._chapter_header
            self.suppress_header_on_page = self.page
        if hasattr(flowable, "_countries"):
            self.current_countries = tuple(flowable._countries)
        if getattr(flowable, "_start_folios", False):
            self.print_folio = True


def _natural_key(path: Path) -> tuple:
    parts = re.split(r"(\d+)", path.name)
    return tuple(int(p) if p.isdigit() else p for p in parts)


def _count_pdf_pages(pdf_path: Path) -> int:
    data = pdf_path.read_bytes()
    counts: list[int] = []
    for pat in (
        rb"<<(?:(?!>>).)*?/Type\s*/Pages\b(?:(?!>>).)*?/Count\s+(\d+)",
        rb"<<(?:(?!>>).)*?/Count\s+(\d+)(?:(?!>>).)*?/Type\s*/Pages\b",
    ):
        for m in re.finditer(pat, data, re.S):
            counts.append(int(m.group(1)))
    if counts:
        return max(counts)
    return len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", data))


def story() -> list:
    s = []

    # Page 1 (Recto): Half Title
    s += [
        Spacer(1, 2.35 * inch),
        Paragraph("OUTRIDING THE MAP", styles["half"]),
        Spacer(1, 0.14 * inch),
        WheelMark(r=14),
    ]

    # Page 2 (Verso): Illustrated Oxford Frontispiece (faces Title Page)
    s += [
        NextPageTemplate("front_plain"),
        PageBreak(),
        Spacer(1, 0.65 * inch),
        OxfordFrontispiece(),
    ]

    # Page 3 (Recto): Double-Ruled Oxford Title Page
    s += [
        NextPageTemplate("title_border"),
        PageBreak(),
        Spacer(1, 0.95 * inch),
        Paragraph("AN OXFORD &amp; LONDON TRAVEL CHRONICLE", styles["title_kicker"]),
        Paragraph("OUTRIDING<br/>THE MAP", styles["title_big"]),
        OxfordChapterRule(span=110),
        Spacer(1, 0.08 * inch),
        Paragraph("The Ten-Year Bicycle Ride from London to Kuala Lumpur", styles["title_sub"]),
        Paragraph("Kembara Berbasikal: Sepuluh Tahun dari London ke Kuala Lumpur", styles["title_sub"]),
        ArabicParagraph("رحلة الدراجة: عشر سنوات من لندن إلى كوالالمبور", styles["arabic_title_sub"]),
        Paragraph("ETHELRED FERNSBY", styles["title_author"]),
        Spacer(1, 1.15 * inch),
        WheelMark(r=13),
        Spacer(1, 0.12 * inch),
        Paragraph("FERN &amp; SPOKE PRESS", styles["imprint"]),
        Paragraph("UNITED KINGDOM", styles["imprint"]),
    ]

    # Page 4 (Verso): Copyright
    s += [NextPageTemplate("front_plain"), PageBreak()]
    copyright_groups = [
        ("First Oxford Heritage proof edition, December 2026.",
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
    s.append(Spacer(1, 0.90 * inch))
    for en, ms, ar in copyright_groups:
        s.append(Paragraph(prose(en), styles["copyright"]))
        s.append(Paragraph(prose(ms), styles["copyright"]))
        s.append(ArabicParagraph(ar, styles["arabic_copyright"]))
        s.append(Spacer(1, 4))
    s.append(PageBreak())

    # Page 5 (Recto): Epigraph
    s += [
        Spacer(1, 2.2 * inch),
        OxfordChapterRule(span=90),
        Spacer(1, 0.14 * inch),
        Paragraph("A map is a promise.<br/>A road is what happens next.", styles["epigraph"]),
        Paragraph("Peta tu cuma janji.<br/>Jalan kat depan tu lah cerita sebenar.", styles["epigraph"]),
        ArabicParagraph("الخريطة مجرد وعد.\nوالطريق هو اللي بصير بعدين.", styles["arabic_epigraph"]),
        Paragraph("— Crispin Fernsby, in a kitchen, with cake on his hands", styles["epigraph_attr"]),
        Paragraph("— Crispin Fernsby, dekat dapur, dengan tangan penuh kek", styles["epigraph_attr"]),
        ArabicParagraph("— كريسبين فيرنزبي، بالمطبخ، وإيديه ملزّقة كيك", styles["arabic_epigraph_attr"]),
        Spacer(1, 0.14 * inch),
        OxfordChapterRule(span=90),
        PageBreak(),
    ]

    # Contents
    toc = TableOfContents(tableStyle=TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("FONTNAME", (0, 0), (-1, -1), BODY),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    toc.levelStyles = [ParagraphStyle(
        name="TOC", fontName=BODY, fontSize=8.8, leading=11.0, textColor=INK,
        leftIndent=10, rightIndent=10,
    )]
    toc.dotsMinLevel = 0
    s += [
        Spacer(1, 0.45 * inch),
        Paragraph("CONTENTS", styles["chapter_num"]),
        OxfordChapterRule(span=100),
        Spacer(1, 10),
        toc,
        NextPageTemplate("plain"),
        PageBreak(),
    ]

    # Prologue
    pro = BOOK / "front-matter.md"
    if pro.exists():
        _, body = parse_front_matter(pro.read_text(encoding="utf-8-sig"))
        blocks = markdown_blocks(body)
        heading = Paragraph("Before We Start", styles["prologue_title"])
        heading._toc_entry = (0, "Before We Start")
        heading._chapter_header = "Before We Start"
        s.append(StartFolios())
        s.append(heading)
        if blocks and blocks[0][0] == "p":
            s.append(Paragraph(prose(blocks[0][1]), styles["prologue_date"]))
            blocks = blocks[1:]
        s.append(OxfordChapterRule())
        s += render_blocks(blocks)
        s.append(PageBreak())

    # Chapters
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

    # Clean blank final flyleaf without running header/flags.
    s.append(NextPageTemplate("blank"))
    s.append(PageBreak())
    return s


def build_pdf(out: Path, max_pages: int = 699) -> tuple[int, str]:
    chosen_name = TYPOGRAPHY_PROFILES[0][0]
    total_pages = 9999
    for profile in TYPOGRAPHY_PROFILES:
        chosen_name = apply_typography_profile(profile)
        doc = BookDoc(
            str(out), pagesize=(PAGE_W, PAGE_H),
            leftMargin=0.75 * inch, rightMargin=0.75 * inch,
            topMargin=0.68 * inch, bottomMargin=0.65 * inch,
            title="Outriding the Map", author="Ethelred Fernsby",
            subject="A ten-year bicycle journey from London to Kuala Lumpur",
            initialFontName=BODY, initialFontSize=styles["body"].fontSize,
            initialLeading=styles["body"].leading,
            trimBox=(0, 0, PAGE_W, PAGE_H), cropBox=(0, 0, PAGE_W, PAGE_H),
            pageCompression=1,
        )
        frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="main")
        doc.addPageTemplates([
            PageTemplate(id="front_plain", frames=[frame], onPage=page_background),
            PageTemplate(id="title_border", frames=[frame], onPage=page_oxford_title_border),
            PageTemplate(id="plain", frames=[frame], onPage=page_background, onPageEnd=page_furniture),
            PageTemplate(id="blank", frames=[frame], onPage=page_background),
        ])
        doc.multiBuild(story())
        total_pages = _count_pdf_pages(out)
        if total_pages <= max_pages:
            break
    return total_pages, chosen_name


def main() -> None:
    out = DIST / "Outriding-the-Map_contents.pdf"
    total_pages, profile_name = build_pdf(out, max_pages=699)
    status = "SAFE <= 699" if total_pages <= 699 else "OVER LIMIT (> 699)"
    print(f"Built {out} ({total_pages} pages, profile '{profile_name}' — {status})")
    if BODY == "Times-Roman":
        print("  WARNING: TrueType body font not found; install Georgia/LiberationSerif for embedded fonts.")


if __name__ == "__main__":
    main()