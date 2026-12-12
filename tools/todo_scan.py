"""Report what is still untranslated or unbalanced in the tri blocks."""
import re
from pathlib import Path

CHAPTERS = Path("book/chapters")
TAG = re.compile(r"^(EN|MS|AR):?\s+(.*)")


def lang_of(s: str):
    m = TAG.match(s)
    return m.group(1) if m else None


for p in sorted(CHAPTERS.glob("ch*.md")):
    t = p.read_text(encoding="utf-8")
    in_block = False
    in_code = False
    in_fm = t.startswith("---")
    counts = {"EN": 0, "MS": 0, "AR": 0}
    plain = []
    block_start = 0
    for n, line in enumerate(t.splitlines(), 1):
        s = line.strip()
        if in_fm:
            if n > 1 and s == "---":
                in_fm = False
            continue
        if s.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        if s.startswith(":::tri"):
            in_block = True
            counts = {"EN": 0, "MS": 0, "AR": 0}
            block_start = n
            continue
        if s == ":::":
            if in_block:
                missing = [k for k, v in counts.items() if v == 0]
                if missing:
                    print(f"{p.name}: block at {block_start} missing {missing} (counts {counts})")
            in_block = False
            continue
        if in_block:
            lang = lang_of(s)
            if lang:
                counts[lang] += 1
            elif s:
                print(p.name, n, "untagged in block:", s[:60])
        else:
            if lang_of(s):
                print(p.name, n, "tagged outside block:", s[:60])
            elif (
                s
                and not s.startswith("#")
                and not (s.startswith("**") and s.endswith("**"))
                and not s.startswith("---")
                and not re.match(r"^[a-z_]+:", s)
            ):
                plain.append((n, s[:55]))
    if plain:
        print(p.name, "PLAIN ENGLISH LINES:", len(plain))
        for n, s in plain:
            print("   ", n, s)
    if in_block:
        print(p.name, "UNCLOSED BLOCK starting", block_start)
