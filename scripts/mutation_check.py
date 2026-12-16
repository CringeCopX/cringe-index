#!/usr/bin/env python3
"""Proves the negative tests bite.

1. Control: an unchanged copy of the repo must pass the tests. If it does not, the script stops with exit 2,
   because a mutation that "fails" on a copy that already fails proves nothing.
2. Each mutation breaks one thing in a fresh temporary copy. It counts as caught only when the test run fails
   AND at least one of the tests named for that mutation is among the failed tests. A non-zero exit caused by
   some other test does not count.
Usage: python3 scripts/mutation_check.py   (exit 0 only if the control passes and every break is caught by its own test)"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IGNORE = shutil.ignore_patterns(".venv", ".git", "demo-out", "__pycache__")

# (name, file, text to find, replacement, intended tests: the mutation counts only if one of these fails)
MUTATIONS = [
    ("quote-lock accepts everything", "cringe_index/quotelock.py", "    q = normalize(quote)\n", '    return True, "", "title"\n    q = normalize(quote)\n',
     ["test_fabricated_quote_fails", "test_quote_from_another_item_fails"]),
    ("safety lists switched off", "cringe_index/collect.py", "        self.safety = [(k, radar.compile_terms(kw[k])) for k in SAFETY_KEYS]", "        self.safety = []",
     ["test_unsafe_and_excluded_items_are_dropped_and_logged", "test_safety_lists_win_over_extras"]),
    ("malformed JSON treated as an empty answer", "cringe_index/schema.py", '        raise BatchError("reply is not valid JSON")', "        return []",
     ["test_batch_rejects_garbage"]),
    ("records for unknown items accepted", "cringe_index/build.py", "not isinstance(iid, str) or iid not in by_id", "False",
     ["test_record_for_an_item_that_was_never_sent_is_dropped", "test_reply_for_an_item_id_that_was_never_prepared_is_dropped"]),
    ("bot mode ignores a changed items.json", "cringe_index/botmode.py", 'if sha256_file(items_path) != meta.get("items_sha256"):', "if False:",
     ["test_changed_items_file_is_refused"]),
    ("bot mode retries a saved reply", "cringe_index/botmode.py", 'meta["pre_drops"]], retry=False)', 'meta["pre_drops"]], retry=True)',
     ["test_fabricated_quote_is_rejected_and_logged_without_a_retry"]),
    ("every feed tier read by default", "cringe_index/collect.py", 'allowed = {"ok", "ids_only"} | (', 'allowed = {"ok", "ids_only", "unclear", "personal"} | (',
     ["test_default_feeds_are_the_ok_tier_only"]),
    ("export-public keeps every record", "cringe_index/cli.py", '        if r.get("feed_terms") == "ok":\n            keep.append(r)', "        if True:\n            keep.append(r)",
     ["test_export_public_keeps_only_ok_records"]),
    ("export-public keeps X quotes", "cringe_index/cli.py", 'keep.append(dict(r, evidence_quote="", quote_field=""))', "keep.append(r)",
     ["test_collect_prepare_ingest_export_keeps_ids_and_blanks_quotes"]),
    ("protected X authors kept", "cringe_index/xposts.py", 'if author and author.get("protected"):', "if False:",
     ["test_drops_are_logged_with_a_reason"]),
    ("prune-x removes nothing", "cringe_index/xcompliance.py", 'keep = [r for r in rows if r.get("post_id") not in gone]\n    write_jsonl(path, keep)', "keep = rows\n    write_jsonl(path, keep)",
     ["test_prune_removes_records_everywhere_and_logs_without_text", "test_prune_x_command"]),
    ("links and long tails decide the story", "cringe_index/collect.py", 'radar.tokens(story_text(title)) - STORY_STOP,', 'radar.tokens(title) - STORY_STOP,',
     ["test_links_do_not_merge_unrelated_posts", "test_long_posts_are_matched_on_their_opening_only"]),
    ("common words decide the story", "cringe_index/collect.py", 'radar.tokens(story_text(title)) - STORY_STOP,', 'radar.tokens(story_text(title)),',
     ["test_posts_that_share_only_common_words_do_not_merge"]),
    ("prepare.json keeps X post text", "cringe_index/botmode.py", '"" if POST_LINK.match(d[0]) else d[1]', "d[1]",
     ["test_collect_prepare_ingest_export_keeps_ids_and_blanks_quotes"]),
    ("weak off-topic words excused by any text", "cringe_index/collect.py", "if all(t in self.weak_offtopic for t in found) and radar.hits(self.excusing, text):", "if radar.hits(self.excusing, text):",
     ["test_strong_off_topic_words_still_drop_even_with_an_ad_word"]),
    ("state.md has a stale time row", "state.md", None, None,
     ["test_this_repos_state_md_matches_stat_when_it_exists"]),
]


def run_tests(folder):
    env = {k: v for k, v in os.environ.items() if k != "XAI_API_KEY"}
    r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "."], cwd=folder, env=env, capture_output=True, text=True)
    failed = set(re.findall(r"^(?:FAIL|ERROR): (\S+)", r.stderr, re.M))
    return r.returncode, failed, r.stderr


def fresh_copy(d):
    shutil.copytree(ROOT, d + "/r", ignore=IGNORE)
    return d + "/r"


def control():
    """Return True when an unchanged copy passes."""
    with tempfile.TemporaryDirectory() as d:
        code, failed, err = run_tests(fresh_copy(d))
    if code != 0:
        print("CONTROL FAILED: an unchanged copy does not pass the tests (exit %d). Mutations prove nothing until this is fixed." % code)
        for t in sorted(failed):
            print("  failing test: " + t)
        return False
    print("control: unchanged copy passes the tests")
    return True


def main():
    if not control():
        return 2
    bad = 0
    for name, path, old, new, intended in MUTATIONS:
        with tempfile.TemporaryDirectory() as d:
            folder = fresh_copy(d)
            p = os.path.join(folder, path)
            if old is None:  # state.md is a local file: make its first time row wrong
                if not os.path.isfile(p):
                    print("%-45s skipped (no state.md in this copy of the repo)" % name)
                    continue
                with open(p, encoding="utf-8") as f:
                    s = f.read()
                old = re.search(r"\| \d{4}-\d\d-\d\d \d\d:\d\d Oslo \|", s).group(0)
                new = "| 2000-01-01 00:00 Oslo |"
            else:
                with open(p, encoding="utf-8") as f:
                    s = f.read()
            if old not in s:
                print("SETUP ERROR: text to break not found for: " + name)
                return 2
            before = os.stat(p)
            with open(p, "w", encoding="utf-8") as f:
                f.write(s.replace(old, new, 1))
            code, failed, err = run_tests(folder)
        hit = sorted(failed & set(intended))
        if code != 0 and hit:
            print("%-45s caught by %s" % (name, ", ".join(hit)))
        elif code != 0:
            print("%-45s NOT CAUGHT by its own test (failed instead: %s)" % (name, ", ".join(sorted(failed)) or "none named"))
            bad += 1
        else:
            print("%-45s NOT CAUGHT" % name)
            bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
