"""Parse pasted git log output into commit records.

Four input shapes are supported so that whatever the user already has in their
clipboard will work:

raw      - the default output of a bare "git log"
pipe     - git log --pretty=format:"%H|%an|%ae|%ad|%s|%b"
oneline  - git log --oneline, or git log --pretty=oneline
bare     - a plain list of commit subjects
"""
from __future__ import annotations

import re
from typing import List, Tuple

from .model import Commit

HEX = r"[0-9a-f]{7,40}"
RE_COMMIT_LINE = re.compile(r"^commit (" + HEX + r")(.*)$")
RE_AUTHOR = re.compile(r"^Author:\s*(.+?)\s*<([^>]*)>\s*$")
RE_AUTHOR_NOEMAIL = re.compile(r"^Author:\s*(.+?)\s*$")
RE_DATE = re.compile(r"^Date:\s*(.+?)\s*$")
RE_MERGE = re.compile(r"^Merge:\s+(.+)$")
RE_ONELINE = re.compile(r"^(" + HEX + r")\s+(.*)$")
RE_PIPE_HEADER = re.compile(r"^(sha|hash|commit)\b", re.IGNORECASE)


def _clean_date(value: str) -> str:
    value = value.strip()
    value = re.sub(r"\s*[+-]\d{4}$", "", value)
    return value.strip()


def _mk(sha: str, author: str, email: str, date: str, subject: str, body: str,
        raw: str, fmt: str, index: int) -> Commit:
    commit = Commit(
        sha=sha,
        short_sha=sha[:7],
        author=author.strip(),
        email=email.strip(),
        date=_clean_date(date),
        subject=subject.strip(),
        body=body.strip(),
        raw=raw,
        index=index,
        source_format=fmt,
    )
    return commit


def _parse_raw(text: str) -> List[Commit]:
    commits: List[Commit] = []
    lines = text.splitlines()
    blocks: List[List[str]] = []
    current: List[str] = []
    for line in lines:
        if RE_COMMIT_LINE.match(line):
            if current:
                blocks.append(current)
            current = [line]
        elif current:
            current.append(line)
    if current:
        blocks.append(current)

    for block in blocks:
        header = RE_COMMIT_LINE.match(block[0])
        sha = header.group(1)
        author = ""
        email = ""
        date = ""
        body_lines: List[str] = []
        in_body = False
        for line in block[1:]:
            if not in_body:
                if not line.strip():
                    in_body = True
                    continue
                m = RE_AUTHOR.match(line)
                if m:
                    author = m.group(1)
                    email = m.group(2)
                    continue
                m = RE_AUTHOR_NOEMAIL.match(line)
                if m:
                    author = m.group(1)
                    continue
                m = RE_DATE.match(line)
                if m:
                    date = m.group(1)
                    continue
                if RE_MERGE.match(line):
                    continue
                if line.startswith("    "):
                    in_body = True
                    body_lines.append(line[4:])
                    continue
                in_body = True
                body_lines.append(line.strip())
                continue
            body_lines.append(line[4:] if line.startswith("    ") else line.strip())
        body_lines = [b for b in body_lines if b.strip()]
        subject = body_lines[0].strip() if body_lines else ""
        body = "\n".join(body_lines[1:]).strip() if len(body_lines) > 1 else ""
        commits.append(_mk(sha, author, email, date, subject, body,
                           "\n".join(block), "raw", len(commits)))
    return commits


def _parse_pipe(text: str) -> List[Commit]:
    commits: List[Commit] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        if RE_PIPE_HEADER.match(line.strip()):
            continue
        parts = line.split("|", 5)
        if len(parts) < 5:
            continue
        sha = parts[0].strip()
        author = parts[1].strip()
        email = parts[2].strip()
        date = parts[3].strip()
        subject = parts[4].strip()
        body = parts[5].strip() if len(parts) > 5 else ""
        if "@" in author and not email:
            author, _, email = author.partition(" ")
            author = author.strip().strip("<>")
            email = email.strip().strip("<>")
        commits.append(_mk(sha, author, email, date, subject, body, line,
                           "pipe", len(commits)))
    return commits


def _parse_oneline(text: str) -> List[Commit]:
    commits: List[Commit] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        m = RE_ONELINE.match(stripped)
        if m:
            commits.append(_mk(m.group(1), "", "", "", m.group(2).strip(), "",
                               stripped, "oneline", len(commits)))
    return commits


def _parse_bare(text: str) -> List[Commit]:
    commits: List[Commit] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("- "):
            stripped = stripped[2:].strip()
        if not stripped:
            continue
        commits.append(_mk("", "", "", "", stripped, "", stripped, "bare",
                           len(commits)))
    return commits


def detect_format(text: str) -> str:
    lines = [l for l in text.splitlines() if l.strip()]
    if not lines:
        return "empty"
    if any(RE_COMMIT_LINE.match(l) for l in lines):
        return "raw"
    pipe_lines = [l for l in lines if l.count("|") >= 4 and not RE_PIPE_HEADER.match(l.strip())]
    if pipe_lines and len(pipe_lines) >= max(1, len(lines) // 2):
        return "pipe"
    if any(RE_ONELINE.match(l.strip()) for l in lines):
        return "oneline"
    return "bare"


def parse_log(text: str) -> Tuple[List[Commit], str, List[str]]:
    """Parse pasted git log text. Returns (commits, format, warnings)."""
    warnings: List[str] = []
    if text is None or not text.strip():
        return [], "empty", ["No log text was supplied."]
    fmt = detect_format(text)
    if fmt == "raw":
        commits = _parse_raw(text)
    elif fmt == "pipe":
        commits = _parse_pipe(text)
    elif fmt == "oneline":
        commits = _parse_oneline(text)
    elif fmt == "bare":
        commits = _parse_bare(text)
    else:
        commits = []
    commits = [c for c in commits if c.subject]
    if not commits:
        warnings.append("No commit subjects could be read from the supplied text.")
    if fmt in ("bare", "oneline") and len(commits) > 1:
        warnings.append(
            "Only commit subjects were available, so authors, dates and bodies "
            "could not be checked. Paste raw git log output for a full review."
        )
    return commits, fmt, warnings
