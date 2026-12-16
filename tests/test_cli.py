import os
import subprocess
import sys
import unittest

from .helpers import ROOT, SAMPLES, SFEEDS, read_jsonl, read_text, read_tsv, tmpdir, write_text

FEEDS = os.path.join(SAMPLES, "feeds")
MOCK = os.path.join(SAMPLES, "mock_reply.json")
EXCLUDE = os.path.join(SAMPLES, "exclude-links.txt")
NOW = "2026-12-15T09:00:00Z"


def cli(*args, env_extra=None, drop_key=True):
    env = dict(os.environ)
    if drop_key:
        env.pop("XAI_API_KEY", None)
    env.update(env_extra or {})
    return subprocess.run([sys.executable, "-m", "cringe_index", *args], cwd=ROOT, env=env, capture_output=True, text=True)


def demo(out):
    return cli("run", "--offline", FEEDS, "--feeds", SFEEDS, "--mock", MOCK, "--exclude-links", EXCLUDE, "--now", NOW, "--out", out)


class CliTests(unittest.TestCase):
    def test_no_key_says_so_and_exits_without_reading_feeds_or_writing(self):
        with tmpdir() as d:
            out = os.path.join(d, "data")
            r = cli("run", "--offline", FEEDS, "--feeds", SFEEDS, "--out", out)
            self.assertEqual(r.returncode, 2)
            self.assertIn("XAI_API_KEY is not set", r.stderr)
            self.assertIn("Nothing was sent", r.stderr)
            self.assertFalse(os.path.exists(out))

    def test_blank_key_counts_as_missing(self):
        r = cli("run", "--offline", FEEDS, "--feeds", SFEEDS, env_extra={"XAI_API_KEY": "   "})
        self.assertEqual(r.returncode, 2)

    def test_offline_demo_builds_the_days_dataset(self):
        with tmpdir() as d:
            r = demo(d)
            self.assertEqual(r.returncode, 0, r.stderr)
            rows = read_jsonl(os.path.join(d, "incidents.jsonl"))
            self.assertEqual(len(rows), 7)
            self.assertEqual(len(read_jsonl(os.path.join(d, "daily", "2026-12-15.jsonl"))), 7)
            csv_lines = read_text(os.path.join(d, "incidents.csv")).splitlines()
            self.assertEqual(len(csv_lines), 8)
            self.assertTrue(all(r["model"] == "mock" for r in rows))
            reasons = " ".join(x["reason"] for x in read_tsv(os.path.join(d, "decisions.tsv")))
            for needle in ("tragedy", "minors", "betting", "crypto", "instruction_like", "excluded_link", "no_date",
                           "quote_not_in_item", "schema: cringe_score", "unknown_item_id"):
                self.assertIn(needle, reasons)

    def test_demo_matches_the_shipped_example(self):
        with tmpdir() as d:
            self.assertEqual(demo(d).returncode, 0)
            for name in ("incidents.jsonl", "incidents.csv"):
                self.assertEqual(read_text(os.path.join(d, name)),
                                 read_text(os.path.join(ROOT, "examples", name)), name)
            self.assertEqual(read_text(os.path.join(d, "decisions.tsv")),
                             read_text(os.path.join(ROOT, "examples", "decisions.sample.tsv")))

    def test_mock_reply_ids_match_the_sample_feeds(self):
        # If the sample feeds change, the saved reply must still point at real items.
        import json
        from cringe_index.collect import Filters, collect, load_feeds, read_exclude_links
        from datetime import datetime, timezone
        sel = collect(load_feeds(SFEEDS), Filters(), datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc), 36, FEEDS, read_exclude_links([EXCLUDE]))
        sent = {i.id for i in sel.items}
        ids = [r["item_id"] for r in json.loads(read_text(MOCK))["incidents"]]
        self.assertEqual(len([i for i in ids if i in sent]), 10)
        self.assertEqual(len([i for i in ids if i not in sent]), 1)  # the record for the dropped unsafe item

    def test_second_run_adds_nothing(self):
        with tmpdir() as d:
            demo(d)
            r = demo(d)
            self.assertEqual(r.returncode, 0)
            self.assertEqual(len(read_jsonl(os.path.join(d, "incidents.jsonl"))), 7)

    def test_bad_arguments_exit_2(self):
        self.assertEqual(cli("run", "--offline", "/no/such/folder", "--mock", MOCK).returncode, 2)
        self.assertEqual(cli("run", "--max", "0", "--mock", MOCK).returncode, 2)
        self.assertEqual(cli("run", "--mock", "/no/such/file.json", "--offline", FEEDS, "--feeds", SFEEDS).returncode, 2)
        self.assertEqual(cli("run", "--offline", FEEDS, "--feeds", SFEEDS, "--mock", MOCK, "--now", "yesterday").returncode, 1)

    def test_malformed_mock_reply_exits_3_and_leaves_no_dataset(self):
        with tmpdir() as d:
            bad = os.path.join(d, "bad.json")
            write_text(bad, "not json")
            out = os.path.join(d, "data")
            r = cli("run", "--offline", FEEDS, "--feeds", SFEEDS, "--mock", bad, "--now", NOW, "--out", out)
            self.assertEqual(r.returncode, 3)
            self.assertFalse(os.path.exists(os.path.join(out, "incidents.jsonl")))

    def test_report_counts_the_week(self):
        with tmpdir() as d:
            demo(d)
            r = cli("report", "--out", d, "--now", NOW)
            self.assertEqual(r.returncode, 0, r.stderr)
            text = read_text(os.path.join(d, "reports", "2026-W51.md"))
            self.assertIn("Incidents collected: 7", text)


