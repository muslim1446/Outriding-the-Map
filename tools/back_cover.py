"""Build the Oxford Heritage back cover: classic serif word cloud + formal ISBN ledger.

Usage: python tools/back_cover.py
Outputs: book/dist/back_cover.pdf and book/dist/back_cover.png (300 dpi)
"""
from __future__ import annotations

import random
import math
import unicodedata
from pathlib import Path

from PIL import Image
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as _canvas

try:
    if __package__:
        from .build_book_contents import (
            BLUE, CREAM, GREEN, INK, MUSTARD, MUTED, PAGE_H, PAGE_W,
            PAPER_LINE, TOMATO,
        )
    else:
        from build_book_contents import (
            BLUE, CREAM, GREEN, INK, MUSTARD, MUTED, PAGE_H, PAGE_W,
            PAPER_LINE, TOMATO,
        )
except Exception:
    PAGE_W, PAGE_H = 6 * 72, 9 * 72
    CREAM = HexColor("#FBF5E6")
    INK = HexColor("#14223D")
    TOMATO = HexColor("#B5332E")
    MUSTARD = HexColor("#C79222")
    GREEN = HexColor("#2B5E42")
    BLUE = HexColor("#27588A")
    MUTED = HexColor("#635846")
    PAPER_LINE = HexColor("#D5C5A3")

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "book" / "dist"
DIST.mkdir(parents=True, exist_ok=True)
FONT_DIR = Path("C:/Windows/Fonts")

# Cloud zone: top 78% of canvas. Formal block lives below.
CLOUD_TOP = PAGE_H
CLOUD_BOTTOM = PAGE_H * 0.22
CLOUD_LEFT = 0.0
CLOUD_RIGHT = PAGE_W
CLOUD_AREA = (CLOUD_RIGHT - CLOUD_LEFT) * (CLOUD_TOP - CLOUD_BOTTOM)


# ---------------------------------------------------------------- Oxford heritage fonts
def register_font(filename: str, name: str, fallbacks: tuple[str, ...] = ()) -> str | None:
    for candidate in (FONT_DIR / filename,) + tuple(Path(f) for f in fallbacks):
        if candidate.exists():
            pdfmetrics.registerFont(TTFont(name, str(candidate)))
            return name
    return None


F_BODY = register_font("georgia.ttf", "BC-Georgia", (
    "/Library/Fonts/Georgia.ttf",
    "/System/Library/Fonts/Supplemental/Georgia.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
))
F_BOLD = register_font("georgiab.ttf", "BC-Georgia-Bold", (
    "/Library/Fonts/Georgia Bold.ttf",
    "/System/Library/Fonts/Supplemental/Georgia Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
))
F_ITAL = register_font("georgiai.ttf", "BC-Georgia-Italic", (
    "/Library/Fonts/Georgia Italic.ttf",
    "/System/Library/Fonts/Supplemental/Georgia Italic.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf",
))
F_BITAL = register_font("georgiaz.ttf", "BC-Georgia-BoldItalic", (
    "/Library/Fonts/Georgia Bold Italic.ttf",
    "/System/Library/Fonts/Supplemental/Georgia Bold Italic.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSerif-BoldItalic.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif-BoldItalic.ttf",
))
F_PALA = register_font("pala.ttf", "BC-Palatino", (
    "/System/Library/Fonts/Palatino.ttc",
))
F_PALAB = register_font("palab.ttf", "BC-Palatino-Bold")
F_PALAI = register_font("palai.ttf", "BC-Palatino-Italic")
F_AR = register_font("majalla.ttf", "BC-Majalla", (
    "C:/Windows/Fonts/arial.ttf",
    "/Library/Fonts/Arial.ttf",
    "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
))
F_ARB = register_font("majallab.ttf", "BC-Majalla-Bold")

LATIN = [f for f in (F_BODY, F_BOLD, F_ITAL, F_BITAL, F_PALA, F_PALAB, F_PALAI) if f]


def is_arabic_font(font: str) -> bool:
    return font in (F_AR, F_ARB)


def arabic_visual(text: str) -> str:
    import arabic_reshaper
    from bidi.algorithm import get_display
    reshaped = arabic_reshaper.reshape(unicodedata.normalize("NFC", text))
    return get_display(reshaped, base_dir="R")


# ---------------------------------------------------------------- words
WORDS: list[tuple[str, float, str]] = []


