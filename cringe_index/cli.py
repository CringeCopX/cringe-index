"""Command line: python -m cringe_index run | report"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone

from . import __version__, xposts
from .xcompliance import gone_ids, prune
from .build import build, read_jsonl, write_csv, write_jsonl
from .botmode import BotModeError, DEFAULT_LABEL, ingest as bot_ingest, prepare_selection
from .collect import CollectError, Filters, collect, load_feeds, read_exclude_links
from .grok_client import ClientError, GrokClient, MissingKeyError, MockClient, SdkMissingError
from .report import build_report


def parse_now(s):
    if not s:
        return datetime.now(timezone.utc)
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        raise SystemExit("error: --now must look like 2026-12-15T09:00:00Z")
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def make_parser():
    ap = argparse.ArgumentParser(prog="cringe_index", description="Build the daily Cringe Index dataset of brand blunders.")
    ap.add_argument("--version", action="version", version="cringe-index " + __version__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="read feeds, extract records with Grok, quote-lock them, write the dataset")
    r.add_argument("--out", default="data", help="folder for incidents.jsonl, incidents.csv, daily/ and decisions.tsv (default: data)")
    r.add_argument("--offline", metavar="DIR", help="read saved feeds <DIR>/<feed id>.xml instead of the network")
    r.add_argument("--mock", metavar="FILE", help="use a saved model reply instead of calling Grok (no key needed)")
    r.add_argument("--feeds", help="a feeds.json file (default: the built-in feeds, OK tier only)")
    r.add_argument("--include-unclear", action="store_true", help="also read feeds whose terms are unclear (records are tagged and kept out of export-public)")
    r.add_argument("--include-personal-use", action="store_true", help="also read feeds whose terms say personal use only (records are tagged and kept out of export-public)")
    r.add_argument("--exclude-links", action="append", default=[], metavar="FILE", help="a file of links to skip (repeatable)")
    r.add_argument("--max", type=int, default=12, help="most items to send to the model per run (default 12)")
    r.add_argument("--hours", type=float, default=36, help="only items published in the last N hours (default 36)")
    r.add_argument("--now", help="fix the clock, e.g. 2026-12-15T09:00:00Z (for repeatable runs)")
    b = sub.add_parser("prepare", help="bot mode: select items and write prompt.md and items.json to a work folder (no key, no model call)")
    b.add_argument("--work", required=True, metavar="DIR", help="work folder for prompt.md, items.json and prepare.json")
    b.add_argument("--dataset", default="data", metavar="DIR", help="dataset folder; links already in its incidents.jsonl are skipped (default: data)")
    b.add_argument("--offline", metavar="DIR", help="read saved feeds <DIR>/<feed id>.xml instead of the network")
    b.add_argument("--feeds", help="a feeds.json file (default: the built-in feeds, OK tier only)")
    b.add_argument("--include-unclear", action="store_true", help="also read feeds whose terms are unclear (records are tagged and kept out of export-public)")
    b.add_argument("--include-personal-use", action="store_true", help="also read feeds whose terms say personal use only (records are tagged and kept out of export-public)")
    b.add_argument("--exclude-links", action="append", default=[], metavar="FILE", help="a file of links to skip (repeatable)")
    b.add_argument("--max", type=int, default=12, help="most items to put in the prompt (default 12)")
    b.add_argument("--hours", type=float, default=36, help="only items published in the last N hours (default 36)")
    b.add_argument("--now", help="fix the clock, e.g. 2026-12-15T09:00:00Z")
    g = sub.add_parser("ingest", help="bot mode: quote-lock a reply JSON file and write the dataset")
    g.add_argument("--work", required=True, metavar="DIR", help="the work folder written by prepare")
    g.add_argument("--reply", metavar="FILE", help='the reply JSON file, shape {"incidents": [...]}')
    g.add_argument("--out", default="data", help="dataset folder (default: data)")
    g.add_argument("--model-label", default=DEFAULT_LABEL, help="value for the model field of new records (default: %s)" % DEFAULT_LABEL)
    g.add_argument("--now", help="fix the clock (default: the time prepare used)")
    cx = sub.add_parser("collect-x", help="bot mode for X: turn saved X search responses into a folder that prepare can read")
    cx.add_argument("--in", dest="inputs", nargs="+", required=True, metavar="PATH", help="saved X JSON responses, or folders of them")
    cx.add_argument("--out", required=True, metavar="DIR", help="folder to write x-posts.xml, feeds.json and collect-x.json")
    cx.add_argument("--now", help="fix the clock, e.g. 2026-12-15T09:00:00Z")
    cx.add_argument("--exclude-users", nargs="+", default=[], metavar="NAME", help="skip posts by these accounts (for example your own)")
    px = sub.add_parser("prune-x", help="delete dataset records for X posts that X reports as deleted, protected or withheld")
    px.add_argument("--out", default="data", help="dataset folder (default: data)")
    px.add_argument("--posts", nargs="+", required=True, metavar="FILE", help="saved get_posts_by_ids responses")
    px.add_argument("--now", help="fix the clock")
    x = sub.add_parser("export-public", help="copy only records from OK-terms feeds into a folder you can publish")
    x.add_argument("--out", default="data", help="dataset folder to read (default: data)")
    x.add_argument("--dest", default="public", help="folder to write incidents.jsonl and incidents.csv (default: public)")
    p = sub.add_parser("report", help="write a weekly report from the dataset")
    p.add_argument("--out", default="data")
    p.add_argument("--week", help="ISO week like 2026-W51 (default: the current week)")
    p.add_argument("--now", help="fix the clock")
    return ap


def cmd_run(a) -> int:
    if a.max < 1 or a.max > 50:
        print("error: --max must be between 1 and 50", file=sys.stderr)
        return 2
    if a.hours <= 0 or a.hours > 720:
        print("error: --hours must be between 0 and 720", file=sys.stderr)
        return 2
    try:
        client = MockClient.from_file(a.mock) if a.mock else GrokClient()
    except MissingKeyError as e:
        print("error: " + str(e), file=sys.stderr)
        return 2
    except ClientError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    if a.offline and not os.path.isdir(a.offline):
        print("error: --offline folder not found: %s" % a.offline, file=sys.stderr)
        return 2
    now = parse_now(a.now)
    try:
        filters = Filters()
        sel = collect(load_feeds(a.feeds, a.include_unclear, a.include_personal_use), filters, now, a.hours, a.offline, read_exclude_links(a.exclude_links), a.max)
    except CollectError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    tier_note(a)
    print("feeds: ok=%d failed=%d, items read=%d, selected for the model=%d" % (len(sel.feeds_ok), len(sel.feeds_failed), sel.items_read, len(sel.items)))
    for fid, err in sel.feeds_failed:
        print("  feed %s: %s" % (fid, err))
    if not sel.feeds_ok:
        print("error: no feed could be read, so there is nothing to build.", file=sys.stderr)
        return 3
    res = build(sel.items, client, filters, a.out, now, sel.drops)
    dropped = ", ".join("%s=%d" % (k, v) for k, v in sel.counts.items() if v and k in (
        "no_date", "off_topic", "tragedy", "minors", "betting", "crypto", "instruction_like", "excluded_link"))
    print("dropped before the model: " + (dropped or "none"))
    if res.status == "model_failed":
        print("error: " + res.message, file=sys.stderr)
        print("The dataset was not changed. Details: %s" % os.path.join(a.out, "decisions.tsv"), file=sys.stderr)
        return 3
    if res.status == "no_items":
        print(res.message)
        return 0
    print("model calls=%d, accepted=%d, dropped=%d, new in dataset=%d" % (res.calls, res.accepted, res.rejected, len(res.new_records)))
    if res.usage.input_tokens or res.usage.output_tokens:
        print("tokens: input=%d output=%d reasoning=%d, about $%.4f" % (res.usage.input_tokens, res.usage.output_tokens, res.usage.reasoning_tokens, res.usage.cost_usd))
    print("wrote %s, %s, daily/ and decisions.tsv" % (os.path.join(a.out, "incidents.jsonl"), os.path.join(a.out, "incidents.csv")))
    return 0


def cmd_prepare(a) -> int:
    if a.max < 1 or a.max > 50:
        print("error: --max must be between 1 and 50", file=sys.stderr)
        return 2
    if a.hours <= 0 or a.hours > 720:
        print("error: --hours must be between 0 and 720", file=sys.stderr)
        return 2
    if a.offline and not os.path.isdir(a.offline):
        print("error: --offline folder not found: %s" % a.offline, file=sys.stderr)
        return 2
    try:
        meta = prepare_selection(a.work, a.dataset, Filters(), load_feeds(a.feeds, a.include_unclear, a.include_personal_use), parse_now(a.now), a.hours, a.max,
                                 a.offline, a.exclude_links)
    except (CollectError, BotModeError) as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    tier_note(a)
    print("feeds: ok=%d failed=%d, items read=%d, selected=%d" % (len(meta["feeds_ok"]), len(meta["feeds_failed"]), meta["items_read"], meta["items"]))
    for fid, err in meta["feeds_failed"]:
        print("  feed %s: %s" % (fid, err))
    if not meta["feeds_ok"]:
        print("error: no feed could be read, so there is nothing to prepare.", file=sys.stderr)
        return 3
    dropped = ", ".join("%s=%d" % (k, v) for k, v in meta["counts"].items() if v and k in (
        "no_date", "off_topic", "tragedy", "minors", "betting", "crypto", "instruction_like", "excluded_link", "already_in_dataset"))
    print("dropped before the prompt: " + (dropped or "none"))
    if meta["status"] == "no_items":
        print("0 items qualified. That is a normal answer. Run ingest without --reply to log the day, or skip it.")
        return 0
    print("wrote %s, %s, %s" % tuple(os.path.join(a.work, f) for f in ("prompt.md", "items.json", "prepare.json")))
    print("next: follow prompt.md, write %s, then run ingest" % os.path.join(a.work, "reply.json"))
    return 0


def cmd_ingest(a) -> int:
    try:
        res, summary = bot_ingest(a.work, a.reply, a.out, Filters(), parse_now(a.now) if a.now else None, a.model_label)
    except BotModeError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    if res.status == "model_failed":
        print("error: " + res.message, file=sys.stderr)
        print("The dataset was not changed. Details: %s" % os.path.join(a.out, "decisions.tsv"), file=sys.stderr)
        return 3
    if res.status == "no_items":
        print(res.message)
        return 0
    print("accepted=%d, dropped after the reply=%d, new in dataset=%d, already in dataset=%d" % (
        summary["accepted"], summary["dropped_after_reply"], summary["new_in_dataset"], summary["already_in_dataset"]))
    print("wrote %s, %s, daily/, decisions.tsv and %s" % (os.path.join(a.out, "incidents.jsonl"), os.path.join(a.out, "incidents.csv"), os.path.join(a.work, "ingest.json")))
    return 0


def tier_note(a) -> None:
    if a.include_unclear or a.include_personal_use:
        print("note: records from non-OK feeds are tagged feed_terms=unclear or personal and are left out of export-public. See docs/feeds.md.")


def cmd_export_public(a) -> int:
    src = os.path.join(a.out, "incidents.jsonl")
    if not os.path.isfile(src):
        print("error: no dataset found at %s" % src, file=sys.stderr)
        return 2
    rows = read_jsonl(src)
    keep = []
    stripped = 0
    for r in rows:
        if r.get("feed_terms") == "ok":
            keep.append(r)
        elif r.get("feed_terms") == "ids_only":
            keep.append(dict(r, evidence_quote="", quote_field=""))  # X: post ids and our own fields only
            stripped += 1
    os.makedirs(a.dest, exist_ok=True)
    write_jsonl(os.path.join(a.dest, "incidents.jsonl"), keep)
    write_csv(os.path.join(a.dest, "incidents.csv"), keep)
    print("exported %d of %d records to %s (%d X records without the quote)" % (len(keep), len(rows), a.dest, stripped))
    return 0


def cmd_collect_x(a) -> int:
    try:
        files = xposts.read_files(a.inputs)
        posts, users, digests = xposts.load(files)
    except xposts.XPostsError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    now = parse_now(a.now)
    items, drops, counts = xposts.convert(posts, users, Filters(), now, a.exclude_users)
    rep = xposts.write_folder(a.out, items, drops, counts, digests, now, len(posts))
    dropped = ", ".join("%s=%d" % (k, v) for k, v in counts.items() if v)
    print("files=%d, posts read=%d, usable=%d (%d clipped at %d characters)" % (len(files), len(posts), len(items), rep["clipped"], xposts.MAX_TEXT))
    print("dropped: " + (dropped or "none"))
    print("wrote %s, %s, %s" % tuple(os.path.join(a.out, n) for n in (xposts.FEED_ID + ".xml", "feeds.json", "collect-x.json")))
    print("next: prepare --offline %s --feeds %s --work RUN --dataset data" % (a.out, os.path.join(a.out, "feeds.json")))
    return 0


def cmd_prune_x(a) -> int:
    try:
        gone = gone_ids(a.posts)
    except xposts.XPostsError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    removed = prune(a.out, gone, parse_now(a.now))
    print("posts reported gone=%d, records removed=%d" % (len(gone), len(removed)))
    for pid, why in removed:
        print("  removed post %s (%s)" % (pid, why))
    return 0


def cmd_report(a) -> int:
    text = build_report(a.out, parse_now(a.now), a.week)
    os.makedirs(os.path.join(a.out, "reports"), exist_ok=True)
    week = a.week or text.splitlines()[0].rsplit(" ", 1)[-1]
    path = os.path.join(a.out, "reports", week + ".md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print("wrote " + path)
    return 0


def main(argv=None) -> int:
    a = make_parser().parse_args(argv)
    try:
        return {"run": cmd_run, "prepare": cmd_prepare, "ingest": cmd_ingest, "export-public": cmd_export_public, "collect-x": cmd_collect_x, "prune-x": cmd_prune_x, "report": cmd_report}[a.cmd](a)
    except SdkMissingError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
