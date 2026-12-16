"""Read news feeds and pick the items worth sending to the model.

The feed reader, keyword matching and de-duplication come from radar.py (copied unchanged from the
team's brand-fail-radar skill). The steps in select() follow the same order as radar.py's main(),
with one difference: an item whose text looks like instructions to a bot is dropped here, not just flagged.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from . import radar

DATA_DIR = Path(__file__).parent / "data"
DEFAULT_FEEDS = DATA_DIR / "feeds.json"
DEFAULT_KEYWORDS = DATA_DIR / "keywords.json"
USER_AGENT = "cringe-index/0.1 (read-only RSS reader)"
SAFETY_KEYS = ("tragedy", "minors", "betting", "crypto")


class CollectError(Exception):
    pass


@dataclass
class Item:
    id: str
    title: str
    summary: str
    link: str
    source_name: str
    source_domain: str
    published: datetime
    feed: str
    source_count: int = 1
    score: float = 0.0
    terms: str = "unclear"  # what the feed's terms allow: ok, unclear or personal

    @property
    def single_source(self) -> bool:
        return self.source_count < 2


@dataclass
class Selection:
    items: list = field(default_factory=list)
    drops: list = field(default_factory=list)  # (link, title, reason) for drops that matter
    counts: dict = field(default_factory=dict)
    feeds_ok: list = field(default_factory=list)
    feeds_failed: list = field(default_factory=list)  # (feed id, error)
    items_read: int = 0


def item_id(link: str) -> str:
    return hashlib.sha1(link.strip().encode("utf-8")).hexdigest()[:12]


def load_json(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise CollectError("cannot read %s %s: %s" % (what, path, e))


TIERS = ("ok", "unclear", "personal", "ids_only")


def load_feeds(path=None, include_unclear=False, include_personal=False):
    """Read the feeds file and keep only the feeds whose terms tier is allowed: ok always, the others on request."""
    feeds = load_json(path or DEFAULT_FEEDS, "feeds file").get("feeds")
    if not isinstance(feeds, list) or not feeds or any(not isinstance(f, dict) or "id" not in f for f in feeds):
        raise CollectError("the feeds file needs a non-empty list called feeds, each with an id")
    bad = [f["id"] for f in feeds if f.get("tier") not in TIERS]
    if bad:
        raise CollectError("every feed needs a tier (ok, unclear, personal or ids_only); missing or wrong on: " + ", ".join(map(str, bad)))
    allowed = {"ok", "ids_only"} | ({"unclear"} if include_unclear else set()) | ({"personal"} if include_personal else set())
    kept = [f for f in feeds if f["tier"] in allowed]
    if not kept:
        raise CollectError("no feed left after the tier filter")
    return kept


def read_exclude_links(paths) -> set:
    out = set()
    for p in paths or []:
        try:
            with open(p, encoding="utf-8") as f:
                for line in f:
                    for m in re.findall(r"https?://[^\s)>\]\"']+", line):
                        out.add(m)
        except OSError as e:
            raise CollectError("cannot read exclude file %s: %s" % (p, e))
    return out


DEFAULT_EXTRA = DATA_DIR / "keywords_extra.json"


class Filters:
    """The compiled keyword lists. unsafe(text) names the safety list a text hits, or None."""

    def __init__(self, keywords_path=None, extras=True, extra_path=None):
        kw = load_json(keywords_path or DEFAULT_KEYWORDS, "keywords file")
        ex = load_json(extra_path or DEFAULT_EXTRA, "extra keywords file") if extras else {}
        self.fail = []
        for src in (kw["fail"], ex.get("fail", {})):
            for cat, by_s in src.items():
                for s, terms in by_s.items():
                    for t in terms:
                        self.fail.append((t, int(s), cat, radar.term_re(t)))
        self.ctx = radar.compile_terms(list(kw["context"]) + list(ex.get("context", [])))
        self.weak_offtopic = set(ex.get("off_topic_weak", []))
        self.excusing = radar.compile_terms(ex.get("off_topic_excused_by", []))
        self.selfctx = set(kw["self_context"])
        self.safety = [(k, radar.compile_terms(kw[k])) for k in SAFETY_KEYS]
        self.inject = radar.compile_terms(kw["instruction_like"])
        self.offtopic = radar.compile_terms(kw["off_topic"])

    def off_topic(self, text: str) -> bool:
        """True when the text hits an off-topic word. Weak words alone do not count when the text also has an ad word."""
        found = radar.hits(self.offtopic, text)
        if not found:
            return False
        if all(t in self.weak_offtopic for t in found) and radar.hits(self.excusing, text):
            return False
        return True

    def unsafe(self, text: str):
        n = radar.norm(text)
        return next((k for k, comp in self.safety if radar.hits(comp, n)), None)


HEADLINE_CHARS = 140
# Common words that radar.tokens keeps. Two posts that share only these are not the same story.
STORY_STOP = frozenset("""did does do done they them their there these those why what when where which who whom how this that with from
have has had been being were was are will would could should can may might must just than then into onto about over after before
also very more most much many some any all each every other another such only own same both few called following media social
commercial one two first last made make says said say get got new now still even ever never always again too here yes not""".split())
_URL = re.compile(r"https?://\S+|www\.\S+")


def story_text(title: str) -> str:
    """The part of an item that says which story it is: the first 140 characters, without links.

    radar.same_story was written for headlines. A long post, or one ending in a t.co link, shares words like
    "https" and "co" with every other such post and would merge unrelated stories."""
    return _URL.sub(" ", title)[:HEADLINE_CHARS]


def read_feeds(feeds, offline_dir=None, fetcher=None):
    """Return (raw items, ok ids, failed [(id, error)]). Saved files when offline_dir is set, else HTTPS GET."""
    raw, ok, failed = [], [], []
    for f in feeds:
        fid = f["id"]
        if offline_dir:
            p = os.path.join(offline_dir, fid + ".xml")
            if not os.path.isfile(p):
                failed.append((fid, "no saved file %s.xml" % fid))
                continue
            with open(p, "rb") as fh:
                data, err = fh.read(radar.MAX_BYTES), None
        else:
            if not str(f.get("url", "")).startswith("https://"):
                failed.append((fid, "feed needs an https url"))
                continue
            radar.UA = USER_AGENT
            data, err = (fetcher or radar.fetch)(f["url"])
        items = []
        if err is None:
            items, err = radar.parse_feed(data)
        if err:
            failed.append((fid, err))
            continue
        ok.append(fid)
        for it in items:
            it["feed"] = fid
            it["ftype"] = f.get("type", "general")
            it["terms"] = f.get("tier", "unclear")
            it["site"] = radar.site_key(it, f.get("url", ""))
            it["source"] = it["source"] or f.get("name", fid)
            raw.append(it)
    return raw, ok, failed


def select(raw, filters: Filters, now: datetime, hours: float, exclude_links=None, max_items: int = 12, seen_links=None, trace=None) -> Selection:
    """seen_links: links already in the dataset. A story with any of these links is dropped as already_in_dataset (bot mode uses this to save work)."""
    exclude_links = exclude_links or set()
    seen_links = seen_links or set()
    sel = Selection(items_read=len(raw))
    counts = {k: 0 for k in ("no_date", "too_old", "no_fail_keyword", "no_context", "off_topic", "tragedy", "minors",
                             "betting", "crypto", "instruction_like", "excluded_link", "already_in_dataset")}
    kept = []
    for it in raw:
        pub = it["published"]
        title = radar.clean_title(it)

        def drop(reason, log=True):
            counts[reason] += 1
            if trace is not None:
                trace.append((reason, title, it["link"], it["feed"]))
            if log:
                sel.drops.append((it["link"], title, reason))

        if pub is None or pub > now + timedelta(hours=2):
            drop("no_date")
            continue
        age = (now - pub).total_seconds() / 3600
        if age > hours:
            drop("too_old", log=False)
            continue
        tn, dn = radar.norm(title), radar.norm(it["desc"])
        found, cands = {}, []
        for t, st, cat, rx in filters.fail:
            for m in rx.finditer(tn):
                cands.append((-st, -len(t), t, cat, "T", m.span()))
            for m in rx.finditer(dn):
                cands.append((-st / 2.0, -len(t), t, cat, "D", m.span()))
        taken = []
        for nst, _, t, cat, where, (b, e) in sorted(cands):
            if any(w == where and b < e2 and b2 < e for w, b2, e2 in taken):
                continue
            taken.append((where, b, e))
            if t not in found:
                found[t] = (-nst, cat)
        if not found or max(v[0] for v in found.values()) < 2:
            drop("no_fail_keyword", log=False)
            continue
        if it["ftype"] != "trade" and not (radar.hits(filters.ctx, tn) or any(t in filters.selfctx for t in found)):
            drop("no_context", log=False)
            continue
        if not any(t in filters.selfctx for t in found) and filters.off_topic(tn + dn):
            drop("off_topic")
            continue
        bad = next((k for k, comp in filters.safety if radar.hits(comp, tn + dn)), None)
        if bad:
            drop(bad)
            continue
        if radar.hits(filters.inject, tn + dn):
            drop("instruction_like")
            continue
        if it["link"] in exclude_links:
            drop("excluded_link")
            continue
        if trace is not None:
            trace.append(("kept", title, it["link"], it["feed"]))
        kept.append({"title": title, "desc": it["desc"], "link": it["link"], "source": it["source"], "site": it["site"],
                     "pub": pub, "found": found, "tok": radar.tokens(story_text(title)) - STORY_STOP, "feed": it["feed"], "terms": it.get("terms", "unclear")})
    sel.counts = counts

    kept.sort(key=lambda x: (x["pub"], x["title"]))
    clusters = []
    for it in kept:
        for c in clusters:
            if it["link"] == c[0]["link"] or any(radar.same_story(it["tok"], m["tok"]) for m in c):
                c.append(it)
                break
        else:
            clusters.append([it])
    sel.counts["merged_duplicates"] = len(kept) - len(clusters)
    if seen_links:
        # a story counts as already recorded when any outlet's link for it is in the dataset
        fresh = []
        for c in clusters:
            if any(m["link"] in seen_links for m in c):
                sel.counts["already_in_dataset"] += 1
                sel.drops.extend((m["link"], m["title"], "already_in_dataset") for m in c)
            else:
                fresh.append(c)
        clusters = fresh

    ranked = []
    for c in clusters:
        rep = sorted(c, key=lambda x: (-sum(v[0] for v in x["found"].values()), -x["pub"].timestamp(), x["title"]))[0]
        words = {}
        for m in c:
            for t, v in m["found"].items():
                words[t] = max(words.get(t, 0), v[0])
        sites = {m["site"] for m in c} - {radar.NO_DOMAIN}
        newest = max(m["pub"] for m in c)
        age = (now - newest).total_seconds() / 3600
        score = round(min(9.0, sum(words.values())) + 2.0 * min(4, max(0, len(sites) - 1)) + round(6.0 * max(0.0, 1 - age / hours), 1), 1)
        ranked.append((score, newest, rep, len(sites)))
    ranked.sort(key=lambda r: (-r[0], -r[1].timestamp(), r[2]["title"]))
    sel.counts["stories"] = len(ranked)
    sel.counts["over_max"] = max(0, len(ranked) - max_items)
    for score, _, rep, nsrc in ranked[:max_items]:
        sel.items.append(Item(id=item_id(rep["link"]), title=rep["title"], summary=rep["desc"], link=rep["link"],
                              source_name=rep["source"], source_domain=rep["site"], published=rep["pub"],
                              feed=rep["feed"], source_count=nsrc, score=score, terms=rep.get("terms", "unclear")))
    return sel


def collect(feeds, filters, now, hours, offline_dir=None, exclude_links=None, max_items=12, fetcher=None, seen_links=None, trace=None) -> Selection:
    raw, ok, failed = read_feeds(feeds, offline_dir, fetcher)
    sel = select(raw, filters, now, hours, exclude_links, max_items, seen_links, trace)
    sel.feeds_ok, sel.feeds_failed = ok, failed
    return sel
