"""Flask API and UI for changelog-forge."""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from flask import Flask, Response, jsonify, request, send_from_directory

from engine import analyze
from engine.samples import list_samples, load_sample
from engine.score import PROFILES

ROOT = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(ROOT, "static")
DATA_DIR = os.path.join(ROOT, "data")
DB_PATH = os.environ.get("CHANGELOG_FORGE_DB") or os.path.join(DATA_DIR, "releases.db")

app = Flask(__name__, static_folder=None)


def get_db() -> sqlite3.Connection:
    directory = os.path.dirname(DB_PATH)
    if directory and not os.path.exists(directory):
        os.makedirs(directory, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_db() -> None:
    connection = get_db()
    connection.execute(
        "CREATE TABLE IF NOT EXISTS releases ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT,"
        "created_at TEXT NOT NULL,"
        "current_version TEXT,"
        "target_version TEXT,"
        "recommended_version TEXT,"
        "version TEXT,"
        "profile TEXT,"
        "score REAL,"
        "verdict TEXT,"
        "commit_count INTEGER,"
        "log_text TEXT,"
        "report_json TEXT,"
        "rating INTEGER,"
        "notes TEXT)"
    )
    connection.commit()
    connection.close()


init_db()


def row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    data = dict(row)
    report = data.pop("report_json", None)
    data["report"] = json.loads(report) if report else None
    return data


def payload_from_request() -> Dict[str, Any]:
    body = request.get_json(silent=True) or {}
    return {
        "log": body.get("log") or "",
        "current_version": (body.get("current_version") or "").strip(),
        "target_version": (body.get("target_version") or "").strip(),
        "repo_url": (body.get("repo_url") or "").strip(),
        "profile": body.get("profile") or "general",
        "include_noise": bool(body.get("include_noise")),
    }


def run_analysis(payload: Dict[str, Any]) -> Dict[str, Any]:
    profile = payload.get("profile") or "general"
    if profile not in PROFILES:
        profile = "general"
    return analyze(
        payload.get("log") or "",
        current_version=payload.get("current_version") or "",
        target_version=payload.get("target_version") or "",
        repo_url=payload.get("repo_url") or "",
        profile=profile,
        include_noise=bool(payload.get("include_noise")),
    )


@app.route("/")
def index():
    return send_from_directory(STATIC_DIR, "index.html")


@app.route("/static/<path:filename>")
def static_files(filename: str):
    return send_from_directory(STATIC_DIR, filename)


@app.route("/api/health")
def health():
    return jsonify({"status": "ok", "service": "changelog-forge"})


@app.route("/api/profiles")
def profiles():
    return jsonify({"profiles": sorted(PROFILES.keys())})


@app.route("/api/samples")
def samples():
    return jsonify({"samples": list_samples()})


@app.route("/api/samples/<sample_id>")
def sample(sample_id: str):
    data = load_sample(sample_id)
    if not data:
        return jsonify({"error": "unknown sample"}), 404
    return jsonify(data)


@app.route("/api/analyze", methods=["POST"])
def analyze_endpoint():
    payload = payload_from_request()
    report = run_analysis(payload)
    return jsonify(report)


@app.route("/api/releases", methods=["GET"])
def list_releases():
    connection = get_db()
    rows = connection.execute(
        "SELECT id, created_at, current_version, recommended_version, version, "
        "profile, score, verdict, commit_count, rating, notes "
        "FROM releases ORDER BY id DESC").fetchall()
    connection.close()
    return jsonify({"releases": [dict(row) for row in rows]})


@app.route("/api/releases", methods=["POST"])
def save_release():
    payload = payload_from_request()
    report = run_analysis(payload)
    body = request.get_json(silent=True) or {}
    rating = body.get("rating")
    notes = body.get("notes") or ""
    connection = get_db()
    cursor = connection.execute(
        "INSERT INTO releases (created_at, current_version, target_version, "
        "recommended_version, version, profile, score, verdict, commit_count, "
        "log_text, report_json, rating, notes) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
            report.get("current_version") or "",
            report.get("target_version") or "",
            report.get("recommended_version") or "",
            report.get("version") or "",
            report.get("profile") or "general",
            report.get("score") or 0.0,
            report.get("verdict") or "",
            report.get("stats", {}).get("total", 0),
            payload.get("log") or "",
            json.dumps(report),
            int(rating) if rating else None,
            notes,
        ))
    connection.commit()
    release_id = cursor.lastrowid
    row = connection.execute("SELECT * FROM releases WHERE id = ?", (release_id,)).fetchone()
    connection.close()
    return jsonify({"release": row_to_dict(row)}), 201


@app.route("/api/releases/<int:release_id>")
def get_release(release_id: int):
    connection = get_db()
    row = connection.execute("SELECT * FROM releases WHERE id = ?", (release_id,)).fetchone()
    connection.close()
    if row is None:
        return jsonify({"error": "release not found"}), 404
    return jsonify({"release": row_to_dict(row)})


@app.route("/api/releases/<int:release_id>", methods=["POST"])
def update_release(release_id: int):
    body = request.get_json(silent=True) or {}
    connection = get_db()
    row = connection.execute("SELECT id FROM releases WHERE id = ?", (release_id,)).fetchone()
    if row is None:
        connection.close()
        return jsonify({"error": "release not found"}), 404
    rating = body.get("rating")
    notes = body.get("notes")
    if rating is not None:
        connection.execute("UPDATE releases SET rating = ? WHERE id = ?",
                           (int(rating), release_id))
    if notes is not None:
        connection.execute("UPDATE releases SET notes = ? WHERE id = ?",
                           (notes, release_id))
    connection.commit()
    row = connection.execute("SELECT * FROM releases WHERE id = ?", (release_id,)).fetchone()
    connection.close()
    return jsonify({"release": row_to_dict(row)})


@app.route("/api/releases/<int:release_id>", methods=["DELETE"])
def delete_release(release_id: int):
    connection = get_db()
    connection.execute("DELETE FROM releases WHERE id = ?", (release_id,))
    connection.commit()
    connection.close()
    return jsonify({"deleted": release_id})


def export_payload(report: Dict[str, Any], fmt: str):
    if fmt == "json":
        return json.dumps(report, indent=2), "application/json"
    if fmt == "changelog":
        return report.get("changelog", ""), "text/markdown"
    if fmt == "release-notes":
        return report.get("release_notes", ""), "text/markdown"
    if fmt == "csv":
        return report.get("commits_csv", ""), "text/csv"
    return report.get("audit_markdown", ""), "text/markdown"


@app.route("/api/releases/<int:release_id>/export/<fmt>")
def export_release(release_id: int, fmt: str):
    connection = get_db()
    row = connection.execute("SELECT report_json FROM releases WHERE id = ?",
                              (release_id,)).fetchone()
    connection.close()
    if row is None or not row["report_json"]:
        return jsonify({"error": "release not found"}), 404
    report = json.loads(row["report_json"])
    body, mimetype = export_payload(report, fmt)
    return Response(body, mimetype=mimetype)


@app.route("/api/export/<fmt>", methods=["POST"])
def export_now(fmt: str):
    payload = payload_from_request()
    report = run_analysis(payload)
    body, mimetype = export_payload(report, fmt)
    return Response(body, mimetype=mimetype)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5011"))
    app.run(host="127.0.0.1", port=port, debug=False)