def add(words: str, weight: float, kind: str) -> None:
    WORDS.append((words, weight, kind))


PLACES = {
    "London": 10, "Kuala Lumpur": 10, "Dover": 7.5, "Istanbul": 7, "Tehran": 6.5,
    "Athens": 6.5, "Penang": 6.5, "Malacca": 5.5, "Ipoh": 5.5, "Muar": 5.5,
    "Kuching": 5.5, "Bangkok": 5.5, "Hanoi": 5.5, "Tbilisi": 5.5, "Bishkek": 5.5,
    "Almaty": 5.5, "Samarkand": 5.5, "Bukhara": 5.5, "Isfahan": 5.5,
    "Sarajevo": 5, "Ulaanbaatar": 5, "Chengdu": 4.5, "Kunming": 4.5,
    "Xi'an": 4.5, "Yazd": 4.5, "Tabriz": 4.5, "Trabzon": 4.5, "Batumi": 4.5,
    "Tirana": 4.5, "Skopje": 4.5, "Brugge": 4.5, "Rotterdam": 4.5,
    "Cologne": 4.5, "Basel": 4.5, "Interlaken": 4.5, "Salzburg": 4.5,
    "Ljubljana": 4.5, "Zagreb": 4.5, "Mostar": 4.5, "Thessaloniki": 4.5,
    "Ankara": 4.5, "Göreme": 4.5, "Mashhad": 4.5, "Novosibirsk": 4.5,
    "Luang Prabang": 4.5, "Vientiane": 4.5, "Hoi An": 4.5, "Phnom Penh": 4.5,
    "Siem Reap": 4.5, "Angkor": 4.5, "Kotor": 4, "Ohrid": 4, "Kars": 4,
    "Erzurum": 4, "Kayseri": 4, "Kutaisi": 4, "Yerevan": 4, "Gyumri": 4,
    "Meghri": 3.5, "Kandovan": 3.5, "Ashgabat": 4, "Dushanbe": 4,
    "Khorog": 3.5, "Murghab": 3.5, "Osh": 4, "Karakol": 3.5,
    "Petropavl": 3.5, "Omsk": 3.5, "Barnaul": 3.5, "Ölgii": 3.5,
    "Hohhot": 3.5, "Dali": 3.5, "Xishuangbanna": 3.5, "Vinh": 3.5,
    "Hue": 3.5, "Ha Long": 3.5, "Krabi": 3.5, "George Town": 3.5,
    "Cameron Highlands": 3.5, "Kuantan": 3.5, "Kuala Terengganu": 3.5,
    "Port Dickson": 3.5, "Sarawak": 4.5, "Sichuan": 4, "Kent": 4,
    "Highbury": 3.5, "Borneo": 4, "Gobi": 3.5, "Siberia": 4, "Rhine": 3.5,
    "Moselle": 3, "Alps": 3.5, "Black Sea": 3.5, "Europe": 4, "Asia": 4,
}
for name in [
    "Finsbury Park", "Islington", "Limehouse", "Greenwich", "Dartford",
    "Rochester", "Faversham", "Canterbury", "Calais", "Gravelines", "Dunkirk",
    "De Panne", "Sluis", "Breskens", "Vlissingen", "Middelburg", "Arnhem",
    "Emmerich", "Xanten", "Koblenz", "Sankt Goar", "Bacharach", "Rüdesheim",
    "Mainz", "Freiburg", "Meiringen", "Brünig Pass", "Lungern", "Brig",
    "Domodossola", "Verbania", "Stresa", "Bolzano", "Bressanone", "Ortisei",
    "Seceda", "Brenner Pass", "Innsbruck", "Graz", "Maribor", "Bled",
    "Karlovac", "Plitvice", "Zadar", "Trebinje", "Herceg Novi", "Budva",
    "Shkodër", "Üsküdar", "Nevşehir", "Avanos", "Derinkuyu", "Ani",
    "Lake Sevan", "Nurduz", "Sarakhs", "Merv", "Darvaza", "Farap",
    "Panjakent", "Kalai Khum", "Ak-Baital Pass", "Karakul", "Song-Kul",
    "Jeti-Ögüz", "Biysk", "Katun valley", "Chuya Steppe", "Tashanta",
    "Zamyn-Üüd", "Erlian", "Luang Namtha", "Cau Treo", "Ninh Binh",
    "Poipet", "Aranyaprathet", "Ayutthaya", "Surat Thani", "Padang Besar",
    "Butterworth", "Tanah Rata", "Semenggoh", "Annah Rais", "Cherating",
    "Pagoh", "Batu Pahat", "Seremban", "Kajang", "Ho Chi Minh City",
    "Sunni", "Shia", "Hidung Mancung", "Hidung Kemek", "Kulit Putih",
    "Kulit Hitam", "Sawo Matang", "White", "Black", "Yellow", "God's creation",
]:
    add(name, PLACES.get(name, 2.5), "place")

