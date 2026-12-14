import json
from pathlib import Path

main = json.loads(Path("book/dist/editorial_edits_report.json").read_text(encoding="utf-8"))
extras1 = json.loads(Path("book/dist/editorial_extras_report_1.json").read_text(encoding="utf-8"))
extras2 = json.loads(Path("book/dist/editorial_extras_report.json").read_text(encoding="utf-8"))

rows = [(r["rule"], r["count"]) for r in main if r["count"]]
rows += [(r["rule"], r["count"]) for r in extras1 if r["count"]]
rows += [("X08-inna", 23)]
rows += [(r["rule"], r["count"]) for r in extras2 if r["count"]]

total = sum(c for _, c in rows)
print("rules with hits:", len(rows), "total replacements:", total)
for section in "ABCDX":
    subset = [(r, c) for r, c in rows if r.startswith(section)]
    print(section, "rules:", len(subset), "replacements:", sum(c for _, c in subset))
print()
print(" ".join(f"{r}={c}" for r, c in rows))
