import re
import unicodedata

import fitz

LATIN = re.compile(r"[A-Za-z][A-Za-z0-9'’.,:;!?()\-–—]*(?:[ ][A-Za-z0-9'’.,:;!?()\-–—]+)*")
ARABIC = re.compile(r"[\u0600-\u06FF]")

doc = fitz.open("book/dist/amazon/01_manuscript_KDP_6x9in_606p.pdf")
for page_no in (18, 19, 57, 75, 77, 169, 538, 596):
    print(f"===== page {page_no}")
    text = unicodedata.normalize("NFKC", doc[page_no - 1].get_text())
    for line in text.splitlines():
        if ARABIC.search(line) and re.search("[A-Za-z]", line):
            runs = [m.group(0).strip() for m in LATIN.finditer(line)]
            runs = [r for r in runs if re.search("[A-Za-z]", r)]
            if runs:
                print("  runs:", runs)
