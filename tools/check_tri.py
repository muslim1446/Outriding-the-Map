"""Audit a trilingual temp file against its English source chapter.

Usage: python tools/check_tri.py book/chapters/chNN.md book/chapters/chNN.tri.tmp.md
Exit code 0 = accepted, 1 = rejected.
"""
import re
import sys
from pathlib import Path


def parse_fm(text: str):
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    data = {}
    for line in text[3:end].strip().splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            data[k.strip()] = v.strip()
    return data, text[end + 4:]


def tri_blocks(body: str):
    return re.findall(r":::tri(.*?):::", body, flags=re.S)


def fences(text: str):
    return re.findall(r"```(.*?)```", text, flags=re.S)


def words(text: str) -> int:
    return len(re.findall(r"[A-Za-zÀ-ÿ0-9’'\-]+|[\u0600-\u06FF\u0750-\u077F]+", text))


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def main() -> int:
    src, tri = Path(sys.argv[1]), Path(sys.argv[2])
    st, tt = src.read_text(encoding="utf-8"), tri.read_text(encoding="utf-8")
    sfm, sbody = parse_fm(st)
    tfm, tbody = parse_fm(tt)

    errors, warnings = [], []
    if sfm != tfm:
        errors.append("front matter differs from source")
    if fences(sbody) != fences(tbody):
        errors.append("map/code blocks differ from source")

    source_paras = [p.strip() for p in re.sub(r"```.*?```", "", sbody, flags=re.S).split("\n\n") if p.strip()]
    blocks = tri_blocks(tbody)
    en = ms = ar = 0
    en_all = []
    for i, block in enumerate(blocks, 1):
        lines = [re.sub(r"^(EN|MS|AR):\s+", r"\1 ", ln) for ln in block.strip().splitlines() if ln.strip()]
        if len(lines) % 3 != 0:
            errors.append(f"block {i}: line count {len(lines)} is not a multiple of 3")
            continue
        for j in range(0, len(lines), 3):
            group = lines[j:j + 3]
            langs = [ln.split(" ", 1)[0] for ln in group]
            if langs != ["EN", "MS", "AR"]:
                errors.append(f"block {i} group {j // 3 + 1}: expected EN/MS/AR, got {langs}")
                continue
            en_all.append(group[0][3:].strip())
            en += words(group[0][3:])
            ms += words(group[1][3:])
            ar += words(group[2][3:])
            if not re.search(r"[\u0600-\u06FF]", group[2]) and norm(group[2][3:]) != norm(group[0][3:]):
                errors.append(f"block {i} group {j // 3 + 1}: Arabic line has no Arabic script and is not a preserved name")
            if re.search(r"[\u0600-\u06FF]", group[1]):
                errors.append(f"block {i} group {j // 3 + 1}: Malay line contains Arabic script")

    source_text = re.sub(r"```.*?```", "", sbody, flags=re.S)
    if norm(" ".join(en_all)) != norm(source_text):
        errors.append("concatenated EN lines do not match the source prose")

    if chr(0xFFFD) in tt:
        errors.append("U+FFFD corruption present")

    print(f"EN {en}  MS {ms}  AR {ar}")
    for e in errors:
        print("ERROR", e)
    for w in warnings:
        print("WARN", w[:140])
    print("PASS" if not errors else "FAIL")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
