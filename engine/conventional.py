"""Conventional Commits classification and semver helpers."""
from __future__ import annotations

import re
from typing import List, Optional, Tuple

from .model import Classification, Commit

TYPES = [
    "feat", "fix", "docs", "style", "refactor", "perf", "test", "build",
    "ci", "chore", "revert",
]

TYPE_LABELS = {
    "feat": "Added",
    "fix": "Fixed",
    "perf": "Performance",
    "refactor": "Changed",
    "docs": "Documentation",
    "test": "Tests",
    "build": "Build",
    "ci": "CI",
    "style": "Styling",
    "chore": "Miscellaneous",
    "revert": "Reverted",
    "other": "Other",
}

SECTION_ORDER = [
    "Added", "Changed", "Fixed", "Performance", "Documentation", "Tests",
    "Build", "CI", "Styling", "Reverted", "Miscellaneous", "Other",
]

TYPE_WEIGHT = {
    "feat": 3, "fix": 2, "perf": 2, "revert": 2, "refactor": 1,
    "docs": 1, "test": 1, "build": 1, "ci": 1, "style": 1, "chore": 0,
    "other": 0,
}

RE_HEADER = re.compile(
    r"^(?P<type>[A-Za-z][A-Za-z0-9_-]*)(?:\((?P<scope>[^)]*)\))?"
    r"(?P<bang>!)?:\s*(?P<desc>.*)$"
)
RE_BREAKING = re.compile(r"^BREAKING[ -]CHANGE:\s*(.+)$", re.IGNORECASE | re.MULTILINE)
RE_COAUTHOR = re.compile(r"^Co-authored-by:\s*(.+)$", re.IGNORECASE | re.MULTILINE)
RE_REF = re.compile(r"(?:(?<=[\s(\[])#(\d+)\b)|(?:\b(?:gh|GH)-(\d+)\b)|"
                    r"(?:\b([A-Z][A-Z0-9]{1,9}-\d+)\b)|(?:\bissues/(\d+)\b)")
RE_REVERT_SHA = re.compile(r"\b[0-9a-f]{7,40}\b")
RE_FIXUP = re.compile(r"^(fixup|squash|amend)!\s*", re.IGNORECASE)
RE_MERGE = re.compile(
    r"^Merge (pull request|branch|remote-tracking|tag|commit)", re.IGNORECASE)

IMPERATIVE_HINTS = (
    "fix", "add", "remove", "update", "improve", "support", "refactor",
    "rename", "move", "delete", "clean", "simplify", "bump", "handle",
    "prevent", "reduce", "allow", "make", "use", "introduce", "extract",
    "document", "replace", "drop", "deprecate", "split", "merge", "return",
    "implement", "expose", "guard", "validate", "cache", "instrument",
)

PAST_TENSE = re.compile(r"\w+(ed|ing)$")


def description_only(classification) -> str:
    subject = (classification.raw_subject or "").strip()
    match = RE_HEADER.match(subject)
    if match:
        return match.group("desc").strip()
    return subject


def suggest_subject(classification) -> str:
    """Build a clean conventional subject from a messy one."""
    subject = (classification.raw_subject or "").strip()
    if not subject:
        return ""
    ctype = classification.type if classification.type != "other" else "chore"
    scope = (classification.scope or "").strip()
    if classification.reason == "no conventional header":
        desc = subject
    else:
        desc = (classification.description or "").strip() or subject
    desc = desc.rstrip(".")
    if desc:
        desc = desc[0].lower() + desc[1:]
    if len(desc) > 68:
        desc = desc[:68].rstrip() + "..."
    header = ctype + (("(" + scope + ")") if scope else "")
    return header + ": " + desc


def extract_refs(text: str) -> List[str]:
    refs: List[str] = []
    for match in RE_REF.finditer(text or ""):
        value = None
        for group in match.groups():
            if group:
                value = group
                break
        if value and value not in refs:
            refs.append(value)
    return refs


def extract_coauthors(body: str) -> List[str]:
    names: List[str] = []
    for match in RE_COAUTHOR.finditer(body or ""):
        name = match.group(1).strip()
        name = re.sub(r"<[^>]*>", "", name).strip()
        if name and name not in names:
            names.append(name)
    return names


def breaking_note(body: str) -> str:
    match = RE_BREAKING.search(body or "")
    if not match:
        return ""
    return match.group(1).strip()


