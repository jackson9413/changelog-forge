"""Built-in sample logs."""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLES_DIR = os.path.join(ROOT, "samples")

SAMPLE_META: Dict[str, Dict[str, Any]] = {
    "clean_release": {
        "title": "Clean release",
        "description": "Ten well formed conventional commits with scopes, issue "
                       "references and real bodies. The control case.",
        "current_version": "1.4.2",
        "target_version": "",
        "profile": "general",
    },
    "breaking_release": {
        "title": "Breaking release",
        "description": "A major version release with a marked breaking "
                       "change, a migration path and a version bump that "
                       "matches the range.",
        "current_version": "2.3.0",
        "target_version": "3.0.0",
        "profile": "release_gate",
    },
    "messy_history": {
        "title": "Messy history",
        "description": "No conventional commits, typos, past tense subjects, a "
                       "WIP marker, an unknown type and a 120 character "
                       "subject.",
        "current_version": "v0.9",
        "target_version": "",
        "profile": "general",
    },
    "duplicate_cherrypick": {
        "title": "Duplicate and cherry picked commits",
        "description": "The same fix committed four times under one pull "
                       "request number, plus a merge commit and a fixup.",
        "current_version": "3.2.1",
        "target_version": "",
        "profile": "changelog_cleanup",
    },
    "secret_leak": {
        "title": "Credential in a commit message",
        "description": "A credential shaped string pasted into a commit body. "
                       "It is published to everyone who can read the log.",
        "current_version": "1.0.3",
        "target_version": "",
        "profile": "release_gate",
    },
    "version_mismatch": {
        "title": "Version mismatch",
        "description": "A release candidate whose version is not semver and "
                       "whose target version contradicts the changes in the "
                       "range.",
        "current_version": "1.8.3",
        "target_version": "2.0.0",
        "profile": "release_gate",
    },
}


def list_samples() -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for sample_id, meta in SAMPLE_META.items():
        path = os.path.join(SAMPLES_DIR, sample_id + ".txt")
        out.append({
            "id": sample_id,
            "title": meta["title"],
            "description": meta["description"],
            "current_version": meta["current_version"],
            "target_version": meta["target_version"],
            "profile": meta["profile"],
            "available": os.path.exists(path),
        })
    return out


def load_sample(sample_id: str) -> Optional[Dict[str, Any]]:
    meta = SAMPLE_META.get(sample_id)
    if not meta:
        return None
    path = os.path.join(SAMPLES_DIR, sample_id + ".txt")
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as handle:
        content = handle.read()
    data = {"id": sample_id, "content": content}
    data.update(meta)
    return data
