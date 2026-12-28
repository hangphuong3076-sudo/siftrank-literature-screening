# Failure modes and recovery (SiftRank)

> **v1.4 note:** this table covers the optional audited pipeline. For the default
> direct-authoring path, use the exception/status table in `SKILL.md` and run
> `screen.py validate`; a failing validation is fixed by editing `result.json`, not by
> running `assemble`/`commit`.

SiftRank is fail-closed where possible: a missing judgement never becomes keep, a bad
quote never counts as evidence, an unresolved contract field is flagged, and a
readable-but-unstructured input is not silently called empty. This table maps the
common failure modes to the exact state you will see and the action to take.

| # | What went wrong / symptom | Why | Recovery |
|---|---|---|---|
| 1 | `assemble` prints `status=partial`, `fallback records=N`, top-k all `maybe` | No judgement cards for some canonical records; lexical fallback is triage only | Run `show` (no `--batch` = first unjudged batch), write cards for the missing canonical records, run `assemble` again. Duplicates inherit their canonical, so you usually do not need to judge duplicates. |
| 2 | `check` error: `Decision/evidence rule violations: … keep with required criterion I2 not verified` or `R001 maybe` after you wrote keep | That criterion's verdict is `yes` but has no quote, or the quote is not a contiguous substring, or the required verdict is missing | Copy an exact contiguous quote for that criterion (use `show --full` if truncated). Do not edit the input. Re-run `assemble` → `commit --force` → `check`. |
| 3 | `check` error: `Evidence quote(s) claimed verified but not found` or `Input metadata was altered` | `check` verifies quotes against the **input** records, not result-side text; this means the result was hand-edited, source text was altered, or another tool produced it | Compare the quote to the input `abstract`/`fulltext`/title using `show`. Restore the original input text in the result if you edited it; replace the quote with a verbatim substring or remove the claim. Keep/exclude rules will re-evaluate. |
| 4 | Many records are `E_pending` (`missing_abstract`, `missing_year`, `REQUIRED_NOT_VERIFIED`) | The snapshot genuinely lacks the required evidence, or you used `unknown` because a required criterion was not quoted | This is honest if the input is thin. If you have evidence, quote it. Do not infer missing metadata from memory; do not use `title`-only for keep. A small pending set is a feature, not a bug. |
| 5 | A review is ranked first, or a title-trap is kept | You labelled review `relevance=direct` and `study_type=primary` by mistake, or ignored the design/outcome contradiction | Re-judge: review under a primary-study question → `study_type=review`, `relevance=background`, label keep → tier `C_background`; title trap → mark the mismatching criterion `no` with the abstract quote and label exclude. |
| 6 | Duplicate/preprint pair occupies two top-k slots | The dedupe link was rejected or missed, or both rows were given different IDs/DOIs and no author overlap | Check `duplicate_groups` in the result and `packet.md`; if the pair is the same work, write `work/links.json` with `relation: "duplicate"`/`"version"` and `canonical`, then re-assemble. Prefer the published version as canonical. Never delete the duplicate row — it should remain `label=duplicate`, `rank=null`. |
| 7 | Two different trials were wrongly merged | Over-aggressive auto-merge can happen if titles are near-identical and authors/year match | Inspect `duplicate_groups`/`metadata_conflicts`. If they are distinct works, add `work/links.json` with `{"ids":["R…","R…"],"relation":"different"}` and re-assemble: a 2-member auto cluster is split back into two records (a 1-member-per-side link can also remove a false companion). A cluster of >2 cannot be split reliably; it stays merged with a warning, which is your signal to report the near-identical input and handle it conservatively. |
| 8 | Input opinions conflict; record is pending | Both include-like and exclude-like opinions exist and verifiable evidence was not strong/moderate + confidence≥0.65 | Either provide a decisive verified abstract/body quote and label keep/exclude with strong/moderate evidence (then it resolves by evidence), or accept pending and let the review queue handle it. Never copy a reviewer label as gold. |
| 9 | Contract field missing / wrong type / `unresolved=[...]` | The contract uses an unusual name/shape, or prose-only / task.md fields not in case.json | Read `work/contract_report.json` → `mapping`/`unresolved`; write `work/contract_overrides.json` with exact field names and values; `assemble`, `commit --force`, `check`. If the contract is prose-only, read `task.md` and author the fields; keep canonical fields for `check`. |
| 10 | `status` is not in the contract enum | The field was hand-edited or the enum is nonstandard | Let `assemble` bind `status` from `status_canonical`; if you must edit, use an allowed value and keep `status_canonical` truthful. `check` verifies both. |
| 11 | Contract report says a report file is missing after `commit` | The field was overridden after `commit`, or the file hint was not recognized | Re-run `assemble` + `commit --force` and `check`; confirm `contract_files_exist`. A contract-named report file is generated beside `result.json`. |
| 12 | `commit` didn't overwrite `result.json` | By design: `commit` refuses to overwrite an existing result unless `--force`; the complete new proposal is kept as `result.proposed.json` + `proposed/` (+ `PROPOSAL_NOTE.txt`) and the old result **and its report/evidence/audit** are left untouched | Review the proposal bundle. If it is correct, run `commit --force`; otherwise edit your judgements/overrides and re-run. A manual edit to `result.json` is preserved unless you force. |
| 13 | `result.json` missing at the end | You never ran `commit` (or it failed before writing) | Run `assemble` then `commit` even with partial judgements; a partial result is far better than none. If `case.json` is unreadable, commit writes an `error` result with `status_reason`. |
| 14 | Empty candidate set but PDFs are present | The deterministic parser does not OCR PDFs | Status is `partial` with `no_structured_candidates_pdf_present`, not a fabricated complete result. Use the provided PDF text tool to extract candidate metadata; the agent must not claim the snapshot is complete. |
| 15 | Malformed JSON / a broken material file | One bad file should not erase the rest | `prepare`/`assemble` record the error and still write what was parsed; `status=error` if the case itself is unreadable, `partial` for secondary file errors. Read `warnings`/`errors` and the shape report. |
| 16 | `check` says `result.json differs from work/proposed_result.json` | The agent hand-edited or authored the final result | Expected after manual adaptation. Confirm your edits preserved canonical fields, re-run `check`, and explain in your final response that you authored/edited the contract-specific fields. Warnings are not errors. |
| 17 | Many pending/conflict items; queue looks large | Over-strict requiredness or over-conservative exclusions | Check whether an inclusion criterion with facet outcome/time/context should be soft; see `method.md` §3. Do not lower evidence standards for required object/population/design. A queue of only genuinely uncertain records is the goal. |
| 18 | A key paper is just outside top-k | k is small or several same-tier records tie | Inspect `boundary_tie`/`top_k_tied_extra`; the extra record is disclosed. Do not manipulate scores; consider whether the record should be a higher tier (e.g. review as background) or whether k/task says something else. Report the cut transparently. |
| 19 | `check` fails `coverage_all_records` after you edited the result | Canonical `candidates` was renamed/removed or records were filtered out of it | Keep all input rows in `candidates` (full audit) and add custom fields separately; `screening_results`/ranked/top-k are derived views, never replace `candidates`. |
| 20 | You are running out of time | Too many records per batch or over-polishing prose | Write cards for remaining canonical records in one compact batch (per-criterion, short quotes), run `assemble`, `commit`, `check`. If still missing, accept `partial`; never leave no result. |

