"""List English prose lines that are still outside tri blocks."""
import re
import sys
from pathlib import Path

p = Path(sys.argv[1])
lines = p.read_text(encoding="utf-8").splitlines()
in_block = in_code = in_fm = False
fm = bool(lines) and lines[0].strip() == "---"
for n, line in enumerate(lines, 1):
    s = line.strip()
    if fm:
        if n > 1 and s == "---":
            fm = False
        continue
    if s.startswith("```"):
        in_code = not in_code
        continue
    if in_code:
        continue
    if s.startswith(":::tri"):
        in_block = True
        continue
    if s == ":::":
        in_block = False
        continue
    if in_block:
        continue
    if not s or s.startswith("#") or (s.startswith("**") and s.endswith("**")):
        continue
    if re.match(r"^(EN|MS|AR):? ", line):
        continue
    print(n, s.encode("ascii", "backslashreplace").decode()[:130])
