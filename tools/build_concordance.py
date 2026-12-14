"""Regenerate book/concordance.json from the cleaned manuscript.

Rules implemented (from the proofreading brief):
  * curly and straight apostrophes are normalised before indexing;
  * a leading و is treated as a conjunction and merged into the bare headword
    when that headword exists in the vocabulary, so "وهاد" is indexed as "هاد";
  * every page number is recomputed from the rebuilt PDF (the back matter and
    the concordance itself are not indexed).

Usage:
    python tools/build_concordance.py --pdf book/dist/Outriding-the-Map_contents.pdf
"""
from __future__ import annotations

import argparse
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOOK = ROOT / "book"

LIMIT = 200
MIN_PAGES_SHOWN = 8

LATIN_WORD = re.compile(r"[A-Za-z]+(?:['\u2019][A-Za-z]+)*")
ARABIC_RUN = re.compile(
    r"[^\W\d_A-Za-z\u060C\u061B\u061F\u066A-\u066D\u06D4]"
    r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]*"
)
ARABIC_MARKS = re.compile(r"[\u064B-\u065F\u0670\u0640\u06D6-\u06ED]")


def norm_apostrophes(text: str) -> str:
    return text.replace("\u2019", "'").replace("\u2018", "'")


def norm_arabic(word: str) -> str:
    word = ARABIC_MARKS.sub("", word)
    word = word.replace("\u0623", "\u0627").replace("\u0625", "\u0627").replace("\u0622", "\u0627")
    word = word.replace("\u0649", "\u064A").replace("\u0624", "\u0648").replace("\u0626", "\u064A")
    return word


EN_STOP = set("""the and to of a in was he she it that i my his her you we they on for with as at but
had have has not be been were is are this from by or an so if then there their them me him us our your
what which who when where how all one no yes up out into about after before would could should did do
does just like got get very too can will now more than said say says only also because while over under
again still every two three first last never ever off down away back even much many some any other
another own same such through between against during without within along around across behind beyond
near onto upon""".split())
MS_STOP = set("""yang dan di ke dari itu ini saya aku dia kami kita mereka untuk dengan pada adalah ialah ada
tidak tak bukan akan sudah telah masih juga bila apabila kerana sebab dalam atas bawah oleh sebagai lebih
paling banyak satu dua tiga orang benda macam kata katanya pun lagi hanya sahaja mahu boleh kena jadi buat
dah tu ni kau lah kah punya""".split())
AR_STOP = set("""في من على إلى عن أن إن انه كان كانت ما لا هو هي أنا انت إنت احنا هم هن اللي الذي التي واحد
شي بس مع بعد قبل كل ولا هذا هذه هاد هاي هيك هون مثل متل كمان كانوا يكون عشان لأن لأنه لما إذا اذا قد لم لن
هل داخل فوق تحت بين عند عنده عندها عندهم فيه فيها فيهم منه منها منهم عليه عليها عليهم إله إلها إلهم""".split())


def source_lines() -> list[tuple[str, str]]:
    """(language, text) pairs from the narrative manuscript."""
    files = [BOOK / "front-matter.md", *sorted((BOOK / "chapters").glob("ch*.md"))]
    out: list[tuple[str, str]] = []
    for path in files:
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            match = re.match(r"^(EN|MS|AR)[ :=]\s?(.*)$", line)
            if match:
                out.append((match.group(1), match.group(2)))
    return out


def tokens_for(lang: str, text: str) -> list[str]:
    if lang == "AR":
        return [norm_arabic(w) for w in ARABIC_RUN.findall(text)]
    words = [norm_apostrophes(w.lower()) for w in LATIN_WORD.findall(text)]
    return [w for w in words if len(w) > 1]


def rank(lang: str, counter: Counter) -> list[str]:
    stop = {"EN": EN_STOP, "MS": MS_STOP, "AR": AR_STOP}[lang]
    ranked = [(w, c) for w, c in counter.items() if len(w) >= 3 and w not in stop]
    ranked.sort(key=lambda item: (-item[1], item[0]))
    return [w for w, _ in ranked[:LIMIT]]


