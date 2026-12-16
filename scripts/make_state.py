#!/usr/bin/env python3
"""make_state.py: keeps the file-time tables in state.md equal to stat.

  python3 scripts/make_state.py           rewrite every table row from stat (Europe/Oslo). Run it as the last step before a commit.
  python3 scripts/make_state.py --check   change nothing; exit 1 and list every row that disagrees with stat, exit 2 on a row whose file is missing.

A table row is a line of the form  | path/in/repo | YYYY-MM-DD HH:MM Oslo |  . Other lines are left alone.
state.md is a local file (it is in .gitignore), so --check says so and exits 0 when it is not there."""
import argparse
import datetime as dt
import os
import re
import sys
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROW = re.compile(r"^\| (?P<path>[^|\s][^|]*?) \| (?P<time>\d{4}-\d\d-\d\d \d\d:\d\d) Oslo \|$")


def stat_time(root: str, rel: str) -> str:
    when = dt.datetime.fromtimestamp(os.stat(os.path.join(root, rel)).st_mtime, ZoneInfo("Europe/Oslo"))
    return when.strftime("%Y-%m-%d %H:%M")


def process(text: str, root: str):
    """Return (new text, [(line number, path, stated time, stat time)] for stale rows, [(line number, path)] for missing files)."""
    out, stale, missing = [], [], []
    for n, line in enumerate(text.split("\n"), 1):
        m = ROW.match(line)
        if m:
            rel = m.group("path")
            if not os.path.isfile(os.path.join(root, rel)):
                missing.append((n, rel))
            else:
                actual = stat_time(root, rel)
                if actual != m.group("time"):
                    stale.append((n, rel, m.group("time"), actual))
                line = "| %s | %s Oslo |" % (rel, actual)
        out.append(line)
    return "\n".join(out), stale, missing


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--root", default=ROOT, help="repo folder (default: this repo)")
    ap.add_argument("--state", help="the state file (default: ROOT/state.md)")
    a = ap.parse_args(argv)
    path = a.state or os.path.join(a.root, "state.md")
    if not os.path.isfile(path):
        print("state.md not present (it is a local file, not in git): time-table check skipped")
        return 0
    with open(path, encoding="utf-8") as f:
        text = f.read()
    new, stale, missing = process(text, a.root)
    rows = sum(1 for l in text.split("\n") if ROW.match(l))
    for n, rel in missing:
        print("state.md:%d: %s does not exist" % (n, rel))
    if missing:
        return 2
    if a.check:
        for n, rel, stated, actual in stale:
            print("state.md:%d: %s says %s, stat says %s" % (n, rel, stated, actual))
        if stale:
            print("%d of %d rows disagree with stat; run: python3 scripts/make_state.py" % (len(stale), rows))
            return 1
        print("state.md: all %d time rows match stat" % rows)
        return 0
    if new != text:
        with open(path, "w", encoding="utf-8") as f:
            f.write(new)
    print("state.md: %d rows rewritten from stat (%d changed)" % (rows, len(stale)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
