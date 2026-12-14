import re
import unicodedata

import fitz

AR = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]+")

doc = fitz.open("book/dist/amazon/01_manuscript_KDP_6x9in_606p.pdf")
for page_no in (9,):
    text = doc[page_no - 1].get_text()
    norm = unicodedata.normalize("NFKC", text)
    tokens = [run[::-1] for run in AR.findall(norm)]
    print(tokens[:60])
