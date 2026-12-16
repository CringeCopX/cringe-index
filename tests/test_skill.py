import os
import re
import shlex
import unittest

from cringe_index.cli import make_parser

from .helpers import ROOT, read_text

SKILL = os.path.join(ROOT, "skills", "cringe-index-daily", "SKILL.md")


class SkillTests(unittest.TestCase):
    def test_every_command_in_the_skill_parses(self):
        text = read_text(SKILL)
        cmds = re.findall(r"^\s*(?:- .*?`)?(python3 -m cringe_index [^`\n]+)", text, re.M)
        self.assertGreaterEqual(len(cmds), 4)
        for c in cmds:
            c = c.replace("$RUN", "runs/2026-12-15").replace("$DAY", "2026-12-15")
            args = shlex.split(c)[3:]
            try:
                make_parser().parse_args(args)
            except SystemExit:
                self.fail("the skill shows a command the CLI rejects: " + c)

    def test_skill_has_front_matter_and_names_no_install_path(self):
        text = read_text(SKILL)
        self.assertTrue(text.startswith("---\nname: cringe-index-daily\n"))
        self.assertNotIn("/home/box/agent-data", text)

    def test_skill_files_paths_match_what_the_code_writes(self):
        text = read_text(SKILL)
        for name in ("prompt.md", "items.json", "prepare.json", "ingest.json", "incidents.jsonl", "decisions.tsv"):
            self.assertIn(name, text)


if __name__ == "__main__":
    unittest.main()
