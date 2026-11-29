"""Frontend and backend contract tests."""
from __future__ import annotations

import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from engine import analyze
from engine.samples import load_sample

TOP_LEVEL_KEYS = [
    "score", "verdict", "axes", "findings", "fix_plan", "stats", "commits",
    "changelog", "release_notes", "commits_csv", "recommended_version",
    "recommended_reason", "caps", "warnings", "log_format", "profile",
    "profile_label", "current_version", "target_version", "version",
]

# Keys the browser code reads directly out of the report object.
FRONTEND_KEYS = [
    "score", "verdict", "axes", "findings", "fix_plan", "stats", "commits",
    "changelog", "release_notes", "recommended_version", "recommended_reason",
    "caps", "warnings", "log_format", "profile", "profile_label",
]

AXIS_KEYS = ["name", "label", "weight", "score", "detail"]
FINDING_KEYS = ["rule", "severity", "axis", "title", "evidence", "why", "fix", "sha"]
FIX_KEYS = ["rule", "title", "severity", "axis", "score_gain", "action"]
COMMIT_KEYS = ["sha", "short_sha", "author", "date", "subject", "type",
               "type_label", "scope", "description", "breaking", "refs",
               "include", "excluded_reason", "suggested_subject", "conventional"]


def read(name: str) -> str:
    path = os.path.join(ROOT, "static", name)
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.js = read("app.js")
        self.html = read("index.html")
        data = load_sample("clean_release")
        self.report = analyze(data["content"], current_version="1.4.2")

    def test_backend_exposes_every_top_level_key(self):
        for key in TOP_LEVEL_KEYS:
            self.assertIn(key, self.report, key)

    def test_frontend_uses_every_top_level_key(self):
        for key in FRONTEND_KEYS:
            self.assertIn(key, self.js, key)

    def test_axis_shape_matches_the_frontend(self):
        for axis in self.report["axes"]:
            for key in AXIS_KEYS:
                self.assertIn(key, axis, key)
        for key in AXIS_KEYS:
            self.assertIn(key, self.js, key)

    def test_finding_shape_matches_the_frontend(self):
        broken = analyze("Fixed the thing\n", current_version="1.0.0")
        self.assertTrue(broken["findings"])
        for finding in broken["findings"]:
            for key in FINDING_KEYS:
                self.assertIn(key, finding, key)
        for key in FINDING_KEYS:
            self.assertIn(key, self.js, key)

    def test_fix_plan_shape_matches_the_frontend(self):
        broken = analyze("Fixed the thing\n", current_version="1.0.0")
        for fix in broken["fix_plan"]:
            for key in FIX_KEYS:
                self.assertIn(key, fix, key)
        for key in FIX_KEYS:
            self.assertIn(key, self.js, key)

    def test_commit_shape_matches_the_frontend(self):
        for commit in self.report["commits"]:
            for key in COMMIT_KEYS:
                self.assertIn(key, commit, key)
        for key in COMMIT_KEYS:
            self.assertIn(key, self.js, key)

    def test_every_element_the_script_reads_exists_in_the_page(self):
        ids = set(re.findall(r'byId\("([^"]+)"\)', self.js))
        self.assertTrue(ids)
        for element_id in ids:
            self.assertIn('id="' + element_id + '"', self.html, element_id)

    def test_every_tab_has_a_panel(self):
        tabs = set(re.findall(r'data-tab="([^"]+)"', self.html))
        self.assertTrue(tabs)
        for name in tabs:
            self.assertIn('id="panel-' + name + '"', self.html, name)
        self.assertIn('"panel-" + key', self.js)

    def test_the_script_calls_the_real_endpoints(self):
        for path in ["/api/analyze", "/api/samples", "/api/releases",
                     "/api/profiles", "/api/export/"]:
            self.assertIn(path, self.js, path)

    def test_no_external_resources(self):
        for marker in ["http://", "https://cdn", "unpkg", "googleapis"]:
            self.assertNotIn(marker, self.js, marker)
            self.assertNotIn(marker, self.html, marker)


if __name__ == "__main__":
    unittest.main()
