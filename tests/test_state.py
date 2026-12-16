import os
import subprocess
import sys
import unittest

from .helpers import ROOT, tmpdir, write_text

SCRIPT = os.path.join(ROOT, "scripts", "make_state.py")


def run(*args):
    return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True)


class MakeStateTests(unittest.TestCase):
    def setup(self, d, stated):
        write_text(os.path.join(d, "a.txt"), "x")
        os.utime(os.path.join(d, "a.txt"), (1797300000, 1797300000))  # 2026-12-15 02:00 UTC = 03:00 Oslo
        state = os.path.join(d, "state.md")
        write_text(state, "# t\n| file | modified |\n|---|---|\n| a.txt | %s Oslo |\ntext | not a row |\n" % stated)
        return state

    def test_check_passes_when_every_row_matches_stat(self):
        with tmpdir() as d:
            state = self.setup(d, "2026-12-15 03:00")
            r = run("--check", "--root", d, "--state", state)
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertIn("all 1 time rows match", r.stdout)

    def test_check_fails_and_names_a_stale_row_without_changing_the_file(self):
        with tmpdir() as d:
            state = self.setup(d, "2026-12-15 01:00")
            before = open(state, encoding="utf-8").read()
            r = run("--check", "--root", d, "--state", state)
            self.assertEqual(r.returncode, 1)
            self.assertIn("state.md:4: a.txt says 2026-12-15 01:00, stat says 2026-12-15 03:00", r.stdout)
            self.assertEqual(open(state, encoding="utf-8").read(), before)

    def test_rewrite_fixes_rows_and_leaves_other_lines(self):
        with tmpdir() as d:
            state = self.setup(d, "2026-12-15 01:00")
            self.assertEqual(run("--root", d, "--state", state).returncode, 0)
            text = open(state, encoding="utf-8").read()
            self.assertIn("| a.txt | 2026-12-15 03:00 Oslo |", text)
            self.assertIn("text | not a row |", text)
            self.assertEqual(run("--check", "--root", d, "--state", state).returncode, 0)

    def test_a_row_for_a_missing_file_is_an_error(self):
        with tmpdir() as d:
            state = self.setup(d, "2026-12-15 03:00")
            write_text(state, open(state, encoding="utf-8").read() + "| gone.txt | 2026-12-15 03:00 Oslo |\n")
            self.assertEqual(run("--check", "--root", d, "--state", state).returncode, 2)

    def test_without_a_state_file_the_check_says_so(self):
        with tmpdir() as d:
            r = run("--check", "--root", d)
            self.assertEqual(r.returncode, 0)
            self.assertIn("skipped", r.stdout)

    def test_this_repos_state_md_matches_stat_when_it_exists(self):
        r = run("--check")
        self.assertEqual(r.returncode, 0, r.stdout)


if __name__ == "__main__":
    unittest.main()
