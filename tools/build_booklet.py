"""Impose the 6x9 interior as a 2-up saddle-stitch booklet.

The imposition invariant is preserved exactly: for every output side,
page_left + page_right = total_pages + 1.

Usage:
    python tools/build_booklet.py book/dist/amazon/01_manuscript_KDP_6x9in_606p.pdf \
        book/dist/amazon/01_manuscript_KDP_6x9in_606p-booklet.pdf
"""
from __future__ import annotations

import sys
from pathlib import Path

import fitz


def sides_for(total: int) -> list[tuple[int, int]]:
    sides: list[tuple[int, int]] = []
    sheets = (total + 3) // 4
    for i in range(sheets):
        front_left, front_right = total - 2 * i, 1 + 2 * i
        back_left, back_right = 2 + 2 * i, total - 1 - 2 * i
        if 1 <= front_left <= total and 1 <= front_right <= total and front_left != front_right:
            sides.append((front_left, front_right))
        if back_left < back_right:
            sides.append((back_left, back_right))
    return sides


def main() -> None:
    src_path = Path(sys.argv[1] if len(sys.argv) > 1 else "book/dist/amazon/01_manuscript_KDP_6x9in_606p.pdf")
    out_path = Path(sys.argv[2] if len(sys.argv) > 2 else src_path.with_name(src_path.stem + "-booklet.pdf"))
    src = fitz.open(str(src_path))
    total = src.page_count
    sides = sides_for(total)
    for left, right in sides:
        assert left + right == total + 1, (left, right, total)

    out = fitz.open()
    width, height = src[0].rect.width, src[0].rect.height
    for left, right in sides:
        page = out.new_page(width=2 * width, height=height)
        page.show_pdf_page(fitz.Rect(0, 0, width, height), src, left - 1)
        page.show_pdf_page(fitz.Rect(width, 0, 2 * width, height), src, right - 1)
    out.save(str(out_path), garbage=3, deflate=True)
    out.close()
    src.close()
    print(f"booklet: {total} source pages -> {len(sides)} 2-up sides ({2 * width / 72:.1f}x{height / 72:.1f} in)")
    print(f"imposition invariant holds on all {len(sides)} sides: page_left + page_right = {total + 1}")
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
