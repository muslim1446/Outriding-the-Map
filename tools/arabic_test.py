"""One-page visual check that Arabic shapes correctly in the PDF."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_book_contents as b  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.platypus import Paragraph, SimpleDocTemplate  # noqa: E402

LINES = [
    "قَبْل ما أكمّل سِتّ سِنين بيوم، كُنت في الحديقة مع ألفي موت.",
    "ألفي كان عُمره تمانية، أكل دودة عشان تحدّي، وكان يعرف أَشياء.",
    "رجّال مرّ من جنبنا شايل صندوق حليب على كتفه، ويحكي عالتلفون بلغة ما عرفتها.",
    "ما عَجَبني الجواب، فما كتبته.",
    "Teşekkür ederim، قال سيد كايا.",
]

doc = SimpleDocTemplate("book/dist/arabic_test.pdf", pagesize=A4)
doc.build([Paragraph(b.arabic_text(line), b.styles["arabic"]) for line in LINES])
print("built book/dist/arabic_test.pdf")
