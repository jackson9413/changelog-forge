"""Boot the real server and hit it, to prove the app actually runs."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ["CHANGELOG_FORGE_DB"] = os.path.join(tempfile.gettempdir(), "changelog_forge_smoke.db")

from werkzeug.serving import make_server

import app as app_module


def fetch(path, payload=None):
    url = "http://127.0.0.1:5019" + path
    if payload is None:
        with urllib.request.urlopen(url, timeout=10) as response:
            return response.status, response.read().decode("utf-8")
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.status, response.read().decode("utf-8")


def main() -> int:
    server = make_server("127.0.0.1", 5019, app_module.app)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        status, body = fetch("/api/health")
        print("health", status, body.strip())
        status, body = fetch("/")
        print("index", status, "changelog-forge" in body)
        status, body = fetch("/static/app.js")
        print("app.js", status, len(body))
        status, body = fetch("/api/samples")
        print("samples", status, len(json.loads(body)["samples"]))
        status, body = fetch("/api/analyze", {
            "log": "feat(api): add the thing (#12)",
            "current_version": "1.4.2",
        })
        report = json.loads(body)
        print("analyze", status, report["score"], report["verdict"],
              report["recommended_version"])
        status, body = fetch("/api/export/changelog", {
            "log": "feat(api): add the thing (#12)",
            "current_version": "1.4.2",
        })
        print("export", status, "### Added" in body)
    finally:
        server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