def classify(commit: Commit) -> Classification:
    subject = (commit.subject or "").strip()
    body = commit.body or ""
    result = Classification(raw_subject=subject, body_text=body)

    result.coauthors = extract_coauthors(body)
    result.breaking_note = breaking_note(body)

    if RE_FIXUP.match(subject):
        result.is_fixup = True
        result.type = "other"
        result.reason = "fixup or squash commit"
        result.issues.append("fixup_commit")
        return result

    if re.match(r"^Revert\b", subject) or re.match(r"^revert:\s*", subject, re.IGNORECASE):
        result.is_revert = True
        result.type = "revert"
        sha_match = RE_REVERT_SHA.search(subject)
        if sha_match:
            result.reverted_ref = sha_match.group(0)
        head = RE_HEADER.match(subject)
        if head:
            result.scope = head.group("scope") or ""
            result.description = head.group("desc").strip()
        else:
            result.description = subject
        result.valid = True
        result.reason = "revert"
        result.issues.append("revert_commit")
        return result

    if RE_MERGE.match(subject):
        result.is_merge = True
        result.type = "other"
        result.reason = "merge commit"
        result.issues.append("merge_commit")
        return result

    match = RE_HEADER.match(subject)
    if not match:
        result.type = "other"
        result.description = subject
        result.reason = "no conventional header"
        result.issues.append("not_conventional")
        return result

    ctype = match.group("type").lower()
    scope = (match.group("scope") or "").strip()
    description = match.group("desc").strip()
    bang = bool(match.group("bang"))

    result.type = ctype if ctype in TYPES else "other"
    result.scope = scope
    result.description = description
    result.valid = ctype in TYPES and bool(description)
    result.breaking = bang or bool(result.breaking_note)
    result.reason = "conventional header"

    if ctype not in TYPES:
        result.issues.append("unknown_type")
    if not description:
        result.issues.append("empty_description")
    if match.group("type") != ctype:
        result.issues.append("type_not_lowercase")
    if scope and (scope != scope.lower() or " " in scope):
        result.issues.append("scope_format")
    if description and description[0].isupper():
        result.issues.append("subject_capitalised")
    words = description.split()
    if words:
        first = words[0].lower().strip(":,")
        if PAST_TENSE.search(first) and first not in IMPERATIVE_HINTS:
            result.issues.append("subject_not_imperative")
    if len(description) > 72:
        result.issues.append("subject_too_long")
    if "  " in description:
        result.issues.append("double_space")
    if description.endswith("..."):
        result.issues.append("trailing_ellipsis")
    if bang:
        result.issues.append("breaking_bang")
    if result.breaking_note and not bang:
        result.issues.append("breaking_without_bang")
    if bang and not result.breaking_note:
        result.issues.append("breaking_without_note")

    result.refs = extract_refs(subject)
    for ref in extract_refs(body):
        if ref not in result.refs:
            result.refs.append(ref)
    return result


# --- semver -----------------------------------------------------------------

RE_SEMVER = re.compile(
    r"^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+([0-9A-Za-z.-]+))?$"
)


def parse_version(value: str) -> Optional[Tuple[int, int, int, str]]:
    if not value:
        return None
    match = RE_SEMVER.match(value.strip())
    if not match:
        return None
    major, minor, patch, pre, _build = match.groups()
    return int(major), int(minor), int(patch), pre or ""


def format_version(parts: Tuple[int, int, int, str]) -> str:
    major, minor, patch, pre = parts
    text = "%d.%d.%d" % (major, minor, patch)
    if pre:
        text += "-" + pre
    return text


def bump(version: str, level: str) -> Optional[str]:
    parts = parse_version(version)
    if not parts:
        return None
    major, minor, patch, _pre = parts
    if level == "major":
        return "%d.0.0" % (major + 1)
    if level == "minor":
        return "%d.%d.0" % (major, minor + 1)
    if level == "patch":
        return "%d.%d.%d" % (major, minor, patch + 1)
    return None


def compare_versions(left: str, right: str) -> int:
    a = parse_version(left)
    b = parse_version(right)
    if not a or not b:
        return 0
    for i in range(3):
        if a[i] != b[i]:
            return -1 if a[i] < b[i] else 1
    if a[3] and not b[3]:
        return -1
    if b[3] and not a[3]:
        return 1
    return 0
