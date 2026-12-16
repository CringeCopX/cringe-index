"""Deletion handling for X posts: remove dataset records whose post X no longer returns.

Policy: stored X content must be deleted when it is deleted, protected or withheld on X, within 24 hours of a request.
The bot re-reads the stored post ids with get_posts_by_ids (one read per 100 ids) and saves the responses; prune-x reads them.
"""
from __future__ import annotations

import json
import os
from datetime import timezone

from .build import iso, read_jsonl, write_csv, write_jsonl
from .xposts import XPostsError


def gone_ids(files) -> dict:
    """Post ids that a saved response reports as deleted, protected, suspended or withheld -> reason."""
    gone = {}
    for f in files:
        try:
            with open(f, encoding="utf-8") as fh:
                obj = json.load(fh)
        except (OSError, ValueError) as e:
            raise XPostsError("cannot read %s as JSON (%s)" % (f, type(e).__name__))
        if not isinstance(obj, dict):
            raise XPostsError("%s is not a JSON object" % f)
        for e in obj.get("errors") or []:
            if not isinstance(e, dict) or e.get("section") == "includes":
                continue  # a problem with a quoted or replied-to post says nothing about ours
            rid = str(e.get("resource_id") or e.get("value") or "")
            if rid.isdigit():
                gone[rid] = str(e.get("title") or e.get("type") or "error")[:60]
        users = {str(u.get("id")): u for u in (obj.get("includes") or {}).get("users") or [] if isinstance(u, dict)}
        for p in obj.get("data") or []:
            if not isinstance(p, dict) or not str(p.get("id", "")).isdigit():
                continue
            if (users.get(str(p.get("author_id"))) or {}).get("protected"):
                gone[str(p["id"])] = "protected"
            elif p.get("withheld"):
                gone[str(p["id"])] = "withheld"
    return gone


def _filter_files(folder, gone):
    n = 0
    if not os.path.isdir(folder):
        return n
    for name in sorted(os.listdir(folder)):
        if name.endswith(".jsonl"):
            path = os.path.join(folder, name)
            rows = read_jsonl(path)
            keep = [r for r in rows if r.get("post_id") not in gone]
            if len(keep) != len(rows):
                n += len(rows) - len(keep)
                write_jsonl(path, keep)
                write_csv(path[:-6] + ".csv", keep)
    return n


def prune(out_dir, gone, now) -> list:
    """Remove records for gone posts from incidents.* and daily/*. Returns [(post id, reason)] actually removed."""
    path = os.path.join(out_dir, "incidents.jsonl")
    rows = read_jsonl(path) if os.path.isfile(path) else []
    removed = [(r["post_id"], gone[r["post_id"]]) for r in rows if r.get("post_id") in gone]
    if not removed:
        return []
    keep = [r for r in rows if r.get("post_id") not in gone]
    write_jsonl(path, keep)
    write_csv(os.path.join(out_dir, "incidents.csv"), keep)
    _filter_files(os.path.join(out_dir, "daily"), gone)
    log = os.path.join(out_dir, "x-prune-log.tsv")
    new = not os.path.isfile(log)
    with open(log, "a", encoding="utf-8", newline="") as f:
        if new:
            f.write("time_utc\tpost_id\treason\n")
        for pid, why in removed:
            f.write("%s\t%s\t%s\n" % (iso(now.astimezone(timezone.utc)), pid, why.replace("\t", " ")))
    return removed
