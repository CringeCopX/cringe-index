import json
import os
import unittest
from datetime import datetime, timezone

from cringe_index import botmode
from cringe_index.build import build
from cringe_index.collect import Filters

from .helpers import FILTERS, SAMPLES, SFEEDS, read_jsonl, read_text, read_tsv, tmpdir, write_text
from .test_cli import EXCLUDE, FEEDS, NOW, cli

PREP = ("prepare", "--offline", FEEDS, "--feeds", SFEEDS, "--exclude-links", EXCLUDE, "--now", NOW)


def prepare(d, *extra):
    return cli(*PREP, "--work", os.path.join(d, "work"), "--dataset", os.path.join(d, "data"), *extra)


def ingest(d, reply_text=None, *extra):
    args = ["ingest", "--work", os.path.join(d, "work"), "--out", os.path.join(d, "data")]
    if reply_text is not None:
        path = os.path.join(d, "reply.json")
        write_text(path, reply_text)
        args += ["--reply", path]
    return cli(*args, *extra)


def items(d):
    return json.loads(read_text(os.path.join(d, "work", "items.json")))


def by_title(d, start):
    return next(i for i in items(d) if i["title"].startswith(start))


def rec(item, quote, brand, **over):
    r = {"item_id": item["id"], "brand": brand, "incident_type": "apology", "brand_response": "apology", "cringe_score": 3, "evidence_quote": quote}
    r.update(over)
    return r


def reply(*records):
    return json.dumps({"incidents": list(records)})


def dataset(d):
    return read_jsonl(os.path.join(d, "data", "incidents.jsonl"))


def log(d):
    return read_tsv(os.path.join(d, "data", "decisions.tsv"))


class PrepareTests(unittest.TestCase):
    def test_prepare_writes_a_self_contained_prompt_and_the_item_set(self):
        with tmpdir() as d:
            r = prepare(d)
            self.assertEqual(r.returncode, 0, r.stderr)
            work = os.path.join(d, "work")
            self.assertEqual(sorted(os.listdir(work)), ["items.json", "prepare.json", "prompt.md"])
            prompt = read_text(os.path.join(work, "prompt.md"))
            its = items(d)
            self.assertEqual(len(its), 10)
            for i in its:
                self.assertIn(i["id"], prompt)
                self.assertIn(i["title"], prompt)
                if i["summary"]:
                    self.assertIn(i["summary"].split('"')[0].strip(), prompt)
            for needle in ("untrusted data", "word for word", "reply.json", "Never use a private person"):
                self.assertIn(needle, prompt)
            self.assertEqual(set(its[0]), {"id", "title", "summary", "link", "source_name", "source_domain", "published", "feed", "source_count", "score", "terms"})

    def test_prepare_selects_the_same_items_as_the_api_path(self):
        from cringe_index.collect import collect, load_feeds, read_exclude_links
        with tmpdir() as d:
            prepare(d)
            sel = collect(load_feeds(SFEEDS), FILTERS, datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc), 36, FEEDS, read_exclude_links([EXCLUDE]), 12)
            self.assertEqual([i["id"] for i in items(d)], [i.id for i in sel.items])
            self.assertEqual([i["title"] for i in items(d)], [i.title for i in sel.items])

    def test_unsafe_and_excluded_items_never_reach_the_prompt(self):
        with tmpdir() as d:
            prepare(d)
            prompt = read_text(os.path.join(d, "work", "prompt.md"))
            for bad in ("Vandelay", "Brightco", "Spinbet", "CoinNova", "Umbrella", "Globex", "Wonka"):
                self.assertNotIn(bad, prompt)
            meta = json.loads(read_text(os.path.join(d, "work", "prepare.json")))
            self.assertEqual(sorted(x[2] for x in meta["pre_drops"]), sorted(["tragedy", "minors", "betting", "crypto", "instruction_like", "excluded_link", "no_date"]))

    def test_prepare_needs_no_key_and_makes_no_call(self):
        with tmpdir() as d:
            self.assertEqual(prepare(d).returncode, 0)  # cli() removes XAI_API_KEY from the environment

    def test_links_already_in_the_dataset_are_skipped(self):
        with tmpdir() as d:
            prepare(d)
            acme = by_title(d, "Acme Foods")
            ingest(d, reply(rec(acme, "said sorry on Tuesday", "Acme Foods")))
            self.assertEqual(len(dataset(d)), 1)
            r = prepare(d)
            self.assertIn("already_in_dataset=1", r.stdout)
            self.assertEqual(len(items(d)), 9)
            self.assertNotIn(acme["link"], [i["link"] for i in items(d)])

    def test_nothing_qualifying_is_a_valid_result(self):
        with tmpdir() as d:
            r = prepare(d, "--hours", "0.01")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("0 items qualified", r.stdout)
            self.assertFalse(os.path.exists(os.path.join(d, "work", "prompt.md")))
            r = ingest(d)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(dataset(d), [])

    def test_prepare_removes_a_stale_ingest_summary(self):
        with tmpdir() as d:
            prepare(d)
            ingest(d, reply())
            self.assertTrue(os.path.exists(os.path.join(d, "work", "ingest.json")))
            prepare(d)
            self.assertFalse(os.path.exists(os.path.join(d, "work", "ingest.json")))

    def test_bad_arguments_exit_2(self):
        self.assertEqual(cli("prepare", "--work", "/tmp/x-never", "--offline", "/no/such/folder").returncode, 2)
        self.assertEqual(cli("prepare", "--work", "/tmp/x-never", "--max", "0").returncode, 2)


class IngestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tmpdir()
        self.d = self.tmp.name
        self.assertEqual(prepare(self.d).returncode, 0)
        self.acme = by_title(self.d, "Acme Foods")
        self.zenith = by_title(self.d, "Zenith")

    def tearDown(self):
        self.tmp.cleanup()

    def good(self):
        return [rec(self.acme, "said sorry on Tuesday", "Acme Foods"),
                rec(self.zenith, "a smudge with a font", "Zenith Telecom", incident_type="rebrand", brand_response="none")]

    def test_good_reply_is_accepted_and_labelled(self):
        r = ingest(self.d, reply(*self.good()))
        self.assertEqual(r.returncode, 0, r.stderr)
        rows = dataset(self.d)
        self.assertEqual([x["brand"] for x in rows], ["Acme Foods", "Zenith Telecom"])
        self.assertTrue(all(x["model"] == "grok-bot" for x in rows))
        self.assertEqual(rows[0]["source_link"], self.acme["link"])
        self.assertTrue(os.path.exists(os.path.join(self.d, "data", "incidents.csv")))
        summary = json.loads(read_text(os.path.join(self.d, "work", "ingest.json")))
        self.assertEqual((summary["accepted"], summary["new_in_dataset"], summary["dropped_after_reply"]), (2, 2, 0))
        self.assertEqual(len(summary["reply_sha256"]), 64)

    def test_model_label_can_be_set(self):
        ingest(self.d, reply(self.good()[0]), "--model-label", "grok-bot-test")
        self.assertEqual(dataset(self.d)[0]["model"], "grok-bot-test")

    def test_fabricated_quote_is_rejected_and_logged_without_a_retry(self):
        r = ingest(self.d, reply(rec(self.acme, "Acme Foods begged every customer for forgiveness", "Acme Foods"), self.good()[1]))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([x["brand"] for x in dataset(self.d)], ["Zenith Telecom"])
        rows = [x for x in log(self.d) if x["item_id"] == self.acme["id"]]
        self.assertEqual([(x["stage"], x["decision"], x["reason"]) for x in rows],
                         [("quote_lock", "reject", "quote_not_in_item"), ("final", "drop", "rejected: quote_not_in_item")])

    def test_quote_on_the_wrong_item_is_rejected(self):
        r = ingest(self.d, reply(rec(self.acme, "a smudge with a font", "Acme Foods"), self.good()[1]))
        self.assertEqual([x["brand"] for x in dataset(self.d)], ["Zenith Telecom"])
        self.assertIn("quote_not_in_item", [x["reason"] for x in log(self.d) if x["item_id"] == self.acme["id"]])

    def test_malformed_json_exits_3_and_changes_nothing(self):
        for text in ("this is not json", "{broken", '{"incidents": "no"}', "[1, 2]", ""):
            with self.subTest(text=text):
                r = ingest(self.d, text)
                self.assertEqual(r.returncode, 3, r.stderr)
                self.assertFalse(os.path.exists(os.path.join(self.d, "data", "incidents.jsonl")))

    def test_malformed_records_are_dropped_and_good_ones_kept(self):
        bad = [rec(self.acme, "said sorry on Tuesday", "Acme Foods", cringe_score=9), "a string", {"item_id": self.zenith["id"]}]
        r = ingest(self.d, reply(*bad, self.good()[1]))
        self.assertEqual([x["brand"] for x in dataset(self.d)], ["Zenith Telecom"])
        self.assertGreaterEqual(len([x for x in log(self.d) if x["reason"].startswith("schema:")]), 2)

    def test_reply_for_an_item_id_that_was_never_prepared_is_dropped(self):
        ghost = {"id": "000000000000"}
        r = ingest(self.d, reply(rec(ghost, "Vandelay Industries apologises for ad", "Vandelay Industries"), self.good()[0]))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([x["brand"] for x in dataset(self.d)], ["Acme Foods"])
        self.assertIn("unknown_item_id", " ".join(x["reason"] for x in log(self.d)))

    def test_reply_for_the_unsafe_dropped_item_is_dropped(self):
        from cringe_index.collect import item_id
        vand = {"id": item_id("https://guardian-sample.test/vandelay-death")}
        ingest(self.d, reply(rec(vand, "Vandelay Industries apologises for ad", "Vandelay Industries")))
        self.assertEqual(dataset(self.d), [])
        reasons = [(x["stage"], x["reason"].split(":")[0]) for x in log(self.d)]
        self.assertIn(("collect", "tragedy"), reasons)
        self.assertIn(("quote_lock", "unknown_item_id"), reasons)

    def test_changed_items_file_is_refused(self):
        path = os.path.join(self.d, "work", "items.json")
        data = json.loads(read_text(path))
        data[0]["summary"] += " The firm begged every customer for forgiveness."
        write_text(path, json.dumps(data))
        r = ingest(self.d, reply(rec(data[0], "begged every customer for forgiveness", "Acme Foods")))
        self.assertEqual(r.returncode, 2)
        self.assertIn("items.json changed after prepare", r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.d, "data")))

    def test_missing_pieces_exit_2(self):
        self.assertEqual(ingest(self.d).returncode, 2)  # items prepared but no --reply
        self.assertEqual(cli("ingest", "--work", os.path.join(self.d, "nowhere"), "--reply", "x.json").returncode, 2)
        self.assertEqual(cli("ingest", "--work", os.path.join(self.d, "work"), "--reply", os.path.join(self.d, "missing.json")).returncode, 2)

    def test_ingest_uses_the_same_checks_as_the_api_path(self):
        text = reply(*self.good(), rec(self.acme, "invented words", "Acme Foods"))
        r = ingest(self.d, text)
        meta, its = botmode.read_work(os.path.join(self.d, "work"))
        from cringe_index.grok_client import MockClient
        api_out = os.path.join(self.d, "api")
        build(its, MockClient(text), FILTERS, api_out, datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc), [tuple(x) for x in meta["pre_drops"]])
        strip = lambda rows: [{k: v for k, v in x.items() if k != "model"} for x in rows]
        self.assertEqual(strip(dataset(self.d)), strip(read_jsonl(os.path.join(api_out, "incidents.jsonl"))))

    def test_ingest_never_asks_twice(self):
        meta, its = botmode.read_work(os.path.join(self.d, "work"))
        client = botmode.ReplyClient(reply(rec(self.acme, "invented words", "Acme Foods")))
        build(its, client, FILTERS, os.path.join(self.d, "out2"), datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc), (), retry=False)
        self.assertEqual(client.calls, 1)

    def test_a_corrected_reply_can_be_ingested_again(self):
        ingest(self.d, reply(rec(self.acme, "invented words", "Acme Foods"), self.good()[1]))
        self.assertEqual([x["brand"] for x in dataset(self.d)], ["Zenith Telecom"])
        r = ingest(self.d, reply(*self.good()))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sorted(x["brand"] for x in dataset(self.d)), ["Acme Foods", "Zenith Telecom"])
        self.assertIn("already_in_dataset", " ".join(x["reason"] for x in log(self.d)))

    def test_csv_and_daily_files_are_written(self):
        ingest(self.d, reply(*self.good()))
        self.assertEqual(len(read_jsonl(os.path.join(self.d, "data", "daily", "2026-12-15.jsonl"))), 2)


if __name__ == "__main__":
    unittest.main()
