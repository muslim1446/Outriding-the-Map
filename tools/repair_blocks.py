"""Repair tri blocks whose opening tag was lost at a splice seam."""
import re
from pathlib import Path

JOBS = [
    ("ch04", "Dad looked at me like I had said something clever"),
    ("ch05", "We camped outside Middelburg"),
]

for name, anchor in JOBS:
    p = Path(f"book/chapters/{name}.md")
    lines = p.read_text(encoding="utf-8").splitlines()
    i = next(k for k, l in enumerate(lines) if anchor in l and not l.startswith("EN "))
    lines[i] = "EN " + lines[i]
    j = next(k for k in range(i + 1, len(lines)) if lines[k].strip() == ":::")
    lines.insert(i, ":::tri")
    del lines[j + 1]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{name}: wrapped from line {i + 1}, removed stray close")

p = Path("book/chapters/ch08.md")
t = p.read_text(encoding="utf-8")
t2 = re.sub(r"(?m)^\W*:::tri$", ":::tri", t)
p.write_text(t2, encoding="utf-8")
print("ch08: quote before tag removed" if t2 != t else "ch08: no change")
