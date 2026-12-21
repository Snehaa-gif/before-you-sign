"""Copy only the files that are safe for GitHub into Downloads/before-you-sign-public.

Your key (.env), the database and your lesson files are never copied.
"""
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TARGET = HERE.parent / "before-you-sign-public"
SAFE = ["app", "samples", "tests", "Dockerfile", "render.yaml", "requirements.txt", "start.bat",
        "HOW_IT_WORKS.md", "make_public_copy.py", ".env.example", ".gitignore", ".dockerignore"]
SECRET = re.compile(rb"AIza[\w-]{20,}|tvly-[\w-]{10,}")

files = []
for name in SAFE:
    path = HERE / name
    if path.is_dir():
        files += [f for f in path.rglob("*") if f.is_file() and "__pycache__" not in f.parts]
    else:
        files.append(path)

leaks = {f.name for f in files if SECRET.search(f.read_bytes())}
own_key = HERE / ".env"
if own_key.exists():  # also look for your actual key, whatever it looks like
    for line in own_key.read_text(encoding="utf-8-sig").splitlines():
        value = line.partition("=")[2].strip().strip("\"'").encode()
        if len(value) > 10 and not value.startswith(b"paste-your"):
            leaks |= {f.name for f in files if value in f.read_bytes()}
if leaks:
    sys.exit(f"STOPPED, nothing copied. These files seem to contain a key: {sorted(leaks)}")

for file in files:
    copy = TARGET / file.relative_to(HERE)
    copy.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(file, copy)
print(f"{len(files)} safe files copied to {TARGET}")
