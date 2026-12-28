# SiftRank — Evidence-Grounded Literature Screening & Explainable Ranking

**Skill name:** `literature-screening-ranking` · **Version:** 1.4.0 · **Status:** usable

SiftRank turns a **finite candidate literature snapshot** into an auditable shortlist.
It has a focused primary path and an optional deterministic audit pipeline:

- **Primary path (v1.4, recommended):** the agent reads `/input/case.json`,
  `/input/task.md` and any native resources the case actually supplies, writes a
  full-coverage skeleton immediately, then authors `/app/output/result.json` directly.
It screens each unique version/work once against explicit required/priority criteria and
  propagates the decision to every input **occurrence**; duplicates/versions are linked
  and a deduplicated ordered `shortlist` names eligible representatives. A focused
  second pass checks evidence-to-label consistency, bidirectional title traps and the
  top-k/cutoff boundary. Source PDFs are read only where the record or task needs them.
  Query hit/omission evidence, prior labels/conflicts and explicitly defined metric
  ordering are supported. A loose `validate` command that never overwrites the result checks contract fields,
  coverage, shortlist/ranking integrity, verbatim quotes, DOIs, source-file existence
  and source-bound extracted text.
- **Optional audited pipeline:** `prepare -> judgement cards -> assemble -> commit ->
  check` provides fixed weights, deterministic tier-first scoring, quote verification,
  counts, tie/k disclosure, a stability audit, contract binding and companion reports.
  It remains available for cases where those audits are worth the extra structure;
  its canonical labels are `keep / maybe / exclude`, not the case's own labels.

**Case-native interfaces, annotation standards and the case's output contract always
outrank SiftRank's defaults.**

It is designed for a Skill-authoring task where the evaluator installs the Skill at
`/skills/weekly-skill`, runs official DeepSeek Harness on fixed cases under
`/input/case.json` + `/input/task.md`, and reads `/app/output/result.json` (with all
original `output_contract` fields and `case_id`).

> This repository contains **no official case answers, hidden case data or per-rubric
> scores**. Only the public platform totals (65.0 / 62.6667 / 72.0 / 71.0 / 71.0) are
> recorded. All
> example records/authors/journals/DOIs are synthetic (10.5555/…). Never cite them as
> real papers. Local A/B numbers in `SUBMISSION.md` are synthetic illustrations.

## Why SiftRank

The task names four failure modes of literature triage:

1. **Title-keyword bias** — a paper with the right words in its title can study the
   wrong population/object/design; the primary path makes the agent judge the abstract,
   use a three-part "title hit / abstract evidence / conclusion" rationale for traps,
   and never include on title-only evidence. The audited pipeline adds per-criterion
   verdicts and automatic quote verification.
2. **Reviews vs original studies** — reviews are kept as background (`C_background`)
   under a primary-study question, not mixed into core evidence; they become core only
   under a synthesis question.
3. **Duplicates/versions** — exact identifiers, conservative title/author/year,
   preprint↔published and trial-linked companion reports are clustered/retained with
   `duplicate_of` and a study-unit count; duplicates never occupy top-k; every input row
   stays in the output.
4. **Unexplainable scores** — each record carries criterion verdicts, verified quotes
   with field/char locator, a decision basis, a transparent score decomposition,
   explicit tier-first ordering, tie groups, boundary-tie disclosure, a stability audit
   and a review queue. The independent `check` re-reads the result and input.
5. **Case-native delivery (v1.3, kept conditionally in v1.4)** — hidden cases may carry native `interface-example`/
   `execution-contract` resources, multiple query exports, repeated occurrences and
   source PDFs. The primary path follows the native shape, preserves every input
   occurrence separately from the deduplicated shortlist, keeps prior labels and query
   hit/omission evidence, and supports explicit metric/cutoff ordering instead of
   assuming a generic score is wanted.
6. **Two-pass, evidence-first judgment (v1.4)** — each unique version/work gets a short
   required/priority criteria check with a verbatim anchor; after the first complete
   pass, a focused second pass re-checks cases both ways (title-keyword bait and
   title-keyword misses), pending items that supplied evidence can already resolve, and
   the top-k/cutoff boundary. Every correction is kept in `change_record`. This targets
   label accuracy and verifiability rather than adding more output fields.

