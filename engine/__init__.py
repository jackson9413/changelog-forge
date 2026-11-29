"""changelog-forge engine.

Paste a git log, get a release review, a changelog and release notes.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional

from . import checks as checks_module
from . import report as report_module
from . import score as score_module
from .conventional import TYPE_WEIGHT, bump, classify, parse_version, suggest_subject
from .model import Classification, Commit, Finding
from .parser import parse_log

__all__ = ["analyze", "parse_log", "classify"]


def recommend_version(classes: List[Classification], current_version: str
                      ) -> Dict[str, Any]:
    types = set(c.type for c in classes)
    has_breaking = any(c.breaking for c in classes)
    if has_breaking:
        level = "major"
    elif "feat" in types:
        level = "minor"
    elif types & {"fix", "perf", "revert"}:
        level = "patch"
    else:
        level = "none"
    version = ""
    if current_version and parse_version(current_version) and level != "none":
        version = bump(current_version, level) or ""
    reasons = {
        "major": "a breaking change is in this range",
        "minor": "new features are in this range",
        "patch": "only fixes and housekeeping are in this range",
        "none": "nothing worth releasing is in this range",
    }
    return {
        "level": level,
        "version": version,
        "reason": reasons[level],
    }


def analyze(log_text: str, current_version: str = "", target_version: str = "",
            repo_url: str = "", profile: str = "general",
            include_noise: bool = False,
            release_date: Optional[str] = None) -> Dict[str, Any]:
    commits, fmt, warnings = parse_log(log_text)
    classes = [classify(commit) for commit in commits]

    recommendation = recommend_version(classes, current_version)

    context: Dict[str, Any] = {
        "current_version": current_version,
        "target_version": target_version,
        "repo_url": repo_url,
        "profile": profile,
        "recommended_version": recommendation["version"],
        "recommended_level": recommendation["level"],
    }

    findings, stats = checks_module.run_checks(commits, classes, context)

    axes = score_module.score_axes(findings, stats, profile)
    caps = score_module.apply_caps(axes, findings, stats)
    total = score_module.overall_score(axes)
    total, overall_caps = score_module.apply_overall_caps(total, findings, stats)
    caps = caps + overall_caps
    if not commits:
        total = 0.0
    verdict = score_module.verdict_for(total, not commits)
    fix_plan = score_module.build_fix_plan(findings, axes)

    entries = report_module.build_entries(commits, classes, include_noise)
    for entry, cls in zip(entries, classes):
        entry["suggested_subject"] = suggest_subject(cls)

    today = release_date or date.today().isoformat()
    version = recommendation["version"] or target_version or current_version or "unreleased"

    changelog = report_module.build_changelog(
        entries, version, today, repo_url, current_version)
    release_notes = report_module.build_release_notes(
        entries, version, today, repo_url, current_version, total, verdict)
    commits_csv = report_module.build_commits_csv(entries)

    report: Dict[str, Any] = {
        "generated_at": today,
        "profile": profile,
        "profile_label": score_module.PROFILE_LABELS.get(profile, profile),
        "log_format": fmt,
        "warnings": warnings,
        "current_version": current_version,
        "target_version": target_version,
        "version": version,
        "recommended_version": recommendation["version"],
        "recommended_level": recommendation["level"],
        "recommended_reason": recommendation["reason"],
        "score": total,
        "verdict": verdict,
        "axes": [axis.to_dict() for axis in axes],
        "caps": caps,
        "findings": [finding.to_dict() for finding in findings],
        "fix_plan": [fix.to_dict() for fix in fix_plan],
        "stats": stats,
        "commits": entries,
        "changelog": changelog,
        "release_notes": release_notes,
        "commits_csv": commits_csv,
        "audit_markdown": "",
    }
    report["audit_markdown"] = report_module.build_audit_markdown(report)
    return report
