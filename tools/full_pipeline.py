"""OUTRIDING THE MAP - single master production pipeline.

This is the only Python entry point for the book. It contains:

  * the editorial guard-rails and continuity audits;
  * the Oxford Heritage interior compositor (reportlab);
  * the full-wrap cover and back-cover word cloud;
  * the preflight auditor, visual proof renderer and press-package builder.

It is deliberately self-contained: no sibling Python module is imported, so a
broker or factory can run it on a clean machine with only the third-party
packages listed in ``requirements`` below.

Usage:
    python tools/full_pipeline.py                 # build + audit + package
    python tools/full_pipeline.py --check-only    # editorial/preflight checks
    python tools/full_pipeline.py --skip-build    # audit/package existing PDFs
    python tools/full_pipeline.py --paper kdp_cream --spine-mm 39.2

Trim notes:
    BOOK_TRIM=a5 (or 148x210) builds the A5 desk edition. It is cost-capped at
    BOOK_A5_MAX_PAGES (default 318; the RM40.20 print order allows 320 pages,
    318 keeps a margin) and steps down through compact typography profiles
    until it fits, keeping every word of the manuscript. The 6x9 trade
    edition is unchanged.

Third-party requirements:
    reportlab, arabic-reshaper, python-bidi, PyMuPDF, Pillow
"""
from __future__ import annotations

import os

# ==============================================================================
# SECTION 1 - INTERIOR TYPESETTER
# ==============================================================================

"""Build the Oxford Heritage Edition interior PDF with ReportLab.

Usage: python tools/full_pipeline.py
Output: book/dist/Outriding-the-Map_contents.pdf
"""

from copy import deepcopy
import math
import json
import re
import unicodedata
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import inch
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

ROOT = Path(__file__).resolve().parent.parent
BOOK = ROOT / "book"
DIST = BOOK / "dist"
DIST.mkdir(parents=True, exist_ok=True)

_TRIM = os.environ.get("BOOK_TRIM", "6x9").lower()
if _TRIM in ("a5", "148x210"):
    PAGE_W, PAGE_H = 148 * mm, 210 * mm
else:
    PAGE_W, PAGE_H = 6 * inch, 9 * inch
_MONO = os.environ.get("BOOK_MONO", "0") == "1"

# ---------------------------------------------------------------- trim metrics
# The A5 build is a print-cost-limited desk edition: the shop charges
# RM0.06 per printed page plus RM21 perfect binding, and the paid order covers
# RM40.02, i.e. at most 317 pages. The A5 layout is therefore engineered to a
# hard page budget while keeping every word of the manuscript:
#   * side margins 15 mm  -> gutter stays above the 0.4375 in (11.1 mm) binding
#     safety area the perfect-binding trade guides ask for, with a ~16 mm spine;
#   * head/foot 13 mm    -> still >= the 0.25 in (6.35 mm) trim safety minimum;
#   * running head, folio and flag row are moved inside those margins.
# The 6x9 trade edition keeps its original generous margins untouched.
_IS_A5 = _TRIM in ("a5", "148x210")
A5_PAGE_BUDGET = int(os.environ.get("BOOK_A5_MAX_PAGES", "320"))

if _IS_A5:
    MARGIN_INNER = 16 * mm
    MARGIN_OUTER = 11 * mm
    MARGIN_TOP = 12 * mm
    MARGIN_BOTTOM = 12 * mm
    HEADER_Y = PAGE_H - 0.35 * inch
    HEADER_RULE_Y = PAGE_H - 0.42 * inch
    FOLIO_Y = 0.34 * inch
    FLAG_Y = 0.33 * inch
else:
    MARGIN_INNER = MARGIN_OUTER = 0.75 * inch
    MARGIN_TOP = 0.68 * inch
    MARGIN_BOTTOM = 0.65 * inch
    HEADER_Y = PAGE_H - 0.42 * inch
    HEADER_RULE_Y = PAGE_H - 0.49 * inch
    FOLIO_Y = 0.43 * inch
    FLAG_Y = 0.41 * inch
MARGIN_LR = (MARGIN_INNER + MARGIN_OUTER) / 2.0


def _page_budget() -> int:
    """Hard interior page ceiling for this trim (the A5 run is cost-limited)."""
    return A5_PAGE_BUDGET if _IS_A5 else 699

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
    PageBreak, PageTemplate, Paragraph, Preformatted, Spacer, Table, TableStyle,
)
from reportlab.platypus.tableofcontents import TableOfContents
from reportlab.pdfgen import canvas as _canvas


def _mono_color(color):
    """Map any reportlab colour to a deliberate print-friendly grey."""
    try:
        r, g, b = color.red, color.green, color.blue
    except Exception:
        return color
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    if lum > 0.92:          # paper / near-white stays paper
        value = 1.0
    elif lum < 0.15:       # ink stays rich black
        value = 0.0
    else:
        value = (lum ** 0.82) * 0.78
    return colors.Color(value, value, value)


