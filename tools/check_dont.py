import json
import re
import unicodedata

import fitz

data = json.load(open("book/concordance.json", encoding="utf-8"))
row = next(r for r in data["rows"] if r["en"][0] == "don't")
print("concordance don't:", row["en"])

doc = fitz.open("book/dist/amazon/01_manuscript_KDP_6x9in_606p.pdf")
pages = []
for i, page in enumerate(doc, 1):
    text = unicodedata.normalize("NFKC", page.get_text()).replace("\u2019", "'")
    if i > 40 and "CONCORDANCE" in text:
        break
    if re.search(r"(?<![A-Za-z])don't(?![A-Za-z])", text, re.I):
        pages.append(i)
print("independent scan count:", len(pages))
print("independent scan pages:", pages)

# First shown item must be the first real page.
shown = row["en"][1].removeprefix("pp. ").split(", ")[0]
print("first shown:", shown, "first real:", pages[0])
