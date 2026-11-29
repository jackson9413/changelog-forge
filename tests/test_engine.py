"""Engine tests for changelog-forge."""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from engine import analyze
from engine.checks import find_secrets, find_typos, run_checks
from engine.conventional import bump, classify, compare_versions, parse_version
from engine.parser import detect_format, parse_log
from engine.report import build_changelog, build_commits_csv, build_release_notes
from engine.samples import list_samples, load_sample
from engine.score import PROFILES


RAW_LOG = """commit 1111111111111111111111111111111111111111
Author: Ada Lovelace <ada@example.com>
Date:   Mon Nov 23 10:00:00 2026 -0600

    feat(api): add the thing (#12)

    A body that explains why the change was needed.

commit 2222222222222222222222222222222222222222
Author: Grace Hopper <grace@example.com>
Date:   Mon Nov 23 11:00:00 2026 -0600

    fix(api)!: remove the old field (#13)

    BREAKING CHANGE: the old field is gone. Use new_field instead.
"""


class ParserTests(unittest.TestCase):
    def test_detects_raw_format(self):
        self.assertEqual(detect_format(RAW_LOG), "raw")

    def test_raw_parse_reads_every_field(self):
        commits, fmt, warnings = parse_log(RAW_LOG)
        self.assertEqual(fmt, "raw")
        self.assertEqual(len(commits), 2)
        self.assertEqual(commits[0].author, "Ada Lovelace")
        self.assertEqual(commits[0].email, "ada@example.com")
        self.assertIn("feat(api)", commits[0].subject)
        self.assertIn("explains why", commits[0].body)
        self.assertEqual(warnings, [])

    def test_pipe_format(self):
        text = ("sha|author|email|date|subject|body\n"
                "abc1234|Ada|ada@example.com|2026-11-23|feat: add it|why\n")
        commits, fmt, _warnings = parse_log(text)
        self.assertEqual(fmt, "pipe")
        self.assertEqual(len(commits), 1)
        self.assertEqual(commits[0].subject, "feat: add it")

    def test_oneline_format(self):
        commits, fmt, warnings = parse_log("abc1234 feat: add it\ndef5678 fix: repair it\n")
        self.assertEqual(fmt, "oneline")
        self.assertEqual(len(commits), 2)
        self.assertTrue(warnings[0].startswith("Only commit subjects"))

    def test_bare_format(self):
        commits, fmt, _warnings = parse_log("feat: add it\nfix: repair it\n")
        self.assertEqual(fmt, "bare")
        self.assertEqual(len(commits), 2)

    def test_empty_input(self):
        commits, fmt, warnings = parse_log("")
        self.assertEqual(commits, [])
        self.assertEqual(fmt, "empty")
        self.assertTrue(warnings)


class ClassificationTests(unittest.TestCase):
    def test_feature_with_scope(self):
        commits, _fmt, _warnings = parse_log(RAW_LOG)
        cls = classify(commits[0])
        self.assertEqual(cls.type, "feat")
        self.assertEqual(cls.scope, "api")
        self.assertTrue(cls.valid)
        self.assertFalse(cls.breaking)
        self.assertIn("12", cls.refs)

    def test_breaking_change(self):
        commits, _fmt, _warnings = parse_log(RAW_LOG)
        cls = classify(commits[1])
        self.assertEqual(cls.type, "fix")
        self.assertTrue(cls.breaking)
        self.assertEqual(cls.breaking_note, "the old field is gone. Use new_field instead.")

    def test_merge_and_fixup_are_recognised(self):
        commits, _fmt, _warnings = parse_log(
            "Merge branch 'main' into feature\nfixup! feat: add it\n")
        self.assertTrue(classify(commits[0]).is_merge)
        self.assertTrue(classify(commits[1]).is_fixup)

    def test_non_conventional_is_flagged(self):
        commits, _fmt, _warnings = parse_log("Fixed the thing\n")
        cls = classify(commits[0])
        self.assertFalse(cls.valid)
        self.assertIn("not_conventional", cls.issues)


class SemverTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_version("1.4.2"), (1, 4, 2, ""))
        self.assertEqual(parse_version("v2.0.0"), (2, 0, 0, ""))
        self.assertIsNone(parse_version("release-2026-11"))
        self.assertIsNone(parse_version("1.4"))

    def test_bump(self):
        self.assertEqual(bump("1.4.2", "major"), "2.0.0")
        self.assertEqual(bump("1.4.2", "minor"), "1.5.0")
        self.assertEqual(bump("1.4.2", "patch"), "1.4.3")

    def test_compare(self):
        self.assertEqual(compare_versions("2.0.0", "1.9.0"), 1)
        self.assertEqual(compare_versions("1.5.0", "1.5.0"), 0)
        self.assertEqual(compare_versions("1.4.9", "1.5.0"), -1)