for name, weight in PLACES.items():
    if name in {w for w, _, _ in WORDS}:
        continue
    add(name, weight, "place")

COUNTRIES = {
    "MALAYSIA": 8, "IRAN": 7, "TURKEY": 6.5, "CHINA": 7, "RUSSIA": 6,
    "KAZAKHSTAN": 5, "MONGOLIA": 5, "THAILAND": 5, "CAMBODIA": 5,
    "VIETNAM": 5, "LAOS": 4, "UZBEKISTAN": 5, "TURKMENISTAN": 4,
    "TAJIKISTAN": 4, "KYRGYZSTAN": 4, "GEORGIA": 5, "ARMENIA": 4,
    "GREECE": 5, "ALBANIA": 4, "MONTENEGRO": 3.5, "CROATIA": 4,
    "BOSNIA": 3.5, "SLOVENIA": 3.5, "AUSTRIA": 4, "ITALY": 5,
    "SWITZERLAND": 4, "GERMANY": 5, "NETHERLANDS": 4, "BELGIUM": 4,
    "FRANCE": 5, "UNITED KINGDOM": 6, "ENGLAND": 5,
}
for name, weight in COUNTRIES.items():
    add(name, weight, "country")

PEOPLE = {
    "Meret": 7, "Haziq": 6, "Ethelred": 6, "Crispin": 5, "Amir": 5,
    "Emir": 5, "Aisyah": 5, "Rosamund": 4.5, "Giorgi": 4.5, "Sasha": 4.5,
    "Camille": 4.5, "Aziz": 4.5, "Reza": 4.5, "Bekzat": 4.5,
    "Pak Faizal": 4.5, "Pak Hamid": 4.5, "Alfie Mott": 4, "Karagöz": 4,
    "Aizada": 3.5, "Nurul": 3.5, "Bea": 3.5, "Jonas": 3.5, "Maja": 3.5,
    "Aigul": 3.5, "Adam": 3.5, "Mak Jah": 3.5, "Femke": 3.5, "Lena": 3.5,
    "Miha": 3.5, "Ali": 3.5, "Gulnara": 3.5, "Pak Long": 3, "Mak Long": 3,
    "Uncle Tan": 3, "Nana June": 3, "Zef": 3, "Ardit": 3, "Parisa": 3,
    "Timur": 3, "Temülen": 3, "Sok": 3, "Mr. Kaya": 4, "Mak Cik Salmah": 3.5,
    "Vakhtang": 2.5, "Bakyt": 2.5, "Bars": 2.5, "Durak": 2.5, "Anding": 2.5,
}
for name, weight in PEOPLE.items():
    add(name, weight, "person")

FOODS = {
    "nasi lemak": 4, "laksa": 4, "teh tarik": 4, "durian": 4, "satay": 3.5,
    "rendang": 3.5, "roti": 3, "mango": 3.5, "kuih": 3, "pho": 3.5,
    "plov": 3.5, "kebab": 3.5, "çay": 3.5, "Marmite": 3, "chocolate cake": 3.5,
    "Turkish delight": 3, "sarawak laksa": 3.5, "white coffee": 3.5,
    "char kway teow": 2.5, "cendol": 2.5, "layer cake": 2.5,
    "mango sticky rice": 2.5, "pad thai": 2.5, "milk tea": 2.5,
    "sambal": 2.5, "curry": 2.5, "chai": 2.5, "dumpling": 2.5,
    "apricot": 2.5, "watermelon": 2.5, "honey": 2.5, "mushroom": 2.5,
    "chocolate": 3, "coffee": 3, "tea": 3, "cake": 3, "bread": 2.5,
    "cheese": 2.5, "sausage": 2.5, "soup": 2.5, "rice": 2.5, "goat": 3,
    "chicken": 2.5, "lamb": 2.5, "fish": 2.5, "fig": 2.5,
}
for name, weight in FOODS.items():
    add(name, weight, "food")

