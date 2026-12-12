"""Print the ::: nesting depth line by line for one chapter."""
import sys

path = sys.argv[1]
depth = 0
for n, line in enumerate(open(path, encoding="utf-8"), 1):
    s = line.strip()
    if s.startswith(":::tri"):
        depth += 1
        print(n, "OPEN ", depth)
    elif s == ":::":
        depth -= 1
        print(n, "CLOSE", depth)
print("FINAL DEPTH", depth)
