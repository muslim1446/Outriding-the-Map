"""Fix feminine Arabic forms used for the boy narrator in Chapter 30."""
from pathlib import Path

REPLS = {
    "ما كنت عارفة قدّيش كنت تعبانة": "ما كنت عارف قدّيش كنت تعبان",
    "كنت فخورة بـ": "كنت فخور بـ",
    "ما كنت واضحة عليه": "ما كنت واضح عليه",
    "أنا منيحة": "أنا منيح",
    "خبريني إذا ما كنتِ منيحة": "خبرني إذا ما كنت منيح",
}

p = Path("book/chapters/ch30.md")
t = p.read_text(encoding="utf-8")
count = 0
for old, new in REPLS.items():
    count += t.count(old)
    t = t.replace(old, new)
p.write_text(t, encoding="utf-8")
print("replacements:", count)
