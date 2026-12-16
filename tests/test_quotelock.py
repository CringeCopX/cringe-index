import unittest

from cringe_index import quotelock as q

TITLE = "Acme Foods apologises for tone-deaf Christmas advert after online backlash"
SUMMARY = "Acme Foods said sorry on Tuesday after its \u201cfestive\u201d advert was widely mocked."


class QuoteLockTests(unittest.TestCase):
    def check(self, quote, brand="Acme Foods", title=TITLE, summary=SUMMARY):
        return q.check(quote, brand, title, summary)

    def test_exact_quote_in_title_passes(self):
        self.assertEqual(self.check("apologises for tone-deaf Christmas advert"), (True, "", "title"))

    def test_exact_quote_in_summary_passes(self):
        self.assertEqual(self.check("said sorry on Tuesday"), (True, "", "summary"))

    def test_curly_quotes_pass_both_ways(self):
        self.assertTrue(self.check('its "festive" advert')[0])
        self.assertTrue(q.check("its \u201cfestive\u201d advert", "Acme Foods", "Acme Foods sorry", 'its "festive" advert was mocked')[0])

    def test_whitespace_runs_pass(self):
        self.assertTrue(self.check("apologises  for\n tone-deaf Christmas advert")[0])

    def test_fabricated_quote_fails(self):
        self.assertEqual(self.check("Acme Foods begged customers for forgiveness")[:2], (False, "quote_not_in_item"))

    def test_changed_capital_letters_fail(self):
        self.assertEqual(self.check("apologises for TONE-DEAF Christmas advert")[:2], (False, "quote_not_in_item"))

    def test_quote_from_another_item_fails(self):
        other_title, other_summary = "Pied Piper pulls AI ad", "Viewers said it looked like machine-made slop."
        ok, reason, _ = q.check("looked like machine-made slop", "Acme Foods", TITLE, SUMMARY)
        self.assertEqual((ok, reason), (False, "quote_not_in_item"))
        self.assertTrue(q.check("looked like machine-made slop", "Pied Piper", other_title, other_summary)[0])

    def test_quote_spanning_title_and_summary_fails(self):
        self.assertFalse(self.check("online backlash Acme Foods said sorry")[0])

    def test_brand_not_in_item_fails(self):
        self.assertEqual(self.check("apologises for tone-deaf Christmas advert", brand="Globex")[:2], (False, "brand_not_in_item"))

    def test_brand_match_ignores_capitals(self):
        self.assertTrue(self.check("apologises for tone-deaf Christmas advert", brand="ACME FOODS")[0])

    def test_empty_quote_fails(self):
        self.assertEqual(self.check("   ")[:2], (False, "quote_empty"))

    def test_short_quote_fails(self):
        self.assertEqual(self.check("Acme")[:2], (False, "quote_too_short"))

    def test_long_quote_fails(self):
        long_title = "Acme Foods " + "word " * 40
        self.assertEqual(q.check(long_title.strip(), "Acme Foods", long_title, "")[:2], (False, "quote_too_long"))

    def test_too_many_words_fails(self):
        title = "Acme Foods " + " ".join(["a"] * 25)
        self.assertEqual(q.check(title, "Acme Foods", title, "")[:2], (False, "quote_too_many_words"))


if __name__ == "__main__":
    unittest.main()
