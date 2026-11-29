"""Audit rules for a pasted git log."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Tuple

from .conventional import compare_versions, parse_version, suggest_subject
from .model import Classification, Commit, Finding

TYPOS = {
    "recieve": "receive", "seperate": "separate", "occured": "occurred",
    "teh": "the", "adress": "address", "definately": "definitely",
    "acess": "access", "commited": "committed", "comitted": "committed",
    "paramter": "parameter", "retreive": "retrieve", "sucess": "success",
    "lenght": "length", "explicitely": "explicitly", "existance": "existence",
    "dependancy": "dependency", "seperated": "separated",
    "becuase": "because", "refered": "referred", "supress": "suppress",
    "transfered": "transferred", "wich": "which", "verison": "version",
    "verions": "versions", "chnage": "change", "feautre": "feature",
    "improvment": "improvement", "hierachy": "hierarchy",
    "occurances": "occurrences", "prefered": "preferred",
}

WIP_WORDS = ("wip", "tmp", "temp", "asdf", "test test", "foo", "bar",
             "merge conflict", "todo", "fixme", "xxx")

SECRET_PATTERNS = [
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}"), "a GitHub token"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "an AWS access key id"),
    (re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"), "an API secret key"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"), "a Google API key"),
    (re.compile(r"(?i)\b(api[_-]?key|secret[_-]?key|access[_-]?token|password|passwd)"
                r"\s*[:=]\s*\S{8,}"), "a credential assigned in the commit"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "a private key"),
]

BREAKING_WORDS = ("breaking", "remove ", "drop ", "rename ", "delete ",
                  "incompatible", "no longer")

DEPRECATION_WORDS = ("deprecat", "sunset", "end of life", "eol")

MIGRATION_WORDS = ("migration", "migrate", "upgrade", "breaking",
                   "replace with", "instead of", "no longer", "now requires",
                   "renamed to", "moved to", "switch to")

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}


def _finding(rule: str, severity: str, axis: str, title: str, evidence: str,
             why: str, fix: str, sha: str = "") -> Finding:
    return Finding(rule=rule, severity=severity, axis=axis, title=title,
                   evidence=(evidence or "")[:300], why=why, fix=fix, sha=sha)


def find_typos(text: str) -> List[str]:
    hits: List[str] = []
    lowered = (text or "").lower()
    for wrong, right in TYPOS.items():
        if re.search(r"\b" + wrong + r"\b", lowered):
            hits.append(wrong + " -> " + right)
    return hits


def find_secrets(text: str) -> List[str]:
    hits: List[str] = []
    for pattern, label in SECRET_PATTERNS:
        if pattern.search(text or ""):
            hits.append(label)
    return hits


def run_checks(commits: List[Commit], classes: List[Classification],
               context: Dict[str, Any]) -> Tuple[List[Finding], Dict[str, Any]]:
    findings: List[Finding] = []
    total = len(commits) or 1

    subject_counts = Counter(c.subject.strip().lower() for c in commits if c.subject)
    sha_counts = Counter(c.sha for c in commits if c.sha)
    ref_map = defaultdict(list)
    email_names = defaultdict(set)
    name_emails = defaultdict(set)
    scopes = Counter()
    authors = Counter()
    types = Counter()

    for commit, cls in zip(commits, classes):
        sha = commit.short_sha
        subject = commit.subject
        evidence = subject

        if cls.is_fixup:
            findings.append(_finding(
                "fixup_commit", "medium", "changelog",
                "Fixup or squash commit left in the release",
                evidence,
                "A fixup or squash commit is an editing artefact, not a "
                "change. It shows up as its own line in the changelog and "
                "tells a reader nothing about the product.",
                "Rebase with autosquash before tagging, or drop these commits "
                "from the changelog input.",
                sha))
        elif cls.is_merge:
            findings.append(_finding(
                "merge_commit", "medium", "changelog",
                "Merge commit in the release range",
                evidence,
                "Merge commits duplicate the work of the commits they brought "
                "in. Leaving them in makes the changelog count one change "
                "twice.",
                "Filter with git log --no-merges before generating notes.",
                sha))

        if not cls.valid and not cls.is_merge and not cls.is_fixup and not cls.is_revert:
            if cls.reason == "no conventional header":
                findings.append(_finding(
                    "not_conventional", "high", "hygiene",
                    "Commit subject is not a conventional commit",
                    evidence,
                    "Without a type prefix the changelog generator has to "
                    "guess whether this was a feature, a fix or "
                    "housekeeping, and the reader cannot tell what changed.",
                    "Rewrite it as type(scope): description, for example "
                    "fix(parser): stop dropping the last row.",
                    sha))
            else:
                findings.append(_finding(
                    "unknown_type", "medium", "hygiene",
                    "Unknown commit type",
                    evidence,
                    "The type prefix is not one of the conventional types, so "
                    "the commit lands in an Other bucket and is easy to miss.",
                    "Use one of feat, fix, docs, style, refactor, perf, test, "
                    "build, ci, chore or revert.",
                    sha))

        if "empty_description" in cls.issues:
            findings.append(_finding(
                "empty_description", "high", "hygiene",
                "Commit has a type but no description",
                evidence,
                "A subject with nothing after the colon gives the reader a "
                "category and no information.",
                "Describe the change in the imperative mood: fix(api): return "
                "404 for unknown ids.",
                sha))
        if "type_not_lowercase" in cls.issues:
            findings.append(_finding(
                "type_not_lowercase", "medium", "hygiene",
                "Commit type is not lowercase",
                evidence,
                "Tools that match on the type prefix expect lowercase, so a "
                "capitalised type is silently filed in the wrong bucket.",
                "Lowercase the type: " + suggest_subject(cls),
                sha))
        if "scope_format" in cls.issues:
            findings.append(_finding(
                "scope_format", "low", "hygiene",
                "Scope is not a lowercase single token",
                evidence,
                "Scopes are used to group the changelog. A scope with spaces "
                "or capitals produces two different sections for the same "
                "area.",
                "Use a lowercase token: " + suggest_subject(cls),
                sha))
        if "subject_capitalised" in cls.issues:
            findings.append(_finding(
                "subject_capitalised", "low", "hygiene",
                "Subject starts with a capital letter",
                evidence,
                "Conventional commit subjects are lowercase so they read as "
                "sentences after the type prefix.",
                "Lowercase the description: " + suggest_subject(cls),
                sha))
        if "subject_not_imperative" in cls.issues:
            findings.append(_finding(
                "subject_not_imperative", "medium", "hygiene",
                "Subject is phrased in the past tense",
                evidence,
                "Commit subjects describe the change in the imperative mood "
                "so the changelog reads as a list of what the release does.",
                "Rewrite it in the imperative mood: " + suggest_subject(cls),
                sha))
        if "subject_too_long" in cls.issues:
            findings.append(_finding(
                "subject_too_long", "medium", "hygiene",
                "Subject is longer than 72 characters",
                evidence,
                "Long subjects get truncated in most git hosts and in most "
                "changelog renderers, so the useful part is often cut off.",
                "Shorten it and move the detail into the body.",
                sha))
        if "double_space" in cls.issues:
            findings.append(_finding(
                "double_space", "low", "hygiene",
                "Subject contains a double space",
                evidence,
                "Stray whitespace looks like a typo and survives into the "
                "published changelog.",
                "Collapse the whitespace: " + suggest_subject(cls),
                sha))
        if "trailing_ellipsis" in cls.issues:
            findings.append(_finding(
                "trailing_ellipsis", "low", "hygiene",
                "Subject ends with an ellipsis",
                evidence,
                "An ellipsis in a subject means the change was never "
                "described.",
                "Finish the sentence: " + suggest_subject(cls),
                sha))

        typos = find_typos(subject)
        if typos:
            findings.append(_finding(
                "typo_in_subject", "medium", "hygiene",
                "Spelling mistake in the commit subject",
                subject,
                "Typos in a published changelog are the most visible kind of "
                "carelessness, and they end up in search engines and release "
                "emails where they cannot be edited.",
                "Correct it (" + ", ".join(typos) + "): " + suggest_subject(cls),
                sha))

        lowered = subject.lower()
        if any(word in lowered for word in WIP_WORDS):
            findings.append(_finding(
                "wip_subject", "medium", "hygiene",
                "Work in progress marker in the subject",
                evidence,
                "A WIP marker means the change was never finished, but the "
                "commit is in the release range and will be published.",
                "Rename the commit to describe the finished change, or drop "
                "it from the release range.",
                sha))

        if commit.body and len(commit.body.strip()) < 15:
            findings.append(_finding(
                "body_too_short", "low", "impact",
                "Commit body adds nothing",
                subject + " / " + commit.body.strip()[:40],
                "A one word body is noise. Either explain the change properly "
                "or leave the body empty.",
                "Write a body that says why the change was needed.",
                sha))

        secrets = find_secrets(subject + "\n" + commit.body)
        if secrets:
            findings.append(_finding(
                "secret_in_commit", "critical", "impact",
                "Credential-shaped content in a commit",
                subject,
                "A credential in a commit message is published to every reader "
                "of the repository and stays in the history forever, even "
                "after the commit is deleted.",
                "Revoke the credential now, then rewrite the commit message. "
                "Treat it as compromised.",
                sha))

        if cls.breaking and "breaking_without_bang" in cls.issues:
            findings.append(_finding(
                "breaking_without_bang", "high", "impact",
                "Breaking change is not marked in the subject",
                evidence,
                "The bang marker and the BREAKING CHANGE footer are the two "
                "signals release tooling looks for. Without the bang, the "
                "commit is filed as an ordinary change and consumers are "
                "never warned.",
                "Add the bang: " + suggest_subject(cls),
                sha))
        if cls.breaking and "breaking_without_note" in cls.issues:
            findings.append(_finding(
                "breaking_without_note", "high", "impact",
                "Breaking change has no BREAKING CHANGE explanation",
                evidence,
                "A breaking change without a note forces every reader to "
                "work out what broke and what to do about it.",
                "Add a body with a line starting BREAKING CHANGE: that says "
                "what changed and what the reader must do.",
                sha))

        desc = (cls.description or cls.raw_subject or "").lower()
        if not cls.breaking and any(word in desc for word in BREAKING_WORDS):
            findings.append(_finding(
                "breaking_word_in_subject", "medium", "impact",
                "Subject reads like a breaking change but is not marked as one",
                evidence,
                "Words like remove or rename in the subject usually mean the "
                "public interface changed, and consumers rely on the release "
                "notes to warn them.",
                "Mark it as breaking and add a BREAKING CHANGE note.",
                sha))
        if not cls.breaking and any(word in desc for word in DEPRECATION_WORDS):
            findings.append(_finding(
                "deprecation_unmarked", "low", "impact",
                "Deprecation is not marked as a breaking change",
                evidence,
                "A deprecated feature is still shipping, so consumers need to "
                "know when it goes away, not that it is discouraged today.",
                "Say when the removal lands, and mark the removal itself as a "
                "breaking change when it happens.",
                sha))

        if cls.is_revert:
            if not cls.reverted_ref:
                findings.append(_finding(
                    "revert_without_ref", "low", "traceability",
                    "Revert does not reference the commit it undoes",
                    evidence,
                    "Without the original commit in the subject, a reader "
                    "cannot tell what was rolled back or when it broke.",
                    "Reference the reverted commit sha in the subject.",
                    sha))
            else:
                known = set(c.sha for c in commits if c.sha)
                short = set(c.sha[:7] for c in commits if c.sha)
                if cls.reverted_ref not in known and cls.reverted_ref[:7] not in short:
                    findings.append(_finding(
                        "orphan_revert", "medium", "traceability",
                        "Revert points at a commit that is not in the release",
                        evidence,
                        "The reverted commit is not in this range, so either "
                        "the range is wrong or the revert undoes something "
                        "the readers never saw shipped.",
                        "Check the release range covers the reverted commit.",
                        sha))

        subject_refs = [r for r in cls.refs if r.isdigit()]
        if not subject_refs and not cls.is_merge and not cls.is_fixup:
            findings.append(_finding(
                "no_issue_ref", "info", "traceability",
                "Commit does not reference an issue or pull request",
                evidence,
                "An issue reference is what lets a reader go from a changelog "
                "line back to the discussion and the tests.",
                "Add the issue or pull request number to the subject.",
                sha))

        for ref in subject_refs:
            ref_map[ref].append(sha or subject)

        if not commit.author and not cls.is_merge:
            findings.append(_finding(
                "missing_author", "low", "traceability",
                "Commit has no author",
                evidence,
                "Without an author the release notes cannot credit anyone and "
                "the log was probably pasted in a lossy format.",
                "Paste raw git log output so authors and dates are included.",
                sha))
        if commit.email:
            email_names[commit.email.lower()].add(commit.author)
        if commit.author:
            name_emails[commit.author.strip().lower()].add(commit.email.lower())
            authors[commit.author.strip()] += 1
        if cls.scope:
            scopes[cls.scope.strip().lower()] += 1
        types[cls.type] += 1

        if commit.date:
            year_match = re.search(r"(\d{4})", commit.date)
            if year_match and int(year_match.group(1)) > 2100:
                findings.append(_finding(
                    "future_date", "medium", "traceability",
                    "Commit is dated in the future",
                    commit.date + " / " + subject,
                    "A future date usually means the machine clock is wrong or "
                    "the log was edited, and it makes the release timeline "
                    "nonsense.",
                    "Fix the clock on the committing machine.",
                    sha))
        if len(cls.coauthors) > 2:
            findings.append(_finding(
                "coauthor_fanout", "low", "traceability",
                "More than two co-authors on one commit",
                subject,
                "Large co-author lists on a single commit usually mean a "
                "batch of unrelated changes was squashed together.",
                "Split the change into separate commits.",
                sha))

    for subject, count in subject_counts.items():
        if count > 1:
            shas = [c.short_sha for c in commits
                    if c.subject.strip().lower() == subject]
            findings.append(_finding(
                "duplicate_subject", "high", "traceability",
                "Duplicate commit subject",
                subject + " (" + str(count) + " commits: " + ", ".join(shas) + ")",
                "Identical subjects are usually the same change committed "
                "twice, often a cherry pick that was not dropped. The "
                "changelog then announces one change twice.",
                "Check whether the change was committed twice and drop the "
                "duplicate.",
                shas[0] if shas else ""))
    for sha, count in sha_counts.items():
        if count > 1:
            findings.append(_finding(
                "duplicate_sha", "high", "changelog",
                "The same commit appears more than once",
                sha + " (" + str(count) + " times)",
                "A repeated sha means the log was pasted twice or two ranges "
                "overlap, which inflates every count in the release.",
                "Paste a single contiguous range.",
                sha[:7]))
    for ref, shas in ref_map.items():
        unique = len(set(shas))
        if unique > 1:
            findings.append(_finding(
                "pr_ref_collision", "high", "traceability",
                "The same pull request number appears on different commits",
                "#" + ref + " on " + ", ".join(sorted(set(shas))),
                "One pull request should land as one commit. Several commits "
                "claiming the same number usually means a rebase or a cherry "
                "pick was not cleaned up.",
                "Inspect the range and squash the duplicates.",
                sorted(set(shas))[0] if shas else ""))

    for email, names in email_names.items():
        if len(names) > 1:
            findings.append(_finding(
                "author_identity_conflict", "medium", "traceability",
                "One email address appears under several names",
                email + ": " + ", ".join(sorted(names)),
                "Contributor credit is derived from the author name, so one "
                "person committing under two names is credited twice and can "
                "hide a bus factor of one.",
                "Pick one name and configure git to use it.",
                ""))
    for name, emails in name_emails.items():
        if len(emails) > 1 and all(emails):
            findings.append(_finding(
                "author_name_collision", "low", "traceability",
                "One author name appears under several email addresses",
                name + ": " + ", ".join(sorted(emails)),
                "This is usually a work and a personal address for the same "
                "person, which splits their contribution history in two.",
                "Configure a single email address in git config.",
                ""))

    stats = {
        "total": len(commits),
        "types": dict(types),
        "scopes": dict(scopes),
        "authors": dict(authors),
    }

    if not commits:
        findings.append(_finding(
            "empty_release", "critical", "changelog",
            "No commits were parsed from the input",
            "",
            "There is nothing to release. Either the log was pasted in a "
            "format the parser does not read, or the range is empty.",
            "Paste the output of git log for the release range."))
        return findings, stats

    non_conventional = sum(
        1 for c in classes
        if not c.valid and not c.is_merge and not c.is_fixup and not c.is_revert)
    fixups = sum(1 for c in classes if c.is_fixup)
    merges = sum(1 for c in classes if c.is_merge)
    duplicates = sum(count - 1 for count in subject_counts.values() if count > 1)
    typo_commits = sum(1 for c in commits if find_typos(c.subject))
    user_facing = sum(1 for c in classes
                      if c.type in ("feat", "fix", "perf", "refactor", "revert"))

    stats["non_conventional"] = non_conventional
    stats["fixups"] = fixups
    stats["merges"] = merges
    stats["duplicates"] = duplicates
    stats["typo_commits"] = typo_commits
    stats["user_facing"] = user_facing
    stats["non_conventional_ratio"] = non_conventional / total
    stats["fixup_ratio"] = fixups / total
    stats["merge_ratio"] = merges / total
    stats["duplicate_ratio"] = duplicates / total
    stats["typo_ratio"] = typo_commits / total

    if non_conventional / total > 0.4:
        findings.append(_finding(
            "non_conventional_ratio", "high", "hygiene",
            "Most commits are not conventional commits",
            "%d of %d commits have no conventional header"
            % (non_conventional, total),
            "Above roughly two out of five, the convention has stopped being "
            "a convention, and every changelog generator downstream is "
            "guessing.",
            "Adopt the convention and add a commit template plus a commit "
            "message lint in CI.",
            ""))
    if fixups / total > 0.1:
        findings.append(_finding(
            "fixup_ratio", "high", "changelog",
            "Fixup commits make up a large share of the release",
            "%d of %d commits are fixup or squash commits" % (fixups, total),
            "Fixups are editing noise. In a release they take up space in the "
            "changelog and hide the real changes.",
            "Run git rebase --autosquash before tagging the release.",
            ""))
    if merges / total > 0.3:
        findings.append(_finding(
            "merge_ratio", "medium", "changelog",
            "Merge commits make up a large share of the release",
            "%d of %d commits are merges" % (merges, total),
            "Every merged branch adds a commit that repeats work already "
            "described by the commits it brought in.",
            "Generate notes from git log --no-merges.",
            ""))
    if duplicates / total > 0.15:
        findings.append(_finding(
            "duplicate_ratio", "high", "traceability",
            "Duplicate subjects are common in this range",
            "%d duplicate subjects across %d commits" % (duplicates, total),
            "When duplicates are common the release notes will announce the "
            "same change several times and the count of what shipped will be "
            "wrong.",
            "Clean the range with an interactive rebase before tagging.",
            ""))
    if typo_commits / total > 0.1:
        findings.append(_finding(
            "typo_ratio", "medium", "hygiene",
            "Spelling mistakes are common in this range",
            "%d of %d subjects contain a known typo" % (typo_commits, total),
            "A high typo rate usually means nobody is reading commit messages "
            "before they land.",
            "Add a commit message lint step to CI.",
            ""))
    if user_facing == 0:
        findings.append(_finding(
            "no_user_facing_changes", "medium", "impact",
            "This release contains nothing a user would notice",
            "%d commits, none of them a feature, fix, performance or revert"
            % total,
            "Housekeeping only. Releasing it is fine, but writing release "
            "notes for it will invent something that did not happen.",
            "Publish a short housekeeping note, or hold the release until "
            "there is a user-facing change.",
            ""))

    breaking_commits = [c for c in classes if c.breaking]
    stats["breaking"] = len(breaking_commits)
    for cls in breaking_commits:
        blob = (cls.breaking_note + " " + cls.body_text).lower()
        if cls.breaking_note and not any(word in blob for word in MIGRATION_WORDS):
            findings.append(_finding(
                "breaking_migration_missing", "high", "impact",
                "Breaking change does not say what a reader should do",
                cls.raw_subject,
                "Stating what broke is half of it. Without the migration step, "
                "every consumer has to work out the replacement themselves.",
                "Add the replacement API, the flag or the command the reader "
                "should use instead.",
                ""))

    current_version = (context.get("current_version") or "").strip()
    target_version = (context.get("target_version") or "").strip()
    if not current_version:
        findings.append(_finding(
            "version_missing", "medium", "version",
            "No current version was supplied",
            "",
            "Without the version you are releasing from, the tool cannot tell "
            "you what the next version should be.",
            "Fill in the current version, for example 1.4.2.",
            ""))
    elif not parse_version(current_version):
        findings.append(_finding(
            "version_malformed", "high", "version",
            "Current version is not a semantic version",
            current_version,
            "Semantic versioning needs a major.minor.patch version. A tag "
            "like release-2026-11 cannot be bumped mechanically and it hides "
            "whether this release breaks anything.",
            "Use a semantic version, for example 1.4.2.",
            ""))

    recommended = context.get("recommended_version")
    if target_version and current_version and not parse_version(current_version):
        findings.append(_finding(
            "target_version_uncheckable", "medium", "version",
            "Target version cannot be checked against the current version",
            "current %s, target %s" % (current_version, target_version),
            "The two versions cannot be compared mechanically, so nothing here "
            "can tell you whether the number you plan to publish matches the "
            "changes in the range.",
            "Move to a semantic version first, then re-check the bump.",
            ""))
    if target_version and recommended:
        if parse_version(target_version) is None:
            findings.append(_finding(
                "target_version_malformed", "high", "version",
                "Target version is not a semantic version",
                target_version,
                "The version you plan to publish cannot be compared with the "
                "one this range is releasing from.",
                "Use a semantic version, for example 1.5.0.",
                ""))
        else:
            level = context.get("recommended_level")
            expected = {"major": 1, "minor": 0, "patch": -1}.get(level)
            actual = compare_versions(target_version,
                                      current_version or target_version)
            if expected is not None and actual != expected:
                findings.append(_finding(
                    "target_version_mismatch", "high", "version",
                    "Target version does not match the changes in this range",
                    "current %s, target %s, recommended %s (%s)"
                    % (current_version, target_version, recommended, level),
                    "The bump level and the actual changes disagree, so the "
                    "version number will tell consumers the wrong thing about "
                    "compatibility.",
                    "Use %s, or change the changes." % recommended,
                    ""))

    if authors and len(commits) >= 5:
        top_author, top_count = authors.most_common(1)[0]
        if top_count / total > 0.9:
            findings.append(_finding(
                "author_concentration", "info", "traceability",
                "One author wrote nearly the whole release",
                "%s authored %d of %d commits" % (top_author, top_count, total),
                "Not a problem in itself, but a single-author release has no "
                "second pair of eyes on the notes.",
                "Get another reviewer to read the release notes.",
                ""))
    if len(scopes) > 30:
        findings.append(_finding(
            "scope_explosion", "low", "hygiene",
            "The release uses a very large number of scopes",
            "%d distinct scopes across %d commits" % (len(scopes), total),
            "Dozens of scopes make the changelog a list of one line sections, "
            "which is harder to read than no scope at all.",
            "Agree on a small set of scopes for the project.",
            ""))

    findings.sort(key=lambda f: (SEVERITY_ORDER.get(f.severity, 9), f.rule))
    return findings, stats