class RuleTests(unittest.TestCase):
    def test_typos_are_found(self):
        self.assertIn("recieve -> receive", find_typos("we recieve it"))
        self.assertEqual(find_typos("clean subject"), [])

    def test_secret_shapes_are_found(self):
        self.assertTrue(find_secrets("api_key = placeholder0000000000"))
        self.assertFalse(find_secrets("a normal commit body"))

    def test_duplicates_are_found(self):
        text = ("commit aaaaaaa1111111\nAuthor: A <a@example.com>\nDate:   Mon Nov 23 10:00:00 2026 -0600\n\n"
                "    feat: add it (#1)\n\n    body\n\n"
                "commit bbbbbbb2222222\nAuthor: A <a@example.com>\nDate:   Mon Nov 23 11:00:00 2026 -0600\n\n"
                "    feat: add it (#1)\n\n    body\n")
        commits, _fmt, _warnings = parse_log(text)
        classes = [classify(c) for c in commits]
        findings, _stats = run_checks(commits, classes, {"current_version": "1.0.0"})
        rules = set(f.rule for f in findings)
        self.assertIn("duplicate_subject", rules)
        self.assertIn("pr_ref_collision", rules)

    def test_secret_forces_a_low_score(self):
        report = analyze(RAW_LOG + "\ncommit 3333333333333333333333333333333333333333\n"
                         "Author: E <e@example.com>\nDate:   Mon Nov 23 12:00:00 2026 -0600\n\n"
                         "    feat: add it\n\n    api_key = placeholder0000000000\n",
                         current_version="1.0.0")
        rules = set(f["rule"] for f in report["findings"])
        self.assertIn("secret_in_commit", rules)
        self.assertLessEqual(report["score"], 30.0)


class ScoreTests(unittest.TestCase):
    def test_empty_release_scores_zero(self):
        report = analyze("", current_version="1.0.0")
        self.assertEqual(report["score"], 0.0)
        self.assertEqual(report["verdict"], "nothing_to_release")

    def test_every_profile_runs(self):
        for profile in PROFILES:
            report = analyze(RAW_LOG, current_version="1.0.0", profile=profile)
            self.assertIn(report["profile"], PROFILES)
            self.assertGreaterEqual(report["score"], 0.0)
            self.assertLessEqual(report["score"], 100.0)

    def test_version_mismatch_is_caught(self):
        log = ("commit 1111111111111111111111111111111111111111\n"
               "Author: A <a@example.com>\nDate:   Mon Nov 23 10:00:00 2026 -0600\n\n"
               "    feat(api): add the thing (#12)\n\n    A body that explains why.\n")
        report = analyze(log, current_version="1.0.0", target_version="3.0.0")
        rules = set(f["rule"] for f in report["findings"])
        self.assertIn("target_version_mismatch", rules)
        self.assertEqual(report["recommended_version"], "1.1.0")

    def test_caps_are_reported(self):
        report = analyze(RAW_LOG, current_version="1.0.0")
        self.assertIsInstance(report["caps"], list)
        self.assertEqual(len(report["axes"]), 5)


class ReportTests(unittest.TestCase):
    def test_changelog_has_sections(self):
        report = analyze(RAW_LOG, current_version="1.0.0")
        self.assertIn("### Added", report["changelog"])
        self.assertIn("### Fixed", report["changelog"])
        self.assertIn("**BREAKING**", report["changelog"])
        self.assertIn("## Breaking changes", report["release_notes"])

    def test_release_notes_name_the_upgrade_path(self):
        report = analyze(RAW_LOG, current_version="1.0.0")
        self.assertIn("## Upgrade notes", report["release_notes"])
        self.assertIn("## Full changelog", report["release_notes"])

    def test_csv_has_one_row_per_commit(self):
        report = analyze(RAW_LOG, current_version="1.0.0")
        lines = [line for line in report["commits_csv"].strip().splitlines() if line]
        self.assertEqual(len(lines), 3)

    def test_merges_are_excluded_by_default(self):
        text = RAW_LOG + "\ncommit 4444444444444444444444444444444444444444\nAuthor: A <a@example.com>\nDate:   Mon Nov 23 13:00:00 2026 -0600\n\n    Merge branch 'main'\n"
        report = analyze(text, current_version="1.0.0")
        merged = [c for c in report["commits"] if c["excluded_reason"] == "merge commit"]
        self.assertEqual(len(merged), 1)
        self.assertFalse(merged[0]["include"])

    def test_audit_markdown_lists_findings(self):
        report = analyze("Fixed the thing\n", current_version="1.0.0")
        self.assertIn("## Findings", report["audit_markdown"])


class SampleTests(unittest.TestCase):
    def test_six_samples_exist(self):
        samples = list_samples()
        self.assertEqual(len(samples), 6)
        for sample in samples:
            self.assertTrue(sample["available"])

    def test_samples_are_calibrated(self):
        expected = {
            "clean_release": (95.0, "ship_it"),
            "breaking_release": (90.0, "ship_it"),
            "messy_history": (30.0, "not_ready"),
            "duplicate_cherrypick": (30.0, "not_ready"),
            "secret_leak": (30.0, "risky"),
            "version_mismatch": (30.0, "not_ready"),
        }
        for sample_id, (floor, verdict) in expected.items():
            data = load_sample(sample_id)
            report = analyze(data["content"],
                             current_version=data["current_version"],
                             target_version=data["target_version"],
                             profile=data["profile"])
            self.assertGreaterEqual(report["score"], floor, sample_id)
            self.assertEqual(report["verdict"], verdict, sample_id)


if __name__ == "__main__":
    unittest.main()
