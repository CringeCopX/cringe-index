import hashlib
import os
import unittest
from datetime import datetime, timedelta, timezone

from cringe_index import radar
from cringe_index.collect import DEFAULT_EXTRA, DEFAULT_KEYWORDS, Filters, select, story_text

from .helpers import NOW

def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


OLD = Filters(extras=False)
NEW = Filters()


def item(text, n):
    return {"title": text, "desc": "", "link": "https://x.com/i/status/%d" % n, "published": NOW - timedelta(hours=2), "feed": "x-posts",
            "ftype": "general", "terms": "ids_only", "site": "x.com", "source": "X"}


def kept(filters, *texts):
    trace = []
    sel = select([item(t, 1000 + i) for i, t in enumerate(texts)], filters, NOW, 48, None, 50, None, trace)
    return [r for r, *_ in trace], sel


class ExtraKeywordTests(unittest.TestCase):
    def test_keywords_json_is_still_the_unchanged_radar_copy(self):
        self.assertEqual(hashlib.sha256(read_bytes(DEFAULT_KEYWORDS)).hexdigest(), "a251cc685a1082bcad691cc69138be3a388382a16e5d8dc86ad46e0280268be6")
        self.assertTrue(os.path.isfile(DEFAULT_EXTRA))

    def test_radar_py_is_still_the_unchanged_radar_copy(self):
        self.assertEqual(hashlib.sha256(read_bytes(radar.__file__)).hexdigest(), "1d78c7269b35bd3afb178300d71f6534859af64cc3116a9cfa16823a62ad15c5")

    def test_new_fail_phrases_pass_only_with_extras(self):
        text = "Marketing fail: why do they advertise a bank with a clown? Who approved this ad?"
        self.assertEqual(kept(OLD, text)[0], ["no_fail_keyword"])
        self.assertEqual(kept(NEW, text)[0], ["kept"])

    def test_ceo_and_startup_count_as_context(self):
        text = "An AI startup CEO gave a cringey speech and it was tone deaf."
        self.assertEqual(kept(OLD, text)[0], ["no_context"])
        self.assertEqual(kept(NEW, text)[0], ["kept"])

    def test_company_is_not_context_because_it_lets_idioms_through(self):
        for text in ("dont complain in mixed company if u have a high gpa, it comes off as tone deaf",
                     "From Tadhg: courting Kate, she apologises in advance. The company was lovely."):
            self.assertNotEqual(kept(NEW, text)[0], ["kept"], text)

    def test_ad_stories_about_films_are_not_off_topic_but_other_film_talk_is(self):
        ad = "Fizzo Cola remade its holiday ad as a short film with AI and the internet hated it. Tone deaf."
        talk = "Her film premiere brand deal was tone deaf and the actor ran a cringey speech about the red carpet."
        self.assertEqual(kept(OLD, ad)[0], ["off_topic"])
        self.assertEqual(kept(NEW, ad)[0], ["kept"])
        self.assertEqual(kept(NEW, talk)[0], ["off_topic"])

    def test_commercial_break_does_not_excuse_a_film_or_talk_show_post(self):
        text = "The star mocked the host on the late show and refused to cut to a commercial, a cringey moment in a film."
        self.assertNotEqual(kept(NEW, text)[0], ["kept"])

    def test_strong_off_topic_words_still_drop_even_with_an_ad_word(self):
        text = "Congress ad about the election was tone deaf and brand-damaging."
        self.assertEqual(kept(NEW, text)[0], ["off_topic"])

    def test_safety_lists_win_over_extras(self):
        text = "Marketing fail: brand ad right after the mass shooting, who approved this?"
        self.assertEqual(kept(NEW, text)[0], ["tragedy"])


class ClusteringTests(unittest.TestCase):
    def test_links_do_not_merge_unrelated_posts(self):
        a = "Fizzo Cola ad was tone deaf and the logo looks cheap https://t.co/aaaa1111"
        b = "Zorp Bank apology was tone deaf and the mascot feels sad https://t.co/bbbb2222"
        reasons, sel = kept(NEW, a, b)
        self.assertEqual(reasons, ["kept", "kept"])
        self.assertEqual(len(sel.items), 2)
        self.assertEqual(sel.counts["merged_duplicates"], 0)

    def test_long_posts_are_matched_on_their_opening_only(self):
        tail = " " + " ".join("detail%d" % i for i in range(60))
        a = "Fizzo Cola holiday ad was tone deaf, fans say. " + "q" * 120 + tail
        b = "Zorp Bank logo redesign was tone deaf, users say. " + "r" * 120 + tail
        _, sel = kept(NEW, a, b)
        self.assertEqual(len(sel.items), 2)

    def test_posts_that_share_only_common_words_do_not_merge(self):
        a = "Why did Fizzo Cola make that ad? Most of them called it tone deaf, which it was."
        b = "Why did Zorp Bank change its logo? Most of them called it tone deaf, which it was."
        _, sel = kept(NEW, a, b)
        self.assertEqual(len(sel.items), 2)

    def test_the_same_story_in_two_posts_still_merges(self):
        a = "Fizzo Cola pulls holiday ad after backlash over AI faces"
        b = "Fizzo Cola holiday ad pulled after AI faces backlash"
        _, sel = kept(NEW, a, b)
        self.assertEqual(len(sel.items), 1)
        self.assertEqual(sel.counts["merged_duplicates"], 1)

    def test_story_text_drops_links_and_cuts_at_140_characters(self):
        self.assertEqual(story_text("tone deaf ad https://t.co/abc123 end").split(), ["tone", "deaf", "ad", "end"])
        self.assertEqual(len(story_text("x" * 500)), 140)


if __name__ == "__main__":
    unittest.main()