ARABIC = {
    "لندن": 6, "كوالالمبور": 6, "إسطنبول": 5, "دوفر": 4.5, "طهران": 4,
    "بخارى": 3.5, "أولانباتار": 3.5, "بينانغ": 3.5, "بيشكيك": 3.5,
    "ألماتي": 3.5, "تبليسي": 3.5, "أصفهان": 3.5, "يزد": 3, "عشق آباد": 3,
    "بانكوك": 3.5, "يريفان": 2.8, "الصين": 5, "ماليزيا": 5, "إيران": 4,
    "تركيا": 4,
}
for name, weight in ARABIC.items():
    add(name, weight, "ar")


def size_for(weight: float) -> float:
    return 4.4 + (weight ** 1.15) * 1.75


ASCENT, DESCENT = 0.76, 0.22
AR_ASCENT, AR_DESCENT = 0.84, 0.34


def measure(text: str, font: str, size: float) -> tuple[float, float]:
    width = pdfmetrics.stringWidth(text, font, size)
    height = size * ((AR_ASCENT + AR_DESCENT) if is_arabic_font(font) else (ASCENT + DESCENT))
    return width, height + 1.2


class Grid:
    def __init__(self, cell: float = 18.0):
        self.cell = cell
        self.cells: dict[tuple[int, int], list[int]] = {}
        self.rects: list[tuple[float, float, float, float]] = []

    def _keys(self, x, y, w, h):
        c = self.cell
        for gx in range(int(x // c), int((x + w) // c) + 1):
            for gy in range(int(y // c), int((y + h) // c) + 1):
                yield gx, gy

    def collides(self, x, y, w, h, pad=0.6) -> bool:
        for key in self._keys(x - pad, y - pad, w + 2 * pad, h + 2 * pad):
            for idx in self.cells.get(key, ()):
                rx, ry, rw, rh = self.rects[idx]
                if (x - pad < rx + rw and x + w + pad > rx and
                        y - pad < ry + rh and y + h + pad > ry):
                    return True
        return False

    def add(self, x, y, w, h):
        idx = len(self.rects)
        self.rects.append((x, y, w, h))
        for key in self._keys(x, y, w, h):
            self.cells.setdefault(key, []).append(idx)


def pick_font(kind: str, size: float, rng: random.Random) -> str:
    if kind == "ar":
        return F_ARB if size >= 14 and F_ARB else (F_AR or F_BODY or "Times-Roman")
    if not LATIN:
        return "Times-Roman"
    if size >= 22:
        pool = [F_BOLD] * 6 + [F_PALAB or F_BOLD] * 2 + [F_BODY] * 2
    elif size >= 14:
        pool = [F_BOLD] * 3 + [F_BODY] * 3 + [F_ITAL] * 2 + [F_PALAB or F_BOLD]
    else:
        pool = ([F_BODY] * 4 + [F_PALA or F_BODY] * 2 + [F_ITAL] * 2 +
                [F_PALAI or F_ITAL] * 2 + [F_BITAL or F_BOLD])
    return rng.choice([p for p in pool if p])


def pick_color(size: float, rng: random.Random):
    pool = [INK] * 10 + [BLUE] * 3 + [GREEN] * 3 + [TOMATO] * 2
    if size >= 12:
        pool += [MUSTARD] * 2
    if size >= 9:
        pool += [MUTED]
    return rng.choice(pool)


def pack(seed: int = 11, target: float = 0.78) -> tuple[list[dict], float]:
    rng = random.Random(seed)
    grid = Grid()
    placed: list[dict] = []
    area = 0.0

    # Extra spine-side margin (right edge = spine hinge) & outer trim safety.
    left, right = CLOUD_LEFT + 24, CLOUD_RIGHT - 28
    bottom, top = CLOUD_BOTTOM + 18, CLOUD_TOP - 24

    anchors = []
    step = 13
    y = bottom + 4
    while y < top:
        x = left + 4
        while x < right:
            anchors.append((x, y))
            x += step
        y += step
    cx, cy = (left + right) / 2, (bottom + top) / 2
    anchors_center = sorted(anchors, key=lambda p: (p[0] - cx) ** 2 + (p[1] - cy) ** 2)
    anchors_random = anchors[:]
    rng.shuffle(anchors_random)

    primary = []
    for text, weight, kind in WORDS:
        size = size_for(weight)
        if kind == "ar":
            size *= 1.12
        primary.append({"text": text, "kind": kind, "size": size, "primary": True})
    primary.sort(key=lambda d: -(d["size"] ** 2) * len(d["text"]))

    echoes = []
    for factor in (0.62, 0.5, 0.42):
        for text, weight, kind in WORDS:
            size = max(4.8, size_for(weight) * factor * rng.uniform(0.9, 1.1))
            echoes.append({"text": text, "kind": kind, "size": size, "primary": False})
    echoes.sort(key=lambda d: -d["size"])

    def try_place(inst: dict, fine: bool = False) -> bool:
        nonlocal area
        kind, size = inst["kind"], inst["size"]
        font = pick_font(kind, size, rng)
        text = inst["text"]
        if is_arabic_font(font):
            text = arabic_visual(text)
            inst["rtl"] = True
        w, h = measure(text, font, size)
        rotation = 90 if (kind != "ar" and rng.random() < 0.24) else 0
        bw, bh = (h, w) if rotation == 90 else (w, h)
        if bw > right - left or bh > top - bottom:
            return False

        def commit(px: float, py: float) -> bool:
            nonlocal area
            grid.add(px, py, bw, bh)
            inst.update({"x": px, "y": py, "w": bw, "h": bh, "font": font,
                         "draw_text": text, "rotation": rotation,
                         "color": pick_color(size, rng)})
            placed.append(inst)
            area += bw * bh
            return True

        if fine:
            yy = bottom
            while yy + bh <= top:
                xx = left
                while xx + bw <= right:
                    if not grid.collides(xx, yy, bw, bh):
                        return commit(xx, yy)
                    xx += 2.0
                yy += 2.0
            return False

        order = anchors_center if size >= 17 else anchors_random
        for ax, ay in order:
            for k in range(46):
                ang = k * 0.62
                rad = 0.9 * math.sqrt(k) * 2.2
                px = ax + rad * math.cos(ang) - bw / 2
                py = ay + rad * math.sin(ang) - bh / 2
                if px < left or py < bottom or px + bw > right or py + bh > top:
                    continue
                if grid.collides(px, py, bw, bh):
                    continue
                return commit(px, py)
        return False

    missing = []
    for inst in primary:
        if not try_place(inst):
            missing.append(inst)
    for inst in missing:
        for factor in (0.85, 0.7, 0.55, 0.42):
            retry = dict(inst, size=inst["size"] * factor)
            if try_place(retry):
                break
    for inst in missing:
        if any(p["text"] == inst["text"] for p in placed):
            continue
        for factor in (0.42, 0.34, 0.28, 0.22):
            retry = dict(inst, size=max(3.2, inst["size"] * factor))
            if try_place(retry, fine=True):
                break
    for inst in echoes:
        if area / CLOUD_AREA >= target:
            break
        try_place(inst)
    return placed, area / CLOUD_AREA


def barcode_runs() -> tuple[list[tuple[float, float]], int]:
    im = Image.open(ROOT / "barcode.png").convert("L")
    px = im.load()
    width, height = im.size
    runs: list[tuple[float, float]] = []
    x = 0
    while x < width:
        if any(px[x, y] < 128 for y in range(height)):
            j = x
            while j < width and any(px[j, y] < 128 for y in range(height)):
                j += 1
            runs.append((x, j - x))
            x = j
        else:
            x += 1
    return runs, width


def draw_barcode(c: _canvas.Canvas, x: float, y: float, w: float, h: float) -> None:
    runs, source_w = barcode_runs()
    c.saveState()
    c.setFillColor(HexColor("#000000"))
    for start, run in runs:
        c.rect(x + start * w / source_w, y, run * w / source_w, h, stroke=0, fill=1)
    c.restoreState()


def draw_word(c: _canvas.Canvas, inst: dict) -> None:
    x, y = inst["x"], inst["y"]
    size, font, text = inst["size"], inst["font"], inst["draw_text"]
    ar = is_arabic_font(font)
    ascent = size * (AR_ASCENT if ar else ASCENT)
    descent = size * (AR_DESCENT if ar else DESCENT)
    c.saveState()
    c.setFillColor(inst["color"])
    c.setFont(font, size)
    if inst["rotation"] == 90:
        c.translate(x + ascent, y)
        c.rotate(90)
        c.drawString(0, 0, text)
    else:
        c.drawString(x, y + descent, text)
    c.restoreState()


def draw_back_cover(c: _canvas.Canvas, placed: list[dict]) -> None:
    c.setFillColor(CREAM)
    c.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)

    # Archival vellum frame around word cloud (clears outer cut & spine hinge).
    c.saveState()
    c.setStrokeColor(PAPER_LINE)
    c.setLineWidth(0.55)
    c.rect(20, CLOUD_BOTTOM + 10, PAGE_W - 44, PAGE_H - CLOUD_BOTTOM - 28, stroke=1, fill=0)
    c.restoreState()

    for inst in placed:
        draw_word(c, inst)

    # Double-rule Oxford divider between cloud and formal ledger.
    c.saveState()
    c.setStrokeColor(INK)
    c.setLineWidth(0.9)
    c.line(22, CLOUD_BOTTOM - 0.5, PAGE_W - 26, CLOUD_BOTTOM - 0.5)
    c.setStrokeColor(MUSTARD)
    c.setLineWidth(0.45)
    c.line(22, CLOUD_BOTTOM - 3.2, PAGE_W - 26, CLOUD_BOTTOM - 3.2)
    c.restoreState()

    # Barcode block with pure white quiet zone & hairline border.
    bx, by, bw, bh = 30, 48, 160, 45.0
    c.saveState()
    c.setFillColor(HexColor("#FFFFFF"))
    c.setStrokeColor(PAPER_LINE)
    c.setLineWidth(0.5)
    c.rect(bx - 8, by - 8, bw + 16, bh + 16, stroke=1, fill=1)
    draw_barcode(c, bx, by, bw, bh)
    c.setFillColor(INK)
    c.setFont(F_BODY or "Times-Roman", 7.6)
    c.drawString(bx - 5, by + bh + 12, "ISBN 978-0-667224-76-6")
    c.setFont(F_BODY or "Times-Roman", 6.3)
    c.setFillColor(MUTED)
    c.drawString(bx - 5, by - 13, "FERN & SPOKE PRESS")
    c.restoreState()

    # Currency pricing ledger (extra spine-hinge safe inset on right).
    c.saveState()
    c.setFillColor(INK)
    lines = [("UK", "£67.95"), ("JOD", "83.14"), ("MYR", "370.64")]
    yy = CLOUD_BOTTOM - 44
    for label, price in lines:
        c.setFont(F_BODY or "Times-Roman", 6.8)
        c.setFillColor(MUTED)
        c.drawRightString(PAGE_W - 31, yy + 9.5, label)
        c.setFont(F_BOLD or "Times-Bold", 11.8)
        c.setFillColor(INK)
        c.drawRightString(PAGE_W - 29, yy, price)
        yy -= 26
    c.restoreState()

    # Bottom colophon bar
    c.saveState()
    c.setFillColor(INK)
    c.setFont(F_BODY or "Times-Roman", 7.0)
    c.drawCentredString(PAGE_W / 2, 24,
                        "OUTRIDING THE MAP   ·   ETHELRED FERNSBY   ·   UNITED KINGDOM")
    c.restoreState()


_PLACED_CACHE: list[dict] | None = None


def draw_standalone_back_cover(c: _canvas.Canvas) -> None:
    global _PLACED_CACHE
    if _PLACED_CACHE is None:
        _PLACED_CACHE, _ = pack()
    draw_back_cover(c, _PLACED_CACHE)


def main() -> None:
    placed, coverage = pack()
    pdf_path = DIST / "back_cover.pdf"
    c = _canvas.Canvas(
        str(pdf_path),
        pagesize=(PAGE_W, PAGE_H),
        initialFontName=(F_BODY or "Times-Roman"),
        pageCompression=1,
    )
    c.setTitle("Outriding the Map - back cover")
    c.setAuthor("Fern & Spoke Press")
    draw_back_cover(c, placed)
    c.showPage()
    c.save()

    import fitz
    doc = fitz.open(str(pdf_path))
    pix = doc[0].get_pixmap(dpi=300, alpha=False)
    png_path = DIST / "back_cover.png"
    pix.save(str(png_path))
    doc.close()

    cloud_share = CLOUD_AREA / (PAGE_W * PAGE_H)
    print(f"words placed: {len(placed)} | cloud coverage: {coverage:.1%} (total {coverage * cloud_share:.1%})")
    print(f"wrote {pdf_path} and {png_path}")


if __name__ == "__main__":
    main()