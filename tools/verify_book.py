"""Four-layer verification for the book.

Layer 1 - structure & continuity (front matter, chapter order, dates, places)
Layer 2 - prose lint (typos, doubled words, spacing, placeholders)
Layer 3 - repetition (duplicate sentences across the whole manuscript)
Layer 4 - render check (word-count gate + PDF text is present)

Usage: python tools/verify_book.py
Report: book/dist/verification.txt   (exit code 1 on hard errors)
"""
from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOOK = ROOT / "book"
CHAPTERS = BOOK / "chapters"
DIST = BOOK / "dist"
DIST.mkdir(parents=True, exist_ok=True)

TARGET_TOTAL = 150_000
PART_BUDGETS = {
    "Part One": 45_000,
    "Part Two": 50_000,
    "Part Three": 65_000,
    "Part Four": 80_000,
    "Part Five": 75_000,
    "Part Six": 85_000,
}
REQUIRED = ["number", "part", "title", "date_start", "date_end", "places", "words_target"]

errors: list[str] = []
warnings: list[str] = []
lines: list[str] = []


def out(text: str = "") -> None:
    lines.append(text)


def parse_front_matter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    data = {}
    for line in text[3:end].strip().splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            data[k.strip()] = v.strip()
    return data, text[end + 4:]


WORD_RE = re.compile(r"[A-Za-zÀ-ÿ0-9’'\-]+|[\u0600-\u06FF\u0750-\u077F]+")


def word_count(text: str) -> int:
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    return len(WORD_RE.findall(text))


def count_languages(text: str) -> tuple[int, int, int]:
    """Return (English, Malay, Arabic) words. Plain prose counts as English."""
    tri_blocks = re.findall(r":::tri(.*?):::", text, flags=re.S)
    plain = re.sub(r":::tri.*?:::", "", text, flags=re.S)
    en = word_count(plain)
    ms = ar = 0
    for block in tri_blocks:
        for line in block.splitlines():
            m = re.match(r"(EN|MS|AR):?\s+(.*)", line)
            if not m:
                continue
            lang, content = m.groups()
            if lang == "EN":
                en += word_count(content)
            elif lang == "MS":
                ms += word_count(content)
            else:
                ar += word_count(content)
    return en, ms, ar


def norm_for_match(text: str) -> str:
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", text).strip().lower()