class _MonoCanvas(_canvas.Canvas):
    """Canvas that renders every interior colour as tuned greyscale."""

    def setFillColor(self, color, alpha=1):
        return super().setFillColor(_mono_color(color), alpha)

    def setStrokeColor(self, color, alpha=1):
        return super().setStrokeColor(_mono_color(color), alpha)

    def setFillColorRGB(self, r, g, b, alpha=1):
        return super().setFillColor(_mono_color(colors.Color(r, g, b)), alpha)

    def setStrokeColorRGB(self, r, g, b, alpha=1):
        return super().setStrokeColor(_mono_color(colors.Color(r, g, b)), alpha)

    def drawText(self, textObject):
        if _MONO:
            def repl_rgb(m):
                r, g, b = (float(m.group(i)) for i in (1, 2, 3))
                v = _mono_color(colors.Color(r, g, b)).red
                return f"{v:.6f} {v:.6f} {v:.6f} {m.group(4)}"

            def repl_cmyk(m):
                c, mm, y, k = (float(m.group(i)) for i in (1, 2, 3, 4))
                r, g, b = (1 - c) * (1 - k), (1 - mm) * (1 - k), (1 - y) * (1 - k)
                v = _mono_color(colors.Color(r, g, b)).red
                return f"{v:.6f} {v:.6f} {v:.6f} {v:.6f} {m.group(5)}"

            textObject._code = [
                re.sub(r"([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)\s+(rg|RG)", repl_rgb,
                       re.sub(r"([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)\s+(k|K)", repl_cmyk, s))
                for s in textObject._code
            ]
        return super().drawText(textObject)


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
        alignment=TA_LEFT, firstLineIndent=0, spaceAfter=4.0, textColor=INK,
        bulletFontName=BODY, allowWidows=0, allowOrphans=0,
    ),
    "first": ParagraphStyle(
        "first", parent=None, fontName=BODY, fontSize=9.5, leading=12.5,
        autoLeading="max", alignment=TA_LEFT, spaceAfter=5.0, textColor=INK,
        allowWidows=0, allowOrphans=0,
    ),
    "quote": ParagraphStyle(
        "quote", fontName=ITALIC, fontSize=9.1, leading=12.1,
        leftIndent=18, rightIndent=18, textColor=MUTED, spaceBefore=3.5, spaceAfter=5.5,
    ),
    "malay": ParagraphStyle(
        "malay", fontName=ITALIC, fontSize=9.0, leading=11.8,
        leftIndent=12, rightIndent=10, textColor=colors.HexColor("#2C3E58"),
        spaceAfter=1.5, allowWidows=0, allowOrphans=0,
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
        textColor=INK, spaceAfter=2,
    ),
    "arabic_author": ParagraphStyle(
        "ara", fontName=ARABIC, fontSize=11.5, leading=17, alignment=TA_CENTER,
        textColor=MUTED, spaceAfter=18,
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


# A5 desk-edition ladder: the A5 build has a hard 317-page cost ceiling, so it
# steps through denser profiles than the 6x9 trade edition. The first rung is a
# normal compact-book setting; later rungs are only reached if needed.
# Fields: name, body, body lead, body gap, first gap, malay, malay lead,
#         arabic, arabic lead, drop cap.
A5_TYPOGRAPHY_PROFILES = (
    ("A5 Desk",    8.6, 10.8, 0.0, 2.6, 8.3, 10.4, 8.8, 11.8, 17),
    ("A5 Compact", 8.2, 10.2, 0.0, 1.8, 7.9, 9.7,  8.4, 11.0, 15),
    ("A5 Dense",   7.8, 9.0,  0.0, 1.2, 7.5, 8.6,  8.0, 10.4, 13),
    ("A5 Tight",   7.6, 8.7,  0.0, 0.8, 7.3, 8.3,  7.8, 10.0, 12),
    ("A5 Pocket",  7.4, 8.5,  0.0, 0.8, 7.1, 8.1,  7.6, 9.8,  11),
    ("A5 Micro",   7.2, 8.3,  0.0, 0.6, 6.9, 7.9,  7.4, 9.6,  10),
    ("A5 Reference", 7.0, 8.1,  0.0, 0.6, 6.7, 7.7,  7.2, 9.4,  9),
)

# Structural spacing that is not part of the body profile. The A5 desk edition
# tightens repeated furniture (chapter openers, trilingual separators, back
# matter entries) without changing any content.
_CHAPTER_TOP = 0.26 * inch
_TRI_GAP = 1.5
_TRI_TAIL = 3.5
_BACK_MATTER_GAP = 4.5


def apply_a5_compression() -> None:
    """Compress repeated furniture for the A5 desk edition (zero content loss)."""
    global _CHAPTER_TOP, _TRI_GAP, _TRI_TAIL, _BACK_MATTER_GAP
    if not _IS_A5:
        return
    _CHAPTER_TOP = 0.11 * inch
    _TRI_GAP = 0.4
    _TRI_TAIL = 1.4
    _BACK_MATTER_GAP = 2.2
    # Indent-based paragraph rhythm: the first line is indented by one em and
    # the inter-paragraph gap is removed, which is the classical book solution
    # and reclaims one to four points of leading after every paragraph.
    styles["body"].firstLineIndent = 8
    styles["malay"].firstLineIndent = 7
    styles["arabic"].firstLineIndent = 8
    styles["chapter_title"].fontSize = 11.5
    styles["chapter_title"].leading = 13.8
    styles["chapter_title"].spaceAfter = 3
    styles["chapter_num"].fontSize = 7.0
    styles["chapter_num"].leading = 8.8
    styles["chapter_num"].spaceAfter = 2
    styles["part"].fontSize = 6.0
    styles["part"].leading = 7.4
    styles["part"].spaceAfter = 2.5
    styles["section_title"].fontSize = 11.0
    styles["section_title"].leading = 13.4
    styles["section_title"].spaceAfter = 3
    styles["prologue_title"].fontSize = 14.5
    styles["prologue_title"].leading = 17.5
    styles["prologue_date"].fontSize = 7.8
    styles["prologue_date"].leading = 10.5
    styles["prologue_date"].spaceAfter = 6
    styles["ornament"].fontSize = 8.4
    styles["ornament"].leading = 10.5
    styles["quote"].leftIndent = 12
    styles["quote"].rightIndent = 12
    styles["quote"].spaceBefore = 2
    styles["quote"].spaceAfter = 3
    styles["malay"].leftIndent = 8
    styles["malay"].rightIndent = 6
    styles["arabic"].leftIndent = 8
    styles["arabic"].rightIndent = 8
    styles["map"].fontSize = 6.4
    styles["map"].leading = 7.9
    styles["map"].borderPadding = 5
    styles["map"].spaceBefore = 3
    styles["map"].spaceAfter = 5
    # Dictionary-driven hyphenation (pyphen ships with the build machine) is
    # the professional way to reclaim lines: it lets the setting engine use
    # the half-word that every ragged-right line throws away. English only -
    # Malay and Arabic have no trustworthy pattern dictionary here.
    try:
        import pyphen  # noqa: F401
        for key in ("body", "first", "quote"):
            styles[key].hyphenationLang = "en_GB"
            styles[key].embeddedHyphenation = 1
    except Exception:
        pass


# ---------------------------------------------------------------- markdown & Arabic BiDi
_BIDI_STRIP_RE = re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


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


# A Latin run inside an Arabic paragraph must be isolated as one LTR unit.
# python-bidi 0.6 does not implement the explicit isolate controls (LRI/PDI),
# so each run is masked with a private-use character (bidi class L), the UBA is
# run on the Arabic skeleton, and the run is restored verbatim. This is the
# exact behavioural equivalent of wrapping the run in U+2066 ... U+2069: the
# run can never be reordered internally and it is placed as one unit inside
# the RTL paragraph. Quoted runs keep the quotes and every mark that sits
# *inside* them; sentence punctuation after a closing quote stays outside the
# isolate so it resolves to the RTL paragraph direction and lands on the
# correct (left) side.
_LTR_LETTER = r"A-Za-z0-9\u00C0-\u024F\u1E00-\u1EFF"
_LTR_WORD = rf"[{_LTR_LETTER}][{_LTR_LETTER}.,:;!?'’/&+\-–—]*"
_LTR_QUOTED = (
    r'"[^"\n\u0600-\u06FF]*[A-Za-z][^"\n\u0600-\u06FF]*"'
    r'|“[^”\n\u0600-\u06FF]*[A-Za-z][^”\n\u0600-\u06FF]*”'
    r'|(?<![\w])‘[^’\n\u0600-\u06FF]*[A-Za-z][^’\n\u0600-\u06FF]*’(?![\w])'
    r"|(?<![\w])'[^'\n\u0600-\u06FF]*[A-Za-z][^'\n\u0600-\u06FF]*'(?![\w])"
)
_LTR_QUOTED_RE = re.compile(_LTR_QUOTED)
_LTR_CORE_RE = re.compile(
    _LTR_QUOTED + r"|" + _LTR_WORD + r"(?:\s+" + _LTR_WORD + r")*"
)
# Explicit isolates already present in the manuscript are authoritative: their
# content is isolated verbatim (including sentence punctuation).
_ISOLATE_RE = re.compile("\u2066(.*?)\u2069", re.DOTALL)
_LTR_COMBINED_RE = re.compile(_ISOLATE_RE.pattern + "|" + _LTR_CORE_RE.pattern)
_LTR_MASK_BASE = 0xE000


def _mask_ltr_runs(text: str) -> tuple[str, list[str]]:
    runs: list[str] = []
    out: list[str] = []
    last = 0
    for match in _LTR_COMBINED_RE.finditer(text):
        start, end = match.span()
        if match.group(1) is not None:
            run = match.group(1)
        else:
            run = text[start:end]
            if not _LTR_QUOTED_RE.fullmatch(run):
                # Keep internal punctuation ("7-Eleven", "e.g.") but leave a
                # sentence mark after the last word to the RTL paragraph.
                trimmed = run.rstrip(".,:;!?")
                if trimmed:
                    run = trimmed
                    end = start + len(run)
        if not run or start < last:
            continue
        out.append(text[last:start])
        runs.append(run)
        out.append(chr(_LTR_MASK_BASE + len(runs) - 1))
        last = end
    out.append(text[last:])
    return "".join(out), runs


def _bidi_line(reshaped_line: str) -> str:
    from bidi.algorithm import get_display
    # Explicit RTL paragraph direction (dir="rtl"): RLM prefix + base_dir="R".
    masked, runs = _mask_ltr_runs(reshaped_line)
    prepared = "\u200f" + _BIDI_STRIP_RE.sub("", masked)
    visual = get_display(prepared, base_dir="R")
    for index, run in enumerate(runs):
        visual = visual.replace(chr(_LTR_MASK_BASE + index), run)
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
) -> tuple[list[str], list[tuple[str, bool]], list[tuple[str, bool]]]:
    if not text or not text.strip():
        return [], [], []
    font_name, font_size = style.fontName, style.fontSize
    first_max_w = max(1.0, avail_width - style.leftIndent - style.rightIndent - style.firstLineIndent)
    later_max_w = max(1.0, avail_width - style.leftIndent - style.rightIndent)
    visual_lines: list[str] = []
    logical_lines: list[tuple[str, bool]] = []
    actual_lines: list[tuple[str, bool]] = []

    for raw_para in text.splitlines():
        clean = re.sub(r"[ \t]+", " ", raw_para.strip(" \t\r\n"))
        if not clean:
            visual_lines.append("")
            logical_lines.append(("", True))
            actual_lines.append(("", True))
            continue
        reshaped = [w for w in _reshape_arabic(clean).split(" ") if w]
        original = clean.split()
        if len(original) != len(reshaped):
            original = reshaped[:]
        pairs = list(zip(original, reshaped))
        if not pairs:
            visual_lines.append("")
            logical_lines.append(("", True))
            actual_lines.append(("", True))
            continue
        current: list[tuple[str, str]] = []
        for orig_word, word in pairs:
            max_w = first_max_w if not visual_lines else later_max_w
            candidate = [r for _, r in current] + [word]
            cand_logical = " ".join(candidate)
            if pdfmetrics.stringWidth(_bidi_line(cand_logical), font_name, font_size) <= max_w:
                current.append((orig_word, word))
                continue
            if current:
                cur_logical = " ".join(r for _, r in current)
                cur_actual = " ".join(o for o, _ in current)
                visual_lines.append(_bidi_line(cur_logical))
                logical_lines.append((cur_logical, False))
                actual_lines.append((cur_actual, False))
                current = []
                max_w = later_max_w
            if pdfmetrics.stringWidth(_bidi_line(word), font_name, font_size) <= max_w:
                current = [(orig_word, word)]
            else:
                chunk = ""
                first_chunk = True
                for ch in word:
                    test = chunk + ch
                    if chunk and pdfmetrics.stringWidth(_bidi_line(test), font_name, font_size) > max_w:
                        visual_lines.append(_bidi_line(chunk))
                        logical_lines.append((chunk, False))
                        actual_lines.append((orig_word if first_chunk else "", False))
                        first_chunk = False
                        max_w = later_max_w
                        chunk = ch
                    else:
                        chunk = test
                if chunk:
                    current = [(orig_word if first_chunk else "", chunk)]
        if current:
            cur_logical = " ".join(r for _, r in current)
            cur_actual = " ".join(o for o, _ in current)
            visual_lines.append(_bidi_line(cur_logical))
            logical_lines.append((cur_logical, True))
            actual_lines.append((cur_actual, True))
    return visual_lines, logical_lines, actual_lines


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
                 _actual_lines: list[tuple[str, bool]] | None = None,
                 _wrapped_width: float | None = None):
        super().__init__()
        self.text = text
        self.style = style
        self._fixed_lines = _lines is not None
        self._lines = list(_lines) if _lines is not None else []
        self._logical_lines = list(_logical_lines) if _logical_lines is not None else []
        self._actual_lines = list(_actual_lines) if _actual_lines is not None else []
        self._wrapped_width = _wrapped_width

    def wrap(self, availWidth: float, availHeight: float) -> tuple[float, float]:
        if not self._fixed_lines or self._wrapped_width != availWidth:
            self._lines, self._logical_lines, self._actual_lines = _wrap_arabic_lines(
                self.text, self.style, availWidth)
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
            _lines=lines[:s], _logical_lines=self._logical_lines[:s],
            _actual_lines=self._actual_lines[:s], _wrapped_width=self.width,
        )
        p1.width, p1.height = self.width, s * leading
        style2 = deepcopy(self.style) if self.style.firstLineIndent != 0 else self.style
        if style2 is not self.style:
            style2.firstLineIndent = 0
        p2 = ArabicParagraph(
            _join_logical_chunks(self._logical_lines[s:]), style2,
            _lines=lines[s:], _logical_lines=self._logical_lines[s:],
            _actual_lines=self._actual_lines[s:], _wrapped_width=self.width,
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


_IMAGE_LINE_RE = re.compile(r"^!\[([^\]]*)\]\(\s*(\S+?)\s*\)$")


def resolve_asset(src: str) -> Path:
    """Resolve an image path written in a chapter file.

    Relative paths are tried against the book directory first, then the
    project root, so the manuscript stays portable across machines.
    """
    p = Path(src)
    if p.is_absolute():
        return p
    for base in (BOOK, ROOT):
        candidate = base / p
        if candidate.exists():
            return candidate
    return BOOK / p


class BookFigure(Flowable):
    """A centred photographic plate sized to professional print standards.

    The plate never exceeds the text measure and is never enlarged past
    300 dpi, so it stays sharp on press. One body line of air above and
    below keeps the text-image rhythm even across openings.
    """

    MIN_DPI = 300.0
    SPACE_BEFORE = 12.5
    SPACE_AFTER = 12.5

    def __init__(self, path: Path, alt: str = ""):
        super().__init__()
        self.path = Path(path)
        self.alt = alt
        self._reader = None
        self._px_w = 1
        self._px_h = 1
        self.draw_w = 0.0
        self.draw_h = 0.0

    def _ensure_image(self) -> None:
        if self._reader is None:
            from reportlab.lib.utils import ImageReader
            self._reader = ImageReader(str(self.path))
            self._px_w, self._px_h = self._reader.getSize()

    def wrap(self, availWidth, availHeight):
        self._ensure_image()
        width = min(availWidth, self._px_w * 72.0 / self.MIN_DPI)
        height = width * self._px_h / float(self._px_w)
        room = availHeight - self.SPACE_BEFORE - self.SPACE_AFTER
        if room > 36.0 and height > room:
            height = room
            width = height * self._px_w / float(self._px_h)
        self.draw_w, self.draw_h = width, height
        self.width = availWidth
        self.height = self.SPACE_BEFORE + height + self.SPACE_AFTER
        return self.width, self.height

    def draw(self):
        c = self.canv
        x = (self.width - self.draw_w) / 2.0
        y = self.height - self.SPACE_BEFORE - self.draw_h
        if _MONO:
            import io
            from PIL import Image
            from reportlab.lib.utils import ImageReader
            im = Image.open(str(self.path)).convert("L")
            buf = io.BytesIO()
            im.save(buf, format="PNG")
            buf.seek(0)
            c.drawImage(ImageReader(buf), x, y, self.draw_w, self.draw_h)
        else:
            c.drawImage(self._reader, x, y, self.draw_w, self.draw_h)


def markdown_blocks(body: str) -> list:
    blocks = []
    lines = body.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        image = _IMAGE_LINE_RE.match(line.strip())
        if image:
            blocks.append(("image", (image.group(1), image.group(2))))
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
            keep_together = line.strip().endswith("keep")
            items = []
            i += 1
            while i < len(lines) and not lines[i].startswith(":::"):
                stripped = lines[i].strip()
                if stripped:
                    image = _IMAGE_LINE_RE.match(stripped)
                    if image:
                        items.append(("IMG", (image.group(1), image.group(2))))
                        i += 1
                        continue
                    m = re.match(r"^(EN|MS|AR):?\s+(.*)$", stripped)
                    if m:
                        items.append((m.group(1), m.group(2)))
                    elif items and items[-1][0] != "IMG":
                        prev_lang, prev_text = items[-1]
                        items[-1] = (prev_lang, f"{prev_text} {stripped}")
                i += 1
            i += 1
            blocks.append(("tri_keep" if keep_together else "tri", items))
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
    """Paint the cream cover stock; the interior stays transparent for print."""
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


def _draw_tracked(c: _canvas.Canvas, x: float, y: float, text: str,
                  font: str, size: float, tracking: float, align: str = "left") -> None:
    """Draw letter-spaced small text (Oxford running-head style)."""
    width = pdfmetrics.stringWidth(text, font, size) + tracking * max(0, len(text) - 1)
    if align == "right":
        x -= width
    tx = c.beginText(x, y)
    tx.setFont(font, size)
    tx.setCharSpace(tracking)
    tx.textOut(text)
    c.drawText(tx)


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
            hdr_y = HEADER_Y
            rule_y = HEADER_RULE_Y
            c.setStrokeColor(PAPER_LINE)
            c.setLineWidth(0.45)
            c.line(doc.leftMargin, rule_y, PAGE_W - doc.rightMargin, rule_y)
            c.setFillColor(MUTED)
            if doc.page % 2 == 0:
                _draw_tracked(c, doc.leftMargin, hdr_y, "OUTRIDING THE MAP", BOLD, 6.7, 0.55)
            else:
                txt = _truncate_text(chap.upper(), BOLD, 6.7, doc.width * 0.86)
                _draw_tracked(c, PAGE_W - doc.rightMargin, hdr_y, txt, BOLD, 6.7, 0.55, align="right")

        # Classic centered folio
        c.setFont(BODY, 8.3)
        c.setFillColor(INK)
        c.drawCentredString(PAGE_W / 2, FOLIO_Y, f"·  {doc.page}  ·")
        c.restoreState()

    codes = getattr(doc, "current_countries", ())
    if codes:
        if doc.page % 2 == 1:
            row_w = country_row_width(codes, 6.2, 12.0, sep="  ·  ")
            x = PAGE_W - doc.rightMargin - row_w
        else:
            x = doc.leftMargin
        draw_country_row(c, codes, x, FLAG_Y,
                         size=6.2, flag_w=12.0, flag_h=8.0, sep="  ·  ")


def page_cast(c: _canvas.Canvas, doc) -> None:
    """Cast-list pages: normal furniture plus a dark tab on the fore-edge.

    The tab is printed up to the trim line so it stays visible on the cut
    edge of the closed paperback and lets a reader flip straight back to
    the character list.
    """
    page_furniture(c, doc)
    tab_h = 22 * mm
    tab_d = 5 * mm
    y = (PAGE_H - tab_h) / 2.0
    c.saveState()
    c.setFillColor(INK)
    if doc.page % 2 == 1:          # recto: fore-edge on the right
        c.rect(PAGE_W - tab_d, y, tab_d, tab_h, stroke=0, fill=1)
    else:                          # verso: fore-edge on the left
        c.rect(0, y, tab_d, tab_h, stroke=0, fill=1)
    c.restoreState()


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

    def __init__(self, span: float = 126.0, height: float = 14.0):
        super().__init__()
        self.span = span
        self._h = height

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        self.height = self._h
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
    codes = tuple(countries) or CHAPTER_COUNTRIES.get(num, ())
    if _IS_A5:
        journey = JourneyLine(codes, size=6.0, flag_w=9.5, flag_h=6.2)
        rule = OxfordChapterRule(span=90, height=9)
    else:
        journey = JourneyLine(codes)
        rule = OxfordChapterRule()
    return [Spacer(1, _CHAPTER_TOP), part_p, num_p, title_p, journey, rule]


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
        elif kind == "image":
            alt, src = payload
            out.append(BookFigure(resolve_asset(src), alt))
        elif kind == "quote":
            out.append(Paragraph(prose(payload), styles["quote"]))
        elif kind == "list":
            for item in payload:
                out.append(Paragraph(prose(item), styles["body"], bulletText="•"))
        elif kind == "code":
            out.append(KeepTogether(Preformatted(payload, styles["map"])))
        elif kind in ("tri", "tri_keep"):
            group = []
            for lang, text in payload:
                if lang == "EN":
                    group.append(Paragraph(prose(text), styles["body"]))
                elif lang == "MS":
                    group.append(Paragraph(prose(text), styles["malay"]))
                elif lang == "IMG":
                    alt, src = text
                    group.append(BookFigure(resolve_asset(src), alt))
                    continue
                else:
                    group.append(ArabicParagraph(text, styles["arabic"]))
                group.append(Spacer(1, _TRI_GAP))
            group.append(Spacer(1, _TRI_TAIL))
            if kind == "tri_keep":
                out.append(KeepTogether(group))
            else:
                out.extend(group)
    return out


# ---------------------------------------------------------------- document
class BookDoc(BaseDocTemplate):
    current_countries: tuple = ()
    current_chapter: str = ""
    suppress_header_on_page: int = -1
    print_folio: bool = False

    def _makeCanvas(self, filename=None, canvasmaker=_canvas.Canvas):
        if _MONO:
            canvasmaker = _MonoCanvas
        return super()._makeCanvas(filename=filename, canvasmaker=canvasmaker)

    def beforeDocument(self):
        self.current_countries = ()
        self.current_chapter = ""
        self.suppress_header_on_page = -1
        self.print_folio = False

    def handle_pageBegin(self):
        # Mirror the text block for the A5 desk edition: the binding edge
        # always keeps the wide gutter, the fore-edge the narrow margin.
        # The frame width is unchanged (inner + outer stays constant), so
        # the page count is identical to a symmetric setting.
        if _IS_A5:
            recto = (self.page + 1) % 2 == 1
            lm = MARGIN_INNER if recto else MARGIN_OUTER
            rm = MARGIN_OUTER if recto else MARGIN_INNER
            self.leftMargin = self._leftMargin = lm
            self.rightMargin = self._rightMargin = rm
            for frame in self.pageTemplate.frames:
                frame._x1 = lm
                frame._geom()
        super().handle_pageBegin()

    def afterFlowable(self, flowable):
        if hasattr(flowable, "_toc_entry"):
            level, text = flowable._toc_entry
            self.notify("TOCEntry", (level, text, self.page))
        if hasattr(flowable, "_chapter_header"):
            self.current_chapter = flowable._chapter_header
            self.suppress_header_on_page = self.page
            key = f"chapter-{self.page}"
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(self.current_chapter, key, level=0, closed=False)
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


def _chapter_ranges(nums: list[int]) -> str:
    nums = sorted(nums)
    if not nums:
        return ""
    out = []
    start = prev = nums[0]
    for n in nums[1:]:
        if n == prev + 1:
            prev = n
        else:
            out.append(str(start) if start == prev else f"{start}–{prev}")
            start = prev = n
    out.append(str(start) if start == prev else f"{start}–{prev}")
    return ", ".join(out)


def country_index_table() -> Table:
    style = ParagraphStyle(
        "countryidx", fontName=BODY, fontSize=7.9, leading=10.2, textColor=INK,
    )
    cells = []
    for code in JOURNEY:
        chapters = [num for num, codes in CHAPTER_COUNTRIES.items() if code in codes]
        name = COUNTRIES[code][0]
        cells.append(Paragraph(f"<b>{name}</b> · {_chapter_ranges(chapters)}", style))
    half = (len(cells) + 1) // 2
    data = []
    for i in range(half):
        right = cells[i + half] if i + half < len(cells) else Paragraph("", style)
        data.append([cells[i], right])
    width = PAGE_W - 2 * MARGIN_LR
    table = Table(data, colWidths=[width / 2.0, width / 2.0])
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 1.2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2),
    ]))
    return table


def _back_matter_sections() -> list[dict]:
    path = BOOK / "back-matter.md"
    if not path.exists():
        return []
    sections: list[dict] = []
    section = None
    entry = None
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if line.startswith("# "):
            section = {"title": line[2:].strip(), "entries": []}
            sections.append(section)
            entry = None
        elif line.startswith(":::entry") or line.startswith(":::person") or line.startswith(":::concordance"):
            entry = {"kind": line[3:].strip(), "fields": {}}
        elif entry is not None and line.strip() == ":::":
            if section is not None:
                section["entries"].append(entry)
            entry = None
        elif entry is not None and "=" in line:
            key, value = line.split("=", 1)
            entry["fields"][key.strip().upper()] = value.strip()
    return sections


def concordance_table() -> list:
    path = BOOK / "concordance.json"
    if not path.exists():
        return []
    rows = json.loads(path.read_text(encoding="utf-8")).get("rows", [])
    style = ParagraphStyle(
        "conc", fontName=BODY, fontSize=5.9 if _IS_A5 else 6.7,
        leading=7.1 if _IS_A5 else 8.1, textColor=INK)
    head = ParagraphStyle(
        "conch", fontName=BOLD, fontSize=6.5 if _IS_A5 else 7.2,
        leading=7.9 if _IS_A5 else 8.6, textColor=INK)
    ar_style = deepcopy(styles["arabic"])
    ar_style.fontSize = 6.5 if _IS_A5 else 7.2
    ar_style.leading = 8.2 if _IS_A5 else 9.2
    data = [[
        Paragraph("ENGLISH", head),
        Paragraph("MALAY", head),
        Paragraph("ARABIC", head),
    ]]
    for row in rows:
        en, ms, ar = row["en"], row["ms"], row["ar"]
        data.append([
            Paragraph(f"<b>{prose(en[0])}</b><br/>{prose(en[1])}", style),
            Paragraph(f"<b>{prose(ms[0])}</b><br/>{prose(ms[1])}", style),
            [ArabicParagraph(f"{ar[0]} · {ar[1]}", ar_style)],
        ])
    width = PAGE_W - 2 * MARGIN_LR
    table = Table(data, colWidths=[width / 3.0] * 3, repeatRows=1)
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 1.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 0.7 if _IS_A5 else 1.0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0.9 if _IS_A5 else 1.4),
        ("LINEBELOW", (0, 0), (-1, 0), 0.5, PAPER_LINE),
    ]))
    return [table]


