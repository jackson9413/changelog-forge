# changelog-forge

**A release review workbench for commit history.** Paste a git log, get a release readiness score, the findings behind it, a generated changelog and release notes you can publish.

No API keys, no network calls, no LLM. The engine is a standard-library Python package with a Flask API, a CLI and a dark vanilla-JS UI. Everything runs on your machine and the release log stays in a local SQLite file.

## Why it matters

Writing release notes from a commit log is not a writing problem. It is an arithmetic problem that nobody does.

- **The version bump is a fact, not a guess.** A breaking change means a major bump. A feature means a minor. A fix means a patch. Tools that guess wrong tell your users the wrong thing about compatibility.
- **A breaking change that is not marked is a breaking change nobody was warned about.** The bang marker and the BREAKING CHANGE footer are the only two signals release tooling looks for.
- **The same fix committed four times is one change.** Cherry picks and duplicated merge ranges inflate every count in the release notes.
- **A credential pasted into a commit message is published to everyone who can read the log**, and it stays in the history forever.
- **Merge and fixup commits are editing artefacts.** They show up as their own lines in the changelog and tell a reader nothing about the product.

So the review answers the question people actually have: *I have a range of commits, what is really in this release, and what do I write before I tag it?*

## What the engine actually does

**It reads the log in four shapes.** Plain git log output, the pipe format (git log --pretty=format:"%H|%an|%ae|%ad|%s|%b"), git log --oneline, and a plain list of commit subjects. It tells you which shape it read.

**It classifies every commit the way Conventional Commits says.** Type, scope, breaking marker, issue references, co-authors, reverts, fixups and merge commits are all recognised, and a messy subject gets a suggested replacement.

**It runs 40+ rules, and every finding carries the evidence that triggered it, why it matters and a concrete fix.** Non-conventional subjects, unknown types, empty descriptions, capitalised or past tense subjects, over-long subjects, typos in the subject, WIP markers, bodies that add nothing, credential-shaped content, breaking changes without a bang, breaking changes without a note, breaking changes with no migration step, deprecations with no removal date, duplicate subjects, the same commit twice, the same pull request number on different commits, reverts pointing at commits outside the range, merge and fixup commits, orphan reverts, author names split across email addresses, and a target version that contradicts the changes in the range.

**It scores the release 0-100 across five axes:**

| Axis | Weight | What it measures |
| --- | --- | --- |
| Commit hygiene | 25% | Are the commit messages well formed? |
| Release impact clarity | 25% | Do readers know what changed and what breaks? |
| Version discipline | 15% | Does the version number tell the truth? |
| Traceability | 15% | Can a reader get from a line to the work? |
| Changelog hygiene | 20% | Will the generated note read cleanly? |

**Structural caps stop a release from scoring well by skipping the hard part.** A credential in a commit caps the score at 30. An undocumented breaking change caps it at 55. A range where almost no commit follows the convention caps it at 42. A range that is mostly duplicated caps it at 40. Every cap that fired is listed in the report.

**It recommends the next version and checks the one you planned.** Breaking change, feature or fix only, the recommended bump is derived from the range itself. Give it a target version and it tells you when the number contradicts the changes.

**It writes the changelog and the release notes.** A Keep a Changelog style CHANGELOG.md section, and release notes with highlights, a breaking changes section, an upgrade notes section, a contributor list and a compare link. Merge and fixup commits are excluded unless you ask for them.

**Five review profiles re-weight the axes:** general, release gate, changelog cleanup, contributor review and hotfix.

## Quick start

~~~
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 app.py
~~~

Then open http://127.0.0.1:5011

Load one of the six built in samples to see the engine work, or paste your own log. Press Cmd or Ctrl + Enter inside the log box to run the review.

## Command line

~~~
# review a log file and print the release notes
python3 cli.py --input log.txt --version 1.4.2

# write every artefact into a folder
python3 cli.py --input log.txt --version 1.4.2 --repo https://github.com/owner/repo --out ./release

# just the changelog, or just the machine readable report
python3 cli.py --sample clean_release --changelog
python3 cli.py --sample clean_release --json

# list the built in samples
python3 cli.py --list-samples
~~~

## REST API

| Method | Path | What it does |
| --- | --- | --- |
| GET | /api/health | Liveness check |
| GET | /api/profiles | The available review profiles |
| GET | /api/samples | The built in sample logs |
| GET | /api/samples/<id> | One sample log |
| POST | /api/analyze | Review a pasted log and return the full report |
| POST | /api/releases | Save a release to the local log |
| GET | /api/releases | List the saved releases |
| GET | /api/releases/<id> | One saved release with its full report |
| POST | /api/releases/<id> | Rate or annotate a saved release |
| DELETE | /api/releases/<id> | Delete a saved release |
| GET | /api/releases/<id>/export/<fmt> | Export a saved release as md, json, changelog, release-notes or csv |
| POST | /api/export/<fmt> | Export the current review as md, json, changelog, release-notes or csv |

~~~
curl -s http://127.0.0.1:5011/api/analyze \
  -H 'Content-Type: application/json' \
  -d '{"log":"feat(api): add the thing (#12)","current_version":"1.4.2"}' | head -40
~~~

## Built in samples

| Sample | Score | What it shows |
| --- | --- | --- |
| clean_release | 100.0 ship it | Ten well formed conventional commits. The control case, zero findings. |
| breaking_release | 98.9 ship it | A major release with a marked breaking change and a migration path. |
| messy_history | 42.0 not ready | No conventional commits, typos, past tense, a WIP marker, a 120 character subject. |
| duplicate_cherrypick | 40.0 not ready | The same fix committed four times under one pull request number, plus a merge and a fixup. |
| secret_leak | 30.0 risky | A credential shaped string pasted into a commit body. |
| version_mismatch | 42.0 not ready | A target version that contradicts the changes in the range. |

## Tests

~~~
python3 run_tests.py
~~~

51 tests: engine, API, and a frontend contract check that reads static/app.js and asserts every field it reads exists in the API response, that every element it looks up exists in the page, and that the page loads nothing from a CDN.

There is also a live server smoke test:

~~~
python3 tests/smoke_server.py
~~~

## Layout

~~~
engine/            the analysis engine, standard library only
  parser.py        reads git log output in four shapes
  conventional.py  Conventional Commits classification and semver
  checks.py        the audit rules
  score.py         axes, structural caps, fix plan
  report.py        changelog, release notes and CSV generation
  samples.py       the built in sample catalogue
app.py             Flask API and static file serving
cli.py             command line interface
static/            the dark vanilla-JS UI
samples/           the six built in sample logs
tests/             engine, API and frontend contract tests
~~~

## Privacy

Everything runs locally. The log you paste is never sent anywhere, there are no API keys, no telemetry and no network calls. The release log is a SQLite file in data/ that you can delete at any time.
