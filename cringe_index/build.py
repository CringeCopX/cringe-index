"""Turn selected feed items into dataset records: ask the client, quote-lock every record, write the files."""
from __future__ import annotations

import csv
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import quotelock
from .collect import item_id
from .grok_client import ClientError, MODEL, Usage
from .schema import RECORD_FIELDS, SCHEMA_VERSION, BatchError, SchemaError, parse_batch, parse_extraction

LOG_FIELDS = ("time_utc", "item_id", "link", "stage", "decision", "reason")


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _cell(s, limit=160) -> str:
    return re.sub(r"[\t\r\n]+", " ", str(s))[:limit]


class DecisionLog:
    """One row per decision: what happened to which item, and why. Written as TSV."""

    def __init__(self, now: datetime):
        self.now = iso(now)
        self.rows = []

    def add(self, item, stage, decision, reason, item_id="", link=""):
        if item is not None:
            item_id, link = item.id, item.link
        self.rows.append((self.now, _cell(item_id, 40), _cell(link, 200), stage, decision, _cell(reason)))

    def write(self, path):
        new = not os.path.exists(path)
        with open(path, "a", encoding="utf-8", newline="") as f:
            if new:
                f.write("\t".join(LOG_FIELDS) + "\n")
            for r in self.rows:
                f.write("\t".join(r) + "\n")


@dataclass
class BuildResult:
    status: str = "ok"  # ok | no_items | model_failed
    message: str = ""
    new_records: list = field(default_factory=list)
    accepted: int = 0
    rejected: int = 0
    already_in_dataset: int = 0
    calls: int = 0
    usage: Usage = field(default_factory=Usage)


X_POST_LINK = re.compile(r"^https://x\.com/i/status/(\d+)$")


def post_id(link: str) -> str:
    """The X post id when the link is an X post link made by collect-x, else empty."""
    m = X_POST_LINK.match(link or "")
    return m.group(1) if m else ""


def _record(item, ex, quote_field, now, model) -> dict:
    return {
        "id": item.id,
        "collected_date": now.astimezone(timezone.utc).strftime("%Y-%m-%d"),
        "published": iso(item.published),
        "brand": ex.brand,
        "incident_type": ex.incident_type,
        "brand_response": ex.brand_response,
        "cringe_score": ex.cringe_score,
        "evidence_quote": quotelock.normalize(ex.evidence_quote),
        "quote_field": quote_field,
        "source_name": item.source_name,
        "source_link": item.link,
        "source_domain": item.source_domain,
        "feed_terms": item.terms,
        "post_id": post_id(item.link),
        "source_count": item.source_count,
        "single_source": item.single_source,
        "reviewed": False,
        "model": model,
        "schema_version": SCHEMA_VERSION,
    }


def _ask(client, items, feedback, log, result, stage):
    """One client call. Returns a list of raw records, or None when the reply is unusable."""
    try:
        res = client.extract(items, feedback)
    except ClientError as e:
        log.add(None, stage, "error", "client_error: " + str(e), item_id="*")
        result.message = "the Grok call failed: %s" % e
        return None, True
    result.calls += 1
    result.usage.add(res.usage)
    try:
        return parse_batch(res.text), False
    except BatchError as e:
        log.add(None, stage, "reject", "malformed_reply: %s" % e, item_id="*")
        return None, False


def _process(raw_records, by_id, accepted, filters, log, now, model, stage, allowed=None):
    """Check each raw record. Returns {item_id: reason} for records that may be retried."""
    failed = {}
    for rec in raw_records:
        iid = rec.get("item_id") if isinstance(rec, dict) else None
        if allowed is not None and iid not in allowed:
            continue
        if not isinstance(iid, str) or iid not in by_id:
            log.add(None, stage, "drop", "unknown_item_id: %s" % _cell(iid, 40), item_id="?")
            continue
        item = by_id[iid]
        if iid in accepted:
            log.add(item, stage, "drop", "second_record_for_same_item")
            continue
        try:
            ex = parse_extraction(rec)
        except SchemaError as e:
            failed[iid] = "schema: %s" % e
            log.add(item, stage, "reject", failed[iid])
            continue
        ok, reason, qfield = quotelock.check(ex.evidence_quote, ex.brand, item.title, item.summary)
        if not ok:
            failed[iid] = reason
            log.add(item, stage, "reject", reason)
            continue
        bad = filters.unsafe(ex.brand + " " + ex.evidence_quote + " " + item.title + " " + item.summary)
        if bad:
            log.add(item, stage, "drop", "unsafe_%s" % bad)
            continue
        accepted[iid] = _record(item, ex, qfield, now, model)
        log.add(item, stage, "accept", "quote_locked_in_" + qfield)
    return failed


