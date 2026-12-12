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
    PageBreak, PageTemplate, Paragraph, Preformatted, Spacer,
)
from reportlab.platypus.tableofcontents import TableOfContents
from reportlab.pdfgen import canvas as _canvas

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
        "arabic": ("arial.ttf", "Arabic", (
            "/Library/Fonts/Arial.ttf",
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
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

styles = {
    "body": ParagraphStyle(
        "body", fontName=BODY, fontSize=10, leading=15,
        alignment=TA_LEFT, firstLineIndent=0, spaceAfter=7.5,
        textColor=INK,
    ),
    "first": ParagraphStyle(
        "first", parent=None, fontName=BODY, fontSize=10, leading=15,
        autoLeading="max", alignment=TA_LEFT, spaceAfter=10.5, textColor=INK,
    ),
    "quote": ParagraphStyle(
        "quote", fontName=ITALIC, fontSize=9.8, leading=14.5,
        leftIndent=18, rightIndent=18, textColor=INK, spaceBefore=4, spaceAfter=8,
    ),
    "malay": ParagraphStyle(
        "malay", fontName=ITALIC, fontSize=9.4, leading=13.5,
        leftIndent=12, rightIndent=12, textColor=INK, spaceAfter=2,
    ),
    "arabic": ParagraphStyle(
        "arabic", fontName=ARABIC, fontSize=11, leading=18,
        alignment=TA_RIGHT, rightIndent=12, leftIndent=12, textColor=INK,
        spaceAfter=2,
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
        textColor=TOMATO, spaceAfter=18, keepWithNext=True,
    ),
    "half": ParagraphStyle(
        "half", fontName=BOLD, fontSize=20, leading=24, alignment=TA_CENTER,
        textColor=INK,
    ),
    "title_big": ParagraphStyle(
        "tb", fontName=BOLD, fontSize=34, leading=38, alignment=TA_CENTER,
        textColor=INK, spaceAfter=10,
    ),
    "title_sub": ParagraphStyle(
        "ts", fontName=ITALIC, fontSize=12, leading=17, alignment=TA_CENTER,
        textColor=INK, spaceAfter=36,
    ),
    "title_author": ParagraphStyle(
        "ta", fontName=BOLD, fontSize=13, leading=17, alignment=TA_CENTER,
        textColor=INK, spaceAfter=60,
    ),
    "imprint": ParagraphStyle(
        "imp", fontName=BODY, fontSize=8.5, leading=12, alignment=TA_CENTER,
        textColor=INK,
    ),
    "copyright": ParagraphStyle(
        "cr", fontName=BODY, fontSize=8.6, leading=13, alignment=TA_LEFT,
        textColor=INK, spaceAfter=8,
    ),
    "epigraph": ParagraphStyle(
        "ep", fontName=ITALIC, fontSize=11.5, leading=18, alignment=TA_CENTER,
        textColor=INK, leftIndent=30, rightIndent=30, spaceAfter=10,
    ),
    "epigraph_attr": ParagraphStyle(
        "ea", fontName=BODY, fontSize=8.5, leading=12, alignment=TA_CENTER,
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
    visual = get_display(reshaped_line, base_dir="R")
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


def footer(c: _canvas.Canvas, doc) -> None:
    cream_page(c)
    if doc.page > 1:
        c.saveState()
        c.setFont(BODY, 8.5)
        c.setFillColor(INK)
        c.drawCentredString(PAGE_W / 2, 0.42 * inch, str(doc.page))
        c.restoreState()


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


def cover(c: _canvas.Canvas, doc) -> None:
    cream_page(c)
    c.saveState()
    # torn-paper map fragments behind the wheel
    c.setFillColor(colors.HexColor("#E9DFC6"))
    c.setStrokeColor(colors.HexColor("#D8C9A8"))
    c.setLineWidth(0.8)
    frag = c.beginPath()
    frag.moveTo(0.55 * inch, 3.1 * inch)
    frag.lineTo(1.5 * inch, 3.25 * inch)
    frag.lineTo(1.35 * inch, 4.2 * inch)
    frag.lineTo(0.5 * inch, 3.95 * inch)
    frag.close()
    c.drawPath(frag, stroke=1, fill=1)
    frag = c.beginPath()
    frag.moveTo(4.6 * inch, 2.5 * inch)
    frag.lineTo(5.6 * inch, 2.75 * inch)
    frag.lineTo(5.45 * inch, 3.6 * inch)
    frag.lineTo(4.5 * inch, 3.35 * inch)
    frag.close()
    c.drawPath(frag, stroke=1, fill=1)

    draw_wheel(c, 3.0 * inch, 3.85 * inch, 1.62 * inch)

    # abstract mountain, wave, moon, dotted route
    c.setFillColor(GREEN)
    tri = c.beginPath()
    tri.moveTo(0.75 * inch, 2.15 * inch)
    tri.lineTo(1.25 * inch, 2.85 * inch)
    tri.lineTo(1.75 * inch, 2.15 * inch)
    tri.close()
    c.drawPath(tri, stroke=0, fill=1)
    c.setFillColor(BLUE)
    c.circle(5.1 * inch, 5.65 * inch, 0.22 * inch, stroke=0, fill=1)
    c.setFillColor(CREAM)
    c.circle(5.22 * inch, 5.73 * inch, 0.19 * inch, stroke=0, fill=1)
    c.setStrokeColor(TOMATO)
    c.setLineWidth(1.2)
    c.setDash(1.4, 4)
    route = c.beginPath()
    route.moveTo(0.8 * inch, 5.4 * inch)
    route.curveTo(1.8 * inch, 5.0 * inch, 2.2 * inch, 6.0 * inch, 3.1 * inch, 5.55 * inch)
    c.drawPath(route, stroke=1, fill=0)
    c.setDash()
    c.setStrokeColor(BLUE)
    c.setLineWidth(1.6)
    wave = c.beginPath()
    wave.moveTo(4.25 * inch, 1.75 * inch)
    for k in range(3):
        wave.curveTo(
            4.25 * inch + k * 0.5 * inch + 0.25 * inch, 1.95 * inch,
            4.25 * inch + k * 0.5 * inch + 0.5 * inch, 1.55 * inch,
            4.25 * inch + k * 0.5 * inch + 0.75 * inch, 1.75 * inch,
        )
    c.drawPath(wave, stroke=1, fill=0)

    # title
    c.setFillColor(INK)
    c.setFont(BOLD, 38)
    c.drawCentredString(PAGE_W / 2, 7.45 * inch, "OUTRIDING")
    c.drawCentredString(PAGE_W / 2, 6.95 * inch, "THE MAP")
    c.setFont(ITALIC, 9.5)
    c.drawCentredString(PAGE_W / 2, 6.62 * inch, "A BICYCLE BOOK BY ETHELRED FERNSBY")
    c.setFont(BODY, 9)
    c.drawCentredString(PAGE_W / 2, 1.05 * inch, "FERN & SPOKE PRESS")
    c.drawCentredString(PAGE_W / 2, 0.85 * inch, "LONDON  /  KUALA LUMPUR")
    c.restoreState()


# ---------------------------------------------------------------- flowables

class Ornament(Paragraph):
    pass


def ornament() -> Paragraph:
    return Paragraph("·  ·  ·", styles["ornament"])


NUM_WORDS = {1: "ONE", 2: "TWO", 3: "THREE", 4: "FOUR", 5: "FIVE", 6: "SIX", 7: "SEVEN", 8: "EIGHT"}


def chapter_heading(num: int, title: str, part: str) -> list:
    num_p = Paragraph(NUM_WORDS.get(num, str(num)), styles["chapter_num"])
    num_p._toc_entry = (0, prose(f"{num}. {title}"))
    part_p = Paragraph(prose(part.upper()), styles["part"]) if part else Spacer(1, 0)
    title_p = Paragraph(prose(title), styles["chapter_title"])
    return [Spacer(1, 0.9 * inch), part_p, num_p, title_p, ornament()]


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
    def afterFlowable(self, flowable):
        if hasattr(flowable, "_toc_entry"):
            level, text = flowable._toc_entry
            self.notify("TOCEntry", (level, text, self.page))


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
        Spacer(1, 1.2 * inch),
        Paragraph("OUTRIDING<br/>THE MAP", styles["title_big"]),
        Paragraph("The Ten-Year Bicycle Ride from London to Kuala Lumpur", styles["title_sub"]),
        Paragraph("ETHELRED FERNSBY", styles["title_author"]),
        Spacer(1, 1.7 * inch),
        Paragraph("FERN &amp; SPOKE PRESS", styles["imprint"]),
        Paragraph("LONDON / KUALA LUMPUR", styles["imprint"]),
        PageBreak(),
    ]
    # copyright
    s += [
        Spacer(1, 4.2 * inch),
        Paragraph("First proof edition, December 2026.", styles["copyright"]),
        Paragraph("Text © Ethelred Fernsby, 2026. Cover and interior design © Fern &amp; Spoke Press.", styles["copyright"]),
        Paragraph("All places named in this book are real. Most of the people are. Some names have been changed to protect the innocent, the guilty, and the goat.", styles["copyright"]),
        Paragraph("Set in Georgia. Printed on the road, which is why the pages smell faintly of chain oil.", styles["copyright"]),
        Paragraph("A catalogue record for this book is available from the British Library under a name that is not this one, because the librarian laughed.", styles["copyright"]),
        PageBreak(),
    ]
    # epigraph
    s += [
        Spacer(1, 3.0 * inch),
        Paragraph("A map is a promise.<br/>A road is what happens next.", styles["epigraph"]),
        Paragraph("— Crispin Fernsby, in a kitchen, with cake on his hands", styles["epigraph_attr"]),
        PageBreak(),
    ]
    # contents
    toc = TableOfContents()
    toc.levelStyles = [ParagraphStyle(
        name="TOC", fontName=BODY, fontSize=9.5, leading=17, textColor=INK,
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
    for path in chapters:
        meta, body = parse_front_matter(path.read_text(encoding="utf-8-sig"))
        num = int(meta.get("number", 1))
        title = meta.get("title", path.stem)
        part = meta.get("part", "")
        heading = chapter_heading(num, title, part)
        blocks = markdown_blocks(body)
        s += heading + render_blocks(blocks)
        s.append(PageBreak())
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
        PageTemplate(id="plain", frames=[frame], onPage=footer),
        PageTemplate(id="body", frames=[frame], onPage=footer),
    ])
    doc.multiBuild(story())
    print(f"Built {out}")


if __name__ == "__main__":
    main()