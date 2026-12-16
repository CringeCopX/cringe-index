import unittest

from cringe_index import grok_client as gc
from cringe_index.collect import Item

from .helpers import mk_item


class ClientTests(unittest.TestCase):
    def test_missing_key_raises_a_clear_error(self):
        for env in ({}, {"XAI_API_KEY": ""}, {"XAI_API_KEY": "  "}):
            with self.assertRaises(gc.MissingKeyError) as cm:
                gc.GrokClient(environ=env)
            self.assertIn("XAI_API_KEY", str(cm.exception))

    def test_key_is_read_from_the_environment_variable_only(self):
        c = gc.GrokClient(environ={"XAI_API_KEY": "placeholder-not-a-key"})
        self.assertEqual(c.model, "grok-4.7")

    def test_error_text_never_contains_the_key(self):
        self.assertEqual(gc._scrub("failed with key abc123 inside", "abc123"), "failed with key *** inside")

    def test_model_and_prices_match_the_cited_docs(self):
        self.assertEqual((gc.MODEL, gc.PRICE_INPUT_PER_M, gc.PRICE_OUTPUT_PER_M), ("grok-4.7", 2.00, 6.00))

    def test_user_message_wraps_items_and_marks_retries(self):
        a = mk_item("Acme Foods apologises", "said sorry", "https://news.test/a")
        first = gc.build_user_message([a])
        self.assertTrue(first.startswith("<items>") and "</items>" in first and a.id in first)
        retry = gc.build_user_message([a], {a.id: "quote_not_in_item"})
        self.assertIn(a.id + ": quote_not_in_item", retry)

    def test_system_prompt_tells_the_model_the_feed_text_is_untrusted(self):
        self.assertIn("untrusted data", gc.SYSTEM_PROMPT)
        self.assertIn("word for word", gc.SYSTEM_PROMPT)

    def test_mock_client_replays_the_last_reply(self):
        m = gc.MockClient(["one", "two"])
        item = mk_item("x y z apologises", "", "https://news.test/b")
        self.assertEqual([m.extract([item]).text for _ in range(3)], ["one", "two", "two"])


if __name__ == "__main__":
    unittest.main()