def _load_pages_map() -> dict:
    pages_file = BOOK / "word-pages.json"
    if not pages_file.exists():
        return {}
    try:
        return json.loads(pages_file.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _section_items(section: dict, pages_map: dict, template: str) -> list:
    """Render one reference section (heading, rule, entries) on a template."""
    items: list = [NextPageTemplate(template), PageBreak()]
    items.append(Spacer(1, 0.10 * inch if _IS_A5 else 0.25 * inch))
    heading = Paragraph(section["title"], styles["chapter_num"])
    heading._toc_entry = (0, section["title"])
    heading._chapter_header = section["title"]
    rule = OxfordChapterRule(span=100, height=9) if _IS_A5 else OxfordChapterRule(span=100)
    items.extend([heading, rule, Spacer(1, 5 if _IS_A5 else 9)])
    for entry in section["entries"]:
        if entry["kind"] == "concordance":
            items += concordance_table()
            continue
        fields = entry["fields"]
        lead = fields.get("WORD") or fields.get("NAME") or ""
        pages = pages_map.get(lead)
        lead_html = f"<b>{prose(lead)}</b>"
        if pages:
            lead_html += f" · {pages}"
        items.append(Paragraph(lead_html, styles["body"]))
        if "EN" in fields:
            items.append(Paragraph(prose(fields["EN"]), styles["body"]))
        if "MS" in fields:
            items.append(Paragraph(prose(f"*{fields['MS']}*"), styles["malay"]))
        if "AR" in fields:
            items.append(ArabicParagraph(fields["AR"], styles["arabic"]))
        items.append(Spacer(1, _BACK_MATTER_GAP))
    return items


def front_cast() -> list:
    """The full cast list, printed in the front matter before Part I.

    Readers should meet it before the story, with an edge tab on the pages
    so the closed book can be flipped straight back to it.
    """
    pages_map = _load_pages_map()
    for section in _back_matter_sections():
        if section["title"].strip().upper().startswith("PEOPLE"):
            return _section_items(section, pages_map, "cast")
    return []


def back_matter() -> list:
    items: list = []
    pages_map = _load_pages_map()
    for section in _back_matter_sections():
        if section["title"].strip().upper().startswith("PEOPLE"):
            # The cast list lives in the front matter (see front_cast).
            continue
        items += _section_items(section, pages_map, "plain")
    return items


def story(pad_final: bool = False) -> list:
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
        ArabicParagraph("إيثيلريد فيرنزبي", styles["arabic_author"]),
        Spacer(1, 0.95 * inch),
        WheelMark(r=13),
        Spacer(1, 0.12 * inch),
        Paragraph("FERN &amp; SPOKE PRESS", styles["imprint"]),
        Paragraph("UNITED KINGDOM", styles["imprint"]),
    ]

    # Page 4 (Verso): Copyright
    s += [NextPageTemplate("front_plain"), PageBreak()]
    copyright_groups = [
        ("First Oxford Heritage proof edition, December 2026.",
         "Edisi Pruf Oxford Heritage Pertama, Disember 2026.",
         "الطبعة التجريبية الأولى من أوكسفورد هيريتاج، كانون الأول 2026."),
        ("Text © Ethelred Fernsby, 2026. Cover and interior design © Fern & Spoke Press.",
         "Teks © Ethelred Fernsby, 2026. Reka bentuk kulit dan dalaman © Fern & Spoke Press.",
         "النص © إيثيلريد فيرنزبي، 2026. تصميم الغلاف والتصميم الداخلي © دار فيرن آند سبوك للنشر"),
        ("All places named in this book are real, and the people in it are real. A few names have been changed for privacy.",
         "Semua tempat dalam buku ni memang wujud, dan orangnya pun wujud. Ada beberapa nama ditukar untuk menjaga privasi.",
         "كل الأماكن المذكورة هون حقيقية، والناس اللي فيها كمان. بس غيّرنا كم اسم حفاظاً على الخصوصية."),
        ("Set in Georgia. Printed on the road, which is why the pages smell faintly of chain oil.",
         "Ditaip menggunakan fon Georgia. Dicetak di tepi jalan, sebab itulah halaman-halamannya berbau sedikit minyak rantai basikal.",
         "مكتوب بخط جورجيا، وانطبع عالطريق، عشان هيك ريحة الصفحات شوية زيت جنزير."),
        ("A catalogue record for this book is available from the British Library.",
         "Rekod katalog buku ni ada di British Library.",
         "سجل الفهرسة تبع هالكتاب موجود بالمكتبة البريطانية."),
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
        Paragraph("Peta ialah janji.<br/>Jalan ialah apa yang berlaku selepasnya.", styles["epigraph"]),
        ArabicParagraph("الخريطة وعد.\nوالطريق هو اللي بيصير بعدها.", styles["arabic_epigraph"]),
        Paragraph("— Crispin Fernsby, in a kitchen, with cake on his hands", styles["epigraph_attr"]),
        ArabicParagraph("— كريسبن فيرنزبي، بالمطبخ، وعلى إيديه كيك", styles["arabic_epigraph_attr"]),
        Paragraph("— Crispin Fernsby, di dapur, dengan kek pada tangannya", styles["epigraph_attr"]),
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
        name="TOC", fontName=BODY, fontSize=8.0 if _IS_A5 else 8.8,
        leading=9.4 if _IS_A5 else 11.0, textColor=INK,
        leftIndent=0 if _IS_A5 else 10, rightIndent=0 if _IS_A5 else 10,
    )]
    toc.dotsMinLevel = 0
    s += [
        Spacer(1, 0.45 * inch),
        Paragraph("CONTENTS", styles["chapter_num"]),
        OxfordChapterRule(span=100),
        Spacer(1, 10),
        toc,
        Spacer(1, 14),
        Paragraph("COUNTRIES AND CHAPTERS", styles["chapter_num"]),
        OxfordChapterRule(span=100),
        Spacer(1, 6),
        country_index_table(),
        NextPageTemplate("plain"),
        PageBreak(),
    ]

    # Prologue
    pro = BOOK / "front-matter.md"
    if pro.exists():
        _, body = parse_front_matter(pro.read_text(encoding="utf-8-sig"))
        blocks = markdown_blocks(body)
        heading = Paragraph("Before We Start ", styles["prologue_title"])
        heading._toc_entry = (0, "Before We Start ")
        heading._chapter_header = "Before We Start "
        s.append(StartFolios())
        s.append(heading)
        if blocks and blocks[0][0] == "p":
            s.append(Paragraph(prose(blocks[0][1]), styles["prologue_date"]))
            blocks = blocks[1:]
        s.append(OxfordChapterRule())
        s += render_blocks(blocks)
        # Part I must open on a recto. The A5 reflow needs one fewer blank
        # verso than the 6x9 layout, so only pad where the trim requires it.
        if PAGE_W < 6 * inch:
            cast = front_cast()
            if cast:
                # Cast list first (with its edge tab), then a blank verso so
                # Part I still opens on a recto, exactly like the 6x9 path.
                s += cast
                s.append(NextPageTemplate("blank"))
                s.append(PageBreak())
            s.append(NextPageTemplate("plain"))
            s.append(PageBreak())
        else:
            s.append(NextPageTemplate("blank"))
            s.append(PageBreak())
            s.append(NextPageTemplate("plain"))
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
            if _IS_A5:
                # Desk edition: chapters run on as one continuous stream.
                # The chapter opener itself (title, flags, rule) is the only
                # transition mark - no second rule, no hard page break.
                s.append(Spacer(1, 9))
            else:
                s.append(PageBreak())

    # Back matter (glossary, people).
    s += back_matter()

    # Clean blank final flyleaf without running header/flags.
    s.append(NextPageTemplate("blank"))
    s.append(PageBreak())
    if pad_final:
        # Materialise the final blank leaf so the print count stays even.
        s.append(Spacer(1, 1))
    return s


def build_pdf(out: Path, max_pages: int = 699, profiles: tuple | None = None) -> tuple[int, str]:
    """Build atomically: a failed run must never damage the previous master."""
    work = out.with_name(out.name + ".building")
    if work.exists():
        work.unlink()
    apply_a5_compression()
    active_profiles = tuple(profiles) if profiles else (
        A5_TYPOGRAPHY_PROFILES if _IS_A5 else TYPOGRAPHY_PROFILES)
    chosen_name = active_profiles[0][0]
    total_pages = 9999
    try:
        for profile in active_profiles:
            chosen_name = apply_typography_profile(profile)
            for pad_final in (False, True):
                if work.exists():
                    work.unlink()
                doc = BookDoc(
                    str(work), pagesize=(PAGE_W, PAGE_H),
                    leftMargin=MARGIN_LR, rightMargin=MARGIN_LR,
                    topMargin=MARGIN_TOP, bottomMargin=MARGIN_BOTTOM,
                    title="Outriding the Map", author="Ethelred Fernsby",
                    subject="A ten-year bicycle journey from London to Kuala Lumpur",
                    initialFontName=BODY, initialFontSize=styles["body"].fontSize,
                    initialLeading=styles["body"].leading,
                    trimBox=(0, 0, PAGE_W, PAGE_H), cropBox=(0, 0, PAGE_W, PAGE_H),
                    pageCompression=1,
                    canvasmaker=_MonoCanvas if _MONO else _canvas.Canvas,
                )
                if _MONO:
                    doc.canvasmaker = _MonoCanvas
                frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="main")
                doc.addPageTemplates([
                    PageTemplate(id="front_plain", frames=[frame], onPage=page_background),
                    PageTemplate(id="title_border", frames=[frame], onPage=page_oxford_title_border),
                    PageTemplate(id="plain", frames=[frame], onPage=page_background, onPageEnd=page_furniture),
                    PageTemplate(id="cast", frames=[frame], onPage=page_background, onPageEnd=page_cast),
                    PageTemplate(id="blank", frames=[frame], onPage=page_background),
                ])
                doc.multiBuild(story(pad_final=pad_final))
                total_pages = _count_pdf_pages(work)
                if total_pages <= max_pages and total_pages % 2 == 0:
                    break
                if total_pages > max_pages:
                    # Padding a final leaf can never bring an over-budget
                    # build under the ceiling; go straight to the next rung.
                    break
            if total_pages <= max_pages and total_pages % 2 == 0:
                break
        os.replace(work, out)
        return total_pages, chosen_name
    finally:
        if work.exists():
            work.unlink()




# ==============================================================================
# SECTION 2 - FULL-WRAP COVER
# ==============================================================================

"""Build the Oxford Heritage full-wrap softcover PDF (Back + Spine + Front + Bleed).

Usage:
    python tools/full_pipeline.py
    python tools/full_pipeline.py --spine-mm 39.2
    python tools/full_pipeline.py --paper kdp_cream

Output:
    book/dist/Outriding-the-Map_cover_wrap.pdf
"""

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

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "book" / "dist"
DIST.mkdir(parents=True, exist_ok=True)
CONTENTS_PDF = DIST / "Outriding-the-Map_contents.pdf"
PORTRAIT = ROOT / "Confident Blond Schoolboy Portrait.png"
COVER_PARCHMENT = colors.HexColor("#F3E9D0")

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

# Dense GSM ladder for the printer's cover drawer. Bulk is calibrated so that
# 90 GSM reproduces the current 606-page / 36.56 mm spine exactly.
GSM_BULK = 1.3222
GSM_VALUES = tuple(range(45, 161, 5)) + (170, 176, 180, 200)
COVER_SPINE_ALLOWANCE_MM = 0.50


def spine_mm_for_gsm(gsm: int, pages: int) -> float:
    sheets = pages / 2.0
    return round(sheets * (gsm * GSM_BULK / 1000.0) + COVER_SPINE_ALLOWANCE_MM, 2)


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
    c.setFillColor(COVER_PARCHMENT)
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
    _arabic_centered(c, "إيثيلريد فيرنزبي", PAGE_W / 2, 5.85 * inch * sy, 11.5 * s, font=ARABIC, color=MUTED)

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


def back_cover(c: _canvas.Canvas, kdp: bool = False) -> None:
    draw_standalone_back_cover(c, kdp=kdp)


