"""Changelog and release-note generation."""
from __future__ import annotations

import csv
import io
import re
from datetime import date
from typing import Any, Dict, List, Optional

from .conventional import SECTION_ORDER, TYPE_LABELS

USER_FACING_TYPES = ("feat", "fix", "perf", "refactor", "revert")


def build_entries(commits, classes, include_noise: bool = False) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    for commit, cls in zip(commits, classes):
        include = True
        reason = ""
        if cls.is_merge:
            include = include_noise
            reason = "merge commit"
        elif cls.is_fixup:
            include = include_noise
            reason = "fixup or squash commit"
        entry = {
            "sha": commit.sha,
            "short_sha": commit.short_sha,
            "author": commit.author,
            "email": commit.email,
            "date": commit.date,
            "subject": commit.subject,
            "body": commit.body,
            "type": cls.type,
            "type_label": TYPE_LABELS.get(cls.type, "Other"),
            "scope": cls.scope,
            "description": cls.description or commit.subject,
            "breaking": cls.breaking,
            "breaking_note": cls.breaking_note,
            "refs": cls.refs,
            "coauthors": cls.coauthors,
            "conventional": cls.valid,
            "include": include,
            "excluded_reason": reason,
            "suggested_subject": "",
        }
        entries.append(entry)
    return entries


def _entry_line(entry: Dict[str, Any]) -> str:
    text = entry.get("description") or entry.get("subject") or ""
    # A conventional subject carries its issue reference at the end, so strip
    # it before the reference list is appended again.
    text = re.sub(r"\s*\(#\d+(?:\s*,\s*#\d+)*\)\s*$", "", text)
    parts = []
    if entry.get("scope"):
        parts.append("**" + entry["scope"] + ":** ")
    parts.append(text)
    line = "".join(parts).strip()
    refs = [r for r in entry.get("refs", []) if r.isdigit()]
    if refs:
        line += " (" + ", ".join("#" + r for r in refs) + ")"
    if entry.get("breaking"):
        line = "**BREAKING** " + line
    return line


