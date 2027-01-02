# Blue Thumb · Draft 11 reproduction

**Intent.** Trace each Draft 11 result to the code, data and dependencies that produce it. Deliver a clean, repeatable way to recreate every result in one pull request.

## Project Charter & Role Definition

Reproduce the Blue Thumb accuracy and precision analyses. Contributors own the investigation, implementation and tests. The maintainers retain scientific decisions and the upstream merge.

## What You’re Building

Start with the volunteer precision table, then regenerate every result in Draft 11. You may rewrite or reorganize relevant code on your fork’s branch and submit a public pull request. Do not push directly to upstream `master`, merge the PR, alter raw data or the manuscript, publish the manuscript, deploy changes or modify live services or AIV rules.

## Setup

**Source.** Use the [public Blue Thumb repository at the merged master revision](https://github.com/Black-Box-Research-Labs/ok-blue-thumb-data-validation/tree/4cbd74851ab97949f5144902dec8c1eb874a37a4) (`4cbd74851ab97949f5144902dec8c1eb874a37a4`). You can use all [54 files changed in PR #1](https://github.com/Black-Box-Research-Labs/ok-blue-thumb-data-validation/pull/1/files) and any other relevant scientific references in the repository. Choose the code and dependencies that best reproduce Draft 11.

**Authoritative starting inputs.** Verify the four datasets using the SHA-256 manifest below. Record discrepancies and continue unaffected checks.

```
2e49de76bf9bb4480a43d8bb158de5242b12280d772e9cbab6c78642f3afa1dc  data/chloride QA data for Miguel.xlsx
b8d2ddb9f1af964e36c1c8363178b50f41ebf6bd39bb6ab1d0b2843a619d7e39  data/raw/kim_qa_results.xlsx
0d69696a340ad4991c7aefeb990608127f170924fc2384224e89f216693d5015  data/raw/arcgis_volunteer_all_params.csv
9f8a5af7cb374ce2b05a06da8da65230a4e0bb1845ab854459ba6261b856a0a0  data/raw/qa_rotating_basin_4.4-3.5.xlsx
```

Investigate the full pinned repository. Use any additional scientific sources, code, settings or dependencies needed to reproduce a result. Record each additional item’s path or version, which result needs it and why. Keep the four original datasets fixed. Never replace one with a fresh download or an older snapshot such as `_full.csv`. Use saved reports, generated tables and audit records for comparison only. Demonstrate reproduction by calculating the results again.

**Delivery.** Fork the [public Blue Thumb repository](https://github.com/Black-Box-Research-Labs/ok-blue-thumb-data-validation) into your own GitHub account as a public fork. Create a branch from [the pinned `master` commit](https://github.com/Black-Box-Research-Labs/ok-blue-thumb-data-validation/tree/4cbd74851ab97949f5144902dec8c1eb874a37a4) (`4cbd74851ab97949f5144902dec8c1eb874a37a4`). You may overhaul the relevant code on your branch to reproduce all Draft 11 results. Push only to your fork and open one review-ready pull request from your branch to `Black-Box-Research-Labs/ok-blue-thumb-data-validation:master`. You need no upstream write access.

**AI tools and public evidence.** You may use Claude Code, Codex or other AI tools for the assigned research, including analysis of the supplied manuscript, code, inputs and supporting evidence. Public research data, new row-level calculations and relevant evidence may accompany the PR. Keep the unpublished manuscript, private communications and credentials out of public files. Do not distribute them outside the authorized work.

**Starting branch and target.** In a clean clone of your own public fork, verify that `origin` is your fork and `upstream` is https://github.com/Black-Box-Research-Labs/ok-blue-thumb-data-validation (repository ID 1124895356). The starting revision and the original upstream master baseline are both `4cbd74851ab97949f5144902dec8c1eb874a37a4`. Run each setup command separately and stop on failure.

```sh
git fetch upstream refs/heads/master
git merge-base --is-ancestor 4cbd74851ab97949f5144902dec8c1eb874a37a4 FETCH_HEAD
git switch -c reproduce/draft-11 4cbd74851ab97949f5144902dec8c1eb874a37a4
```

At submission repeat the fetch and ancestry check, then verify the same baseline is an ancestor of your submitted HEAD. A descendant merge on master is fine. Keep the original starting point. Stop and report missing access, a missing commit, rewritten or unrelated history, or an unresolved conflict. For changed inputs follow the digest instructions above and isolate affected results.

**First commit and review.** Use the [Start PR workflow](https://github.com/Black-Box-Research-Labs/aiv-workflow/blob/f6607a503f9a83317e84d9c013beb6a0b87e387c/skills/start-pr/SKILL.md) before editing and the same workflow revision for checks and closeout. Use [AIV Protocol](https://github.com/Black-Box-Research-Labs/aiv-protocol/tree/474899f9d380759c668e4bd3bf71baa884ce1c22) at that exact revision for the CLI (`src/aiv/cli/main.py`, entry point `aiv.cli.main:app`). Verify both revisions in the working environment. Use the supplied immutable public URL for this approved file as the first Class E intent reference. If missing or different, ask BBRL before committing. Never use private correspondence or the manuscript as the public intent.

Use `aiv commit` for the supplied root `BUILD_GUIDE.md` as the first project-file commit. Leave the older ETL guide at `docs/BUILD_GUIDE.md` intact. Keep one project file per atomic commit and its required evidence. Hooks alone do not replace the CLI. Preserve normal hooks and historical records. Keep genuine `.github/aiv-evidence/EVIDENCE_*.md` and `.github/aiv-packets/PACKET_*.md` or `VERIFICATION_PACKET_*.md` records in their respective directories. Reference the actual distinct commits and evidence. Use exact SHA and line links in Class B. If punctuation in numeric filenames inflates the step count, cite those entries by identifier in the shared methodology while retaining the full links and real steps. Preserve failures and limitations. Run strict validation and audit without bypasses. Link both directories and the audit at the submitted head in the PR. BBRL coordinates independent review against that head.

## Task 1: Reproduce Draft 11

1. Trace each exhibit and reported result to its scripts, inputs, dependencies and settings. Show that mapping in a table with one row per result and explain how you’ll verify it. The three objective scripts are starting points. Follow the evidence across the pinned repository to find what each result actually needs.

2. Reproduce **Table 2: volunteer field-test precision (Draft 11, page 5)** first. Use the pinned archived ArcGIS volunteer export and consult `scripts/objective2_precision.py` as needed. Do not substitute a new download. Check all five rows. For pH, check 3,273 pairs across 166 sites, mean absolute difference 0.0253, sample SD 0.0796, and 85.4% exact agreement. The signed test gives t = −0.077, P = 0.9383. Nitrate has 3,425 pairs across 166 sites, mean absolute difference 0.0337 mg/L, sample SD 0.23201 mg/L, and 96.6% exact agreement. The signed test gives t = 4.455, P < 0.001. Use first minus second for the signed tests, not the absolute differences. Treat these as verification targets. Calculate all results independently. The legacy Part A summary does not supply site counts, sample SDs or signed tests. Compute these from the retained pairs. Show the first mismatch if there is one.

3. Provide one documented command that regenerates **all four tables and the results stated in the text**, including the sensitivity and site-level results, from a fresh output folder. Draft 11 has no figures. Use pinned files with no live download. Match counts exactly and numeric results at the precision printed in the paper. Keep the manuscript’s analysis population and method fixed. The professional chloride cutoff and reference-session choices are author decisions. Keep alternatives separate. Mark absent inputs or unreproduced results openly. Don't change a filter to force a match.

**Draft 11 orthophosphate check (Table 1, page 4).** In the analysis only, use `12/150` in place of `12/15` for `Spr 2024-pH,OP!E78` and `20/150` in place of `20/1505` for `Spr 2026-OP!C53`. Leave the original workbook unchanged. For 382 readings across 5 sessions, check mean signed error +0.00337 mg/L as P, sample SD 0.024079, median +0.00100, t(381) = 2.734 and P = 0.0066. With equal weight per session, P = 0.169. Excluding spring 2019 gives 293 readings, mean +0.00566 mg/L as P and SD 0.025646. Adding spring 2020 to the primary analysis gives 399 readings, mean +0.00815 mg/L as P, SD 0.099872 and P = 0.1040.

Keep signed errors separate from absolute differences. Check numeric zeros, ranges, exclusions, repeated visits, site and session weighting, chloride sensitivity, routine versus duplicate and spatial pairs, and the single descriptive dissolved oxygen duplicate. Preserve the printed precision, inequality signs and nonestimable entries. Report any ambiguity instead of guessing.

**Readable code:** Aim for a Radon median of **4 or lower** across the new production Python functions and methods, measured without tests or archived review scripts. Include the function count and list each function at **10 or higher**. Break up new or rewritten functions that hit 10 where you can do so without changing the result. Explain any exception for review. Don’t make the median look better by adding trivial helpers.

## Working With an Agent

Use the AIV workflow before editing. Keep the methods fixed, trace the dependencies and check the first table. If an unresolved question affects one result, document it and continue the independent work. Leave the merge to the maintainers.

## What to Hand Back

- [ ] One review-ready upstream PR from your public fork to [the Blue Thumb repository’s `master` branch](https://github.com/Black-Box-Research-Labs/ok-blue-thumb-data-validation/tree/master), with this guide, actual `aiv commit` evidence, and the AIV audit result linked in the PR. Follow the pinned review rules and flag any unavailable review route.

- [ ] A clean-checkout command, result comparison, test output, complexity report, and a short list of anything still unresolved. No copying old outputs in place of a run.

- [ ] Check that the public fork, PR, Git history, CI logs, review packets and outputs contain no unpublished manuscript text, private communications, credentials or other confidential material.

- [ ] Supply a result map and a locked Python environment. Identify each input and tool version. Keep expected results separate from production calculations. A second reviewer must be able to rerun the command in a clean checkout and compare all four tables and the text.
