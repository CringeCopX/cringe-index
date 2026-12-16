#!/usr/bin/env python3
"""Fail if any file in a folder holds a key-shaped string. Usage: python3 scripts/secret_scan.py [FOLDER]

Skips .git, .venv and __pycache__. Prints file, line and rule name, and only the first 4 characters of a hit.
The placeholder in .env.example (your_key_here) is allowed.
"""
import math
import os
import re
import sys

SKIP_DIRS = {".git", ".venv", "__pycache__", ".pytest_cache"}
RULES = [
    ("xai-key", re.compile(r"\bxai-[A-Za-z0-9]{20,}")),
    ("sk-key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")),
    ("github-token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})")),
    ("aws-key-id", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("google-key", re.compile(r"\bAIza[0-9A-Za-z_-]{30,}")),
    ("slack-token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}")),
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("key-assignment", re.compile(r"(?i)\b(?:api[_-]?key|secret|token|password)\b\s*[:=]\s*[\"']?([A-Za-z0-9_\-/+]{20,})")),
]
LONG_TOKEN = re.compile(r"[A-Za-z0-9_+=]{32,}")  # no - or /, so file paths and kebab-case names split into short pieces
PLACEHOLDERS = ("your_key_here", "paste-your-key-here")


def entropy(s):
    return -sum(s.count(c) / len(s) * math.log2(s.count(c) / len(s)) for c in set(s))


def scan_text(text):
    hits = []
    for n, line in enumerate(text.splitlines(), 1):
        if any(p in line for p in PLACEHOLDERS):
            continue
        for name, rx in RULES:
            m = rx.search(line)
            if m:
                hits.append((n, name, m.group(0)))
        if "://" not in line:
            for m in LONG_TOKEN.finditer(line):
                t = m.group(0)
                if re.search(r"[a-z]", t) and re.search(r"[A-Z]", t) and re.search(r"\d", t) and entropy(t) >= 4.0:
                    hits.append((n, "long-random-token", t))
    return hits


def scan_folder(folder):
    out = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            path = os.path.join(root, name)
            try:
                with open(path, encoding="utf-8") as f:
                    text = f.read()
            except (UnicodeDecodeError, OSError):
                continue
            for n, rule, hit in scan_text(text):
                out.append((os.path.relpath(path, folder), n, rule, hit[:4] + "..."))
    return out


if __name__ == "__main__":
    folder = sys.argv[1] if len(sys.argv) > 1 else "."
    hits = scan_folder(folder)
    for path, n, rule, shown in hits:
        print("%s:%d: %s (%s)" % (path, n, rule, shown))
    print("secret scan: %d hit(s) in %s" % (len(hits), folder))
    sys.exit(1 if hits else 0)