def group_entries(entries: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for entry in entries:
        if not entry.get("include"):
            continue
        label = entry.get("type_label") or "Other"
        groups.setdefault(label, []).append(entry)
    ordered = {}
    for label in SECTION_ORDER:
        if groups.get(label):
            ordered[label] = groups[label]
    for label, items in groups.items():
        if label not in ordered:
            ordered[label] = items
    return ordered


def build_changelog(entries: List[Dict[str, Any]], version: str, release_date: str,
                    repo_url: str = "", current_version: str = "") -> str:
    groups = group_entries(entries)
    lines = ["## [" + (version or "unreleased") + "] - " + release_date, ""]
    if not groups:
        lines.append("No user facing changes were found in this range.")
        lines.append("")
    for label, items in groups.items():
        if label == "Miscellaneous" and len(items) > 8:
            lines.append("### " + label)
            lines.append("")
            lines.append("%d housekeeping commits (not itemised)." % len(items))
            lines.append("")
            continue
        lines.append("### " + label)
        lines.append("")
        for entry in items:
            lines.append("- " + _entry_line(entry))
        lines.append("")
    if repo_url and version and current_version:
        lines.append("[%s]: %s/compare/v%s...v%s"
                     % (version, repo_url.rstrip("/"), current_version, version))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def build_release_notes(entries: List[Dict[str, Any]], version: str, release_date: str,
                        repo_url: str = "", current_version: str = "",
                        score: float = 0.0, verdict: str = "") -> str:
    groups = group_entries(entries)
    breaking = [e for e in entries if e.get("include") and e.get("breaking")]
    user_facing = [e for e in entries
                   if e.get("include") and e.get("type") in USER_FACING_TYPES]

    lines = []
    lines.append("# " + (version or "unreleased") + " - " + release_date)
    lines.append("")

    if user_facing:
        lines.append("## Highlights")
        lines.append("")
        for entry in user_facing[:5]:
            scope = ("**" + entry["scope"] + ":** ") if entry.get("scope") else ""
            lines.append("- " + scope + (entry.get("description") or entry.get("subject")))
        lines.append("")
    else:
        lines.append("## Highlights")
        lines.append("")
        lines.append("- Housekeeping only. No user facing change in this range.")
        lines.append("")

    if breaking:
        lines.append("## Breaking changes")
        lines.append("")
        for entry in breaking:
            note = entry.get("breaking_note") or ""
            scope = ("**" + entry["scope"] + ":** ") if entry.get("scope") else ""
            line = "- " + scope + (entry.get("description") or entry.get("subject"))
            if note:
                line += "\n  - " + note
            lines.append(line)
        lines.append("")

    if breaking:
        lines.append("## Upgrade notes")
        lines.append("")
        for entry in breaking:
            note = entry.get("breaking_note") or "No upgrade guidance was recorded."
            lines.append("- " + note)
        lines.append("")
        lines.append("Read the full upgrade guide before upgrading.")
        lines.append("")

    for label, items in groups.items():
        if label in ("Added", "Fixed", "Performance"):
            continue
        lines.append("## " + label)
        lines.append("")
        if label == "Miscellaneous" and len(items) > 8:
            lines.append("%d housekeeping commits (not itemised)." % len(items))
            lines.append("")
            continue
        for entry in items:
            lines.append("- " + _entry_line(entry))
        lines.append("")

    contributors = []
    for entry in entries:
        if not entry.get("include"):
            continue
        name = entry.get("author") or ""
        if name and name not in contributors:
            contributors.append(name)
        for co in entry.get("coauthors", []):
            if co and co not in contributors:
                contributors.append(co)
    if contributors:
        lines.append("## Contributors")
        lines.append("")
        lines.append(", ".join(contributors))
        lines.append("")

    lines.append("## Full changelog")
    lines.append("")
    if repo_url and version and current_version:
        lines.append("Compare " + repo_url.rstrip("/") + "/compare/v" + current_version
                     + "...v" + version)
    else:
        lines.append("Add the repository URL and the current version to link the "
                     "full diff.")
    lines.append("")
    lines.append("Release readiness score: " + ("%.1f" % score) + " (" + verdict + ").")
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def build_commits_csv(entries: List[Dict[str, Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["sha", "date", "author", "type", "scope", "breaking",
                     "conventional", "included", "subject"])
    for entry in entries:
        writer.writerow([
            entry.get("short_sha") or entry.get("sha") or "",
            entry.get("date") or "",
            entry.get("author") or "",
            entry.get("type") or "",
            entry.get("scope") or "",
            "yes" if entry.get("breaking") else "no",
            "yes" if entry.get("conventional") else "no",
            "yes" if entry.get("include") else "no",
            entry.get("subject") or "",
        ])
    return buffer.getvalue()


def build_audit_markdown(report: Dict[str, Any]) -> str:
    lines = []
    lines.append("# Release review - " + (report.get("version") or "unreleased"))
    lines.append("")
    lines.append("- Readiness score: **%.1f / 100** (%s)"
                 % (report.get("score", 0.0), report.get("verdict", "")))
    lines.append("- Commits read: %d" % report.get("stats", {}).get("total", 0))
    lines.append("- Recommended version: %s" % (report.get("recommended_version") or "unknown"))
    lines.append("- Profile: %s" % report.get("profile_label", ""))
    lines.append("")
    lines.append("## Axis scores")
    lines.append("")
    lines.append("| Axis | Weight | Score |")
    lines.append("| --- | --- | --- |")
    for axis in report.get("axes", []):
        lines.append("| %s | %d%% | %.1f |"
                     % (axis["label"], round(axis["weight"] * 100), axis["score"]))
    lines.append("")
    if report.get("caps"):
        lines.append("## Structural caps applied")
        lines.append("")
        for cap in report["caps"]:
            lines.append("- " + cap)
        lines.append("")
    lines.append("## Findings")
    lines.append("")
    if not report.get("findings"):
        lines.append("No findings. This range is clean.")
        lines.append("")
    else:
        for finding in report["findings"]:
            lines.append("### [%s] %s" % (finding["severity"].upper(), finding["title"]))
            lines.append("")
            if finding.get("evidence"):
                lines.append("Evidence: " + finding["evidence"])
                lines.append("")
            lines.append("Why it matters: " + finding["why"])
            lines.append("")
            lines.append("Fix: " + finding["fix"])
            lines.append("")
    lines.append("## Prioritised fix plan")
    lines.append("")
    lines.append("| Score gain | Severity | Axis | What to do |")
    lines.append("| --- | --- | --- | --- |")
    for fix in report.get("fix_plan", [])[:15]:
        lines.append("| %.2f | %s | %s | %s |"
                     % (fix["score_gain"], fix["severity"], fix["axis"], fix["action"]))
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"