## What *not* to do

- Do not edit `/input` to make a quote match; the input is evidence.
- Do not add records/DOIs/titles to `candidates`; extra rids fail coverage.
- Do not use fuzzy quote repair or paraphrase; the check requires exact contiguous text.
- Do not solve a large pending queue by copying input labels or by mass-excluding unknowns.
- Do not run `commit --force` after hand-editing `result.json` unless you have a backup
  of the edit (the proposal would overwrite it).
- Do not claim a contract is satisfied when `contract_compliance.unresolved` is non-empty;
  override it or report partial honestly.

## Recovery commands cheat-sheet

```bash
# first pass
python3 /skills/weekly-skill/scripts/screen.py prepare
python3 /skills/weekly-skill/scripts/screen.py show --work /app/work --batch 1
# ... write /app/work/judgments.d/batch-01.json ...
python3 /skills/weekly-skill/scripts/screen.py status --work /app/work
python3 /skills/weekly-skill/scripts/screen.py assemble
python3 /skills/weekly-skill/scripts/screen.py commit
python3 /skills/weekly-skill/scripts/screen.py check

# fix contract
# edit /app/work/contract_overrides.json
python3 /skills/weekly-skill/scripts/screen.py assemble
python3 /skills/weekly-skill/scripts/screen.py commit --force
python3 /skills/weekly-skill/scripts/screen.py check

# inspect only
python3 /skills/weekly-skill/scripts/screen.py show --work /app/work --records R001 --full
python3 /skills/weekly-skill/scripts/screen.py check --json
```
