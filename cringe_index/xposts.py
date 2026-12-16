"""Turn saved X API search responses into a folder that prepare can read offline.

The bot saves each X read (search_posts_all) as a JSON file. collect-x keeps the usable original posts, drops the rest
with a reason, and writes x-posts.xml (an RSS file whose item text is the full post text), feeds.json and collect-x.json.
Then: prepare --offline FOLDER --feeds FOLDER/feeds.json. Standard library only.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from email.utils import format_datetime
from xml.sax.saxutils import escape

from . import radar

MAX_TEXT = 2000  # characters of post text kept per item
LINK_BASE = "https://x.com/i/status/"
POST_LINK = re.compile(r"^https://x\.com/i/status/(\d+)$")
FEED_ID = "x-posts"
DROP_REASONS = ("no_id", "no_text", "no_date", "protected_author", "withheld", "repost", "reply", "not_english", "duplicate",
                "instruction_like", "excluded_user")


class XPostsError(Exception):
    """A saved X response could not be read."""


def post_text(p: dict) -> str:
    """The whole text: note_tweet or note_post when present (long posts), else text."""
    for k in ("note_tweet", "note_post"):
        n = p.get(k)
        if isinstance(n, dict) and isinstance(n.get("text"), str) and n["text"].strip():
            return n["text"]
    t = p.get("text")
    return t if isinstance(t, str) else ""


def parse_time(s):
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def read_files(paths):
    """Expand folders to their *.json files. Returns the file list."""
    files = []
    for p in paths:
        if os.path.isdir(p):
            files += sorted(os.path.join(p, n) for n in os.listdir(p) if n.endswith(".json"))
        elif os.path.isfile(p):
            files.append(p)
        else:
            raise XPostsError("not found: %s" % p)
    if not files:
        raise XPostsError("no .json files to read")
    return files


def load(files):
    """Return (posts in file order, users by id, input digests)."""
    posts, users, digests = [], {}, []
    for f in files:
        try:
            raw = open(f, "rb").read()
            obj = json.loads(raw.decode("utf-8"))
        except (OSError, ValueError) as e:
            raise XPostsError("cannot read %s as JSON (%s)" % (f, type(e).__name__))
        if not isinstance(obj, dict):
            raise XPostsError("%s is not a JSON object" % f)
        digests.append({"file": os.path.basename(f), "sha256": hashlib.sha256(raw).hexdigest()})
        for u in (obj.get("includes") or {}).get("users") or []:
            if isinstance(u, dict) and u.get("id"):
                users[str(u["id"])] = u
        for p in obj.get("data") or []:
            if isinstance(p, dict):
                posts.append(p)
    return posts, users, digests


def convert(posts, users, filters, now, exclude_users=()):
    """Return (items, drops, counts). item = dict(id, text, link, published, clipped). drops = [(post id, reason)]."""
    items, drops, seen = [], [], set()
    skip_users = {u.lstrip("@").lower() for u in exclude_users}
    counts = {r: 0 for r in DROP_REASONS}
    counts["unsafe"] = 0

    def drop(pid, reason):
        counts[reason] = counts.get(reason, 0) + 1
        drops.append((pid, reason))

    for p in posts:
        pid = str(p.get("id", "")).strip()
        if not pid.isdigit():
            drop(pid or "?", "no_id")
            continue
        if pid in seen:
            drop(pid, "duplicate")
            continue
        seen.add(pid)
        text = re.sub(r"\s+", " ", post_text(p)).strip()
        if not text:
            drop(pid, "no_text")
            continue
        when = parse_time(p.get("created_at"))
        if when is None or when > now:
            drop(pid, "no_date")
            continue
        author = users.get(str(p.get("author_id", "")))
        if author and str(author.get("username", "")).lower() in skip_users:
            drop(pid, "excluded_user")
            continue
        if author and author.get("protected"):
            drop(pid, "protected_author")
            continue
        if p.get("withheld"):
            drop(pid, "withheld")
            continue
        refs = {r.get("type") for r in (p.get("referenced_tweets") or p.get("referenced_posts") or []) if isinstance(r, dict)}
        if "retweeted" in refs or text.startswith("RT @"):
            drop(pid, "repost")
            continue
        if "replied_to" in refs:
            drop(pid, "reply")
            continue
        if p.get("lang") != "en":
            drop(pid, "not_english")
            continue
        if radar.hits(filters.inject, radar.norm(text)):
            drop(pid, "instruction_like")
            continue
        bad = filters.unsafe(text)
        if bad:
            counts["unsafe"] += 1
            drops.append((pid, bad))
            continue
        clipped = len(text) > MAX_TEXT
        items.append({"id": pid, "text": text[:MAX_TEXT], "link": LINK_BASE + pid, "published": when, "clipped": clipped})
    return items, drops, counts


def to_rss(items) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<rss version="2.0"><channel><title>X posts (saved search results)</title>',
           "<link>https://x.com/</link><description>Generated by cringe-index collect-x</description>"]
    for i in sorted(items, key=lambda x: x["id"]):
        out.append("<item><title>%s</title><link>%s</link><guid>%s</guid><pubDate>%s</pubDate></item>" % (
            escape(i["text"]), i["link"], i["link"], format_datetime(i["published"].astimezone(timezone.utc))))
    out.append("</channel></rss>")
    return "\n".join(out) + "\n"


def feeds_entry() -> dict:
    return {"id": FEED_ID, "name": "X", "type": "general", "url": "https://x.com/", "tier": "ids_only",
            "terms": "x-developer-policy.md", "note": "X posts: only post ids may be published (docs/x-source.md)"}


def write_folder(out, items, drops, counts, digests, now, posts_in) -> dict:
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, FEED_ID + ".xml"), "w", encoding="utf-8") as f:
        f.write(to_rss(items))
    with open(os.path.join(out, "feeds.json"), "w", encoding="utf-8") as f:
        json.dump({"feeds": [feeds_entry()]}, f, indent=1)
        f.write("\n")
    report = {
        "tool": "cringe-index collect-x",
        "now": now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "inputs": digests,
        "posts_in": posts_in,
        "items_out": len(items),
        "clipped": sum(1 for i in items if i["clipped"]),
        "counts": counts,
        "drops": [list(d) for d in drops],
    }
    with open(os.path.join(out, "collect-x.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return report
