"""Core data structures for changelog-forge."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional


@dataclass
class Commit:
    """One commit parsed out of a pasted git log."""

    sha: str = ""
    short_sha: str = ""
    author: str = ""
    email: str = ""
    date: str = ""
    subject: str = ""
    body: str = ""
    raw: str = ""
    index: int = 0
    source_format: str = "unknown"

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["short_sha"] = self.short_sha or (self.sha[:7] if self.sha else "")
        return data


@dataclass
class Classification:
    """The conventional-commit reading of a commit subject and body."""

    type: str = "other"
    scope: str = ""
    breaking: bool = False
    description: str = ""
    raw_subject: str = ""
    valid: bool = False
    reason: str = ""
    issues: List[str] = field(default_factory=list)
    refs: List[str] = field(default_factory=list)
    coauthors: List[str] = field(default_factory=list)
    is_merge: bool = False
    is_fixup: bool = False
    is_revert: bool = False
    reverted_ref: str = ""
    breaking_note: str = ""
    body_text: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Finding:
    """A single audit finding."""

    rule: str
    severity: str
    axis: str
    title: str
    evidence: str
    why: str
    fix: str
    sha: str = ""
    count: int = 1

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AxisScore:
    name: str
    label: str
    weight: float
    score: float
    detail: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Fix:
    rule: str
    title: str
    severity: str
    axis: str
    score_gain: float
    action: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
