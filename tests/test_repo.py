import os
import re
import subprocess
import sys
import tempfile
import unittest

from .helpers import ROOT, read_text, write_text


def J(*parts):
    return ''.join(parts)  # keeps fixture secrets from being key-shaped in this file


class RepoTests(unittest.TestCase):
    def test_requirements_are_all_pinned(self):
        lines = [l.strip() for l in read_text(os.path.join(ROOT, "requirements.txt")).splitlines() if l.strip() and not l.startswith("#")]
        self.assertTrue(lines)
        for l in lines:
            self.assertRegex(l, r"^[A-Za-z0-9_.\-]+==[0-9][^=<>~ ]*$")
        self.assertIn("xai-sdk==1.21.0", lines)

    def test_license_is_mit(self):
        self.assertTrue(read_text(os.path.join(ROOT, "LICENSE")).startswith("MIT License"))

    def test_env_example_holds_only_the_placeholder(self):
        self.assertEqual(read_text(os.path.join(ROOT, ".env.example")).strip(), "XAI_API_KEY=your_key_here")

    def test_gitignore_keeps_secrets_and_logs_out(self):
        text = read_text(os.path.join(ROOT, ".gitignore")).split()
        for needle in (".env", ".venv/", "decisions.tsv"):
            self.assertIn(needle, text)

    def test_the_key_variable_is_read_in_one_module_only(self):
        hits = []
        for root, dirs, files in os.walk(os.path.join(ROOT, "cringe_index")):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for f in files:
                if f.endswith(".py") and "XAI_API_KEY" in read_text(os.path.join(root, f)):
                    hits.append(f)
        self.assertEqual(hits, ["grok_client.py"])

    def test_no_repo_file_holds_real_feed_items(self):
        # the real radar fixtures must not be copied in
        self.assertFalse(os.path.exists(os.path.join(ROOT, "tests", "data", "real")))
        for name in os.listdir(os.path.join(ROOT, "samples", "feeds")):
            self.assertIn("SYNTHETIC", read_text(os.path.join(ROOT, "samples", "feeds", name)))

    def test_source_files_parse_as_python_3_10(self):
        import ast
        for base in ("cringe_index", "tests", "scripts"):
            for root, dirs, files in os.walk(os.path.join(ROOT, base)):
                for f in files:
                    if f.endswith(".py"):
                        src = read_text(os.path.join(root, f))
                        ast.parse(src, f, feature_version=(3, 10))

    def feeds_data(self):
        import json
        return json.loads(read_text(os.path.join(ROOT, "cringe_index", "data", "feeds.json")))["feeds"]

    def test_feeds_file_has_no_guardian_bbc_or_google_news(self):
        text = read_text(os.path.join(ROOT, "cringe_index", "data", "feeds.json"))
        for needle in ("theguardian", "bbci", "bbc.co", "news.google.com"):
            self.assertNotIn(needle, text)

    def test_each_built_in_feed_has_a_tier_a_saved_terms_file_and_a_row_in_the_docs(self):
        docs = read_text(os.path.join(ROOT, "docs", "feeds.md"))
        for f in self.feeds_data():
            self.assertIn(f["tier"], ("ok", "unclear", "personal"))
            self.assertTrue(os.path.isfile(os.path.join(ROOT, "evidence", "feed-terms", f["terms"])), f["id"])
            self.assertIn("`" + f["id"] + "`", docs)

    def test_docs_verdicts_match_the_tiers(self):
        docs = read_text(os.path.join(ROOT, "docs", "feeds.md"))
        word = {"ok": "| OK |", "unclear": "| Unclear |", "personal": "| Personal use only |"}
        for f in self.feeds_data():
            row = [l for l in docs.splitlines() if "`" + f["id"] + "`" in l and l.startswith("|")][0]
            self.assertIn(word[f["tier"]], row, f["id"])

    def test_every_quote_in_the_docs_is_in_the_saved_file(self):
        docs = read_text(os.path.join(ROOT, "docs", "feeds.md"))
        pairs = re.findall(r'^- `(evidence/feed-terms/[^`]+)`: "(.+)"$', docs, re.M)
        self.assertGreaterEqual(len(pairs), 15)
        for path, quote in pairs:
            saved = re.sub(r"\s+", " ", read_text(os.path.join(ROOT, path)))
            self.assertIn(re.sub(r"\s+", " ", quote), saved, path)

    def test_every_quote_in_the_x_docs_is_in_the_saved_file(self):
        docs = read_text(os.path.join(ROOT, "docs", "x-source.md"))
        pairs = re.findall(r'^- `(evidence/x-terms/[^`]+)`: "(.+)"$', docs, re.M)
        self.assertGreaterEqual(len(pairs), 9)
        for path, quote in pairs:
            saved = re.sub(r"\s+", " ", read_text(os.path.join(ROOT, path)))
            self.assertIn(re.sub(r"\s+", " ", quote), saved, path)

    def test_each_saved_x_terms_file_names_its_source_and_save_time(self):
        folder = os.path.join(ROOT, "evidence", "x-terms")
        names = sorted(os.listdir(folder))
        self.assertGreaterEqual(len(names), 6)
        for n in names:
            head = read_text(os.path.join(folder, n))[:600]
            self.assertIn("https://", head, n)
            self.assertIn("2026-12-15", head, n)


class SecretScanTests(unittest.TestCase):
    def scan(self, folder):
        return subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "secret_scan.py"), folder], capture_output=True, text=True)

    def test_repo_has_no_key_shaped_strings(self):
        r = self.scan(ROOT)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_scanner_catches_key_shaped_strings(self):
        samples = {
            "xai": "key = '" + "xai-" + J("Ab3dE6gH", "9jK2mN5p", "Q8sT1vW4", "yZ7") + "'",
            "sk": "OPENAI=" + "sk-" + J("proj_AbC", "dEfGhIjK", "lMnOpQrS", "t1234"),
            "gh": "t = " + "ghp_" + J("A1b2C3d4", "E5f6G7h8", "I9j0K1l2", "M3n4O5p6"),
            "assign": 'api_key = "' + J("q9Zx7Lm2", "Vb8Nc4Rt", "6Ys1Hd3F", "g5") + '"',
            "pem": "-----BEGIN " + "RSA PRIVATE KEY-----",
            "random": "x = " + J("Zk3Qp9Lm", "2Xv7Bn4R", "t8Ys1Hd6", "Fg5Jw0Cq", "2Ea"),
        }
        for name, line in samples.items():
            with tempfile.TemporaryDirectory() as d:
                write_text(os.path.join(d, "f.txt"), line + "\n")
                r = self.scan(d)
                self.assertEqual(r.returncode, 1, name + ": " + r.stdout)
                self.assertNotIn(line.split("=")[-1].strip(" '\"")[:12], r.stdout)  # the secret itself is not printed

    def test_scanner_allows_the_placeholder_and_plain_text(self):
        with tempfile.TemporaryDirectory() as d:
            write_text(os.path.join(d, "a.txt"), "XAI_API_KEY=your_key_here\nplain words only\nhttps://example.test/" + J("Zk3Qp9Lm", "2Xv7Bn4R", "t8Ys1Hd6", "Fg5Jw0Cq", "2Ea") + "\n")
            self.assertEqual(self.scan(d).returncode, 0)


if __name__ == "__main__":
    unittest.main()
