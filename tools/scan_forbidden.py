import pathlib
import re
import sys

FORBIDDEN = ["إنو", "عالفاضي", "عمال آمل", "عالديك", "توريستات", "بسكلاتاتنا", "بتح كرهني",
             "يرذفلي", "رذفتها", "الرابععش", "ناسي لماك", "بدايوح", "بلبليانا", "بغورمه",
             "لعوش", "دوفير", "إنحنا", "دفترتي", "تكتست", "مبحبش", "نقاشة", "بترش الشاي",
             "قطزت", "يقطز", "كبت إيديها", "تستانس", "يوسفي", "كوتشينة", "بالبوري", "تورش",
             "ديسمبر", "أربعتاشر", "تناشر", "إحدعشر", "تلاتاشر"]

MARKS = re.compile(r"[\u064B-\u065F\u0670\u0640]")


def norm(text: str) -> str:
    return MARKS.sub("", text)


root = pathlib.Path("book")
files = [root / "front-matter.md", *sorted((root / "chapters").glob("ch*.md")), root / "back-matter.md",
         pathlib.Path("tools/full_pipeline.py")]
print("== exact (substring) scan ==")
for token in FORBIDDEN:
    hits = []
    for p in files:
        t = p.read_text(encoding="utf-8")
        if token in t:
            for i, line in enumerate(t.splitlines(), 1):
                if token in line:
                    hits.append(f"{p.as_posix()}:{i}")
    if hits:
        print(f"{token!r}: {len(hits)}  {' '.join(hits[:6])}")

print("== diacritic-insensitive scan ==")
for token in FORBIDDEN:
    hits = []
    for p in files:
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if token in norm(line):
                hits.append(f"{p.as_posix()}:{i}")
    if hits:
        print(f"{token!r}: {len(hits)}  {' '.join(hits[:6])}")