What is fixed in scripts (so it is reproducible): input discovery, normalisation,
criteria extraction/requiredness defaults, quote substring verification, dedupe
candidates, evidence-strength caps, tier rules, scores/ranks/ties/k, counts,
contract discovery/mapping, report/CSV/evidence artifacts, self-check, synthetic
self-test, and a loose direct-result validator. What only the agent does: read
abstracts, decide relevance, choose supporting quotes, assign confidence/reason,
resolve messy semantic cases and final contract content. In the audited pipeline a
missing agent judgement becomes an explicit conservative fallback (pending,
`status=partial`), never a fabricated keep/exclude.

## Files

```
SKILL.md                     entry point + exact agent workflow
README.md                    this file
SUBMISSION.md                task-required 好任务 / 好作品 / 好效果 statement
CHANGELOG.md                 version history
LICENSE                      MIT
GITHUB_URL.txt               public repository link (first line) + relative entry
assets/config.json           weights, batch size, tier priority
scripts/screen.py            CLI: prepare / show / status / assemble / commit / check / validate
scripts/lit_common.py        stdlib utilities + CSV/RIS/BibTeX/JSONL/Markdown readers
scripts/lit_screen.py        intake, criteria, records, opinions, dedupe, tiers, scoring, ranking
scripts/lit_output.py        contract binding, reports, independent checks, commit, direct validator
scripts/selftest.py          synthetic end-to-end tests (128 assertions) + local A/B demo
references/judgment-guide.md how to fill judgement cards; boundary cases
references/method.md         algorithm, thresholds, rationale, limits, sources
references/output-contract.md contract discovery/mapping/overrides/check details
references/failure-modes.md  symptoms → recovery table
examples/example_bundle.json 6 synthetic cases (18-record main + empty + ties + schema + keyed + CSV)
examples/README.md           example notes / commands
```

18 text files, ~0.75 MB total, no binaries/symlinks, no `.jsonl` in the package. Python
3.9+ standard library only; no network, no model calls, no third-party packages.

## Quick start (runtime)

### Primary path: judge and write result.json directly

1. Read `/input/case.json` and `/input/task.md`. Read native
   `interface-example`/`execution-contract`/`environment/resources.yaml`/schema files
   only if present; do not search `/app` for absent examples. Start from the supplied
   title/abstract/metadata. Open PDFs/attachments when the abstract is missing or
   insufficient, an exact value/source locator is required, the task asks for full-text
   evidence, or the record is likely eligible / entering the shortlist / at a boundary
   or conflict. For records already clearly failing a required criterion on the
   abstract, full text can be skipped. Extract only the needed pages into
   `/app/work/extracted/` with file/page/line locators.
2. Enumerate every input **occurrence** across queries/exports/nested arrays; keep
   original ids and source/query positions. Immediately write a full-coverage skeleton
   to `/app/output/result.json`: real `case_id`, one entry per occurrence, native
   fields, `status="partial"`.
3. Lock the native output fields, case labels, required/priority criteria, version
   scopes, queries, k/cutoff/tie/metric rules. For each **unique version/work**, record a
   required-criteria check with a verbatim anchor and decide once; assign that decision
   and evidence to its duplicate occurrences. Use case labels verbatim; every inclusion
   and evidence-based exclusion gets a contiguous verbatim quote + field/source locator.
4. Do the focused second pass described in `SKILL.md` (evidence-to-label consistency,
   bidirectional bait, pending resolution, top-k/cutoff). Link
   duplicates/versions/companions with evidence (every input occurrence and original id
   stays visible), keep prior labels/fixture provenance, and produce an ordered
   deduplicated `shortlist` of eligible representatives plus the full ledger. Use k only
   if the case gives one; otherwise include all eligible representatives in order. Record
   query hits/omissions and explicit metric ordering if the case defines them. Fill
   honest status, uncertainty, review queue, limitations and change records.
5. Optionally run the loose validator and fix structural errors:

```bash
python3 /skills/weekly-skill/scripts/screen.py validate
```

