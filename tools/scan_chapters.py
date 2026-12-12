"""Report structural and typographic defects across installed chapters."""
import re
from pathlib import Path

CHAPTERS = Path("book/chapters")

for p in sorted(CHAPTERS.glob("ch*.md")):
    if ".tmp" in p.name:
        continue
    t = p.read_text(encoding="utf-8")
    issues = []
    in_block = False
    in_code = False
    in_fm = t.startswith("---")
    fm_done = not in_fm
    plain = 0
    for n, line in enumerate(t.splitlines(), 1):
        s = line.strip()
        if in_fm:
            if n > 1 and s == "---":
                in_fm = False
                fm_done = True
            continue
        if s.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        if ":::tri" in s and not s.startswith(":::tri"):
            issues.append(f"{n}: embedded tri tag: {s[:70]!r}")
        if s.startswith(":::tri"):
            if in_block:
                issues.append(f"{n}: nested tri open")
            in_block = True
        elif s == ":::" or s.endswith(":::"):
            if not in_block:
                issues.append(f"{n}: stray tri close")
            in_block = False
        elif in_block:
            if s and not re.match(r"^(EN|MS|AR):? ", line):
                issues.append(f"{n}: untagged line inside block: {s[:70]!r}")
        else:
            if re.match(r"^(EN|MS|AR):? ", line):
                issues.append(f"{n}: tagged line outside block: {s[:70]!r}")
            elif s and not s.startswith("#") and not (s.startswith("**") and s.endswith("**")):
                plain += 1
        if s.count("*") % 2 == 1 and not in_block:
            issues.append(f"{n}: odd asterisk count: {s[:70]!r}")
        if chr(0xFFFD) in line:
            issues.append(f"{n}: U+FFFD corruption")
    if in_block:
        issues.append("END: unclosed tri block")
    if issues:
        print(p.name)
        for issue in issues:
            print("   ", issue.encode("ascii", "backslashreplace").decode())
    if plain:
        print(f"{p.name}: unconverted English prose lines = {plain}")
