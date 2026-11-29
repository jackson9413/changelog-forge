"""Scoring: five axes, structural caps, and a prioritised fix plan."""
from __future__ import annotations

from typing import Any, Dict, List

from .model import AxisScore, Finding, Fix

AXES = [
    ("hygiene", "Commit hygiene", "Are the commit messages well formed?"),
    ("impact", "Release impact clarity", "Do readers know what changed and what breaks?"),
    ("version", "Version discipline", "Does the version number tell the truth?"),
    ("traceability", "Traceability", "Can a reader get from a line to the work?"),
    ("changelog", "Changelog hygiene", "Will the generated notes read cleanly?"),
]

PROFILES = {
    "general": {
        "hygiene": 0.25, "impact": 0.25, "version": 0.15,
        "traceability": 0.15, "changelog": 0.20,
    },
    "release_gate": {
        "hygiene": 0.15, "impact": 0.35, "version": 0.25,
        "traceability": 0.10, "changelog": 0.15,
    },
    "changelog_cleanup": {
        "hygiene": 0.20, "impact": 0.10, "version": 0.10,
        "traceability": 0.10, "changelog": 0.50,
    },
    "contributor_review": {
        "hygiene": 0.35, "impact": 0.15, "version": 0.05,
        "traceability": 0.35, "changelog": 0.10,
    },
    "hotfix": {
        "hygiene": 0.20, "impact": 0.45, "version": 0.20,
        "traceability": 0.10, "changelog": 0.05,
    },
}

PROFILE_LABELS = {
    "general": "General release review",
    "release_gate": "Release gate (is this safe to publish)",
    "changelog_cleanup": "Changelog cleanup (is the generated note clean)",
    "contributor_review": "Contributor review (is this history readable)",
    "hotfix": "Hotfix (is the urgency covered by the notes)",
}

SEVERITY_WEIGHT = {"critical": 25.0, "high": 12.0, "medium": 5.0, "low": 2.0, "info": 0.5}

GAIN_SHARE = {"critical": 0.30, "high": 0.18, "medium": 0.08, "low": 0.03, "info": 0.01}

SEVERITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def score_axes(findings: List[Finding], stats: Dict[str, Any],
               profile: str) -> List[AxisScore]:
    weights = PROFILES.get(profile, PROFILES["general"])
    total_commits = max(1, int(stats.get("total") or 0))
    raw = dict((name, 100.0) for name, _, _ in AXES)
    for finding in findings:
        weight = SEVERITY_WEIGHT.get(finding.severity, 2.0)
        if finding.severity == "critical":
            factor = 1.0
        elif finding.sha:
            factor = 0.35 + 0.65 * min(1.0, finding.count / total_commits)
        else:
            factor = 1.0
        raw[finding.axis] = raw.get(finding.axis, 100.0) - weight * factor
    scores = []
    for name, label, detail in AXES:
        scores.append(AxisScore(name=name, label=label, weight=weights.get(name, 0.2),
                                score=round(_clamp(raw.get(name, 100.0)), 1), detail=detail))
    return scores


def apply_caps(scores: List[AxisScore], findings: List[Finding],
               stats: Dict[str, Any]) -> List[str]:
    """Return the list of cap messages that were applied."""
    rules = set(f.rule for f in findings)
    caps: List[str] = []
    by_name = dict((s.name, s) for s in scores)

    def cap_axis(name: str, value: float, message: str) -> None:
        axis = by_name.get(name)
        if axis is None:
            return
        if axis.score > value:
            axis.score = value
            caps.append(message)

    if "secret_in_commit" in rules:
        cap_axis("impact", 30.0, "A credential in a commit caps release impact at 30.")
    if "breaking_without_note" in rules or "breaking_without_bang" in rules:
        cap_axis("impact", 35.0, "An undocumented breaking change caps release impact at 35.")
    if "breaking_migration_missing" in rules:
        cap_axis("impact", 55.0, "A breaking change without migration guidance caps release impact at 55.")
    if "no_user_facing_changes" in rules:
        cap_axis("impact", 45.0, "A release with nothing user facing caps release impact at 45.")
    if stats.get("non_conventional_ratio", 0) > 0.6:
        cap_axis("hygiene", 30.0, "Almost no commit follows the convention, which caps commit hygiene at 30.")
    elif stats.get("non_conventional_ratio", 0) > 0.4:
        cap_axis("hygiene", 40.0, "Most commits are not conventional, which caps commit hygiene at 40.")
    if stats.get("fixup_ratio", 0) > 0.1:
        cap_axis("hygiene", 50.0, "Too many fixup commits, which caps commit hygiene at 50.")
    if stats.get("merge_ratio", 0) > 0.3:
        cap_axis("hygiene", 55.0, "Too many merge commits, which caps commit hygiene at 55.")
    if stats.get("typo_ratio", 0) > 0.1:
        cap_axis("hygiene", 60.0, "A high typo rate caps commit hygiene at 60.")
    if "version_malformed" in rules or "target_version_malformed" in rules:
        cap_axis("version", 35.0, "A version that is not semver caps version discipline at 35.")
    elif "version_missing" in rules:
        cap_axis("version", 60.0, "No current version was supplied, which caps version discipline at 60.")
    if "target_version_mismatch" in rules:
        cap_axis("version", 35.0, "A target version that contradicts the changes caps version discipline at 35.")
    if "author_identity_conflict" in rules:
        cap_axis("traceability", 55.0, "Conflicting author identities cap traceability at 55.")
    if stats.get("duplicate_ratio", 0) > 0.4:
        cap_axis("traceability", 35.0, "Most of the range is duplicated, which caps traceability at 35.")
    elif stats.get("duplicate_ratio", 0) > 0.15 or "duplicate_subject" in rules:
        cap_axis("traceability", 45.0, "Duplicate commits cap traceability at 45.")
    if "pr_ref_collision" in rules:
        cap_axis("traceability", 50.0, "Colliding pull request references cap traceability at 50.")
    return caps


