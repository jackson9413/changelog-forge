"""API tests for changelog-forge."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ["CHANGELOG_FORGE_DB"] = os.path.join(tempfile.gettempdir(), "changelog_forge_test.db")

import app as app_module
from engine.samples import load_sample


class ApiTests(unittest.TestCase):
    def setUp(self):
        app_module.app.config["TESTING"] = True
        self.client = app_module.app.test_client()
        self.data = load_sample("clean_release")

    def test_health(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "ok")

    def test_index_is_served(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"changelog-forge", response.data)

    def test_static_is_served(self):
        response = self.client.get("/static/app.js")
        self.assertEqual(response.status_code, 200)

    def test_samples_listing(self):
        response = self.client.get("/api/samples")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.get_json()["samples"]), 6)

    def test_single_sample(self):
        response = self.client.get("/api/samples/clean_release")
        self.assertEqual(response.status_code, 200)
        self.assertIn("feat(api)", response.get_json()["content"])

    def test_unknown_sample(self):
        response = self.client.get("/api/samples/nope")
        self.assertEqual(response.status_code, 404)

    def test_profiles(self):
        response = self.client.get("/api/profiles")
        self.assertEqual(response.status_code, 200)
        self.assertIn("release_gate", response.get_json()["profiles"])

    def test_analyze_returns_a_report(self):
        response = self.client.post("/api/analyze", json={
            "log": self.data["content"],
            "current_version": "1.4.2",
        })
        self.assertEqual(response.status_code, 200)
        report = response.get_json()
        for key in ["score", "verdict", "axes", "findings", "fix_plan", "stats",
                    "commits", "changelog", "release_notes", "commits_csv",
                    "recommended_version", "caps", "warnings", "log_format"]:
            self.assertIn(key, report)
        self.assertEqual(report["stats"]["total"], 10)

    def test_analyze_with_empty_log(self):
        response = self.client.post("/api/analyze", json={"log": ""})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["verdict"], "nothing_to_release")

    def test_unknown_profile_falls_back(self):
        response = self.client.post("/api/analyze", json={
            "log": self.data["content"], "profile": "not-a-profile"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["profile"], "general")

    def test_release_lifecycle(self):
        created = self.client.post("/api/releases", json={
            "log": self.data["content"], "current_version": "1.4.2",
            "rating": 4, "notes": "shipped on friday"})
        self.assertEqual(created.status_code, 201)
        release = created.get_json()["release"]
        release_id = release["id"]
        self.assertEqual(release["rating"], 4)
        self.assertEqual(release["notes"], "shipped on friday")
        self.assertIsNotNone(release["report"])

        listing = self.client.get("/api/releases")
        self.assertEqual(listing.status_code, 200)
        self.assertTrue(len(listing.get_json()["releases"]) >= 1)

        fetched = self.client.get("/api/releases/" + str(release_id))
        self.assertEqual(fetched.status_code, 200)

        updated = self.client.post("/api/releases/" + str(release_id),
                                    json={"rating": 5, "notes": "went well"})
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["release"]["rating"], 5)

        exported = self.client.get("/api/releases/" + str(release_id) + "/export/changelog")
        self.assertEqual(exported.status_code, 200)
        self.assertIn(b"### Added", exported.data)

        deleted = self.client.delete("/api/releases/" + str(release_id))
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.client.get("/api/releases/" + str(release_id)).status_code, 404)

    def test_export_now(self):
        response = self.client.post("/api/export/changelog", json={
            "log": self.data["content"], "current_version": "1.4.2"})
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"### Added", response.data)

    def test_export_json(self):
        response = self.client.post("/api/export/json", json={
            "log": self.data["content"], "current_version": "1.4.2"})
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"release_notes", response.data)


if __name__ == "__main__":
    unittest.main()
