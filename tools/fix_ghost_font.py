"""Eliminate ReportLab's hidden ghost 'Helvetica' font from build_book_contents.py
and run build_release_package.py.

Usage: python tools/fix_ghost_font.py
"""
from __future__ import annotations

from pathlib import Path
import py_compile
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
CONTENTS = HERE / "build_book_contents.py"
PACKAGER = HERE / "build_release_package.py"

raw = CONTENTS.read_bytes()
has_bom = raw.startswith(b"\xef\xbb\xbf")
text = raw.decode("utf-8-sig")
uses_crlf = "\r\n" in text
work = re.sub(r"\r+\n?", "\n", text)

if "_rl_config.canvas_basefontname = BODY" not in work:
    for label, pat in (
        ("ParagraphStyle import", r"^from reportlab\.lib\.styles import ParagraphStyle[ \t]*\n"),
        ("platypus import", r"^from reportlab\.platypus import \(\n[\s\S]*?\n\)[ \t]*\n"),
        ("TableOfContents import", r"^from reportlab\.platypus\.tableofcontents import TableOfContents[ \t]*\n"),
        ("canvas import", r"^from reportlab\.pdfgen import canvas as _canvas[ \t]*\n"),
    ):
        work, n = re.subn(pat, "", work, count=1, flags=re.M)
        if n != 1:
            raise RuntimeError(f"Could not locate {label}.")

    pat_reg = r"^BODY, BOLD, ITALIC, BOLDITALIC, MONO, ARABIC = register_fonts\(\)[ \t]*$"
    replacement_reg = (
        "BODY, BOLD, ITALIC, BOLDITALIC, MONO, ARABIC = register_fonts()\n\n"
        "from reportlab import rl_config as _rl_config\n"
        "_rl_config.canvas_basefontname = BODY\n"
        'if hasattr(_rl_config, "_SAVED"):\n'
        '    _rl_config._SAVED["canvas_basefontname"] = BODY\n\n'
        "from reportlab.lib.styles import ParagraphStyle\n"
        "from reportlab.platypus import (\n"
        "    BaseDocTemplate, Flowable, Frame, KeepTogether, NextPageTemplate,\n"
        "    PageBreak, PageTemplate, Paragraph, Preformatted, Spacer, TableStyle,\n"
        ")\n"
        "from reportlab.platypus.tableofcontents import TableOfContents\n"
        "from reportlab.pdfgen import canvas as _canvas\n\n"
        'ParagraphStyle.defaults["fontName"] = BODY\n'
        'ParagraphStyle.defaults["bulletFontName"] = BODY'
    )
    work, n2 = re.subn(pat_reg, lambda _m: replacement_reg, work, count=1, flags=re.M)
    if n2 != 1:
        raise RuntimeError("Could not locate register_fonts() call.")

if "bulletFontName=BODY" not in work:
    pat_body = r'("body", fontName=BODY,[^\)]+?textColor=INK,)'
    work, n3 = re.subn(
        pat_body,
        lambda m: f"{m.group(1)} bulletFontName=BODY,",
        work,
        count=1,
    )
    if n3 != 1:
        raise RuntimeError("Could not locate styles['body'] definition.")

if '("FONTNAME", (0, 0), (-1, -1), BODY)' not in work:
    pat_toc = r'(\("VALIGN", \(0, 0\), \(-1, -1\), "TOP"\),)'
    work, n4 = re.subn(
        pat_toc,
        lambda m: f'{m.group(1)}\n        ("FONTNAME", (0, 0), (-1, -1), BODY),',
        work,
        count=1,
    )
    if n4 != 1:
        raise RuntimeError("Could not locate TableOfContents TableStyle.")

bak = CONTENTS.with_suffix(".py.ghost_bak")
if not bak.exists():
    bak.write_bytes(raw)

out_text = work.replace("\n", "\r\n") if uses_crlf else work
out_bytes = out_text.encode("utf-8")
if has_bom:
    out_bytes = b"\xef\xbb\xbf" + out_bytes
CONTENTS.write_bytes(out_bytes)

py_compile.compile(str(CONTENTS), doraise=True)
print(f"[PATCHED & VERIFIED] {CONTENTS.name} (ghost Helvetica eliminated)")

subprocess.run([sys.executable, str(PACKAGER)], check=True)