def overall_score(scores: List[AxisScore]) -> float:
    total = 0.0
    for axis in scores:
        total += axis.score * axis.weight
    return round(_clamp(total), 1)


def apply_overall_caps(score: float, findings: List[Finding],
                     stats: Dict[str, Any]) -> Any:
    """Cap the overall score for structural problems. Returns (score, caps)."""
    rules = set(f.rule for f in findings)
    caps: List[str] = []

    def cap(value: float, message: str) -> None:
        nonlocal score
        if score > value:
            score = value
            caps.append(message)

    if "secret_in_commit" in rules:
        cap(30.0, "A credential in a commit caps the overall score at 30.")
    if "breaking_without_note" in rules or "breaking_without_bang" in rules:
        cap(55.0, "An undocumented breaking change caps the overall score at 55.")
    if "breaking_migration_missing" in rules:
        cap(60.0, "A breaking change without migration guidance caps the overall score at 60.")
    if stats.get("non_conventional_ratio", 0) > 0.6:
        cap(42.0, "Almost no commit follows the convention, which caps the overall score at 42.")
    elif stats.get("non_conventional_ratio", 0) > 0.4:
        cap(55.0, "Most commits are not conventional, which caps the overall score at 55.")
    if stats.get("fixup_ratio", 0) > 0.1:
        cap(65.0, "Too many fixup commits, which caps the overall score at 65.")
    if stats.get("merge_ratio", 0) > 0.3:
        cap(70.0, "Too many merge commits, which caps the overall score at 70.")
    if stats.get("duplicate_ratio", 0) > 0.4:
        cap(40.0, "Most of the range is duplicated, which caps the overall score at 40.")
    elif stats.get("duplicate_ratio", 0) > 0.15:
        cap(60.0, "Duplicate commits cap the overall score at 60.")
    if "target_version_mismatch" in rules:
        cap(70.0, "A target version that contradicts the changes caps the overall score at 70.")
    if "version_malformed" in rules or "target_version_malformed" in rules:
        cap(65.0, "A version that is not semver caps the overall score at 65.")
    if "no_user_facing_changes" in rules:
        cap(60.0, "A release with nothing user facing caps the overall score at 60.")
    if "empty_release" in rules:
        cap(0.0, "There is nothing to release, so the score is 0.")
    return round(score, 1), caps


def verdict_for(score: float, empty: bool) -> str:
    if empty:
        return "nothing_to_release"
    if score >= 90:
        return "ship_it"
    if score >= 78:
        return "release_ready"
    if score >= 65:
        return "mostly_ready"
    if score >= 50:
        return "needs_work"
    if score >= 35:
        return "not_ready"
    return "risky"


def build_fix_plan(findings: List[Finding], scores: List[AxisScore]) -> List[Fix]:
    grouped = {}
    for finding in findings:
        key = finding.rule
        entry = grouped.get(key)
        if entry is None:
            entry = {
                "rule": finding.rule, "title": finding.title,
                "severity": finding.severity, "axis": finding.axis,
                "action": finding.fix, "count": 0,
            }
            grouped[key] = entry
        entry["count"] += 1
        if SEVERITY_RANK.get(finding.severity, 9) < SEVERITY_RANK.get(entry["severity"], 9):
            entry["severity"] = finding.severity
    axis_by_name = dict((a.name, a) for a in scores)
    fixes: List[Fix] = []
    for entry in grouped.values():
        axis = axis_by_name.get(entry["axis"])
        if axis is None:
            continue
        gap = max(0.0, 100.0 - axis.score)
        share = GAIN_SHARE.get(entry["severity"], 0.02)
        count_factor = min(1.0, 0.6 + 0.4 * entry["count"])
        gain = axis.weight * gap * share * count_factor
        fixes.append(Fix(rule=entry["rule"], title=entry["title"],
                         severity=entry["severity"], axis=entry["axis"],
                         score_gain=round(gain, 2), action=entry["action"]))
    fixes.sort(key=lambda f: (-f.score_gain, SEVERITY_RANK.get(f.severity, 9)))
    return fixes
