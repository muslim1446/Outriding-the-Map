"""Close the blocks left open by the splice repairs."""
from pathlib import Path

for name, anchor in [("ch04", "Dad looked at me like"), ("ch05", "We camped outside Middelburg")]:
    p = Path(f"book/chapters/{name}.md")
    lines = p.read_text(encoding="utf-8").splitlines()
    i = next(k for k, l in enumerate(lines) if anchor in l)
    j = next(k for k in range(i, len(lines)) if lines[k].startswith("```"))
    lines.insert(j, ":::")
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(name, "closed before map at line", j + 1)

p = Path("book/chapters/ch08.md")
lines = p.read_text(encoding="utf-8").splitlines()
k = next(i for i, l in enumerate(lines) if "Freiburg was hot" in l)
j = max(i for i in range(0, k) if lines[i].strip() == ":::tri")
lines.insert(j, ":::")
p.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("ch08 closed before line", j + 1)