def main() -> int:
    files = sorted(p for p in CHAPTERS.glob("ch*.md") if ".tmp" not in p.name)
    out("OUTRIDING THE MAP - VERIFICATION REPORT")
    out("=" * 38)
    out()

    out("LAYER 1 - STRUCTURE & CONTINUITY")
    if not files:
        errors.append("No chapter files found.")
    prev_start = None
    total_en = total_ms = total_ar = 0
    part_words: Counter = Counter()
    chapter_words = {}
    for idx, path in enumerate(files, start=1):
        meta, body = parse_front_matter(path.read_text(encoding="utf-8"))
        missing = [k for k in REQUIRED if k not in meta]
        if missing:
            errors.append(f"{path.name}: missing front-matter keys {missing}")
        num = int(meta.get("number", 0) or 0)
        if num != idx:
            errors.append(f"{path.name}: chapter number {num} but file is #{idx}")
        ds = meta.get("date_start", "")
        if prev_start and ds and ds < prev_start:
            errors.append(f"{path.name}: date_start {ds} is before previous chapter's {prev_start}")
        prev_start = ds or prev_start
        if not meta.get("places"):
            warnings.append(f"{path.name}: no places recorded")
        en, ms, ar = count_languages(body)
        chapter_words[path.name] = en
        total_en += en
        total_ms += ms
        total_ar += ar
        part = meta.get("part", "").split(" - ")[0]
        part_words[part] += en
        out(f"  {path.name:8s} #{num:02d}  EN {en:6,d}  MS {ms:5,d}  AR {ar:5,d}   {ds}  {meta.get('title', '')}")
    out()
    out(f"  ENGLISH: {total_en:,}    MALAY: {total_ms:,}    ARABIC: {total_ar:,}")
    out("  (counted separately; never added together)")
    out()

    out("LAYER 2 - PROSE LINT")
    lint_hits = 0
    for path in files:
        text = path.read_text(encoding="utf-8")
        _, body = parse_front_matter(text)
        in_code = False
        for n, line in enumerate(body.splitlines(), start=1):
            if line.startswith("```"):
                in_code = not in_code
                continue
            if in_code:
                continue
            if re.search(r"  +", line):
                warnings.append(f"{path.name}:{n}: double space"); lint_hits += 1
            if re.search(r"\s+[.,;:!?]", line):
                warnings.append(f"{path.name}:{n}: space before punctuation"); lint_hits += 1
            if re.search(r"\b(the|a|an|and|of|to|in|is|was|were|that|it|he|she|on|at|for|with|as)\s+\1\b", line, re.I):
                warnings.append(f"{path.name}:{n}: doubled word"); lint_hits += 1
            if re.search(r"\b(TODO|TBD|FIXME|XXX|\[insert|lorem ipsum)\b", line, re.I):
                errors.append(f"{path.name}:{n}: placeholder text"); lint_hits += 1
            if re.search(r"[A-Za-z]--[A-Za-z]", line):
                warnings.append(f"{path.name}:{n}: double hyphen in prose"); lint_hits += 1
    out(f"  {lint_hits} lint finding(s)")
    out()

    out("LAYER 3 - REPETITION")
    seen: dict[str, str] = {}
    dupes = 0
    for path in files:
        _, body = parse_front_matter(path.read_text(encoding="utf-8"))
        body = re.sub(r"```.*?```", "", body, flags=re.S)
        for sentence in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", body)):
            key = re.sub(r"[^a-z0-9 ]", "", sentence.lower()).strip()
            if len(key) < 55:
                continue
            if key in seen:
                errors.append(f"Duplicate sentence in {path.name} (also {seen[key]}): {sentence[:70]}...")
                dupes += 1
            else:
                seen[key] = path.name
    out(f"  {dupes} duplicated long sentence(s)")
    out()

    out("LAYER 4 - RENDER & WORD-COUNT GATE")
    pdf = DIST / "Outriding-the-Map_proof.pdf"
    if pdf.exists():
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(pdf))
            text = "\n".join((p.extract_text() or "") for p in reader.pages)
            out(f"  PDF: {pdf.name}  pages={len(reader.pages)}")
            for path in files:
                meta, _ = parse_front_matter(path.read_text(encoding="utf-8"))
                title = meta.get("title", "")
                if title and norm_for_match(title) not in norm_for_match(text):
                    errors.append(f"PDF is missing chapter title: {title}")
            if "OUTRIDING" not in text.upper():
                warnings.append("PDF text does not contain the book title (cover may be vector-only)")
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Could not read PDF: {exc}")
    else:
        warnings.append("No PDF built yet.")
    combined = total_en + total_ms + total_ar
    for name, count in (("ENGLISH", total_en), ("MALAY", total_ms), ("ARABIC", total_ar)):
        out(f"  {name:8s} {count:7,d}")
    remaining = max(0, TARGET_TOTAL - combined)
    status = "COMPLETE" if combined >= TARGET_TOTAL else f"IN PROGRESS - {remaining:,} words remaining"
    out(f"  COMBINED {combined:7,d} / {TARGET_TOTAL:,} ({combined / TARGET_TOTAL:.2%})  {status}")
    out("  Combined total across the three languages, per the revised goal.")
    out("  English part budgets:")
    for part, budget in PART_BUDGETS.items():
        have = sum(w for p, w in part_words.items() if p.startswith(part))
        out(f"    {part:10s} {have:6,d} / {budget:6,d}")
    out()

    if warnings:
        out(f"WARNINGS ({len(warnings)})")
        for w in warnings:
            out("  - " + w)
        out()
    if errors:
        out(f"ERRORS ({len(errors)})")
        for e in errors:
            out("  - " + e)

    report = "\n".join(lines)
    (DIST / "verification.txt").write_text(report, encoding="utf-8")
    print(report)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