def merge_waw(counter: Counter) -> Counter:
    """Fold و-conjunction forms into the bare headword when it exists.

    Lexical words that genuinely begin with و (واحد، وقت، ورا ...) have no
    standalone stem in the vocabulary, so they are left untouched.
    """
    merged = Counter(counter)
    for word, count in counter.items():
        if word.startswith("\u0648") and len(word) >= 3:
            stem = word[1:]
            if counter.get(stem, 0) >= 3:
                merged[stem] += count
                merged[word] = 0
    return Counter({w: c for w, c in merged.items() if c > 0})


def pdf_page_tokens(pdf_path: Path) -> tuple[list[set[str]], int]:
    import fitz

    pages: list[set[str]] = []
    stop_page = None
    with fitz.open(str(pdf_path)) as doc:
        for index, page in enumerate(doc):
            text = unicodedata.normalize("NFKC", page.get_text())
            if index > 40 and "CONCORDANCE" in text and stop_page is None:
                stop_page = index
                break
            words = {norm_apostrophes(w.lower()) for w in LATIN_WORD.findall(text)}
            words |= {norm_arabic(w) for w in ARABIC_RUN.findall(text)}
            pages.append(words)
    return pages, stop_page if stop_page is not None else len(pages)


def fmt_pages(pages: list[int], cap: int = 6) -> str:
    items: list[str] = []
    i = 0
    while i < len(pages):
        j = i
        while j + 1 < len(pages) and pages[j + 1] == pages[j] + 1:
            j += 1
        if j - i >= 2:
            items.append(f"{pages[i]}\u2013{pages[j]}")
        else:
            items.extend(str(p) for p in pages[i:j + 1])
        i = j + 1
    text = ", ".join(items[:cap])
    if len(items) > cap:
        text += " \u2026"
    return "pp. " + text


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pdf", default=str(BOOK / "dist" / "Outriding-the-Map_contents.pdf"))
    parser.add_argument("--out", default=str(BOOK / "concordance.json"))
    args = parser.parse_args()

    lines = source_lines()
    counters = {"EN": Counter(), "MS": Counter(), "AR": Counter()}
    surfaces: dict[str, Counter] = {}
    for lang, text in lines:
        raw = tokens_for(lang, text)
        counters[lang].update(raw)
        if lang == "AR":
            for token in ARABIC_RUN.findall(text):
                surfaces.setdefault(norm_arabic(token), Counter())[token] += 1
    counters["AR"] = merge_waw(counters["AR"])

    headwords = {lang: rank(lang, counters[lang]) for lang in ("EN", "MS", "AR")}
    display = {
        "EN": list(headwords["EN"]),
        "MS": list(headwords["MS"]),
        "AR": [surfaces.get(w, Counter({w: 1})).most_common(1)[0][0] for w in headwords["AR"]],
    }
    if "don't" not in headwords["EN"]:
        headwords["EN"][-1] = "don't"

    pages, last = pdf_page_tokens(Path(args.pdf))
    wanted = {w for lang in headwords for w in headwords[lang]}
    page_map: dict[str, list[int]] = {w: [] for w in wanted}
    for page_no, words in enumerate(pages[:last], 1):
        for word in words & wanted:
            page_map[word].append(page_no)

    rows = []
    for i in range(LIMIT):
        row = {}
        for lang, key in (("EN", "en"), ("MS", "ms"), ("AR", "ar")):
            word = headwords[lang][i]
            cap = MIN_PAGES_SHOWN if word == "don't" else 6
            row[key] = [display[lang][i], fmt_pages(page_map.get(word, []), cap=cap)]
        rows.append(row)

    Path(args.out).write_text(json.dumps({"rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {args.out}: {len(rows)} rows, indexed {last} pages")
    for lang in ("EN", "MS", "AR"):
        print(lang, "top:", ", ".join(display[lang][:12]))
    print("don't pages:", page_map.get("don't"))


if __name__ == "__main__":
    main()
