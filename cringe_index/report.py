"""Weekly report: counts by incident type and brand response, from the dataset file."""
from __future__ import annotations

import os
from collections import Counter
from datetime import datetime, timezone

from .build import read_jsonl


def week_label(dt: datetime) -> str:
    y, w, _ = dt.astimezone(timezone.utc).isocalendar()
    return "%d-W%02d" % (y, w)


def build_report(out_dir, now: datetime, week=None) -> str:
    week = week or week_label(now)
    rows = []
    for r in read_jsonl(os.path.join(out_dir, "incidents.jsonl")):
        d = datetime.strptime(r["collected_date"], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        if week_label(d) == week:
            rows.append(r)
    lines = ["# Cringe Index report, %s" % week, "", "Incidents collected: %d" % len(rows), ""]
    if not rows:
        lines.append("No incidents were collected this week.")
        return "\n".join(lines) + "\n"
    avg = sum(r["cringe_score"] for r in rows) / len(rows)
    lines += ["Average cringe score: %.1f" % avg, "Single-source records: %d" % sum(1 for r in rows if r["single_source"]),
              "Reviewed by a person: %d" % sum(1 for r in rows if r["reviewed"]), ""]
    for title, key in (("By incident type", "incident_type"), ("By brand response", "brand_response")):
        lines += ["## " + title, "", "| value | count |", "|---|---|"]
        for k, n in sorted(Counter(r[key] for r in rows).items(), key=lambda kv: (-kv[1], kv[0])):
            lines.append("| %s | %d |" % (k, n))
        lines.append("")
    lines += ["## Highest cringe scores", ""]
    for r in sorted(rows, key=lambda r: (-r["cringe_score"], r["brand"]))[:5]:
        if r.get("feed_terms") == "ids_only":  # X: ids and our own fields only, no post text (docs/x-source.md)
            lines.append("- %d, %s (%s)" % (r["cringe_score"], r["brand"], r["source_link"]))
        else:
            lines.append('- %d, %s: "%s" (%s, %s)' % (r["cringe_score"], r["brand"], r["evidence_quote"], r["source_name"], r["source_link"]))
    lines.append("")
    return "\n".join(lines)