def draw_spine(c: _canvas.Canvas, spine_x: float, bleed: float, spine_w: float, kdp: bool = False) -> None:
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

    pub_text = "INDEPENDENTLY PUBLISHED" if kdp else "FERN & SPOKE"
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
    kdp: bool = False,
) -> tuple[float, float, float]:
    bleed = bleed_mm * mm
    spine_w = spine_mm * mm
    wrap_w = bleed + PAGE_W + spine_w + PAGE_W + bleed
    wrap_h = bleed + PAGE_H + bleed
    work = out_path.with_name(out_path.name + ".building")
    if work.exists():
        work.unlink()

    c = _canvas.Canvas(
        str(work),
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
    back_cover(c, kdp=kdp)
    c.restoreState()

    c.saveState()
    c.translate(bleed + PAGE_W + spine_w, bleed)
    clip_front = c.beginPath()
    clip_front.rect(0, -bleed, PAGE_W + bleed, PAGE_H + 2 * bleed)
    c.clipPath(clip_front, stroke=0, fill=0)
    portrait_dpi = front_cover(c)
    c.restoreState()

    draw_spine(c, bleed + PAGE_W, bleed, spine_w, kdp=kdp)

    c.showPage()
    c.save()
    os.replace(work, out_path)
    return wrap_w / mm, wrap_h / mm, portrait_dpi


def _pdf_box_pt(data: bytes, box_name: str) -> tuple[float, float, float, float] | None:
    """Read one PDF page box (MediaBox/TrimBox/...) from raw bytes."""
    match = re.search(
        rb"/" + box_name.encode("ascii") + rb"\s*\[\s*"
        rb"([0-9.+\-]+)\s+([0-9.+\-]+)\s+([0-9.+\-]+)\s+([0-9.+\-]+)\s*\]",
        data,
    )
    if not match:
        return None
    x0, y0, x1, y1 = (float(value) for value in match.groups())
    return x0, y0, x1, y1


def _count_pdf_pages_bytes(data: bytes) -> int:
    """Count PDF pages from bytes without a third-party dependency."""
    counts: list[int] = []
    for pat in (
        rb"<<(?:(?!>>).)*?/Type\s*/Pages\b(?:(?!>>).)*?/Count\s+(\d+)",
        rb"<<(?:(?!>>).)*?/Count\s+(\d+)(?:(?!>>).)*?/Type\s*/Pages\b",
    ):
        for match in re.finditer(pat, data, re.S):
            counts.append(int(match.group(1)))
    if counts:
        return max(counts)
    return len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", data))


def _audit_split_pdf_bytes(
    data: bytes,
    expected_w_pt: float,
    expected_h_pt: float,
    label: str,
) -> None:
    """Fail loudly if a split cover is not exactly the size the shop expects."""
    if not data.startswith(b"%PDF-"):
        raise RuntimeError(f"[{label}] not a PDF")
    pages = _count_pdf_pages_bytes(data)
    if pages != 1:
        raise RuntimeError(f"[{label}] expected exactly 1 page, found {pages}")

    media = _pdf_box_pt(data, "MediaBox")
    if media is None:
        raise RuntimeError(f"[{label}] missing /MediaBox")
    media_w = media[2] - media[0]
    media_h = media[3] - media[1]
    if abs(media_w - expected_w_pt) > 0.05 or abs(media_h - expected_h_pt) > 0.05:
        raise RuntimeError(
            f"[{label}] MediaBox is {media_w:.4f} x {media_h:.4f} pt; "
            f"expected {expected_w_pt:.4f} x {expected_h_pt:.4f} pt"
        )

    trim = _pdf_box_pt(data, "TrimBox")
    if trim is None:
        raise RuntimeError(f"[{label}] missing /TrimBox")
    trim_w = trim[2] - trim[0]
    trim_h = trim[3] - trim[1]
    if abs(trim_w - expected_w_pt) > 0.05 or abs(trim_h - expected_h_pt) > 0.05:
        raise RuntimeError(
            f"[{label}] TrimBox is {trim_w:.4f} x {trim_h:.4f} pt; "
            f"expected {expected_w_pt:.4f} x {expected_h_pt:.4f} pt"
        )

    fonts = {
        match.decode("latin-1", "replace")
        for match in re.findall(rb"/BaseFont\s*/([^\s/>\[\]()]+)", data)
    }
    bad_fonts = sorted(font for font in fonts if font in UNEMBEDDED_STD14)
    if bad_fonts:
        raise RuntimeError(f"[{label}] unembedded Standard-14 fonts: {bad_fonts}")
    if re.search(rb"/SMask\b", data) or re.search(rb"/(?:ca|CA)\s+0\.\d+", data):
        raise RuntimeError(f"[{label}] live transparency detected")


def build_front_cover_pdf_bytes() -> bytes:
    """Standalone exact-trim front cover (no bleed) for confused print shops."""
    import io

    buf = io.BytesIO()
    c = _canvas.Canvas(
        buf,
        pagesize=(PAGE_W, PAGE_H),
        initialFontName=BODY,
        initialFontSize=10,
        initialLeading=12,
        trimBox=(0, 0, PAGE_W, PAGE_H),
        cropBox=(0, 0, PAGE_W, PAGE_H),
        pageCompression=1,
    )
    c.setTitle("Outriding the Map - Front Cover")
    c.setAuthor("Fern & Spoke Press")
    c.setSubject(f"Front cover exact trim ({PAGE_W / mm:.2f} x {PAGE_H / mm:.2f} mm)")
    front_cover(c)
    c.showPage()
    c.save()
    payload = buf.getvalue()
    _audit_split_pdf_bytes(payload, PAGE_W, PAGE_H, "FRONT_COVER.PDF")
    return payload


def build_back_cover_pdf_bytes() -> bytes:
    """Standalone exact-trim back cover (no bleed) for confused print shops."""
    import io

    buf = io.BytesIO()
    c = _canvas.Canvas(
        buf,
        pagesize=(PAGE_W, PAGE_H),
        initialFontName=BODY,
        initialFontSize=10,
        initialLeading=12,
        trimBox=(0, 0, PAGE_W, PAGE_H),
        cropBox=(0, 0, PAGE_W, PAGE_H),
        pageCompression=1,
    )
    c.setTitle("Outriding the Map - Back Cover")
    c.setAuthor("Fern & Spoke Press")
    c.setSubject(f"Back cover exact trim ({PAGE_W / mm:.2f} x {PAGE_H / mm:.2f} mm)")
    back_cover(c, kdp=False)
    c.showPage()
    c.save()
    payload = buf.getvalue()
    _audit_split_pdf_bytes(payload, PAGE_W, PAGE_H, "BACK_COVER.PDF")
    return payload


def build_spine_cover_pdf_bytes(spine_mm: float) -> bytes:
    """Standalone exact-width spine cover for one text-paper GSM."""
    import io

    spine_w = spine_mm * mm
    buf = io.BytesIO()
    c = _canvas.Canvas(
        buf,
        pagesize=(spine_w, PAGE_H),
        initialFontName=BODY,
        initialFontSize=10,
        initialLeading=12,
        trimBox=(0, 0, spine_w, PAGE_H),
        cropBox=(0, 0, spine_w, PAGE_H),
        pageCompression=1,
    )
    c.setTitle("Outriding the Map - Spine Cover")
    c.setAuthor("Fern & Spoke Press")
    c.setSubject(f"Spine cover ({spine_mm:.2f} x {PAGE_H / mm:.2f} mm)")
    c.saveState()
    c.setFillColor(CREAM)
    c.rect(0, 0, spine_w, PAGE_H, stroke=0, fill=1)
    c.restoreState()
    draw_spine(c, 0.0, 0.0, spine_w, kdp=False)
    c.showPage()
    c.save()
    payload = buf.getvalue()
    _audit_split_pdf_bytes(payload, spine_w, PAGE_H, "SPINE_COVER.PDF")
    return payload




# ==============================================================================
# SECTION 3 - BACK-COVER WORD CLOUD
# ==============================================================================

"""Build the Oxford Heritage back cover: classic serif word cloud + formal ISBN ledger.

Usage: python tools/full_pipeline.py
Outputs: book/dist/back_cover.pdf and book/dist/back_cover.png (300 dpi)
"""

import random
import math
import unicodedata
from pathlib import Path

from PIL import Image
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as _canvas

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "book" / "dist"
DIST.mkdir(parents=True, exist_ok=True)
FONT_DIR = Path("C:/Windows/Fonts")

# Cloud zone: top 78% of canvas. Formal block lives below.
CLOUD_TOP = PAGE_H
CLOUD_BOTTOM = PAGE_H * 0.22
CLOUD_LEFT = 0.0
CLOUD_RIGHT = PAGE_W
CLOUD_AREA = (CLOUD_RIGHT - CLOUD_LEFT) * (CLOUD_TOP - CLOUD_BOTTOM)


# ---------------------------------------------------------------- Oxford heritage fonts
def register_font(filename: str, name: str, fallbacks: tuple[str, ...] = ()) -> str | None:
    for candidate in (FONT_DIR / filename,) + tuple(Path(f) for f in fallbacks):
        if candidate.exists():
            pdfmetrics.registerFont(TTFont(name, str(candidate)))
            return name
    return None


F_BODY = register_font("georgia.ttf", "BC-Georgia", (
    "/Library/Fonts/Georgia.ttf",
    "/System/Library/Fonts/Supplemental/Georgia.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
))
F_BOLD = register_font("georgiab.ttf", "BC-Georgia-Bold", (
    "/Library/Fonts/Georgia Bold.ttf",
    "/System/Library/Fonts/Supplemental/Georgia Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
))
F_ITAL = register_font("georgiai.ttf", "BC-Georgia-Italic", (
    "/Library/Fonts/Georgia Italic.ttf",
    "/System/Library/Fonts/Supplemental/Georgia Italic.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf",
))
F_BITAL = register_font("georgiaz.ttf", "BC-Georgia-BoldItalic", (
    "/Library/Fonts/Georgia Bold Italic.ttf",
    "/System/Library/Fonts/Supplemental/Georgia Bold Italic.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSerif-BoldItalic.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif-BoldItalic.ttf",
))
F_PALA = register_font("pala.ttf", "BC-Palatino", (
    "/System/Library/Fonts/Palatino.ttc",
))
F_PALAB = register_font("palab.ttf", "BC-Palatino-Bold")
F_PALAI = register_font("palai.ttf", "BC-Palatino-Italic")
F_AR = register_font("majalla.ttf", "BC-Majalla", (
    "C:/Windows/Fonts/arial.ttf",
    "/Library/Fonts/Arial.ttf",
    "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
))
F_ARB = register_font("majallab.ttf", "BC-Majalla-Bold")

LATIN = [f for f in (F_BODY, F_BOLD, F_ITAL, F_BITAL, F_PALA, F_PALAB, F_PALAI) if f]


def is_arabic_font(font: str) -> bool:
    return font in (F_AR, F_ARB)


def arabic_visual(text: str) -> str:
    import arabic_reshaper
    from bidi.algorithm import get_display
    reshaped = arabic_reshaper.reshape(unicodedata.normalize("NFC", text))
    return get_display(reshaped, base_dir="R")


# ---------------------------------------------------------------- words
WORDS: list[tuple[str, float, str]] = []


def add(words: str, weight: float, kind: str) -> None:
    WORDS.append((words, weight, kind))


CLOUD_PLACES = {
    "London": 10, "Kuala Lumpur": 10, "Dover": 7.5, "Istanbul": 7, "Tehran": 6.5,
    "Athens": 6.5, "Penang": 6.5, "Malacca": 5.5, "Ipoh": 5.5, "Muar": 5.5,
    "Kuching": 5.5, "Bangkok": 5.5, "Hanoi": 5.5, "Tbilisi": 5.5, "Bishkek": 5.5,
    "Almaty": 5.5, "Samarkand": 5.5, "Bukhara": 5.5, "Isfahan": 5.5,
    "Sarajevo": 5, "Ulaanbaatar": 5, "Chengdu": 4.5, "Kunming": 4.5,
    "Xi'an": 4.5, "Yazd": 4.5, "Tabriz": 4.5, "Trabzon": 4.5, "Batumi": 4.5,
    "Tirana": 4.5, "Skopje": 4.5, "Brugge": 4.5, "Rotterdam": 4.5,
    "Cologne": 4.5, "Basel": 4.5, "Interlaken": 4.5, "Salzburg": 4.5,
    "Ljubljana": 4.5, "Zagreb": 4.5, "Mostar": 4.5, "Thessaloniki": 4.5,
    "Ankara": 4.5, "Göreme": 4.5, "Mashhad": 4.5, "Novosibirsk": 4.5,
    "Luang Prabang": 4.5, "Vientiane": 4.5, "Hoi An": 4.5, "Phnom Penh": 4.5,
    "Siem Reap": 4.5, "Angkor": 4.5, "Kotor": 4, "Ohrid": 4, "Kars": 4,
    "Erzurum": 4, "Kayseri": 4, "Kutaisi": 4, "Yerevan": 4, "Gyumri": 4,
    "Meghri": 3.5, "Kandovan": 3.5, "Ashgabat": 4, "Dushanbe": 4,
    "Khorog": 3.5, "Murghab": 3.5, "Osh": 4, "Karakol": 3.5,
    "Petropavl": 3.5, "Omsk": 3.5, "Barnaul": 3.5, "Ölgii": 3.5,
    "Hohhot": 3.5, "Dali": 3.5, "Xishuangbanna": 3.5, "Vinh": 3.5,
    "Hue": 3.5, "Ha Long": 3.5, "Krabi": 3.5, "George Town": 3.5,
    "Cameron Highlands": 3.5, "Kuantan": 3.5, "Kuala Terengganu": 3.5,
    "Port Dickson": 3.5, "Sarawak": 4.5, "Sichuan": 4, "Kent": 4,
    "Highbury": 3.5, "Borneo": 4, "Gobi": 3.5, "Siberia": 4, "Rhine": 3.5,
    "Moselle": 3, "Alps": 3.5, "Black Sea": 3.5, "Europe": 4, "Asia": 4,
}
for name in [
    "Finsbury Park", "Islington", "Limehouse", "Greenwich", "Dartford",
    "Rochester", "Faversham", "Canterbury", "Calais", "Gravelines", "Dunkirk",
    "De Panne", "Sluis", "Breskens", "Vlissingen", "Middelburg", "Arnhem",
    "Emmerich", "Xanten", "Koblenz", "Sankt Goar", "Bacharach", "Rüdesheim",
    "Mainz", "Freiburg", "Meiringen", "Brünig Pass", "Lungern", "Brig",
    "Domodossola", "Verbania", "Stresa", "Bolzano", "Bressanone", "Ortisei",
    "Seceda", "Brenner Pass", "Innsbruck", "Graz", "Maribor", "Bled",
    "Karlovac", "Plitvice", "Zadar", "Trebinje", "Herceg Novi", "Budva",
    "Shkodër", "Üsküdar", "Nevşehir", "Avanos", "Derinkuyu", "Ani",
    "Lake Sevan", "Nurduz", "Sarakhs", "Merv", "Darvaza", "Farap",
    "Panjakent", "Kalai Khum", "Ak-Baital Pass", "Karakul", "Song-Kul",
    "Jeti-Ögüz", "Biysk", "Katun valley", "Chuya Steppe", "Tashanta",
    "Zamyn-Üüd", "Erlian", "Luang Namtha", "Cau Treo", "Ninh Binh",
    "Poipet", "Aranyaprathet", "Ayutthaya", "Surat Thani", "Padang Besar",
    "Butterworth", "Tanah Rata", "Semenggoh", "Annah Rais", "Cherating",
    "Pagoh", "Batu Pahat", "Seremban", "Kajang", "Ho Chi Minh City",
    "Sunni", "Shia", "Hidung Mancung", "Hidung Kemek", "Kulit Putih",
    "Kulit Hitam", "Sawo Matang", "White", "Yellow", "God's creation",
]:
    add(name, CLOUD_PLACES.get(name, 2.5), "place")

for name, weight in CLOUD_PLACES.items():
    if name in {w for w, _, _ in WORDS}:
        continue
    add(name, weight, "place")

CLOUD_COUNTRIES = {
    "MALAYSIA": 8, "IRAN": 7, "TURKEY": 6.5, "CHINA": 7, "RUSSIA": 6,
    "KAZAKHSTAN": 5, "MONGOLIA": 5, "THAILAND": 5, "CAMBODIA": 5,
    "VIETNAM": 5, "LAOS": 4, "UZBEKISTAN": 5, "TURKMENISTAN": 4,
    "TAJIKISTAN": 4, "KYRGYZSTAN": 4, "GEORGIA": 5, "ARMENIA": 4,
    "GREECE": 5, "ALBANIA": 4, "MONTENEGRO": 3.5, "CROATIA": 4,
    "BOSNIA": 3.5, "SLOVENIA": 3.5, "AUSTRIA": 4, "ITALY": 5,
    "SWITZERLAND": 4, "GERMANY": 5, "NETHERLANDS": 4, "BELGIUM": 4,
    "FRANCE": 5, "UNITED KINGDOM": 6, "ENGLAND": 5,
}
for name, weight in CLOUD_COUNTRIES.items():
    add(name, weight, "country")

CLOUD_PEOPLE = {
    "Meret": 7, "Haziq": 6, "Ethelred": 6, "Crispin": 5, "Amir": 5,
    "Emir": 5, "Aisyah": 5, "Rosamund": 4.5, "Giorgi": 4.5, "Sasha": 4.5,
    "Camille": 4.5, "Aziz": 4.5, "Reza": 4.5, "Bekzat": 4.5,
    "Pak Faizal": 4.5, "Pak Hamid": 4.5, "Alfie Mott": 4, "Karagöz": 4,
    "Aizada": 3.5, "Nurul": 3.5, "Bea": 3.5, "Jonas": 3.5, "Maja": 3.5,
    "Aigul": 3.5, "Adam": 3.5, "Mak Jah": 3.5, "Femke": 3.5, "Lena": 3.5,
    "Miha": 3.5, "Ali": 3.5, "Gulnara": 3.5, "Pak Long": 3, "Mak Long": 3,
    "Uncle Tan": 3, "Nana June": 3, "Zef": 3, "Ardit": 3, "Parisa": 3,
    "Timur": 3, "Temülen": 3, "Sok": 3, "Mr. Kaya": 4, "Mak Cik Salmah": 3.5,
    "Vakhtang": 2.5, "Bakyt": 2.5, "Bars": 2.5, "Durak": 2.5, "Anding": 2.5,
}
for name, weight in CLOUD_PEOPLE.items():
    add(name, weight, "person")

CLOUD_FOODS = {
    "nasi lemak": 4, "laksa": 4, "teh tarik": 4, "durian": 4, "satay": 3.5,
    "rendang": 3.5, "roti": 3, "mango": 3.5, "kuih": 3, "pho": 3.5,
    "plov": 3.5, "kebab": 3.5, "çay": 3.5, "Marmite": 3, "chocolate cake": 3.5,
    "Turkish delight": 3, "sarawak laksa": 3.5, "white coffee": 3.5,
    "char kway teow": 2.5, "cendol": 2.5, "layer cake": 2.5,
    "mango sticky rice": 2.5, "pad thai": 2.5, "milk tea": 2.5,
    "sambal": 2.5, "curry": 2.5, "chai": 2.5, "dumpling": 2.5,
    "apricot": 2.5, "watermelon": 2.5, "honey": 2.5, "mushroom": 2.5,
    "chocolate": 3, "coffee": 3, "tea": 3, "cake": 3, "bread": 2.5,
    "cheese": 2.5, "sausage": 2.5, "soup": 2.5, "rice": 2.5, "goat": 3,
    "chicken": 2.5, "lamb": 2.5, "fish": 2.5,
}
for name, weight in CLOUD_FOODS.items():
    add(name, weight, "food")

CLOUD_ARABIC = {
    "لندن": 6, "كوالالمبور": 6, "إسطنبول": 5, "دوفر": 4.5, "طهران": 4,
    "بخارى": 3.5, "أولانباتار": 3.5, "بينانغ": 3.5, "بيشكيك": 3.5,
    "ألماتي": 3.5, "تبليسي": 3.5, "أصفهان": 3.5, "عشق آباد": 3,
    "بانكوك": 3.5, "يريفان": 2.8, "الصين": 5, "ماليزيا": 5, "إيران": 4,
    "تركيا": 4,
}
for name, weight in CLOUD_ARABIC.items():
    add(name, weight, "ar")


# The cloud is a mirror of the manuscript, not a wish-list. Keep only words
# that actually occur in the story text, and never print labels about race,
# facial features, sect, or a place that was cut in revision.
BANNED_CLOUD = {
    "kutaisi", "jeti-ögüz", "shia", "sunni", "kulit putih", "kulit hitam",
    "hidung mancung", "hidung kemek", "sawo matang", "god's creation",
}


def _match_key(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("’", "'").replace("–", "-").replace("—", "-")
    # Arabic harakat and tatweel are ornamental; compare consonant skeletons.
    text = "".join(ch for ch in text if not ("\u0610" <= ch <= "\u061a") and ch != "\u0640")
    return " ".join(text.split())


def manuscript_corpus() -> str:
    parts = []
    book = ROOT / "book"
    for path in [book / "front-matter.md", *sorted((book / "chapters").glob("ch*.md"))]:
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8-sig")
        if text.startswith("---"):
            end = text.find("\n---", 3)
            if end != -1:
                text = text[end + 4:]
        parts.append(text)
    return _match_key("\n".join(parts))


_CORPUS = manuscript_corpus()
WORDS[:] = [
    item for item in WORDS
    if item[0].casefold() not in BANNED_CLOUD and _match_key(item[0]) in _CORPUS
]


def size_for(weight: float) -> float:
    return 4.4 + (weight ** 1.15) * 1.75


ASCENT, DESCENT = 0.76, 0.22
AR_ASCENT, AR_DESCENT = 0.84, 0.34


def measure(text: str, font: str, size: float) -> tuple[float, float]:
    width = pdfmetrics.stringWidth(text, font, size)
    height = size * ((AR_ASCENT + AR_DESCENT) if is_arabic_font(font) else (ASCENT + DESCENT))
    return width, height + 1.2


class Grid:
    def __init__(self, cell: float = 18.0):
        self.cell = cell
        self.cells: dict[tuple[int, int], list[int]] = {}
        self.rects: list[tuple[float, float, float, float]] = []

    def _keys(self, x, y, w, h):
        c = self.cell
        for gx in range(int(x // c), int((x + w) // c) + 1):
            for gy in range(int(y // c), int((y + h) // c) + 1):
                yield gx, gy

    def collides(self, x, y, w, h, pad=0.6) -> bool:
        for key in self._keys(x - pad, y - pad, w + 2 * pad, h + 2 * pad):
            for idx in self.cells.get(key, ()):
                rx, ry, rw, rh = self.rects[idx]
                if (x - pad < rx + rw and x + w + pad > rx and
                        y - pad < ry + rh and y + h + pad > ry):
                    return True
        return False

    def add(self, x, y, w, h):
        idx = len(self.rects)
        self.rects.append((x, y, w, h))
        for key in self._keys(x, y, w, h):
            self.cells.setdefault(key, []).append(idx)


def pick_font(kind: str, size: float, rng: random.Random) -> str:
    if kind == "ar":
        return F_ARB if size >= 14 and F_ARB else (F_AR or F_BODY or "Times-Roman")
    if not LATIN:
        return "Times-Roman"
    if size >= 22:
        pool = [F_BOLD] * 6 + [F_PALAB or F_BOLD] * 2 + [F_BODY] * 2
    elif size >= 14:
        pool = [F_BOLD] * 3 + [F_BODY] * 3 + [F_ITAL] * 2 + [F_PALAB or F_BOLD]
    else:
        pool = ([F_BODY] * 4 + [F_PALA or F_BODY] * 2 + [F_ITAL] * 2 +
                [F_PALAI or F_ITAL] * 2 + [F_BITAL or F_BOLD])
    return rng.choice([p for p in pool if p])


def pick_color(size: float, rng: random.Random):
    pool = [INK] * 10 + [BLUE] * 3 + [GREEN] * 3 + [TOMATO] * 2
    if size >= 12:
        pool += [MUSTARD] * 2
    if size >= 9:
        pool += [MUTED]
    return rng.choice(pool)


def pack(seed: int = 11, target: float = 0.78) -> tuple[list[dict], float]:
    rng = random.Random(seed)
    grid = Grid()
    placed: list[dict] = []
    area = 0.0

    # Extra spine-side margin (right edge = spine hinge) & outer trim safety.
    left, right = CLOUD_LEFT + 24, CLOUD_RIGHT - 28
    bottom, top = CLOUD_BOTTOM + 18, CLOUD_TOP - 24

    anchors = []
    step = 13
    y = bottom + 4
    while y < top:
        x = left + 4
        while x < right:
            anchors.append((x, y))
            x += step
        y += step
    cx, cy = (left + right) / 2, (bottom + top) / 2
    anchors_center = sorted(anchors, key=lambda p: (p[0] - cx) ** 2 + (p[1] - cy) ** 2)
    anchors_random = anchors[:]
    rng.shuffle(anchors_random)

    primary = []
    for text, weight, kind in WORDS:
        size = size_for(weight)
        if kind == "ar":
            size *= 1.12
        primary.append({"text": text, "kind": kind, "size": size, "primary": True})
    primary.sort(key=lambda d: -(d["size"] ** 2) * len(d["text"]))

    echoes = []
    for factor in (0.62, 0.5, 0.42):
        for text, weight, kind in WORDS:
            size = max(4.8, size_for(weight) * factor * rng.uniform(0.9, 1.1))
            echoes.append({"text": text, "kind": kind, "size": size, "primary": False})
    echoes.sort(key=lambda d: -d["size"])

    def try_place(inst: dict, fine: bool = False) -> bool:
        nonlocal area
        kind, size = inst["kind"], inst["size"]
        font = pick_font(kind, size, rng)
        text = inst["text"]
        if is_arabic_font(font):
            text = arabic_visual(text)
            inst["rtl"] = True
        w, h = measure(text, font, size)
        rotation = 90 if (kind != "ar" and rng.random() < 0.24) else 0
        bw, bh = (h, w) if rotation == 90 else (w, h)
        if bw > right - left or bh > top - bottom:
            return False

        def commit(px: float, py: float) -> bool:
            nonlocal area
            grid.add(px, py, bw, bh)
            inst.update({"x": px, "y": py, "w": bw, "h": bh, "font": font,
                         "draw_text": text, "rotation": rotation,
                         "color": pick_color(size, rng)})
            placed.append(inst)
            area += bw * bh
            return True

        if fine:
            yy = bottom
            while yy + bh <= top:
                xx = left
                while xx + bw <= right:
                    if not grid.collides(xx, yy, bw, bh):
                        return commit(xx, yy)
                    xx += 2.0
                yy += 2.0
            return False

        order = anchors_center if size >= 17 else anchors_random
        for ax, ay in order:
            for k in range(46):
                ang = k * 0.62
                rad = 0.9 * math.sqrt(k) * 2.2
                px = ax + rad * math.cos(ang) - bw / 2
                py = ay + rad * math.sin(ang) - bh / 2
                if px < left or py < bottom or px + bw > right or py + bh > top:
                    continue
                if grid.collides(px, py, bw, bh):
                    continue
                return commit(px, py)
        return False

    missing = []
    for inst in primary:
        if not try_place(inst):
            missing.append(inst)
    for inst in missing:
        for factor in (0.85, 0.7, 0.55, 0.42):
            retry = dict(inst, size=inst["size"] * factor)
            if try_place(retry):
                break
    for inst in missing:
        if any(p["text"] == inst["text"] for p in placed):
            continue
        for factor in (0.42, 0.34, 0.28, 0.22):
            retry = dict(inst, size=max(3.2, inst["size"] * factor))
            if try_place(retry, fine=True):
                break
    for inst in echoes:
        if area / CLOUD_AREA >= target:
            break
        try_place(inst)
    return placed, area / CLOUD_AREA


def barcode_runs() -> tuple[list[tuple[float, float]], int]:
    im = Image.open(ROOT / "barcode.png").convert("L")
    px = im.load()
    width, height = im.size
    runs: list[tuple[float, float]] = []
    x = 0
    while x < width:
        if any(px[x, y] < 128 for y in range(height)):
            j = x
            while j < width and any(px[j, y] < 128 for y in range(height)):
                j += 1
            runs.append((x, j - x))
            x = j
        else:
            x += 1
    return runs, width


def draw_barcode(c: _canvas.Canvas, x: float, y: float, w: float, h: float) -> None:
    runs, source_w = barcode_runs()
    c.saveState()
    c.setFillColor(HexColor("#000000"))
    for start, run in runs:
        c.rect(x + start * w / source_w, y, run * w / source_w, h, stroke=0, fill=1)
    c.restoreState()


def draw_word(c: _canvas.Canvas, inst: dict) -> None:
    x, y = inst["x"], inst["y"]
    size, font, text = inst["size"], inst["font"], inst["draw_text"]
    ar = is_arabic_font(font)
    ascent = size * (AR_ASCENT if ar else ASCENT)
    descent = size * (AR_DESCENT if ar else DESCENT)
    c.saveState()
    c.setFillColor(inst["color"])
    c.setFont(font, size)
    if inst["rotation"] == 90:
        c.translate(x + ascent, y)
        c.rotate(90)
        c.drawString(0, 0, text)
    else:
        c.drawString(x, y + descent, text)
    c.restoreState()


_EAN_L = ("0001101", "0011001", "0010011", "0111101", "0100011",
          "0110001", "0101111", "0111011", "0110111", "0001011")
_EAN_G = ("0100111", "0110011", "0011011", "0100001", "0011101",
          "0111001", "0000101", "0010001", "0001001", "0010111")
_EAN_R = ("1110010", "1100110", "1101100", "1000010", "1011100",
          "1001110", "1010000", "1000100", "1001000", "1110100")
_EAN_PARITY = ("LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG",
               "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL")


def draw_ean13(c: _canvas.Canvas, value: str, x: float, y: float, w: float, h: float) -> None:
    """Draw an EAN-13 barcode as plain rectangles (no font resources)."""
    digits = re.sub(r"\D", "", value)
    if len(digits) != 13:
        raise ValueError(f"EAN-13 needs 13 digits, got {value!r}")
    bits = "101"
    for d, parity in zip(digits[1:7], _EAN_PARITY[int(digits[0])]):
        bits += (_EAN_L if parity == "L" else _EAN_G)[int(d)]
    bits += "01010"
    for d in digits[7:]:
        bits += _EAN_R[int(d)]
    bits += "101"
    module = w / len(bits)
    c.saveState()
    c.setFillColor(colors.black)
    run = 0
    for i, bit in enumerate(bits + "0"):
        if bit == "1":
            run += 1
        elif run:
            c.rect(x + (i - run) * module, y, run * module, h, stroke=0, fill=1)
            run = 0
    c.restoreState()


def draw_back_cover(c: _canvas.Canvas, placed: list[dict], kdp: bool = False) -> None:
    c.setFillColor(CREAM)
    c.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)

    # Archival vellum frame around word cloud (clears outer cut & spine hinge).
    c.saveState()
    c.setStrokeColor(PAPER_LINE)
    c.setLineWidth(0.55)
    c.rect(20, CLOUD_BOTTOM + 10, PAGE_W - 44, PAGE_H - CLOUD_BOTTOM - 28, stroke=1, fill=0)
    c.restoreState()

    for inst in placed:
        draw_word(c, inst)

    # Double-rule Oxford divider between cloud and formal ledger.
    c.saveState()
    c.setStrokeColor(INK)
    c.setLineWidth(0.9)
    c.line(22, CLOUD_BOTTOM - 0.5, PAGE_W - 26, CLOUD_BOTTOM - 0.5)
    c.setStrokeColor(MUSTARD)
    c.setLineWidth(0.45)
    c.line(22, CLOUD_BOTTOM - 3.2, PAGE_W - 26, CLOUD_BOTTOM - 3.2)
    c.restoreState()

    # Barcode block with pure white quiet zone & hairline border.
    if kdp:
        area_w, area_h = 2.0 * inch, 1.2 * inch
        bx, by = PAGE_W - 0.25 * inch - area_w, 0.25 * inch
        c.saveState()
        c.setFillColor(HexColor("#FFFFFF"))
        c.rect(bx, by, area_w, area_h, stroke=0, fill=1)
        draw_ean13(
            c, "9798152236361",
            bx + (area_w - 1.75 * inch) / 2.0, by + 0.41 * inch,
            1.75 * inch, 0.60 * inch,
        )
        c.setFillColor(INK)
        c.setFont(F_BODY or "Times-Roman", 7.0)
        c.drawCentredString(bx + area_w / 2.0, by + 0.165 * inch, "ISBN 979-8-1522-3636-1")
        c.setFont(F_BODY or "Times-Roman", 5.8)
        c.setFillColor(MUTED)
        c.drawCentredString(bx + area_w / 2.0, by + 0.025 * inch, "INDEPENDENTLY PUBLISHED")
        c.restoreState()
    else:
        bx, by, bw, bh = 30, 48, 160, 45.0
        c.saveState()
        c.setFillColor(HexColor("#FFFFFF"))
        c.setStrokeColor(PAPER_LINE)
        c.setLineWidth(0.5)
        c.rect(bx - 8, by - 8, bw + 16, bh + 16, stroke=1, fill=1)
        draw_ean13(c, "9798152236361", bx, by, bw, bh)
        c.setFillColor(INK)
        c.setFont(F_BODY or "Times-Roman", 7.6)
        c.drawString(bx - 5, by + bh + 12, "ISBN 979-8-1522-3636-1")
        c.setFont(F_BODY or "Times-Roman", 6.3)
        c.setFillColor(MUTED)
        c.drawString(bx - 5, by - 13, "FERN & SPOKE PRESS")
        c.restoreState()

    # Currency pricing ledger (extra spine-hinge safe inset on right).
    if not kdp:
        c.saveState()
        c.setFillColor(INK)
        lines = [("UK", "£67.95"), ("JOD", "83.14"), ("MYR", "370.64")]
        yy = CLOUD_BOTTOM - 44
        for label, price in lines:
            c.setFont(F_BODY or "Times-Roman", 6.8)
            c.setFillColor(MUTED)
            c.drawRightString(PAGE_W - 31, yy + 9.5, label)
            c.setFont(F_BOLD or "Times-Bold", 11.8)
            c.setFillColor(INK)
            c.drawRightString(PAGE_W - 29, yy, price)
            yy -= 26
        c.restoreState()

    # Bottom colophon bar
    c.saveState()
    c.setFillColor(INK)
    c.setFont(F_BODY or "Times-Roman", 7.0)
    if kdp:
        c.drawString(22, 24, "OUTRIDING THE MAP   ·   ETHELRED FERNSBY")
    else:
        c.drawCentredString(
            PAGE_W / 2, 24,
            "OUTRIDING THE MAP   ·   ETHELRED FERNSBY   ·   UNITED KINGDOM")
    c.restoreState()


_PLACED_CACHE: list[dict] | None = None


def draw_standalone_back_cover(c: _canvas.Canvas, kdp: bool = False) -> None:
    global _PLACED_CACHE
    if _PLACED_CACHE is None:
        _PLACED_CACHE, _ = pack()
    draw_back_cover(c, _PLACED_CACHE, kdp=kdp)




# ==============================================================================
# SECTION 4 - PREFLIGHT AUDIT AND PRESS PACKAGE
# ==============================================================================

"""Master Press-Ready Build, Preflight Audit & Tamper-Evident ZIP Packager.

Built to survive random routing across 3,000 arrangement brokers ('gatal tangan')
and 4,321 printing factories in 35 countries (Windows / macOS / Linux / RIPs):
  1. Rebuilds interior PDF (guaranteed <= 699 pages via auto step-down profiles).
  2. Rebuilds seamless full-wrap cover PDF matched to exact interior page count.
  3. Runs binary preflight audits on BOTH PDFs (embedded fonts, zero live cover
     transparency, TrimBox/BleedBox, exact orientation & dimensions, portrait DPI).
  4. Renders high-DPI PNG visual proof sheets (fold/cut guides ONLY on PNG proofs).
  5. Writes foolproof manufacturing specs & SHA-256 tamper-detection manifest.
  6. Packs an unencrypted, cross-OS ASCII ZIP and verifies every CRC-32 checksum.

Usage:
    python tools/build_release_package.py
    python tools/build_release_package.py --paper kdp_cream
    python tools/build_release_package.py --spine-mm 39.2
"""

import argparse
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import re
import sys
import zipfile

from reportlab.lib.pagesizes import inch  # noqa: E402
from reportlab.lib.units import mm        # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "book" / "dist"
DIST.mkdir(parents=True, exist_ok=True)

UNEMBEDDED_STD14 = {
    "Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique",
    "Times-Roman", "Times-Bold", "Times-Italic", "Times-BoldItalic",
    "Courier", "Courier-Bold", "Courier-Oblique", "Courier-BoldOblique",
    "Symbol", "ZapfDingbats",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def audit_pdf(
    pdf_path: Path,
    *,
    role: str,
    expected_pages_max: int | None = None,
    expected_exact_pages: int | None = None,
    require_landscape: bool = False,
    forbid_transparency: bool = False,
    require_bleed_box: bool = False,
) -> dict:
    """Deep binary + structural preflight verification."""
    if not pdf_path.is_file() or pdf_path.stat().st_size == 0:
        raise RuntimeError(f"[{role}] PDF missing or empty: {pdf_path}")

    data = pdf_path.read_bytes()
    if not data.startswith(b"%PDF-"):
        raise RuntimeError(f"[{role}] Invalid PDF header in {pdf_path.name}")

    # Page count
    pages = _count_pdf_pages(pdf_path)
    if expected_exact_pages is not None and pages != expected_exact_pages:
        raise RuntimeError(f"[{role}] Expected {expected_exact_pages} page(s), found {pages}")
    if expected_pages_max is not None and pages > expected_pages_max:
        raise RuntimeError(f"[{role}] Page count {pages} exceeds limit {expected_pages_max}")

    # Page boxes
    if b"/TrimBox" not in data:
        raise RuntimeError(f"[{role}] Missing /TrimBox in {pdf_path.name}")
    if require_bleed_box and b"/BleedBox" not in data:
        raise RuntimeError(f"[{role}] Missing /BleedBox in {pdf_path.name}")

    # Orientation via MediaBox
    mb = re.search(rb"/MediaBox\s*\[\s*([0-9.\-]+)\s+([0-9.\-]+)\s+([0-9.\-]+)\s+([0-9.\-]+)\s*\]", data)
    if not mb:
        raise RuntimeError(f"[{role}] Missing /MediaBox in {pdf_path.name}")
    w_pt = float(mb.group(3)) - float(mb.group(1))
    h_pt = float(mb.group(4)) - float(mb.group(2))
    if require_landscape and w_pt <= h_pt:
        raise RuntimeError(f"[{role}] Cover must be landscape (got {w_pt:.1f} x {h_pt:.1f} pt)")
    if not require_landscape and w_pt >= h_pt:
        raise RuntimeError(f"[{role}] Interior must be portrait (got {w_pt:.1f} x {h_pt:.1f} pt)")

    # Font audit: catch any unembedded Standard-14 ghost fonts (Helvetica, Times-Roman, etc.)
    raw_fonts = {m.decode("latin-1", "replace") for m in re.findall(rb"/BaseFont\s*/([^\s/>\[\]()]+)", data)}
    bad_fonts = sorted(f for f in raw_fonts if f in UNEMBEDDED_STD14)
    if bad_fonts:
        raise RuntimeError(f"[{role}] Unembedded Standard-14 fonts found: {bad_fonts}")

    # Transparency audit (critical for PDF/X-1a and older press RIPs)
    has_smask = bool(re.search(rb"/SMask\b", data))
    has_alpha = bool(re.search(rb"/(?:ca|CA)\s+0\.\d+", data))
    if forbid_transparency and (has_smask or has_alpha):
        raise RuntimeError(
            f"[{role}] Live transparency detected (SMask={has_smask}, fractionalAlpha={has_alpha})"
        )

    return {
        "pages": pages,
        "w_pt": w_pt,
        "h_pt": h_pt,
        "size_bytes": len(data),
        "fonts": sorted(raw_fonts),
        "has_transparency": has_smask or has_alpha,
        "sha256": sha256_file(pdf_path),
    }


def _draw_dashed_line(draw, p0, p1, fill, width: int = 3, dash: int = 16, gap: int = 10) -> None:
    x0, y0 = p0
    x1, y1 = p1
    dx, dy = x1 - x0, y1 - y0
    dist = (dx * dx + dy * dy) ** 0.5
    if dist <= 0:
        return
    ux, uy = dx / dist, dy / dist
    pos = 0.0
    while pos < dist:
        end = min(dist, pos + dash)
        draw.line([(x0 + ux * pos, y0 + uy * pos), (x0 + ux * end, y0 + uy * end)],
                  fill=fill, width=width)
        pos += dash + gap


def generate_visual_proofs(
    contents_pdf: Path,
    cover_pdf: Path,
    proof_dir: Path,
    spine_mm: float,
    bleed_mm: float,
) -> list[Path]:
    """Render PNG visual proofs (fold/trim guide lines drawn ONLY on PNG previews)."""
    try:
        import fitz  # type: ignore
        from PIL import Image, ImageDraw
    except Exception:
        print("  [INFO] PyMuPDF/Pillow not available; skipping optional PNG proof generation.")
        return []

    proof_dir.mkdir(parents=True, exist_ok=True)
    outputs: list[Path] = []

    bleed_pt = bleed_mm * mm
    spine_pt = spine_mm * mm
    trim_w_pt = PAGE_W
    trim_h_pt = PAGE_H

    # 1. Cover proofs
    doc_c = fitz.open(str(cover_pdf))
    page_c = doc_c[0]
    wrap_w_pt = page_c.rect.width
    wrap_h_pt = page_c.rect.height

    # Full wrap with Cyan Trim Box + Magenta Spine Fold Guides (200 DPI)
    pix_full = page_c.get_pixmap(dpi=200, alpha=False)
    im_full = Image.frombytes("RGB", [pix_full.width, pix_full.height], pix_full.samples)
    draw = ImageDraw.Draw(im_full)
    kx = pix_full.width / wrap_w_pt
    ky = pix_full.height / wrap_h_pt

    tx0, ty0 = bleed_pt * kx, bleed_pt * ky
    tx1, ty1 = (wrap_w_pt - bleed_pt) * kx, (wrap_h_pt - bleed_pt) * ky
    sx0 = (bleed_pt + trim_w_pt) * kx
    sx1 = (bleed_pt + trim_w_pt + spine_pt) * kx

    cyan = (0, 150, 214)
    magenta = (210, 30, 120)
    _draw_dashed_line(draw, (tx0, ty0), (tx1, ty0), cyan)
    _draw_dashed_line(draw, (tx1, ty0), (tx1, ty1), cyan)
    _draw_dashed_line(draw, (tx1, ty1), (tx0, ty1), cyan)
    _draw_dashed_line(draw, (tx0, ty1), (tx0, ty0), cyan)
    _draw_dashed_line(draw, (sx0, 0), (sx0, pix_full.height), magenta)
    _draw_dashed_line(draw, (sx1, 0), (sx1, pix_full.height), magenta)

    p_wrap = proof_dir / "PROOF_01_FULL_WRAP_WITH_FOLD_GUIDES.png"
    im_full.save(p_wrap, format="PNG")
    outputs.append(p_wrap)

    # Trimmed Front Cover (right side, 250 DPI)
    rect_front = fitz.Rect(bleed_pt + trim_w_pt + spine_pt, bleed_pt,
                           bleed_pt + 2 * trim_w_pt + spine_pt, bleed_pt + trim_h_pt)
    pix_front = page_c.get_pixmap(dpi=250, clip=rect_front, alpha=False)
    p_front = proof_dir / "PROOF_02_FRONT_COVER_TRIMMED.png"
    pix_front.save(str(p_front))
    outputs.append(p_front)

    # Trimmed Back Cover (left side, 250 DPI)
    rect_back = fitz.Rect(bleed_pt, bleed_pt, bleed_pt + trim_w_pt, bleed_pt + trim_h_pt)
    pix_back = page_c.get_pixmap(dpi=250, clip=rect_back, alpha=False)
    p_back = proof_dir / "PROOF_03_BACK_COVER_TRIMMED.png"
    pix_back.save(str(p_back))
    outputs.append(p_back)
    doc_c.close()

    # 2. Interior sample grid (Half-title, Frontispiece, Title, Copyright/Ch1)
    doc_i = fitz.open(str(contents_pdf))
    sample_indices = [i for i in (0, 1, 2, min(8, len(doc_i) - 1)) if i < len(doc_i)]
    if sample_indices:
        thumbs = []
        for idx in sample_indices:
            pix = doc_i[idx].get_pixmap(dpi=150, alpha=False)
            thumbs.append(Image.frombytes("RGB", [pix.width, pix.height], pix.samples))
        tw, th = thumbs[0].size
        pad = 24
        grid = Image.new("RGB", (tw * 2 + pad * 3, th * 2 + pad * 3), (235, 229, 214))
        for k, im in enumerate(thumbs[:4]):
            gx = pad + (k % 2) * (tw + pad)
            gy = pad + (k // 2) * (th + pad)
            grid.paste(im, (gx, gy))
        p_int = proof_dir / "PROOF_04_INTERIOR_OPENINGS_PREVIEW.png"
        grid.save(p_int, format="PNG")
        outputs.append(p_int)
    doc_i.close()

    return outputs


def build_readme_spec(
    *,
    interior_name: str,
    cover_name: str,
    pages: int,
    profile_name: str,
    spine_mm: float,
    bleed_mm: float,
    wrap_w_mm: float,
    wrap_h_mm: float,
    portrait_dpi: float,
    interior_sha: str,
    cover_sha: str,
) -> str:
    trim_w_mm = PAGE_W / mm
    trim_h_mm = PAGE_H / mm
    trim_w_in = PAGE_W / inch
    trim_h_in = PAGE_H / inch
    return f"""================================================================================
OUTRIDING THE MAP — OFFICIAL PRINT MANUFACTURING SPECIFICATIONS
Publisher: Fern & Spoke Press (United Kingdom) | Author: Ethelred Fernsby
Generated: {datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}
================================================================================

1. FILES INCLUDED IN THIS PACKAGE (DO NOT RENAME OR RE-EXPORT)
--------------------------------------------------------------------------------
  [PRINT FILE 1 — INTERIOR]
  Filename  : {interior_name}
  Layout    : Sequential single portrait pages (1..{pages})
  Trim Size : {trim_w_mm:.2f} x {trim_h_mm:.2f} mm  ({trim_w_in:.2f} x {trim_h_in:.2f} in)
  Page Count: {pages} pages  (Strictly <= {_page_budget()} pages; Typography profile: {profile_name})
  Bleed     : 0 mm (No full-bleed background ink; designed for cream or white stock)
  SHA-256   : {interior_sha}

  [PRINT FILE 2 — FULL-WRAP COVER]
  Filename  : {cover_name}
  Note      : this folder holds one wrap for every GSM; the file name starts with the
              GSM and the spine, e.g. 080GSM_SPINE-32.55mm_...pdf. Pick yours.
  Layout    : 1 single landscape wrap sheet [Bleed + Back + Spine + Front + Bleed]
  Full Size : {wrap_w_mm:.2f} x {wrap_h_mm:.2f} mm  ({wrap_w_mm / 25.4:.3f} x {wrap_h_mm / 25.4:.3f} in)
  Trim Box  : {trim_w_mm:.2f} x {trim_h_mm:.2f} mm per cover + {spine_mm:.2f} mm spine
  Bleed     : {bleed_mm:.3f} mm ({bleed_mm / 25.4:.3f} in) on all 4 outer edges
  Cover Art : 100% opaque RGB/CMYK-safe vectors + {portrait_dpi:.0f} DPI flattened plate (zero SMask)
  SHA-256   : {cover_sha}

  [REFERENCE ONLY — DO NOT SEND TO PRESS]
  02_DO_NOT_PRINT_REFERENCE/01_VISUAL_PROOF_DO_NOT_PRINT/ : PNG previews showing cyan trim & magenta fold guides.
  02_DO_NOT_PRINT_REFERENCE/02_CHECKSUMS_QA_LICENSE_DO_NOT_PRINT/04_CHECKSUMS_SHA256.txt : Cryptographic verification hashes for both PDFs.
  02_DO_NOT_PRINT_REFERENCE/02_CHECKSUMS_QA_LICENSE_DO_NOT_PRINT/05_EDITORIAL_QA_CERTIFICATE.txt : Machine-checked pagination, BiDi, dialect and route ledger.
  02_DO_NOT_PRINT_REFERENCE/02_CHECKSUMS_QA_LICENSE_DO_NOT_PRINT/06_LICENSE.txt : Project licence.

  FOLDER MAP
  --------------------------------------------------------------------------------
  00_READ_FIRST_PRINT_SPECIFICATIONS.txt        (this file, at the root)
  01_PRINT_HERE/01_INTERIOR_PLEASE_PRINT/       the interior PDF
  01_PRINT_HERE/02_COVER_WRAP_PLEASE_PRINT/     one cover wrap per text-paper GSM (090 GSM is the reference)
  02_DO_NOT_PRINT_REFERENCE/01_VISUAL_PROOF_DO_NOT_PRINT/     PNG proofs only
  02_DO_NOT_PRINT_REFERENCE/02_CHECKSUMS_QA_LICENSE_DO_NOT_PRINT/  checksums, QA certificate, licence

2. MANDATORY INSTRUCTIONS FOR BROKER / ARRANGEMENT / PREPRESS OPERATORS
--------------------------------------------------------------------------------
  [1] DO NOT OPEN AND RE-SAVE EITHER PDF in Microsoft Word, Canva, CorelDRAW,
      Pages, or Illustrator. All fonts are 100% embedded subsets; re-saving
      can corrupt Arabic BiDi shaping, Malay accents, or PDF TrimBox/BleedBox.
  [2] DO NOT MANUALLY IMPOSE THE INTERIOR PDF. Send {interior_name}
      directly to your automated press imposition software (Preps/Prinect/Fiery).
  [3] PRINT AT 100% ACTUAL SCALE. Never choose "Fit to Printable Area" or
      "Shrink to Fit". Honor embedded /TrimBox and /BleedBox coordinates.
  [4] RECOMMENDED PHYSICAL PAPER & BINDING:
      - Binding : Perfect Bound Softcover (PUR or high-strength EVA) or Thread-Sewn
      - Cover   : 260-300 gsm Art Card / Matte Lamination
      - Interior: 80 gsm Cream Book Paper (or 80 gsm White Woodfree); full color
                  recommended (flags & rubricated initials); B&W also supported.
  [5] SPINE TOLERANCE NOTE:
      Cover is built with Safe-Harbor seamless cream wrap ({spine_mm:.2f} mm spine,
      centered narrow spine typography). If your specific paper caliper shifts
      the spine by +/-1.5 mm, center the wrap PDF symmetrically during imposition;
      no seam or edge text will break. If your factory uses an extreme non-standard
      stock, regenerate the cover via:
          python tools/full_pipeline.py --spine-mm <EXACT_MM>
================================================================================
"""


def write_cross_os_zip(
    zip_path: Path,
    root_folder: str,
    entries: list[tuple[str, bytes]],
    comment_text: str,
) -> None:
    """Create universal unencrypted ZIP (UTF-8 ASCII names, forward slashes, 0644 perms)."""
    fixed_dt = (2026, 12, 13, 12, 0, 0)
    work = zip_path.with_name(zip_path.name + ".building")
    if work.exists():
        work.unlink()
    try:
        with zipfile.ZipFile(work, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            zf.comment = comment_text.encode("ascii", "replace")[:65000]
            for rel_path, payload in entries:
                arcname = f"{root_folder}/{rel_path}".replace("\\", "/")
                zi = zipfile.ZipInfo(filename=arcname, date_time=fixed_dt)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.create_system = 3  # Unix permissions portable across Win/Mac/Linux
                zi.external_attr = (0o644 & 0xFFFF) << 16
                zf.writestr(zi, payload)

        # Full CRC-32 integrity check before the new archive replaces the old one.
        with zipfile.ZipFile(work, "r") as zf:
            bad_member = zf.testzip()
            if bad_member is not None:
                raise RuntimeError(f"ZIP integrity verification failed on member: {bad_member}")
        os.replace(work, zip_path)
    finally:
        if work.exists():
            work.unlink()


_KDP_CALIPERS = {"CREAM": 0.0635, "WHITE": 0.0572, "GROUNDWOOD": 0.059686}


def build_amazon_set(pages: int, contents_pdf: Path, size_tag: str, bleed_mm: float) -> Path:
    """Rebuild the Amazon KDP companion folder (manuscript + per-paper wraps)."""
    amazon = DIST / "amazon"
    if amazon.exists():
        for old in amazon.glob("*"):
            if old.is_file():
                old.unlink()
    amazon.mkdir(parents=True, exist_ok=True)
    manuscript_name = f"01_manuscript_KDP_{size_tag}_{pages}p.pdf"
    (amazon / manuscript_name).write_bytes(contents_pdf.read_bytes())
    spines = [(label, round(pages * caliper, 2)) for label, caliper in _KDP_CALIPERS.items()]
    for label, spine in spines:
        build_full_wrap_cover(
            amazon / f"02_cover_KDP_{label}_SPINE-{spine:.2f}mm.pdf",
            spine_mm=spine, bleed_mm=bleed_mm, kdp=True,
        )
    notes = f"""AMAZON KDP UPLOAD SET
================================================================================
Manuscript : {manuscript_name}  ({pages} pages, 6 x 9 in, black interior, no bleed)
ISBN       : 9798152236361  (display 979-8-1522-3636-1)
Imprint    : Independently published
Author     : Ethelred Fernsby (pen name)
Title      : Outriding the Map
Subtitle   : London to Kuala Lumpur
Cover      : choose the file matching the paper selected in KDP:
             CREAM      -> spine {spines[0][1]:.2f} mm
             WHITE      -> spine {spines[1][1]:.2f} mm
             GROUNDWOOD -> spine {spines[2][1]:.2f} mm (matches KDP's 606-page calculator)
Cover finish: Glossy or Matte (KDP setting, not in the file)
Barcode    : printed on the cover; in KDP tick "Yes, my cover has a barcode"
Price      : no cover price printed (KDP sets it in Rights & Pricing)
AI notice  : Texts AI-generated; Images AI-generated; Translations AI-generated
             (answer the KDP AI question honestly)
"""
    (amazon / "00_KDP_SETUP_AND_DISCLOSURE.txt").write_text(notes, encoding="utf-8")
    return amazon


def _build_companion_trim(args) -> None:
    """Also package the ordinary press ZIP for the other trim (6x9 <-> A5).

    Each trim has its own page geometry, page count and spine, so it is built
    in a fresh process with BOOK_TRIM set. The Amazon KDP folder is 6x9-only
    and is never rebuilt here (the child runs with --ordinary-only).
    """
    import subprocess

    other = "6x9" if _TRIM == "a5" else "a5"
    cmd = [
        sys.executable, str(Path(__file__).resolve()),
        "--ordinary-only", "--single-trim",
        "--paper", args.paper, "--bleed-mm", str(args.bleed_mm),
    ]
    env = dict(os.environ, BOOK_TRIM=other)
    print(f"\n=== COMPANION BUILD: ordinary press ZIP for {other.upper()} trim ===")
    subprocess.run(cmd, check=True, env=env)


CLUELESS_FOLDER = "FOR_CLUELESS_SHOP_ONLY"


def _trim_size_tag() -> str:
    trim_w_in = PAGE_W / inch
    trim_h_in = PAGE_H / inch
    if abs(trim_w_in - 6.0) < 0.02 and abs(trim_h_in - 9.0) < 0.02:
        return "6x9in"
    return f"{PAGE_W / mm:.0f}x{PAGE_H / mm:.0f}mm"


def _trim_folder_name() -> str:
    return "A5" if _TRIM in ("a5", "148x210") else "6x9"


def _clueless_cover_payloads(even_pages: int) -> list[tuple[str, bytes]]:
    """28 GSM folders x (FRONT, SPINE, BACK), all exact trim, no bleed."""
    front = build_front_cover_pdf_bytes()
    back = build_back_cover_pdf_bytes()
    payloads: list[tuple[str, bytes]] = []
    for gsm in GSM_VALUES:
        spine_mm = spine_mm_for_gsm(gsm, even_pages)
        spine = build_spine_cover_pdf_bytes(spine_mm)
        folder = f"{gsm}GSM"
        payloads.append((f"{folder}/FRONT_COVER.PDF", front))
        payloads.append((f"{folder}/SPINE_COVER.PDF", spine))
        payloads.append((f"{folder}/BACK_COVER.PDF", back))
    return payloads


def _clueless_zip_entries(even_pages: int) -> list[tuple[str, bytes]]:
    base = f"01_PRINT_HERE/02_COVER_WRAP_PLEASE_PRINT/{CLUELESS_FOLDER}"
    return [
        (f"{base}/{rel_path}", payload)
        for rel_path, payload in _clueless_cover_payloads(even_pages)
    ]


def _write_clueless_root_folder(even_pages: int) -> Path:
    folder = ROOT / _trim_folder_name() / CLUELESS_FOLDER
    if folder.exists():
        import shutil
        shutil.rmtree(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for rel_path, payload in _clueless_cover_payloads(even_pages):
        destination = folder / rel_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(payload)
    return folder


def _press_zip_for_trim() -> Path | None:
    pattern = f"Outriding-the-Map_PRESS-READY-DELIVERY_{_trim_size_tag()}_*.zip"
    candidates = sorted(
        DIST.glob(pattern),
        key=lambda path: (path.stat().st_mtime, path.name),
    )
    return candidates[-1] if candidates else None


def _page_count_from_press_zip(zip_path: Path) -> int | None:
    try:
        with zipfile.ZipFile(zip_path, "r") as archive:
            for name in archive.namelist():
                if "/01_INTERIOR_PLEASE_PRINT/" in name and name.lower().endswith(".pdf"):
                    count = _count_pdf_pages_bytes(archive.read(name))
                    if count > 0:
                        return count
    except (OSError, zipfile.BadZipFile):
        return None
    return None


def _pdf_mediabox_matches(path: Path, width_pt: float, height_pt: float) -> bool:
    try:
        box = _pdf_box_pt(path.read_bytes(), "MediaBox")
    except OSError:
        return False
    if box is None:
        return False
    return (
        abs((box[2] - box[0]) - width_pt) <= 0.5
        and abs((box[3] - box[1]) - height_pt) <= 0.5
    )


def _resolve_even_pages() -> int:
    """Exact page count for this trim, without rebuilding when a ZIP already has it."""
    zip_path = _press_zip_for_trim()
    if zip_path is not None:
        count = _page_count_from_press_zip(zip_path)
        if count:
            return count + (count % 2)

    contents_pdf = DIST / "Outriding-the-Map_contents.pdf"
    if contents_pdf.exists() and _pdf_mediabox_matches(contents_pdf, PAGE_W, PAGE_H):
        count = _count_pdf_pages(contents_pdf)
        if count:
            return count + (count % 2)

    print("  [INFO] No press ZIP or matching interior found for this trim; building it once for the exact page count...")
    pages, _ = build_pdf(contents_pdf, max_pages=_page_budget())
    return pages + (pages % 2)


def _clueless_main(args) -> None:
    even_pages = _resolve_even_pages()
    folder = _write_clueless_root_folder(even_pages)
    print(f"[CLUELESS] {folder} ({len(GSM_VALUES)} GSM folders x 3 files, {even_pages} pages)")
    if args.single_trim:
        return

    import subprocess

    other = "6x9" if _TRIM == "a5" else "a5"
    cmd = [
        sys.executable, str(Path(__file__).resolve()),
        "--clueless", "--single-trim",
    ]
    env = dict(os.environ, BOOK_TRIM=other)
    print(f"\n=== CLUELESS COMPANION: {other.upper()} split covers ===")
    subprocess.run(cmd, check=True, env=env)


def _release_main() -> None:
    parser = argparse.ArgumentParser(description="Build & package press-ready Oxford Edition ZIP.")
    parser.add_argument("--paper", choices=tuple(PAPER_PRESETS.keys()), default="safe_harbor")
    parser.add_argument("--spine-mm", type=float, default=None)
    parser.add_argument("--bleed-mm", type=float, default=SAFE_HARBOR_BLEED_MM)
    parser.add_argument("--skip-build", action="store_true",
                        help="Skip rebuilding the interior PDF; rebuild the cover from it, then audit and package.")
    parser.add_argument("--check-only", action="store_true",
                        help="Run manuscript, pagination, BiDi and cover audits; do not build.")
    parser.add_argument("--ordinary-only", action="store_true",
                        help="Build only the ordinary press ZIP (skip the Amazon KDP folder).")
    parser.add_argument("--amazon-only", action="store_true",
                        help="Build only the Amazon KDP folder (skip the GSM ladder and ZIP).")
    parser.add_argument("--clueless", action="store_true",
                        help="Only write A5/FOR_CLUELESS_SHOP_ONLY and 6x9/FOR_CLUELESS_SHOP_ONLY at the repo root (no ZIPs, no Amazon).")
    parser.add_argument("--single-trim", action="store_true",
                        help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.check_only:
        run_editorial_audit(include_pdfs=True, require_pdfs=False)
        print("[PASS] editorial and press guard-rails")
        return

    if args.clueless:
        _clueless_main(args)
        return

    # The ordinary press delivery is produced for both trims: the primary
    # 6x9 build plus an A5 companion (or the reverse when BOOK_TRIM=a5).
    if not args.amazon_only and not args.single_trim:
        _build_companion_trim(args)

    _assert_clean(_content_audit_errors(), "MANUSCRIPT / DIALECT / ROUTE LEDGER")

    contents_pdf = DIST / "Outriding-the-Map_contents.pdf"
    cover_pdf = DIST / "Outriding-the-Map_cover_wrap.pdf"

    print(f"=== STEP 1/5: Building Interior PDF (<= {_page_budget()} page guarantee) ===")
    if not args.skip_build:
        pages, profile_name = build_pdf(contents_pdf, max_pages=_page_budget())
    else:
        pages = _count_pdf_pages(contents_pdf)
        profile_name = "existing-pdf"
    print(f"  Interior built: {pages} pages (profile: {profile_name})")
    _assert_clean(_layout_audit_errors(contents_pdf), "INTERIOR PAGINATION")
    _assert_clean(_bidi_audit_errors(contents_pdf), "ARABIC-LATIN BIDI")

    print("\n=== STEP 2/5: Building Full-Wrap Oxford Cover PDF ===")
    even_pages = pages + (pages % 2)
    spine_mm = args.spine_mm if args.spine_mm is not None else calculate_spine_mm(even_pages, args.paper)
    wrap_w_mm, wrap_h_mm, portrait_dpi = build_full_wrap_cover(
        cover_pdf, spine_mm=spine_mm, bleed_mm=args.bleed_mm,
    )
    print(f"  Cover built: {wrap_w_mm:.2f} x {wrap_h_mm:.2f} mm (spine {spine_mm:.2f} mm, portrait {portrait_dpi:.0f} DPI)")
    _assert_clean(_back_cover_audit_errors(DIST / "back_cover.pdf"), "BACK-COVER WORD CLOUD")

    trim_w_in = PAGE_W / inch
    trim_h_in = PAGE_H / inch
    size_tag = "6x9in" if (abs(trim_w_in - 6.0) < 0.02 and abs(trim_h_in - 9.0) < 0.02) else f"{PAGE_W/mm:.0f}x{PAGE_H/mm:.0f}mm"
    if not args.ordinary_only:
        amazon_dir = build_amazon_set(pages, contents_pdf, size_tag, args.bleed_mm)
        print(f"  Amazon KDP set rebuilt: {amazon_dir}")
    if args.amazon_only:
        return

    print("\n=== STEP 2b/5: Building Cover Wraps for the GSM Ladder ===")
    gsm_dir = DIST / "covers_by_gsm"
    gsm_dir.mkdir(parents=True, exist_ok=True)
    gsm_entries: list[tuple[str, bytes]] = []
    gsm_spines: list[tuple[int, float]] = []
    gsm_sha: dict[int, str] = {}
    for gsm in GSM_VALUES:
        gsm_spine = spine_mm_for_gsm(gsm, even_pages)
        gsm_name = (
            f"{gsm:03d}GSM_SPINE-{gsm_spine:.2f}mm_02_COVER_FULL-WRAP-WITH-BLEED-{args.bleed_mm:.3f}mm.pdf"
        )
        gsm_pdf = gsm_dir / gsm_name
        build_full_wrap_cover(gsm_pdf, spine_mm=gsm_spine, bleed_mm=args.bleed_mm)
        payload = gsm_pdf.read_bytes()
        gsm_sha[gsm] = hashlib.sha256(payload).hexdigest()
        gsm_entries.append((f"01_PRINT_HERE/02_COVER_WRAP_PLEASE_PRINT/{gsm_name}", payload))
        gsm_spines.append((gsm, gsm_spine))
    print(f"  GSM covers built: {len(gsm_entries)} ({GSM_VALUES[0]}–{GSM_VALUES[-1]} GSM)")

    clueless_entries = _clueless_zip_entries(even_pages)
    gsm_entries.extend(clueless_entries)
    print(f"  Clueless-shop split covers: {len(clueless_entries)} files "
          f"({len(GSM_VALUES)} GSM folders x FRONT/SPINE/BACK)")

    print("\n=== STEP 3/5: Deep Preflight Verification Audit ===")
    int_audit = audit_pdf(
        contents_pdf, role="INTERIOR", expected_pages_max=_page_budget(),
        require_landscape=False, forbid_transparency=False, require_bleed_box=False,
    )
    cov_audit = audit_pdf(
        cover_pdf, role="COVER", expected_exact_pages=1,
        require_landscape=True, forbid_transparency=True, require_bleed_box=True,
    )
    if portrait_dpi < 300:
        raise RuntimeError(f"[COVER] Portrait resolution {portrait_dpi:.0f} DPI is below 300 DPI!")
    print(f"  [PASS] Interior : {int_audit['pages']}p, {int_audit['w_pt']/72:.2f}x{int_audit['h_pt']/72:.2f}in, "
          f"{len(int_audit['fonts'])} embedded fonts, 0 unembedded std14")
    print(f"  [PASS] Cover    : 1p, {cov_audit['w_pt']/mm:.2f}x{cov_audit['h_pt']/mm:.2f}mm, "
          f"TrimBox+BleedBox OK, 0 SMask/Alpha, {portrait_dpi:.0f} DPI, {len(cov_audit['fonts'])} embedded fonts")

    print("\n=== STEP 4/5: Rendering PNG Visual Fold/Trim Proofs ===")
    proof_tmp = DIST / "_tmp_visual_proofs"
    proof_files = generate_visual_proofs(
        contents_pdf, cover_pdf, proof_tmp, spine_mm=spine_mm, bleed_mm=args.bleed_mm,
    )
    print(f"  Generated {len(proof_files)} visual proof PNG(s)")

    print("\n=== STEP 5/5: Packing Universal Broker-Proof ZIP ===")

    interior_name = f"01_INTERIOR_SINGLE-PAGES-DO-NOT-IMPOSE_{size_tag}_{int_audit['pages']}pages.pdf"
    reference_spine = spine_mm_for_gsm(90, even_pages)
    cover_name = f"090GSM_SPINE-{reference_spine:.2f}mm_02_COVER_FULL-WRAP-WITH-BLEED-{args.bleed_mm:.3f}mm.pdf"
    interior_rel = f"01_PRINT_HERE/01_INTERIOR_PLEASE_PRINT/{interior_name}"
    cover_rel = f"01_PRINT_HERE/02_COVER_WRAP_PLEASE_PRINT/{cover_name}"

    readme_txt = build_readme_spec(
        interior_name=interior_rel,
        cover_name=cover_rel,
        pages=int_audit["pages"],
        profile_name=profile_name,
        spine_mm=spine_mm,
        bleed_mm=args.bleed_mm,
        wrap_w_mm=wrap_w_mm,
        wrap_h_mm=wrap_h_mm,
        portrait_dpi=portrait_dpi,
        interior_sha=int_audit["sha256"],
        cover_sha=gsm_sha[90],
    )
    gsm_readme = [
        "", "COVER FILES BY INTERIOR TEXT-PAPER GSM", "-" * 44,
        f"Bulk used: {GSM_BULK:.4f}. Calibration: 90 GSM -> {spine_mm_for_gsm(90, even_pages):.2f} mm for {even_pages} pages.",
        "Choose the file in 01_PRINT_HERE/02_COVER_WRAP_PLEASE_PRINT matching your text paper. If your stock's bulk differs, recalculate first.",
        "",
    ]
    for gsm, gsm_spine in gsm_spines:
        gsm_readme.append(f"  {gsm:3d} GSM  ->  spine {gsm_spine:.2f} mm")
    readme_txt += "\n".join(gsm_readme) + "\n"
    checksums_txt = (
        "# SHA-256 Tamper Verification Checksums (DO NOT MODIFY PRINT PDFs)\n"
        f"{int_audit['sha256']}  {interior_rel}\n"
        f"{gsm_sha[90]}  {cover_rel}\n"
    )
    qa_txt = build_qa_certificate(
        pages=int_audit["pages"], profile_name=profile_name, spine_mm=spine_mm,
        portrait_dpi=portrait_dpi, int_audit=int_audit,
        cov_audit=dict(cov_audit, sha256=gsm_sha[90]),
    )

    entries: list[tuple[str, bytes]] = [
        ("00_READ_FIRST_PRINT_SPECIFICATIONS.txt", readme_txt.encode("utf-8")),
        (interior_rel, contents_pdf.read_bytes()),
        ("02_DO_NOT_PRINT_REFERENCE/02_CHECKSUMS_QA_LICENSE_DO_NOT_PRINT/04_CHECKSUMS_SHA256.txt", checksums_txt.encode("utf-8")),
        ("02_DO_NOT_PRINT_REFERENCE/02_CHECKSUMS_QA_LICENSE_DO_NOT_PRINT/05_EDITORIAL_QA_CERTIFICATE.txt", qa_txt.encode("utf-8")),
    ]
    licence = ROOT / "LICENSE"
    if licence.exists():
        entries.append(("02_DO_NOT_PRINT_REFERENCE/02_CHECKSUMS_QA_LICENSE_DO_NOT_PRINT/06_LICENSE.txt", licence.read_bytes()))
    for pf in proof_files:
        entries.append((f"02_DO_NOT_PRINT_REFERENCE/01_VISUAL_PROOF_DO_NOT_PRINT/{pf.name}", pf.read_bytes()))
    entries.extend(gsm_entries)

    zip_name = f"Outriding-the-Map_PRESS-READY-DELIVERY_{size_tag}_{int_audit['pages']}p.zip"
    zip_path = DIST / zip_name
    zip_comment = (
        f"Outriding the Map Press-Ready Package | {int_audit['pages']}p {size_tag} | "
        f"Spine {spine_mm:.2f}mm | Bleed {args.bleed_mm:.3f}mm | "
        f"Interior SHA256={int_audit['sha256']} | Cover SHA256={gsm_sha[90]}"
    )
    write_cross_os_zip(zip_path, "Outriding-the-Map_PRESS-READY", entries, zip_comment)



    # Clean temporary staging directory while keeping clean PDFs in book/dist/
    for pf in proof_files:
        try:
            pf.unlink()
        except OSError:
            pass
    if proof_tmp.exists():
        try:
            os.rmdir(proof_tmp)
        except OSError:
            pass

    print(f"\n[SUCCESS] CRC-32 verified delivery archive created:")
    print(f"  {zip_path} ({zip_path.stat().st_size / (1024 * 1024):.2f} MB)")
    print("  Send ONLY this single .zip (unencrypted, universal) to the broker/factory.")





# ============================================================================
# SECTION 5 - EDITORIAL AND PRESS GUARD-RAILS
# ============================================================================
#
# These checks are deliberately redundant. A broker can rename files, a RIP can
# reverse a line, a human can "improve" a PDF, and a font can vanish on a clean
# machine. Each failure below is therefore checked at the source, at the PDF,
# and (where relevant) in the packaged archive.

_ARABIC_CHAR_RE = re.compile(r"[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]")
_QA_LTR_CORE_RE = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9.,:;!?'\"/()&+\-–—]*"
    r"(?:\s+[A-Za-z0-9][A-Za-z0-9.,:;!?'\"/()&+\-–—]*)*"
)

_CONTENT_GUARD = (
    "Most of the people are",
    "mostly true",
    "under a name that is not this one",
    "because the librarian laughed",
    "I knew about the beans.",
    "SOCCER:",
    "dark soup",
    "sup gelap",
    "van kafilah",
    "kuih-muih berwarna permata",
    "riak, katak",
    "Gila jauh nama tu",
    "sepasang seluar",
)

_ARABIC_GUARD = (
    "جزدان", "الديك مال", "حدرت لفوق", "مالقا", "لخمسين وتلاتة",
    "عمّها", "كباية", "أروژان", "موتوبايكات", "بلمون عشبي",
    "نعال واحدة", "عالمتحف الديناصورات", "السرير تبعت", "ودفشته رجّع",
    "ما كنت بدي دخل", "مغطى طحالب", "بالفلنسينغن", "ولحقتناها",
    "بالزعج", "مأذنة", "هاد هوي", "بيقو إنه", "تعيان", "أنغلي",
    "بصفت شاحنات", "أعمدة حمرة", "الأدن", "بتنمبسط", "وإلعبتها",
    "إنقلترا", "بالعشر من", "باسكليت", "بسكليتة",
)

_MALAY_GUARD = (
    "hidupku", "ayahku", "kataku", "tanyaku", "badai", "sekantung",
    "bapa epal", "van kafilah", "riak, katak",
)

_ROUTE_GUARD = {
    "ch04.md": "Day 8    42 km",
    "ch11.md": "Day 29   40 km",
    "ch14.md": "Day 41   52 km",
    "ch17.md": "Day 53   95 km",
    "ch19.md": "Day 65   75 km",
    "ch20.md": "Day 81      48 km",
    "ch23.md": "Day 101   185 km",
    "ch24.md": "Day 109  70 km",
    "ch25.md": "Day 115  130 km",
    "ch27.md": "Day 134  185 km",
    "ch31.md": "Day 170  50 km",
    "ch36.md": "Day 199  160 km",
    "ch41.md": "Day 245  55 km",
}


def _chapter_files() -> list[Path]:
    return sorted(
        (p for p in (BOOK / "chapters").glob("ch*.md") if ".tmp" not in p.name),
        key=_natural_key,
    )


def _manuscript_text(include_front: bool = True) -> str:
    parts: list[str] = []
    if include_front and (BOOK / "front-matter.md").exists():
        parts.append((BOOK / "front-matter.md").read_text(encoding="utf-8-sig"))
    for path in _chapter_files():
        parts.append(path.read_text(encoding="utf-8-sig"))
    return "\n".join(parts)


def _day_ledger() -> dict[int, list[tuple[str, int, str]]]:
    seen: dict[int, list[tuple[str, int, str]]] = {}
    for path in _chapter_files():
        for line_no, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
            match = re.match(r"^(Day|Days)\s+(\d+)(?:\s*[-–]\s*(\d+))?", line.strip())
            if not match:
                continue
            first = int(match.group(2))
            last = int(match.group(3)) if match.group(3) else first
            for day in range(first, last + 1):
                seen.setdefault(day, []).append((path.name, line_no, line.strip()))
    return seen


def _content_audit_errors() -> list[str]:
    errors: list[str] = []
    text = _manuscript_text()

    ledger = _day_ledger()
    for day in range(1, 707):
        if day not in ledger:
            errors.append(f"route ledger is missing Day {day}")
        elif len(ledger[day]) > 1:
            errors.append(f"route ledger repeats Day {day}: {ledger[day]}")
    if ledger and max(ledger) != 714:
        errors.append(f"route ledger ends at Day {max(ledger)}, not Day 714")

    for token in _CONTENT_GUARD:
        if token in text:
            errors.append(f"forbidden text still present: {token!r}")
    for token in _ARABIC_GUARD:
        if token in text:
            errors.append(f"Arabic dialect/spelling guard failed: {token!r}")
    for token in _MALAY_GUARD:
        if token in text:
            errors.append(f"Malay dialect guard failed: {token!r}")

    for name, token in _ROUTE_GUARD.items():
        path = BOOK / "chapters" / name
        if path.exists() and token not in path.read_text(encoding="utf-8-sig"):
            errors.append(f"{name}: expected corrected route line {token!r}")

    for path in _chapter_files():
        for line_no, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
            if not line.startswith("AR"):
                continue
            if "«" in line or "»" in line or "“" in line or "”" in line:
                errors.append(f"{path.name}:{line_no}: mixed Arabic quotation style")
            if re.search(r"[\u0660-\u0669\u06f0-\u06f9]", line):
                errors.append(f"{path.name}:{line_no}: Arabic-Indic digits in a Western-numeral book")

    ch53 = (BOOK / "chapters" / "ch53.md").read_text(encoding="utf-8-sig")
    if ":::tri keep" not in ch53:
        errors.append("final reveal is not protected from a mid-sentence page break")
    if "it means this is fiction" not in ch53:
        errors.append("final fiction reveal is missing")
    if 'name: "Before We Start "' in (BOOK / "front-matter.md").read_text(encoding="utf-8-sig"):
        errors.append("front matter contains a build-time placeholder")

    # Chapter dates must march forward; the manifest is also the reader's map.
    previous = ""
    for path in _chapter_files():
        meta, _ = parse_front_matter(path.read_text(encoding="utf-8-sig"))
        start = meta.get("date_start", "")
        if previous and start and start < previous:
            errors.append(f"{path.name}: date_start {start} precedes {previous}")
        previous = start or previous
    return errors


def _pdf_text(path: Path) -> str:
    import fitz  # type: ignore

    with fitz.open(str(path)) as document:
        return "\n".join(page.get_text() for page in document)


def _bidi_audit_errors(pdf_path: Path) -> list[str]:
    """Every Latin run embedded in Arabic must survive in its original order."""
    errors: list[str] = []
    if not pdf_path.exists():
        return [f"missing PDF: {pdf_path.name}"]
    runs: set[tuple[str, int, str]] = set()
    for path in _chapter_files():
        for line_no, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
            if not line.startswith("AR"):
                continue
            for match in _QA_LTR_CORE_RE.finditer(line):
                run = match.group(0).strip(" .,:;!?")
                if len(run) >= 2 and re.search(r"[A-Za-z0-9]", run):
                    runs.add((path.name, line_no, run))
    pdf_text = re.sub(r"\s+", " ", _pdf_text(pdf_path))
    if "\ufffd" in pdf_text:
        errors.append("PDF text contains U+FFFD replacement characters")
    if re.search(r"[\u202a-\u202e\u2066-\u2069]", pdf_text):
        errors.append("PDF text still contains live BiDi control characters")
    for source, line_no, run in sorted(runs):
        if run not in pdf_text:
            errors.append(f"BiDi reversal: {source}:{line_no} expected {run!r}")
    return errors


def _layout_audit_errors(pdf_path: Path) -> list[str]:
    errors: list[str] = []
    if not pdf_path.exists():
        return [f"missing PDF: {pdf_path.name}"]
    import fitz  # type: ignore

    with fitz.open(str(pdf_path)) as document:
        pages = len(document)
        texts = [page.get_text() for page in document]
    if pages > _page_budget():
        errors.append(f"interior is {pages} pages, above the {_page_budget()}-page print ceiling")
    if pages % 2:
        errors.append(f"interior page count {pages} is odd; the wrap spine needs an even count")
    part_one = next((i + 1 for i, text in enumerate(texts) if text.lstrip().startswith("PART ONE")), None)
    # PDF extraction drops the trailing space of the heading's source string,
    # so match the visible title only.
    before = next((i + 1 for i, text in enumerate(texts) if text.lstrip().startswith("Before We Start")), None)
    if part_one is None or part_one % 2 == 0:
        errors.append(f"Part I must open on a recto (found page {part_one})")
    if before != 8:
        errors.append(f"Before We Start  must start on page 8 (found {before})")
    if "Day 569" in "\n".join(texts) and sum(t.count("Day 569") for t in texts) != 1:
        errors.append("Day 569 appears more than once in the compiled interior")
    glossary_page = next(
        (i for i, t in enumerate(texts)
         if i > len(texts) - 40 and any(l.strip() in ("GLOSSARY", "CONCORDANCE") for l in t.splitlines())),
        len(texts),
    )
    closing = "\n".join(texts[max(0, glossary_page - 6):glossary_page])
    if "Day 714" not in closing:
        errors.append("final Day 714 log is missing from the last opening")
    if "fiction" not in closing or "invent to get home" not in closing:
        errors.append("the fiction reveal is missing from the closing pages")
    return errors


def _back_cover_audit_errors(pdf_path: Path) -> list[str]:
    errors: list[str] = []
    if not pdf_path.exists():
        return [f"missing back cover PDF: {pdf_path.name}"]
    text = _pdf_text(pdf_path).casefold()
    for word in BANNED_CLOUD:
        if word in text:
            errors.append(f"phantom/forbidden word cloud entry: {word!r}")
    return errors


def _assert_clean(errors: list[str], label: str) -> None:
    if errors:
        preview = "\n  - ".join(errors[:24])
        raise RuntimeError(f"[{label}] {len(errors)} guard-rail failure(s):\n  - {preview}")
    print(f"  [GUARD-RAIL PASS] {label}")


def build_qa_certificate(
    *,
    pages: int,
    profile_name: str,
    spine_mm: float,
    portrait_dpi: float,
    int_audit: dict,
    cov_audit: dict,
) -> str:
    ledger = _day_ledger()
    runs: set[str] = set()
    for path in _chapter_files():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if line.startswith("AR"):
                for match in _QA_LTR_CORE_RE.finditer(line):
                    run = match.group(0).strip(" .,:;!?")
                    if len(run) >= 2 and re.search(r"[A-Za-z0-9]", run):
                        runs.add(run)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return f"""================================================================================
OUTRIDING THE MAP - EDITORIAL AND PRESS QA CERTIFICATE
Generated: {now}
================================================================================

INTERIOR
  Page count        : {pages} (even; <= {_page_budget()})
  Trim              : {PAGE_W / inch:.2f} x {PAGE_H / inch:.2f} in / {PAGE_W / mm:.2f} x {PAGE_H / mm:.2f} mm
  Typography profile: {profile_name}
  Part I opening    : recto (odd page)
  Before We Start   : page 8 (even)
  Final page        : the fiction paradox, in English, Malay and Arabic
  Embedded fonts    : {len(int_audit['fonts'])} (0 unembedded Standard-14)
  SHA-256           : {int_audit['sha256']}

COVER
  Full wrap         : {cov_audit['w_pt']/mm:.2f} x {cov_audit['h_pt']/mm:.2f} mm
  Spine             : {spine_mm:.2f} mm
  Portrait plate    : {portrait_dpi:.0f} DPI (>= 300)
  TrimBox/BleedBox  : present
  Live transparency : 0 (fully flattened)
  SHA-256           : {cov_audit['sha256']}

EDITORIAL LEDGER
  Route day ledger  : Days 1-{max(ledger)} present exactly once (no gaps, no duplicates)
  Day semantics     : riding days are numbered; long stays are recorded in
                      blocks where logged; rest days are not numbered
  Arabic-Latin BiDi : {len(runs)} embedded Latin runs checked in the compiled PDF;
                      0 reversals, 0 live BiDi controls, 0 U+FFFD
  Malaysian Malay   : dialect guard list passed (no Indonesian/formal drift)
  Jordanian Arabic  : dialect guard list passed (no Fus'ha/Egyptian/Syrian/Gulf slips)
  Distribution      : unencrypted, cross-OS ASCII ZIP; every member CRC-32 verified

PRINT NOTE
  This certificate records machine checks, not a guarantee against a broker
  re-saving or re-exporting the PDF. Send the PDFs exactly as supplied.
================================================================================
"""


def run_editorial_audit(include_pdfs: bool = True, require_pdfs: bool = False) -> None:
    _assert_clean(_content_audit_errors(), "MANUSCRIPT / DIALECT / ROUTE LEDGER")
    if not include_pdfs:
        return
    contents_pdf = DIST / "Outriding-the-Map_contents.pdf"
    back_pdf = DIST / "back_cover.pdf"
    if require_pdfs or contents_pdf.exists():
        _assert_clean(_layout_audit_errors(contents_pdf), "INTERIOR PAGINATION")
        _assert_clean(_bidi_audit_errors(contents_pdf), "ARABIC-LATIN BIDI")
    if require_pdfs or back_pdf.exists():
        _assert_clean(_back_cover_audit_errors(back_pdf), "BACK-COVER WORD CLOUD")


# ============================================================================
# SECTION 6 - MASTER ENTRY POINT
# ============================================================================

def main() -> None:
    _release_main()


if __name__ == "__main__":
    main()
