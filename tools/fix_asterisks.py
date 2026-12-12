"""Drop the outer asterisks of multi-paragraph italic runs."""
import re
from pathlib import Path

for p in sorted(Path("book/chapters").glob("ch*.md")):
    if ".tmp" in p.name:
        continue
    lines = p.read_text(encoding="utf-8").splitlines()
    changed = 0
    for i, line in enumerate(lines):
        if line.count("*") % 2 == 1:
            m = re.match(r"^((?:EN|MS|AR):? )(.*)$", line)
            if not m:
                continue
            tag, text = m.groups()
            if text.startswith("*"):
                text = text[1:]
            if text.endswith("*"):
                text = text[:-1]
            lines[i] = tag + text
            changed += 1
    if changed:
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(p.name, changed)