`validate` reads the actual input, extracted text under `work/extracted/`, and the final
`result.json`; it **never overwrites the result**, though it writes its own report to
`work/direct_validate.json`. It checks native contract field names, all occurrence IDs,
shortlist/ranking IDs, per-include evidence, and that `source_file`/source-locator
references exist under `input/` or `work/`. When a record declares a document, quotes
are matched to that document's supplied text or to an extracted file whose basename
corresponds to it (prefix collisions, same-name files in another path, an explicit
item source that conflicts with the record union, and a locator pointing at another
candidate's field are not silently accepted). A quote absent from matching source text
is an error even if the same words occur elsewhere; with no `k`, `shortlist` must contain
all eligible representatives (duplicate-only rows do not count as eligible works). A
PDF-only source with no extracted text remains a manual page check (warning), not a
fabricated verification. If an input candidate names a missing source file, the result
must disclose it or mark partial/failed; otherwise the declared completion is flagged.
The validator cannot prove
the page number or semantic meaning; verify those in the original source. It does not
OCR PDFs: do not replace real source quotes just because it cannot parse a PDF. The
complete agent protocol is in **`SKILL.md`**.

### Optional audited pipeline

```bash
# 1) discover shape/criteria/records/dedupe/contract; writes /app/work/packet.md
python3 /skills/weekly-skill/scripts/screen.py prepare

# 2) read /app/work/packet.md, then for each batch:
python3 /skills/weekly-skill/scripts/screen.py show --work /app/work --batch 1
# write the filled card JSON to /app/work/judgments.d/batch-01.json
python3 /skills/weekly-skill/scripts/screen.py status --work /app/work

# 3) compute (writes only work/proposed_result.json and previews)
python3 /skills/weekly-skill/scripts/screen.py assemble
# inspect /app/work/contract_report.json + /app/work/proposed_result.json

# 4) write outputs (refuses to overwrite an existing result without --force)
python3 /skills/weekly-skill/scripts/screen.py commit
python3 /skills/weekly-skill/scripts/screen.py check
```

The pipeline card protocol, shortcuts and failure handling are in
`references/judgment-guide.md`; contract mapping is in
`references/output-contract.md`. Default paths are `/input`, `/app/work`, `/app/output`;
pass `--input`, `--work`, `--out` for local runs.

### Local run on the synthetic example

```bash
python3 scripts/selftest.py            # 128 checks, all synthetic, no network
# or manually:
mkdir -p /tmp/sr/input && python3 - <<'PY'
import json, pathlib
b = json.loads(pathlib.Path("examples/example_bundle.json").read_text(encoding="utf-8"))
c = next(x for x in b["cases"] if x["name"] == "main_exercise_t2d")
pathlib.Path("/tmp/sr/input/case.json").write_text(json.dumps(c["case"], ensure_ascii=False, indent=2), encoding="utf-8")
pathlib.Path("/tmp/sr/judgments.json").write_text(json.dumps(c["judgments"], ensure_ascii=False, indent=2), encoding="utf-8")
PY
python3 scripts/screen.py prepare --input /tmp/sr/input --work /tmp/sr/work --out /tmp/sr/out
mkdir -p /tmp/sr/work/judgments.d && cp /tmp/sr/judgments.json /tmp/sr/work/judgments.d/001.json
python3 scripts/screen.py assemble --input /tmp/sr/input --work /tmp/sr/work --out /tmp/sr/out
python3 scripts/screen.py commit  --input /tmp/sr/input --work /tmp/sr/work --out /tmp/sr/out
python3 scripts/screen.py check   --input /tmp/sr/input --work /tmp/sr/work --out /tmp/sr/out
```

(On Windows use a short local path and `Copy-Item`/`New-Item` or run `selftest.py`,
which creates its own temp dirs and does not shell out.)

### Commands

| Command | What it does |
|---|---|
| `prepare` | inventory `/input`; find case id/question/criteria/k/contract; normalise records and queries/opinions; propose duplicate/version/companion clusters; write `work/intake.json`, `packet.md`, `shape_report.json`, `judgments.d/` |
| `show [--batch N] [--records R1,R2] [--full]` | print one batch of records with metadata, abstract, flags, opinions and a fill-in JSON skeleton (no `--batch` = first batch not fully judged) |
| `status` | show how many candidates already have cards, missing rids, judgement files |
| `assemble` | verify cards/quotes; compute tiers/scores/ranks/tie groups/stability/counts/conflicts/review queue; bind contract; write **work** proposals and preview audit (never final `result.json`) |
| `commit [--force]` | write reviewed `result.json` + report/review/evidence/contract_report/audit to `/app/output`; protects an existing result unless `--force` (a refused overwrite keeps the complete proposal in `result.proposed.json` + `proposed/`, leaving old result and companions untouched) |
| `check [--json]` | independent re-check of committed `result.json` against input/contract/evidence; exit 0 pass, 1 errors |
| `validate [--json] [--result PATH]` | loose validation of a directly authored `result.json` that never overwrites it (writes only `work/direct_validate.json`): contract required fields (exact names)/types/enums/null/strict extra-field checks/companion file hints, every input occurrence represented by a record object with a decision, `shortlist`/ranking layers/alias duplicates/record-decision consistency/k/priority_zone, no-k shortlist set equal to eligible representatives (duplicate-only groups excluded), full-coverage/verbatim/source-attribution checks (supplied or extracted text; prefix/path collisions, explicit-item-vs-record source conflicts and locator wrong-owner are errors; empty/missing declarations are flagged; unextracted PDF-only sources stay warnings), per-include evidence, swapped/unknown DOIs, plus warnings for missing uncertainty/change records/research question; exit 0 pass, 1 errors |

## Input formats

- JSON `case.json` (or any case-like JSON): candidates may be a list, keyed map, or
  nested under `search.queries[].results[]`, `candidates`, `records`, `papers`, `hits`,
  `works`, etc., including a single paper object under an explicit candidate key and a
  singleton bibliographic record under `materials`; criteria under
  inclusion/exclusion/criteria/PICO/timeframe; k under
  `k`/`top_k`/…; contract under `output_contract` (dict/list/JSON Schema/nested/string).
  Key names are accepted in `snake_case`, `camelCase` and common Chinese aliases
  (`paperTitle`, `abstractText`, `publicationYear`, `inclusionCriteria`, `outputContract`,
  `requiredFields`, `rankedCandidates`, `topK`, …).
- Material files in `/input`: JSON/JSONL, CSV/TSV, RIS, BibTeX, Markdown/TXT tables.
- Supplied body/full-text fields (`fulltext`/`full_text`/`body`/`content`/`text`/
  `markdown`/`pdf_text`) are kept as `fulltext`, usable as `field=body` evidence, and
  copied into result candidates so the independent check can re-verify them.
- `annotation_standard`/criteria/PICO/gold/expected/answer/whiteboard subtrees are never
  mined for candidates; files named `interface-example`/`execution-contract` are treated
  as organizer companions and listed in `shape_report.json`, not screened.
- PDFs are inventoried but **not OCR-parsed** by the deterministic parser; if they are
  the only candidate source the result is `partial` with an explicit reason. Use the
  runtime's PDF text tool for PDF-only inputs; do not claim completeness.
- Queries are treated as a finite snapshot (shown, not re-run); no live database.
- Input labels/opinions/reviewer votes are recorded and compared, never copied as gold.
  `gold`/`expected`/`answer`/`whiteboard` fields are detected and ignored; they are
  reported in `shape_report.json` and `input_shape`.

## Outputs (in `/app/output`)

### Primary direct path

- **`result.json`** — the deliverable: real `case_id`, honest `status`/`status_reason`,
  all required native `output_contract` fields (and required nested fields), one row
  per input occurrence with case labels/rationale, verbatim evidence + field or
  file/page/line locators, an ordered deduplicated `shortlist` (plus full ledger where
  the native schema allows), query hit/omission ledger, prior labels/fixtures,
  optional explicit metric values/cutoff/order, `dedup_summary`, conflicts/review queue,
  `uncertainty`/`limitations`, `assumptions`, `case_standard`, `evidence_log` and
  `change_record`. Field names follow the native contract/interface-example; see
  `SKILL.md`. `validate` checks structure and input/extracted-text grounding, not
  semantics.
- Contract-named reports or files (e.g. `report_file`) if the contract asks for them.
- An optional `/app/output/audit.json` if a strict contract leaves no place for audit
  fields.

### Optional audited pipeline artifacts

- **`result.json`** — canonical deliverable: `case_id`, `status` (contract enum mapped)
  + `status_canonical`, `research_question`, `scope`, `criteria`, `counts`,
  `candidates` (full per-record audit), `ranked_candidates`, `top_k`, `duplicate_groups`,
  `conflicts`, `review_queue`, `evidence` (verified/unverified quotes + summary),
  `method` (weights, tier priority, tie rule), `stability`, `tie_groups`,
  `boundary_tie`/`top_k_tied_extra`, `uncertainties`, `limitations`, `warnings`,
  `errors`, `input_files`, `determinism`, `contract_compliance`, `self_check`, and
  **every field named by the original `output_contract`** (mapping details in
  `contract_report.json`; unknown fields are flagged unresolved and the agent supplies
  `work/contract_overrides.json` or edits).
- `report.md` — human-readable Chinese/English report: question/scope, criteria,
  counts, top-k with evidence, full screening table, duplicates, conflicts, review
  queue, stability, limitations, reproduction.
- `review.csv` — one row per input record for manual review.
- `evidence.json` — flat quote list with verification flags/locators.
- `contract_report.json` — required fields, mapping quality, unresolved, file hints.
- `audit.json` — independent check result.
- any contract-named report file (e.g. `screening-report.md`).

`status` (pipeline): `complete` = all canonical records semantically judged, no fallback/unverified
claims counted, no input errors, contract fields resolved. `partial` = missing
judgements/fallback, unverified quotes, unreadable secondary files, unmatched cards or
unresolved contract fields; limits are listed. `empty` = valid zero-candidate snapshot.
`error` = case unreadable; still writes an honest result. Contract enums are mapped
(e.g. `answered`/`partial`/`insufficient_evidence`/`missing_input`) while
`status_canonical` stays truthful.

## Optional audited pipeline — method in one page

- **Criteria:** stable IDs; explicit facets/requiredness when provided; heuristic
  facets/requiredness otherwise; explicit year range is a hard time gate; reviews are
  background under primary-study questions; a synthetic `I1` from the question is used
  when no inclusion criteria exist (holistic mode).
- **Judgement card:** per-criterion `yes/no/unknown` + contiguous verbatim quote;
  label/relevance/study_type/evidence_strength/confidence/reason; optional flags,
  duplicate/companion relation. Holistic card (label + evidence) supported.
- **Evidence:** exact substring after whitespace/case normalisation, then a typographic-
  only fallback (curly quotes/dashes/ligatures/punctuation); ellipsis accepted only as a
  disclosed multi-fragment fallback when every fragment verifies in order
  (`contiguous:false`); no paraphrase; evidence strength capped by verified quotes; keep needs a
  verified abstract/body quote. A required `yes` may be supported by a general verified
  abstract/body quote elsewhere (`general_quote_only_criteria`, lower score); a claimed
  quote that fails verification still fails that criterion and gates to pending.
- **Decisions:** rule exclusion (E criterion verified yes, required hard-facet no with
  verified quote, or verified non-research type) → exclude; strong evidence + confidence
  resolves an opinion conflict, otherwise pending; review-as-background; keep only if
  all required criteria verified, abstract quote verified, moderate+ evidence,
  confidence ≥0.5; otherwise pending.
- **Rank:** tier priority first (`A_core > B_method > C_background > E_pending`; D/V not
  ranked), then `score = 100 × Σ w_i × part_i` (weights in `assets/config.json`:
  criteria .28, relevance .17, evidence .16, design .12, time .08, metadata .06,
  confidence .07, verification .06), then year↓, normalized title↑, rid↑. Ties grouped;
  boundary tie disclosed; k from case/task else 10; shortfall reported.
- **Dedupe:** exact identifiers; identical titles with author/abstract/year support;
  near-identical titles with author overlap and year difference ≤2 (or missing year);
  preprint↔published; trial-registration/companion links (linked study unit,
  not merged); explicit input duplicate markers (`duplicate_of`/`is_duplicate`) and
  extra companion fields are honoured. Conservative → ambiguous pairs go to
  `review_links`/`links.json`.
  `links.json` can confirm duplicate/version/companion or veto a 2-member auto merge
  with `different`. Counts conserve input rows.
- **Conflicts:** both opinions preserved; evidence-based adjudication only with
  moderate/strong verified evidence + confidence ≥0.65; otherwise escalated pending.
- **Contract:** recursive field discovery (dict/list/JSON Schema/nested/JSON string),
  alias/heuristic binding, type coercion, status enum mapping, file hints, overrides;
  ordinary nested Schema constraints validated (type/required/properties/items/enum),
  unsupported ones flagged unresolved; canonical values preserved under
  `canonical_values` when a contract coerces a name's type; broad alias/semantic
  fallbacks for likely organizer names; `interface-example`/`execution-contract`
  companions are read as contract/field hints (and an example contract is adopted when
  case.json has none) without being screened.
- **Self-check:** coverage, metadata preservation, count identities, duplicate handling,
  rank/k/ties, quote substrings **verified against the input records**, abstract/body
  preservation, keep/exclude evidence, status honesty, contract fields/types/enums/
  nested Schema/files; independent of generator.
- **Stability:** 8 deterministic weight perturbations; reports top-k/top-1 retention;
  never changes tiers or deletes evidence.

## Boundaries (be honest)

Finite local snapshot only; no live search, no global recall, no full-text verification
claimed (unless body text is supplied), no independent human/dual screening or kappa,
no gold-set accuracy claim, no precision@k/recall@k/nDCG without complete gold, no
official score/rank claims. Input labels/opinions are fixtures, not gold. PDF-only
inputs are not OCR-parsed by the deterministic parser. Thresholds/weights are fixed
a priori, not tuned on hidden cases; the local synthetic A/B is an illustration, not
the platform baseline. Criteria extraction and contract binding are heuristic for
unusual/prose shapes — the agent must inspect `shape_report.json`,
`contract_report.json`, and override/report honestly.

## Research grounding

PRISMA 2020 (Page et al., BMJ 2021;372:n71), Cochrane Handbook Ch. 3/4/5 + MECIR
C39–C42 (eligibility, over-inclusive title/abstract screening, conflict resolution),
Bramer et al. 2016 (deduplication beyond exact fields), Rayyan include/exclude/maybe,
ASReview (prioritisation ≠ automatic inclusion), recent LLM-screening evaluations
(Dennstädt 2024; Khraisha 2024), Cohen's kappa literature (no kappa claimed here),
Järvelin & Kekäläinen 2002 / trec_eval / scikit-learn nDCG, and deterministic sorting
practice. Full references with URLs are in `references/method.md` §12.

## Maintenance

- Version: `1.4.0` — evidence-first two-pass primary path. Keeps the v1.3 native
  interface/occurrence/shortlist/query/source/metric capabilities when the case defines
  them, restores a transparent five-facet tie-break score, screens each unique version
  once against explicit required/priority criteria (duplicate exports inherit; different
  versions may differ), and includes all eligible representatives when no k is stated.
  It also binds supplied/extracted quotes to a record's declared source file where
  matching text exists; unextracted PDFs remain manual page checks.
  The optional audited pipeline remains. Actual platform results: v1.0.0 **65.0**;
  v1.1.0 **62.6667**; v1.2.0 **72.0** (rank 7 at scoring); v1.3.0 **71.0**; v1.4.0
  **71.0** (final attempt 185683; quota 5/5 exhausted). v1.3 did not
  improve the observed score (causal attribution is untested). v1.4 therefore uses the
  direct workflow associated with the observed 72.0 result and adds conditional native
  features plus a second-pass check; it does not claim a proven causal gain. v1.2
  remains the best-scoring submission; v1.4 did not reach the aspirational 80 target.
  Score history and rationale are in `SUBMISSION.md` and `CHANGELOG.md`.
- `CHANGELOG.md` records changes; weights/batch size in `assets/config.json`; thresholds
  are constants in `scripts/lit_screen.py` (`dedupe_analysis`, `derive_record_decision`)
  and documented in `references/method.md`.
- Self-test after any change: `python3 scripts/selftest.py` (128 assertions) and the
  direct-path probe suite `tests/direct_validate_test.py` plus
  `tests/regression_review.py` in the development workspace (outside this package).
- Known limitations and recovery are in `references/failure-modes.md`; do not tune
  thresholds to hidden cases or claim unverified performance.

## License

MIT — see `LICENSE`. The synthetic examples are CC0/MIT; references belong to their
authors. No official case data, prepared answers or platform-private data included.
