"""Normalise narrator pronouns and fix feminine Arabic slips for Ethelred."""
import re
from pathlib import Path

MS = [(r"\baku\b", "saya"), (r"\bAku\b", "Saya"), (r"\bEmak\b", "Mak"), (r"\bBabah\b", "Ayah")]
AR = [(r"\bزي\b", "متل"), (r"\bماما\b", "أمي"), (r"\bبابا\b", "أبوي")]


def outside_quotes(text, subs):
    parts = text.split('"')
    for i in range(0, len(parts), 2):
        for pat, rep in subs:
            parts[i] = re.sub(pat, rep, parts[i])
    return '"'.join(parts)


changed = 0
for p in sorted(Path("book/chapters").glob("ch*.md")):
    if ".tmp" in p.name:
        continue
    lines = p.read_text(encoding="utf-8").splitlines()
    hits = 0
    for i, line in enumerate(lines):
        m = re.match(r"^(EN|MS|AR):? (.*)$", line)
        if not m:
            continue
        tag, text = m.groups()
        new = outside_quotes(text, MS if tag == "MS" else AR if tag == "AR" else [])
        if new != text:
            lines[i] = f"{tag} {new}"
            hits += 1
    if hits:
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(p.name, hits)
        changed += hits
print("total lines changed:", changed)
