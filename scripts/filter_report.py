#!/usr/bin/env python3
"""Show what the blunder filter keeps and drops on saved feeds, with and without our extra keywords.

  python3 scripts/filter_report.py --offline DIR [--feeds FILE] --hours 48 --now 2026-12-15T22:40:00Z [--show]

Prints counts per reason. With --show it also prints the title of every item whose fate changes. That reads real
feed text, so run it on your own machine and keep the output out of the repo."""
import argparse
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cringe_index.collect import Filters, collect, load_feeds  # noqa: E402

REASONS = ("no_fail_keyword", "no_context", "off_topic", "tragedy", "minors", "betting", "crypto", "instruction_like", "too_old", "no_date")


def run(feeds, off, hours, now, extras):
    trace = []
    sel = collect(feeds, Filters(extras=extras), now, hours, off, None, 50, None, None, trace)
    return sel, {label: (reason, title) for reason, title, label, _f in trace}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--offline", required=True)
    ap.add_argument("--feeds")
    ap.add_argument("--hours", type=float, default=168)
    ap.add_argument("--now", required=True)
    ap.add_argument("--show", action="store_true")
    a = ap.parse_args(argv)
    now = datetime.fromisoformat(a.now.replace("Z", "+00:00")).astimezone(timezone.utc)
    feeds = load_feeds(a.feeds, True, True) if a.feeds else load_feeds(None, True, True)
    before, tb = run(feeds, a.offline, a.hours, now, False)
    after, ta = run(feeds, a.offline, a.hours, now, True)
    print("items seen: %d" % len(ta))
    print("%-18s %8s %8s" % ("reason", "before", "after"))
    for r in ("kept",) + REASONS:
        n0 = sum(1 for v in tb.values() if v[0] == r)
        n1 = sum(1 for v in ta.values() if v[0] == r)
        if n0 or n1:
            print("%-18s %8d %8d" % (r, n0, n1))
    print("%-18s %8d %8d" % ("stories", before.counts["stories"], after.counts["stories"]))
    print("%-18s %8d %8d" % ("selected", len(before.items), len(after.items)))
    if a.show:
        for label, (r1, title) in ta.items():
            r0 = tb[label][0]
            if r0 != r1:
                print("  %s -> %s | %s" % (r0, r1, title[:100].replace("\n", " ")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
