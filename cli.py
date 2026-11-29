"""Command line interface for changelog-forge."""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from engine import analyze
from engine.samples import list_samples, load_sample
from engine.score import PROFILES


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="changelog-forge",
        description="Review a pasted git log and generate release notes.")
    parser.add_argument("--input", "-i", help="File holding the git log output")
    parser.add_argument("--sample", "-s", help="Use a built in sample by id")
    parser.add_argument("--version", dest="current_version", default="",
                        help="The version you are releasing from, for example 1.4.2")
    parser.add_argument("--target", dest="target_version", default="",
                        help="The version you plan to publish")
    parser.add_argument("--repo", dest="repo_url", default="",
                        help="Repository URL, used to build compare links")
    parser.add_argument("--profile", default="general", choices=sorted(PROFILES.keys()))
    parser.add_argument("--include-noise", action="store_true",
                        help="Keep merge and fixup commits in the generated notes")
    parser.add_argument("--json", action="store_true", help="Print the full report as JSON")
    parser.add_argument("--changelog", action="store_true", help="Print the changelog only")
    parser.add_argument("--release-notes", action="store_true",
                        help="Print the release notes only")
    parser.add_argument("--audit", action="store_true", help="Print the full audit report")
    parser.add_argument("--csv", action="store_true", help="Print the commit table as CSV")
    parser.add_argument("--out", default="", help="Write the generated files into this folder")
    parser.add_argument("--list-samples", action="store_true", help="List the built in samples")
    args = parser.parse_args(argv)

    if args.list_samples:
        for sample in list_samples():
            print("%-24s %s" % (sample["id"], sample["title"]))
        return 0

    log_text = ""
    if args.sample:
        data = load_sample(args.sample)
        if not data:
            print("Unknown sample: " + args.sample, file=sys.stderr)
            return 2
        log_text = data["content"]
        if not args.current_version:
            args.current_version = data.get("current_version", "")
        if not args.target_version:
            args.target_version = data.get("target_version", "")
    elif args.input:
        if not os.path.exists(args.input):
            print("No such file: " + args.input, file=sys.stderr)
            return 2
        with open(args.input, "r", encoding="utf-8") as handle:
            log_text = handle.read()
    else:
        parser.error("supply --input or --sample")

    report = analyze(log_text,
                     current_version=args.current_version,
                     target_version=args.target_version,
                     repo_url=args.repo_url,
                     profile=args.profile,
                     include_noise=args.include_noise)

    if args.json:
        print(json.dumps(report, indent=2))
        return 0
    if args.changelog:
        print(report["changelog"])
        return 0
    if args.release_notes:
        print(report["release_notes"])
        return 0
    if args.audit:
        print(report["audit_markdown"])
        return 0
    if args.csv:
        print(report["commits_csv"])
        return 0

    if args.out:
        folder = args.out
        if not os.path.exists(folder):
            os.makedirs(folder, exist_ok=True)
        files = {
            "CHANGELOG.md": report["changelog"],
            "RELEASE-NOTES.md": report["release_notes"],
            "release-review.md": report["audit_markdown"],
            "commits.csv": report["commits_csv"],
            "report.json": json.dumps(report, indent=2),
        }
        for name, content in files.items():
            with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
                handle.write(content)
        print("Wrote %d files to %s" % (len(files), folder))
        return 0

    print("Release readiness: %.1f / 100 (%s)" % (report["score"], report["verdict"]))
    print("Commits read: %d   Recommended version: %s (%s)"
          % (report["stats"].get("total", 0),
             report.get("recommended_version") or "unknown",
             report.get("recommended_reason", "")))
    print("Findings: %d" % len(report["findings"]))
    print("")
    print(report["release_notes"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
