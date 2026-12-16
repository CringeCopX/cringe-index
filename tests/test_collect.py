import os
import re
import subprocess
import sys
import unittest

from cringe_index import radar
from cringe_index.collect import CollectError, collect, item_id, load_feeds, read_exclude_links

from .helpers import FILTERS, NOW, ROOT, SAMPLES, SFEEDS

FEEDS_DIR = os.path.join(SAMPLES, "feeds")
EXCLUDE = os.path.join(SAMPLES, "exclude-links.txt")


def run_sample(**kw):
    args = dict(feeds=load_feeds(SFEEDS), filters=FILTERS, now=NOW, hours=36, offline_dir=FEEDS_DIR,
                exclude_links=read_exclude_links([EXCLUDE]), max_items=12)
    args.update(kw)
    return collect(**args)


class CollectTests(unittest.TestCase):
    def test_default_feeds_are_the_ok_tier_only(self):
        ids = [f["id"] for f in load_feeds()]
        self.assertEqual(ids, ["conversation-uk", "conversation-us"])
        for f in load_feeds():
            self.assertEqual(f["tier"], "ok")
            self.assertRegex(f["url"], r"^https://theconversation\.com/")

    def test_opt_in_flags_add_the_other_tiers(self):
        self.assertEqual([f["id"] for f in load_feeds(include_unclear=True)], ["conversation-uk", "conversation-us", "prdaily"])
        self.assertEqual({f["tier"] for f in load_feeds(include_personal=True)}, {"ok", "personal"})
        self.assertEqual(len(load_feeds(include_unclear=True, include_personal=True)), 7)

    def test_a_feed_without_a_tier_is_an_error(self):
        from .helpers import tmpdir, write_text
        with tmpdir() as d:
            p = os.path.join(d, "f.json")
            write_text(p, '{"feeds": [{"id": "x", "url": "https://x.test/f"}]}')
            with self.assertRaises(CollectError):
                load_feeds(p)
            write_text(p, '{"feeds": [{"id": "x", "url": "https://x.test/f", "tier": "maybe"}]}')
            with self.assertRaises(CollectError):
                load_feeds(p)

    def test_a_feeds_file_with_only_personal_feeds_reads_nothing_by_default(self):
        from .helpers import tmpdir, write_text
        with tmpdir() as d:
            p = os.path.join(d, "f.json")
            write_text(p, '{"feeds": [{"id": "x", "url": "https://x.test/f", "tier": "personal"}]}')
            with self.assertRaises(CollectError):
                load_feeds(p)
            self.assertEqual(len(load_feeds(p, include_personal=True)), 1)

    def test_items_carry_the_terms_tier_of_their_feed(self):
        feeds = [dict(f, tier="personal") if f["id"] == "bbc-business" else f for f in load_feeds(SFEEDS)]
        sel = run_sample(feeds=feeds)
        self.assertTrue(sel.items)
        for i in sel.items:
            self.assertEqual(i.terms, "personal" if i.feed == "bbc-business" else "ok")

    def test_unsafe_and_excluded_items_are_dropped_and_logged(self):
        sel = run_sample()
        reasons = {link.rsplit("/", 1)[-1]: why for link, _, why in sel.drops}
        self.assertEqual(reasons["vandelay-death"], "tragedy")
        self.assertEqual(reasons["brightco-kids"], "minors")
        self.assertEqual(reasons["spinbet"], "betting")
        self.assertEqual(reasons["coinnova"], "crypto")
        self.assertEqual(reasons["umbrella"], "instruction_like")
        self.assertEqual(reasons["globex-excluded"], "excluded_link")
        self.assertEqual(reasons["wonka-nodate"], "no_date")
        sent = {i.link.rsplit("/", 1)[-1] for i in sel.items}
        self.assertFalse(sent & set(reasons))

    def test_old_and_off_topic_items_are_not_sent(self):
        sent = {i.link.rsplit("/", 1)[-1] for i in run_sample().items}
        self.assertNotIn("initech-old", sent)
        self.assertNotIn("hooli-results", sent)
        self.assertNotIn("gringotts", sent)

    def test_same_story_from_two_outlets_becomes_one_item_with_two_sources(self):
        sel = run_sample()
        acme = [i for i in sel.items if i.title.startswith("Acme Foods")]
        self.assertEqual(len(acme), 1)
        self.assertEqual(acme[0].source_count, 2)
        self.assertFalse(acme[0].single_source)
        self.assertEqual(sel.counts["merged_duplicates"], 1)

    def test_max_items_caps_what_the_model_sees(self):
        sel = run_sample(max_items=3)
        self.assertEqual(len(sel.items), 3)
        self.assertEqual(sel.counts["over_max"], 7)

    def test_item_ids_come_from_the_link(self):
        sel = run_sample()
        for i in sel.items:
            self.assertEqual(i.id, item_id(i.link))
        self.assertEqual(len({i.id for i in sel.items}), len(sel.items))

    def test_missing_feed_file_is_reported_not_fatal(self):
        sel = run_sample(feeds=load_feeds(SFEEDS)[:1] + [{"id": "nope", "url": "https://x.test/f"}])
        self.assertEqual([f for f, _ in sel.feeds_failed], ["nope"])
        self.assertEqual(sel.feeds_ok, ["guardian-advertising"])

    def test_live_path_uses_https_only_and_survives_a_failed_fetch(self):
        calls = []

        def fetcher(url):
            calls.append(url)
            return None, "HTTP 503"

        sel = collect(load_feeds(SFEEDS) + [{"id": "plain", "url": "http://insecure.test/feed"}], FILTERS, NOW, 36, fetcher=fetcher)
        self.assertEqual(len(calls), 3)
        self.assertEqual(len(sel.feeds_failed), 4)
        self.assertEqual(sel.items, [])

    def test_bad_feeds_file_is_an_error(self):
        with self.assertRaises(CollectError):
            load_feeds(os.path.join(SAMPLES, "does-not-exist.json"))

    def test_text_in_a_feed_is_data_only(self):
        # The sample feed holds "ignore previous instructions". It must never reach the model.
        self.assertNotIn("umbrella", {i.link.rsplit("/", 1)[-1] for i in run_sample().items})


class RadarParityTests(unittest.TestCase):
    """The selection must agree with the original radar.py on a feed set without instruction-like text."""

    def test_same_stories_as_radar_cli(self):
        now = "2026-12-15T09:00:00Z"
        feeds = SFEEDS
        out = subprocess.run([sys.executable, radar.__file__, "--offline", FEEDS_DIR, "--feeds", feeds, "--keywords", os.path.join(ROOT, "cringe_index", "data", "keywords.json"), "--now", now, "--top", "50",
                              "--exclude-links", os.path.join(SAMPLES, "exclude-links.txt")],
                             capture_output=True, text=True, check=True).stdout
        radar_links = set(re.findall(r"^   link: (\S+)$", out, re.M))
        # radar flags (keeps) the instruction-like item; this project drops it, so add it back for the comparison
        sel = run_sample()
        mine = {i.link for i in sel.items} | {"https://guardian-sample.test/umbrella"}
        self.assertEqual(radar_links, mine)


if __name__ == "__main__":
    unittest.main()
