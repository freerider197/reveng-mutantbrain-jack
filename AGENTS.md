# AGENTS.md

Instructions for AI coding agents (Claude Code, Codex, Cursor, Copilot, Gemini and others).
Humans: start with `README.md`. Keep this file under 150 lines: only what an agent can't work out from the code.

## What this is

Reverse engineering of the SysEx configuration format of the hexinverter **Mutant Brain** (a Eurorack MIDI-to-CV/gate
module: 4 CV and 12 gate outputs). Goal: define enough of the format to write configurations with custom software.
It is a public fork of `noriah/reveng-mutantbrain`. The owner's newer work (MB-ALIGN firmware, simulator, Octatrack latency
tools) is on branches `claude/practical-hawking-icshwk` and `claude/sweet-allen-emkuam`, not on `main` yet.

<!-- core rules v1: the same text in every project of the owner. To change it: change it in every project and bump the version. The project's own rules below win where they differ. -->
## Core rules (v1)

The owner is not a developer: short, plain answers; say what was verified and what was assumed. Ask before anything risky.

**Start**
- One task = one issue = one session = one branch = one small PR. A new task is a new session (or `/clear`).
- No issue yet: create it first, with the goal and "done when" in 2–3 lines. Branch `claude/<issue#>-<short-topic>` from the project's base branch, made before the first commit even if the session started on another branch name.
- Read what the project already wrote down for this task (the issue, the map or brief, open items) before searching the code.
- Bigger job (a new feature, a refactor, many files): a short summary of what you understood plus a rough token estimate, then wait for the owner's go. A small fix: just do it.
- A question gets an answer, not a build. A request that can be read two ways: ask which.
- Only what was asked: no extra features, files, tests or doc rewrites. List ideas at the end.
- Work grows past the issue: stop, say so, propose a follow-up issue.

**Don't pay twice**
- Find first (`grep -n`, small result), then read about 40 lines around it. History, data and generated files (CHANGELOG, HANDOFF, session notes, data, build output): grep only, never read whole.
- Don't re-read a file you already read this session unless it changed, and don't re-read a file after editing it to check the edit.
- Broad "where is X used?" searches go to a search subagent, so only its answer comes back.
- While working, run only the tests the change can reach; the full suite once, before the PR. Show only the end of a run (`| tail -5`).
- One best-guess version, not several variants.
- Setup that every session repeats (toolchains, packages, submodules) belongs in the environment's setup script: if you had to do it by hand, say so.

**Finish**
- Before "done": run the tests, report the count, and say what was not tested (e.g. "not tested on hardware").
- Commits: one change each, subject at most 72 characters, imperative. Don't push to the default branch and don't merge unless the owner says so: open the PR ("Closes #N") and give the owner the link.
- One dated entry at the top of `CHANGELOG.md`, if the project keeps one.
- The owner corrects something every agent should know: propose one line for this project's `AGENTS.md`. If it belongs in every project, say "core rule" so it goes into all of them.

Where this project differs: issues are off (public fork), so the PR carries the goal and "done when", and
branches are `claude/<short-topic>`. There is no `CHANGELOG.md`.

## Commands

On `main` there is no build and no test suite. Python 3 only, no packages.

```bash
# show a SysEx file as hex bytes (xxd is not installed everywhere; od is)
od -An -tx1 "maps/in1 default.syx"

# parse.py is a stub: it reads a .syx from stdin and prints nothing yet
python3 parse.py < "maps/in1 default.syx"
```

## Layout

| path | what |
|---|---|
| `README.md` | project intro, links to the hexinverter manual and online config tool |
| `findings.md` | the decoded format: message structure, object and parameter IDs, examples (grep it, ~11 KB) |
| `maps/*.syx` | example configs saved from the online tool, one setting changed per file (data: don't read) |
| `maps/maps.csv` | name → description of each `.syx` in `maps/` |
| `parse.py` | start of a decoder: ID tables for objects and parameters |

## Safety

- Public fork: push only to `freerider197/reveng-mutantbrain-jack`. Never push to, open PRs on, or comment on the upstream
  `noriah/reveng-mutantbrain`. Run `git remote -v` before pushing.
- Nothing private in the repo (names, emails, paths on the owner's computer): it is public.
- Firmware and SysEx are untested on the real module unless the owner confirmed it on hardware. Say "simulator only" or
  "not tested on hardware". Never tell the owner to flash firmware without saying so.

## PR description

Keep it short. Use exactly these sections:

```
## What changed      (3–5 bullets, user-visible first)
## Why               (link the issue: "Closes #N")
## How I tested      (test count; simulator or hardware?)
## Risks / not done  (anything that touches hardware; what still has to happen after merging)
```