class TermsTierTests(unittest.TestCase):
    def personal_feeds(self, d):
        import json
        data = json.loads(read_text(SFEEDS))
        for f in data["feeds"]:
            f["tier"] = "personal"
        p = os.path.join(d, "feeds.json")
        write_text(p, json.dumps(data))
        return p

    def test_personal_only_feeds_are_not_read_without_the_flag(self):
        with tmpdir() as d:
            p = self.personal_feeds(d)
            r = cli("run", "--offline", FEEDS, "--feeds", p, "--mock", MOCK, "--now", NOW, "--out", os.path.join(d, "o"))
            self.assertEqual(r.returncode, 2)
            self.assertIn("no feed left", r.stderr)
            self.assertFalse(os.path.exists(os.path.join(d, "o", "incidents.jsonl")))

    def test_with_the_flag_records_carry_the_tier_and_export_public_leaves_them_out(self):
        with tmpdir() as d:
            p = self.personal_feeds(d)
            out = os.path.join(d, "o")
            r = cli("run", "--offline", FEEDS, "--feeds", p, "--include-personal-use", "--mock", MOCK, "--exclude-links", EXCLUDE, "--now", NOW, "--out", out)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("left out of export-public", r.stdout)
            rows = read_jsonl(os.path.join(out, "incidents.jsonl"))
            self.assertEqual(len(rows), 7)
            self.assertEqual({x["feed_terms"] for x in rows}, {"personal"})
            x = cli("export-public", "--out", out, "--dest", os.path.join(d, "pub"))
            self.assertEqual(x.returncode, 0, x.stderr)
            self.assertIn("exported 0 of 7", x.stdout)
            self.assertEqual(read_jsonl(os.path.join(d, "pub", "incidents.jsonl")), [])

    def test_export_public_keeps_only_ok_records(self):
        with tmpdir() as d:
            self.assertEqual(demo(d).returncode, 0)
            rows = read_jsonl(os.path.join(d, "incidents.jsonl"))
            from cringe_index.build import write_jsonl
            rows[0]["feed_terms"] = "unclear"
            rows[1]["feed_terms"] = "personal"
            write_jsonl(os.path.join(d, "incidents.jsonl"), rows)
            x = cli("export-public", "--out", d, "--dest", os.path.join(d, "pub"))
            self.assertIn("exported 5 of 7", x.stdout)
            kept = read_jsonl(os.path.join(d, "pub", "incidents.jsonl"))
            self.assertEqual({r["feed_terms"] for r in kept}, {"ok"})
            self.assertEqual(len(read_text(os.path.join(d, "pub", "incidents.csv")).splitlines()), 6)

    def test_export_public_needs_a_dataset(self):
        with tmpdir() as d:
            self.assertEqual(cli("export-public", "--out", os.path.join(d, "none")).returncode, 2)

    def test_prepare_reports_items_by_terms(self):
        import json
        with tmpdir() as d:
            p = self.personal_feeds(d)
            r = cli("prepare", "--work", os.path.join(d, "w"), "--dataset", os.path.join(d, "ds"), "--offline", FEEDS, "--feeds", p, "--include-unclear",
                    "--exclude-links", EXCLUDE, "--now", NOW)
            self.assertEqual(r.returncode, 2)  # unclear flag alone does not unlock personal-only feeds
            r = cli("prepare", "--work", os.path.join(d, "w"), "--dataset", os.path.join(d, "ds"), "--offline", FEEDS, "--feeds", p, "--include-personal-use",
                    "--exclude-links", EXCLUDE, "--now", NOW)
            self.assertEqual(r.returncode, 0, r.stderr)
            meta = json.loads(read_text(os.path.join(d, "w", "prepare.json")))
            self.assertEqual(meta["items_by_terms"]["personal"], meta["items"])
            self.assertEqual(meta["items_by_terms"]["ok"], 0)


if __name__ == "__main__":
    unittest.main()
