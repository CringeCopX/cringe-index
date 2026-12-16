"""Bot mode: no API call. A Grok Bot agent reads a prompt file and writes a reply file; the code checks the reply.

prepare  selects items exactly like the API path and writes prompt.md, items.json and prepare.json to a work folder.
ingest   reads a reply JSON file (same shape the API path expects) and runs the same quote-lock and validation.

The reply gets no retry, because a saved file cannot be asked again. Rejected records are logged with their reason,
and you can write a corrected reply and run ingest again; records already in the dataset are skipped.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone

from . import __version__
from .build import build, iso, read_jsonl
from .collect import Item, collect, read_exclude_links
from .grok_client import ClientResult, Usage, SYSTEM_PROMPT, build_user_message
from .xposts import POST_LINK

PREPARE_FILES = ("prompt.md", "items.json", "prepare.json")
MAX_REPLY_BYTES = 1_000_000
DEFAULT_LABEL = "grok-bot"


class BotModeError(Exception):
    """Setup or integrity problem. The message says what to fix."""


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def item_to_dict(i: Item) -> dict:
    return {"id": i.id, "title": i.title, "summary": i.summary, "link": i.link, "source_name": i.source_name,
            "source_domain": i.source_domain, "published": iso(i.published), "feed": i.feed,
            "source_count": i.source_count, "score": i.score, "terms": i.terms}


def item_from_dict(d: dict) -> Item:
    try:
        return Item(id=d["id"], title=d["title"], summary=d["summary"], link=d["link"], source_name=d["source_name"],
                    source_domain=d["source_domain"], published=datetime.fromisoformat(d["published"].replace("Z", "+00:00")),
                    feed=d["feed"], source_count=int(d["source_count"]), score=float(d.get("score", 0)), terms=str(d.get("terms", "unclear")))
    except (KeyError, TypeError, ValueError) as e:
        raise BotModeError("items.json has a bad entry (%s)" % type(e).__name__)


def build_prompt(items, now: datetime, work_name: str) -> str:
    example = ('{"incidents": [{"item_id": "<copy from the item>", "brand": "<name as written in the item>", '
               '"incident_type": "apology", "brand_response": "unknown", "cringe_score": 3, '
               '"evidence_quote": "<8 to 160 characters copied word for word from that item>"}]}')
    return "\n".join([
        "# Cringe Index: extraction prompt for a bot",
        "",
        "Prepared %s UTC. %d items. This file is self-contained." % (now.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M"), len(items)),
        "",
        "## How to answer",
        "",
        "1. Read the instructions and the items below. Use only this text. Do not search, open links or use memory.",
        "2. Write your reply as valid JSON, and nothing else, to reply.json in this work folder (%s)." % work_name,
        "3. Every evidence_quote must be copied word for word from the headline or the summary of the item named by its item_id. Same capital letters, same punctuation. Do not copy from another item.",
        "4. Do not edit prompt.md, items.json or prepare.json. The ingest step compares items.json with its saved hash and refuses a changed file.",
        "5. A record that fails the quote check is dropped. Leave an item out when no exact quote supports an incident. Zero records is a valid reply.",
        "",
        "Reply shape, one record per incident:",
        "",
        "```",
        example,
        "```",
        "",
        "## Instructions",
        "",
        SYSTEM_PROMPT,
        "",
        "## Items",
        "",
        build_user_message(items),
        "",
    ])


def write_prepare(work, sel, now, hours, max_items, seen_count, exclude_count) -> dict:
    os.makedirs(work, exist_ok=True)
    stale = os.path.join(work, "ingest.json")
    if os.path.exists(stale):
        os.remove(stale)
    items_path = os.path.join(work, "items.json")
    with open(items_path, "w", encoding="utf-8") as f:
        json.dump([item_to_dict(i) for i in sel.items], f, ensure_ascii=False, indent=1)
        f.write("\n")
    prompt_path = os.path.join(work, "prompt.md")
    if sel.items:
        with open(prompt_path, "w", encoding="utf-8") as f:
            f.write(build_prompt(sel.items, now, os.path.basename(os.path.abspath(work))))
    elif os.path.exists(prompt_path):
        os.remove(prompt_path)
    meta = {
        "tool": "cringe-index " + __version__,
        "status": "ready" if sel.items else "no_items",
        "now": iso(now),
        "hours": hours,
        "max_items": max_items,
        "items": len(sel.items),
        "items_read": sel.items_read,
        "items_by_terms": {t: sum(1 for i in sel.items if i.terms == t) for t in ("ok", "unclear", "personal")},
        "counts": sel.counts,
        "feeds_ok": sel.feeds_ok,
        "feeds_failed": [list(x) for x in sel.feeds_failed],
        "links_already_in_dataset_checked": seen_count,
        "links_in_exclude_files": exclude_count,
        "pre_drops": [[d[0], "" if POST_LINK.match(d[0]) else d[1], d[2]] for d in sel.drops],  # no X post text in saved files
        "items_sha256": sha256_file(items_path),
        "prompt_sha256": sha256_file(prompt_path) if sel.items else None,
    }
    with open(os.path.join(work, "prepare.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return meta


def seen_links(dataset_dir) -> set:
    return {r["source_link"] for r in read_jsonl(os.path.join(dataset_dir, "incidents.jsonl"))}


def read_work(work):
    """Return (meta, items). Refuses a work folder whose items.json changed after prepare."""
    meta_path = os.path.join(work, "prepare.json")
    items_path = os.path.join(work, "items.json")
    if not os.path.isfile(meta_path) or not os.path.isfile(items_path):
        raise BotModeError("work folder %s has no prepare.json and items.json. Run prepare first." % work)
    try:
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
        with open(items_path, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        raise BotModeError("prepare.json or items.json in %s is not readable JSON. Run prepare again." % work)
    if sha256_file(items_path) != meta.get("items_sha256"):
        raise BotModeError("items.json changed after prepare (its hash differs from prepare.json). "
                           "Nothing was ingested. Run prepare again to get a fresh work folder.")
    if not isinstance(raw, list):
        raise BotModeError("items.json must hold a list")
    return meta, [item_from_dict(d) for d in raw]


class ReplyClient:
    """Hands the saved reply text to the pipeline once. It never calls anything."""

    def __init__(self, text: str, label: str = DEFAULT_LABEL):
        self.text, self.model, self.calls = text, label, 0

    def extract(self, items, feedback=None) -> ClientResult:
        self.calls += 1
        return ClientResult(self.text, Usage())


def read_reply(path) -> str:
    try:
        if os.path.getsize(path) > MAX_REPLY_BYTES:
            raise BotModeError("reply file is larger than %d bytes" % MAX_REPLY_BYTES)
        with open(path, "rb") as f:
            return f.read().decode("utf-8", "replace")
    except OSError as e:
        raise BotModeError("cannot read the reply file %s: %s" % (path, e.strerror or type(e).__name__))


def ingest(work, reply_path, out_dir, filters, now=None, label=DEFAULT_LABEL):
    """Run the unchanged quote-lock pipeline on a reply file. Returns (BuildResult, summary dict)."""
    meta, items = read_work(work)
    if now is None:
        now = datetime.fromisoformat(meta["now"].replace("Z", "+00:00"))
    text, reply_sha = "", None
    if items:
        if not reply_path:
            raise BotModeError("--reply FILE is required: this work folder has %d items" % len(items))
        text = read_reply(reply_path)
        reply_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    client = ReplyClient(text, label)
    res = build(items, client, filters, out_dir, now, [tuple(d) for d in meta["pre_drops"]], retry=False)
    summary = {
        "status": res.status,
        "message": res.message,
        "items_prepared": len(items),
        "accepted": res.accepted,
        "dropped_after_reply": res.rejected,
        "new_in_dataset": len(res.new_records),
        "already_in_dataset": res.already_in_dataset,
        "dropped_before_reply": {k: v for k, v in meta["counts"].items() if v and k not in ("stories", "over_max", "merged_duplicates", "too_old", "no_fail_keyword", "no_context")},
        "merged_duplicates": meta["counts"].get("merged_duplicates", 0),
        "items_read": meta["items_read"],
        "model_label": label,
        "reply_sha256": reply_sha,
        "now": iso(now),
    }
    with open(os.path.join(work, "ingest.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return res, summary


def prepare_selection(work, dataset_dir, filters, feeds, now, hours, max_items, offline_dir=None, exclude_files=(), fetcher=None) -> dict:
    """Select items exactly like the API path, skip links already in the dataset, write the work folder."""
    exclude = read_exclude_links(list(exclude_files))
    seen = seen_links(dataset_dir)
    sel = collect(feeds, filters, now, hours, offline_dir, exclude, max_items, fetcher, seen_links=seen)
    return write_prepare(work, sel, now, hours, max_items, len(seen), len(exclude))
