import json
import os
import unittest

from cringe_index.build import build
from cringe_index.grok_client import ClientError, MockClient, Usage

from .helpers import FILTERS, NOW, mk_item, read_jsonl, read_text, read_tsv, rec, reply, tmpdir

ACME = mk_item("Acme Foods apologises for tone-deaf Christmas advert", "The firm said sorry on Tuesday.", "https://news.test/acme")
ZENITH = mk_item("Zenith Telecom rebrand mocked by customers", 'The new logo was called "a smudge with a font".', "https://news.test/zenith")


def run(items, replies, out, pre_drops=()):
    client = MockClient(replies)
    return build(items, client, FILTERS, out, NOW, pre_drops), client


def log(out):
    return read_tsv(os.path.join(out, "decisions.tsv"))


class PipelineTests(unittest.TestCase):
    def test_good_records_are_accepted_and_written(self):
        with tmpdir() as d:
            res, _ = run([ACME, ZENITH], reply(rec(ACME, "apologises for tone-deaf Christmas advert"),
                                              rec(ZENITH, "a smudge with a font", "Zenith Telecom", "rebrand", "none", 2)), d)
            self.assertEqual((res.status, res.accepted, res.rejected, res.calls), ("ok", 2, 0, 1))
            rows = read_jsonl(os.path.join(d, "incidents.jsonl"))
            self.assertEqual([r["brand"] for r in rows], ["Acme Foods", "Zenith Telecom"])
            self.assertEqual(rows[0]["source_link"], ACME.link)  # the link comes from the feed item, not the model
            self.assertFalse(rows[0]["reviewed"])
            self.assertEqual(rows[1]["quote_field"], "summary")
            self.assertTrue(os.path.exists(os.path.join(d, "incidents.csv")))
            self.assertTrue(os.path.exists(os.path.join(d, "daily", "2026-12-15.jsonl")))

    def test_fabricated_quote_is_rejected_retried_once_and_logged(self):
        with tmpdir() as d:
            res, client = run([ACME], reply(rec(ACME, "Acme Foods begged every customer for forgiveness")), d)
            self.assertEqual((res.accepted, res.rejected, res.calls), (0, 1, 2))
            self.assertEqual(read_jsonl(os.path.join(d, "incidents.jsonl")), [])
            self.assertEqual(client.calls[1]["feedback"], {ACME.id: "quote_not_in_item"})
            self.assertEqual(client.calls[1]["items"], [ACME.id])
            last = log(d)[-1]
            self.assertEqual((last["decision"], last["reason"]), ("drop", "rejected_after_retry: quote_not_in_item"))

    def test_retry_can_fix_a_bad_quote(self):
        with tmpdir() as d:
            res, _ = run([ACME], [reply(rec(ACME, "invented words that are not there")), reply(rec(ACME, "said sorry on Tuesday"))], d)
            self.assertEqual((res.accepted, res.rejected, res.calls), (1, 0, 2))
            self.assertEqual(read_jsonl(os.path.join(d, "incidents.jsonl"))[0]["evidence_quote"], "said sorry on Tuesday")

    def test_quote_on_the_wrong_item_is_rejected(self):
        with tmpdir() as d:
            res, _ = run([ACME, ZENITH], reply(rec(ACME, "a smudge with a font"), rec(ZENITH, "a smudge with a font", "Zenith Telecom")), d)
            rows = read_jsonl(os.path.join(d, "incidents.jsonl"))
            self.assertEqual([r["brand"] for r in rows], ["Zenith Telecom"])
            self.assertIn("quote_not_in_item", [r["reason"] for r in log(d) if r["item_id"] == ACME.id and r["decision"] == "reject"])

    def test_brand_missing_from_item_is_rejected(self):
        with tmpdir() as d:
            res, _ = run([ACME], reply(rec(ACME, "said sorry on Tuesday", brand="Globex")), d)
            self.assertEqual(res.accepted, 0)
            self.assertIn("brand_not_in_item", [r["reason"] for r in log(d)])

    def test_malformed_reply_is_retried_then_recovers(self):
        with tmpdir() as d:
            res, client = run([ACME], ["this is not json at all", reply(rec(ACME, "said sorry on Tuesday"))], d)
            self.assertEqual((res.status, res.accepted, res.calls), ("ok", 1, 2))
            self.assertIn("valid JSON", client.calls[1]["feedback"]["*"])
            self.assertTrue(any(r["reason"].startswith("malformed_reply") for r in log(d)))

    def test_malformed_reply_twice_fails_cleanly_and_changes_nothing(self):
        with tmpdir() as d:
            res, _ = run([ACME], ["{broken", "still { broken"], d)
            self.assertEqual(res.status, "model_failed")
            self.assertFalse(os.path.exists(os.path.join(d, "incidents.jsonl")))
            self.assertTrue(os.path.exists(os.path.join(d, "decisions.tsv")))

    def test_malformed_records_are_dropped_and_good_ones_kept(self):
        bad = [rec(ACME, "said sorry on Tuesday", cringe_score=9), "a string, not an object", {"item_id": ACME.id},
               rec(ACME, "said sorry on Tuesday", incident_type="scandal")]
        with tmpdir() as d:
            res, _ = run([ACME, ZENITH], reply(*bad, rec(ZENITH, "a smudge with a font", "Zenith Telecom")), d)
            self.assertEqual([r["brand"] for r in read_jsonl(os.path.join(d, "incidents.jsonl"))], ["Zenith Telecom"])
            self.assertGreaterEqual(len([r for r in log(d) if r["reason"].startswith("schema:")]), 2)

    def test_reply_with_wrong_top_level_shape_is_malformed(self):
        with tmpdir() as d:
            res, _ = run([ACME], [json.dumps([rec(ACME, "said sorry on Tuesday")])], d)
            self.assertEqual(res.status, "model_failed")

    def test_record_for_an_item_that_was_never_sent_is_dropped(self):
        unsafe = mk_item("Vandelay Industries apologises for ad after worker dies", "x", "https://news.test/vandelay")
        with tmpdir() as d:
            res, _ = run([ACME], reply(rec(ACME, "said sorry on Tuesday"), rec(unsafe, "Vandelay Industries apologises for ad", "Vandelay Industries")), d,
                         pre_drops=[(unsafe.link, unsafe.title, "tragedy")])
            self.assertEqual([r["brand"] for r in read_jsonl(os.path.join(d, "incidents.jsonl"))], ["Acme Foods"])
            reasons = [(r["stage"], r["reason"].split(":")[0]) for r in log(d)]
            self.assertIn(("collect", "tragedy"), reasons)
            self.assertIn(("quote_lock", "unknown_item_id"), reasons)

    def test_unsafe_text_in_a_model_record_is_dropped_even_if_quote_matches(self):
        grim = mk_item("Acme Foods apologises for ad after worker dies in accident", "Sorry.", "https://news.test/grim")
        with tmpdir() as d:
            res, _ = run([grim], reply(rec(grim, "apologises for ad after worker dies")), d)
            self.assertEqual(res.accepted, 0)
            self.assertIn("unsafe_tragedy", [r["reason"] for r in log(d)])

    def test_second_record_for_one_item_is_dropped(self):
        with tmpdir() as d:
            res, _ = run([ACME], reply(rec(ACME, "said sorry on Tuesday"), rec(ACME, "Acme Foods apologises")), d)
            self.assertEqual(len(read_jsonl(os.path.join(d, "incidents.jsonl"))), 1)
            self.assertIn("second_record_for_same_item", [r["reason"] for r in log(d)])

    def test_running_twice_does_not_duplicate(self):
        with tmpdir() as d:
            run([ACME], reply(rec(ACME, "said sorry on Tuesday")), d)
            res, _ = run([ACME], reply(rec(ACME, "said sorry on Tuesday")), d)
            self.assertEqual(len(read_jsonl(os.path.join(d, "incidents.jsonl"))), 1)
            self.assertEqual((res.already_in_dataset, len(res.new_records)), (1, 0))

    def test_item_the_model_skips_is_logged(self):
        with tmpdir() as d:
            run([ACME, ZENITH], reply(rec(ACME, "said sorry on Tuesday")), d)
            self.assertIn((ZENITH.id, "skip"), [(r["item_id"], r["decision"]) for r in log(d)])

    def test_no_items_means_no_model_call(self):
        with tmpdir() as d:
            res, client = run([], reply(), d)
            self.assertEqual((res.status, client.calls), ("no_items", []))

    def test_client_error_stops_the_run_without_touching_the_dataset(self):
        class Boom:
            model = "boom"

            def extract(self, items, feedback=None):
                raise ClientError("RpcError: unavailable")

        with tmpdir() as d:
            res = build([ACME], Boom(), FILTERS, d, NOW)
            self.assertEqual(res.status, "model_failed")
            self.assertIn("unavailable", res.message)
            self.assertFalse(os.path.exists(os.path.join(d, "incidents.jsonl")))

    def test_tabs_and_newlines_cannot_break_the_log(self):
        evil = mk_item("Acme Foods apologises\tfor ad", "x", "https://news.test/evil\tlink")
        with tmpdir() as d:
            run([evil], reply({"item_id": "a\tb\nc", "brand": "x"}), d)
            for line in read_text(os.path.join(d, "decisions.tsv")).splitlines(True):
                self.assertEqual(line.rstrip("\n").count("\t"), 5)

    def test_csv_cannot_start_a_spreadsheet_formula(self):
        f = mk_item("=HYPERLINK apologises for ad backlash", "x", "https://news.test/f")
        with tmpdir() as d:
            run([f], reply(rec(f, "=HYPERLINK apologises for ad backlash", brand="=HYPERLINK")), d)
            text = read_text(os.path.join(d, "incidents.csv"))
            self.assertIn("'=HYPERLINK", text)
            self.assertEqual(read_jsonl(os.path.join(d, "incidents.jsonl"))[0]["brand"], "=HYPERLINK")

    def test_usage_is_summed_and_priced(self):
        u = Usage(1000, 500, 4000)
        self.assertAlmostEqual(u.cost_usd, (1000 * 2.0 + 4500 * 6.0) / 1e6)


if __name__ == "__main__":
    unittest.main()