def extract_records(items, client, filters, log, now, result: BuildResult, model=MODEL, retry=True) -> dict:
    """Ask once, retry the rejected items once (unless retry is False), return {item_id: record}."""
    by_id = {i.id: i for i in items}
    accepted = {}
    raw, hard_error = _ask(client, items, None, log, result, "extract")
    if raw is None and not hard_error and retry:
        raw, hard_error = _ask(client, items, {"*": "your last reply was not valid JSON; return only the JSON object"}, log, result, "extract_retry")
    if raw is None:
        result.status = "model_failed"
        result.message = result.message or ("the model reply was not usable JSON twice in a row" if retry else "the reply was not usable JSON")
        return accepted
    failed = _process(raw, by_id, accepted, filters, log, now, model, "quote_lock")
    if failed and retry:
        retry_items = [by_id[i] for i in failed]
        raw2, hard_error = _ask(client, retry_items, failed, log, result, "retry")
        if raw2 is not None:
            failed2 = _process(raw2, by_id, accepted, filters, log, now, model, "quote_lock_retry", allowed=set(failed))
        else:
            failed2 = {}
        for iid, reason in failed.items():
            if iid not in accepted:
                log.add(by_id[iid], "final", "drop", "rejected_after_retry: %s" % failed2.get(iid, reason))
    elif failed:
        for iid, reason in failed.items():
            log.add(by_id[iid], "final", "drop", "rejected: %s" % reason)
    seen = set(accepted) | set(failed)
    for item in items:
        if item.id not in seen:
            log.add(item, "extract", "skip", "model returned no incident for this item")
    return accepted


def _sanitize_csv(v):
    s = str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def write_csv(path, rows):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(RECORD_FIELDS)
        for r in rows:
            w.writerow([_sanitize_csv(str(r[k]).lower() if isinstance(r[k], bool) else r[k]) for k in RECORD_FIELDS])
    os.replace(tmp, path)


def write_jsonl(path, rows):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        for r in rows:
            f.write(json.dumps({k: r[k] for k in RECORD_FIELDS}, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def read_jsonl(path):
    rows = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rows.append(json.loads(line))
    return rows


def write_dataset(out_dir, new_records, now, log, result: BuildResult):
    """Append new records to incidents.jsonl (keyed by id), then rewrite the CSV and the day's files."""
    os.makedirs(os.path.join(out_dir, "daily"), exist_ok=True)
    path = os.path.join(out_dir, "incidents.jsonl")
    rows = read_jsonl(path)
    have = {r["id"] for r in rows}
    for r in new_records:
        if r["id"] in have:
            result.already_in_dataset += 1
            log.add(None, "dataset", "skip", "already_in_dataset", item_id=r["id"], link=r["source_link"])
            continue
        rows.append(r)
        result.new_records.append(r)
    write_jsonl(path, rows)
    write_csv(os.path.join(out_dir, "incidents.csv"), rows)
    day = now.astimezone(timezone.utc).strftime("%Y-%m-%d")
    todays = [r for r in rows if r["collected_date"] == day]
    write_jsonl(os.path.join(out_dir, "daily", day + ".jsonl"), todays)
    write_csv(os.path.join(out_dir, "daily", day + ".csv"), todays)
    return rows


def build(items, client, filters, out_dir, now, pre_drops=(), retry=True) -> BuildResult:
    """pre_drops: (link, title, reason) rows for items removed before the model call; they go in the log.
    retry=False is for bot mode, where the reply is a saved file and cannot be asked again."""
    model = getattr(client, "model", MODEL)
    result = BuildResult()
    log = DecisionLog(now)
    for link, title, reason in pre_drops:
        log.add(None, "collect", "drop", reason, item_id=item_id(link), link=link)
    os.makedirs(out_dir, exist_ok=True)
    if not items:
        result.status = "no_items"
        result.message = "0 items qualified in the window. That is a normal answer; nothing was sent to the model."
    else:
        accepted = extract_records(items, client, filters, log, now, result, model, retry)
        result.accepted = len(accepted)
        result.rejected = len({r[1] for r in log.rows if r[4] == "drop" and r[3] != "collect"})
        if result.status != "model_failed":
            order = {i.id: n for n, i in enumerate(items)}
            write_dataset(out_dir, [accepted[k] for k in sorted(accepted, key=order.get)], now, log, result)
    if result.status == "no_items":
        write_dataset(out_dir, [], now, log, result)
    log.write(os.path.join(out_dir, "decisions.tsv"))
    return result
