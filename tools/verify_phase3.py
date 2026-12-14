"""Phase 3 automated verification over the regenerated 6x9 interior PDF."""
from __future__ import annotations

import re
import sys
import unicodedata
from pathlib import Path

import fitz

PDF = Path(sys.argv[1] if len(sys.argv) > 1 else "book/dist/amazon/01_manuscript_KDP_6x9in_606p.pdf")
LATIN = re.compile(r"[A-Za-z][A-Za-z'’.,:;!?()\-–\u2013\u2014]*(?: [A-Za-z][A-Za-z'’.,:;!?()\-–\u2013\u2014]*)*")
ARABIC_LETTER = "\u0621-\u064A\u0640"
MARKS = re.compile(r"[\u064B-\u065F\u0670\u0640]")
BIDI = re.compile(r"[\u200E\u200F\u202A-\u202E\u2066-\u2069\uFEFF]")

FORBIDDEN = ["إنو", "عالفاضي", "عمال آمل", "عالديك", "توريستات", "بسكلاتاتنا", "بتح كرهني",
             "يرذفلي", "رذفتها", "الرابععش", "ناسي لماك", "بدايوح", "بلبليانا", "بغورمه",
             "لعوش", "دوفير", "إنحنا", "دفترتي", "تكتست", "مبحبش", "نقاشة", "بترش الشاي",
             "قطزت", "يقطز", "كبت إيديها", "تستانس", "يوسفي", "كوتشينة", "بالبوري", "تورش",
             "ديسمبر", "أربعتاشر", "تناشر", "إحدعشر", "تلاتاشر"]


def norm_ar(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = BIDI.sub("", text)
    return MARKS.sub("", text)


def count_word(text: str, token: str) -> int:
    pattern = f"(?<![{ARABIC_LETTER}]){re.escape(token)}(?![{ARABIC_LETTER}])"
    return len(re.findall(pattern, text))


def main() -> int:
    doc = fitz.open(str(PDF))
    pages = [BIDI.sub("", unicodedata.normalize("NFKC", p.get_text())) for p in doc]
    full = "\n".join(pages)
    norm = MARKS.sub("", full)
    failures = 0

    print(f"PDF: {PDF}  pages={doc.page_count}")
    print("\n[1] forbidden Arabic strings")
    for token in FORBIDDEN:
        if token == "إنو":  # word only: the proper name إنور is not the dialect word
            count = count_word(norm, token)
        else:
            count = norm.count(token)
        if count:
            failures += 1
        print(f"    {token!r}: {count}")

    print("\n[2] Malay 'selsema'")
    count = len(re.findall("selsema", full, re.IGNORECASE))
    failures += count
    print(f"    'selsema': {count}")

    print("\n[3] English 'flashlight'")
    count = len(re.findall("flashlight", full, re.IGNORECASE))
    failures += count
    print(f"    'flashlight': {count}")

    print("\n[4] 'Tirana' in People You Meet")
    people_start = next((i for i, t in enumerate(pages) if i > 400 and "PEOPLE YOU MEET" in t), None)
    people = "\n".join(pages[people_start:]) if people_start is not None else ""
    count = len(re.findall("Tirana", people, re.IGNORECASE))
    failures += count
    print(f"    'Tirana': {count}   (People You Meet starts p. {people_start + 1 if people_start else '-'})")

    print("\n[5] bidi visual order")
    source = "\n".join(
        p.read_text(encoding="utf-8") for p in sorted(Path("book/chapters").glob("ch*.md"))
    ) + Path("book/front-matter.md").read_text(encoding="utf-8") + Path("book/back-matter.md").read_text(encoding="utf-8")
    source = BIDI.sub("", unicodedata.normalize("NFKC", source))
    for page_no in (18, 19, 57, 75, 77, 169, 538, 596):
        text = pages[page_no - 1]
        reversed_runs = []
        for run in LATIN.findall(text):
            run = run.strip(" .,:;!?()")
            if len(run) < 4 or run in source:
                continue
            if run[::-1] in source:
                reversed_runs.append(run)
        bad_marks = re.findall(r"[\u202A-\u202E\u2066-\u2069]", text)
        status = "OK" if not reversed_runs and not bad_marks else "FAIL"
        if status == "FAIL":
            failures += 1
        print(f"    p. {page_no}: {status}"
              + (f"  reversed={reversed_runs[:4]}" if reversed_runs else "")
              + (f"  live-controls={len(bad_marks)}" if bad_marks else ""))

    print(f"\nRESULT: {'PASS' if failures == 0 else 'FAIL'} ({failures} failing checks)")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
