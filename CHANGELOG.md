# Changelog — SiftRank

## 1.4.0 — 2026-12-28 (evidence-first two-pass; conditional native features)

**Outcome:** submitted as attempt **185683**; the platform returned **71.0**
(`partial`), the same score as v1.3 and one point below v1.2's **72.0**. The
contest upload quota is now 5/5. v1.4 did not reach the aspirational 80 target;
v1.2 remains the best-scoring submission. This is a score observation, not a
per-rubric breakdown or proof that any single instruction helped or hurt.

### Why this release

Actual platform results: v1.0.0 **65.0**, v1.1.0 **62.6667**, v1.2.0 **72.0**,
v1.3.0 **71.0**. The v1.3 case-native push (interface-example/execution-contract
reading, occurrence rows, shortlist, query ledger, source files, prior labels,
metric/cutoff ordering) was not followed by a higher score. This is one score
observation, not proof of which instruction caused it; plausible costs were reading
every resource/PDF up front, re-judging duplicate occurrences, replaying supplied
queries, inventing a 20% shortlist when no k was stated, and dropping v1.2's explicit
five-facet score used for tie-breaking. v1.4 restores the direct judgment workflow
associated with the 72 observation and keeps native capabilities **only when the case defines them**, then
spends the saved effort on a second-pass check.

### Changed

- **SKILL.md rewritten** (v1.4) around: read case/task, inspect native files only if
  present, read candidate text first and PDFs/source only where needed; screen each
  unique version/work once against **all** required eligibility conditions (never omit
  or promote priority conditions; derive 2–6 only when the case gives none); propagate
  the decision to duplicate exports of the same version, while different versions and
  different reports of one study may have different labels; then do one focused second pass
  (evidence-to-label, bidirectional title bait, pending resolution, top-k/cutoff).
  The five-facet 0–2 score (explicit anchors, conflict penalty only for unresolved
  conflicts) returns with a single stated fallback ordering when the case gives none.
- **Shortlist/k:** explicit k is obeyed; "full eligible list" or no stated k now means
  include all eligible representatives in order instead of a 20% cap. Reviewer flag:
  the old default could truncate a required full list.
- **Duplicate occurrences:** each occurrence still has a row, but the judgment is made
  once per unique version and inherited by its duplicate exports; different versions
  and different reports of one study are judged separately with the difference recorded.
- **Queries:** use input-provided hit sets as facts; execute a local query only when the
  task asks and it is reproducible on available fields; otherwise mark unresolved rather
  than replaying or inventing hits.
- **Source binding in validate:** extracted quotes are bound to the declared
  `source_file` via supplied text or an extracted filename matching the source stem.
  A quote not present in that bound source text is an error even if the same words
  occur in another material; PDF-only sources without extracted text are reported as
  manual page checks (warnings). Matching respects paths and rejects same-prefix
  collisions, an explicit per-item source overrides a record-level source union, and
  locators pointing at another candidate's field or a non-existent file are errors.
  Empty supplied source files, missing input-declared sources not disclosed as
  partial/failure, evidence strings, and native schemas without a ranking container are
  handled. Field hints and per-item evidence source files are preserved.
- **Validator full-set check:** when no k is stated, `shortlist` must contain all
  eligible representatives; duplicate-only rows are not eligible works. This closes the
  underfilled-no-k gap without treating duplicate exports as mandatory selections.
- Version bumped to 1.4.0; CLI/intake messages and references updated. The optional
  audited pipeline is unchanged and still not the primary path.

### Tests added

- Source-extracted quote for the declared `source_file` counts as verified.
- Quote found only in unrelated extracted text is rejected when the declared source's
  supplied or extracted text does not contain it (reviewer reproduction rerun).
- Source-path/prefix collisions, explicit-item-vs-record source conflicts, locator
  wrong-owner, empty supplied source text, and underfilled no-k shortlist are rejected;
  a valid `native09` walkthrough with duplicate exports, version pairs, conflicts and a
  real synthetic text PDF passes. Existing 128-check selftest, direct/regression/edge/
  pollution/camel probes and pipeline compatibility still pass. A later technical
  review's crash on an input-declared missing source and false missing-file error for a
  space-containing locator filename were fixed; the wrong-attribution quote no longer
  increments `verified`.
- **Isolated blind run:** a fresh DSH subagent, given only a copy of this Skill and the
  synthetic 9-occurrence native case (not the review result), produced 9/9 occurrence
  coverage, labels matching the pre-written manual expectation 9/9, the same five
  representative shortlist, and 45/45 verified hard quotes. It read P07's real text PDF
  with pypdf and bound the extracted text to the original page. Strict schema and the
  loose validator passed. This is a functional smoke test on invented data, not an
  official case, a baseline comparison or score evidence.

### Known limits

No official hidden inputs, outputs or per-rubric scores were used. 80 was the aspirational
target, not an established ceiling from the public data; the final actual score was
**71.0**, with v1.2's **72.0** remaining the best. Two independent read-only
review passes of the v1.4 candidate were done; the final rubric review recommended
submitting the corrected snapshot after fixes, and the final technical recheck on the
`lit_output.py` hash returned READY with no remaining P1/P2 (no official platform score
was used by those reviews, and no official model rerun was claimed). The isolated blind run above used invented data,
not the official cases. No base-vs-skill 12-run local experiment was run, so no causal
gain is claimed. The validator still
cannot prove page numbers or semantic meaning; the two-pass protocol is an agent
procedure, not an independent second rater or inter-annotator agreement. A
`source_file` that names a JSON/CSV query export is treated as data/raw input rather
than a document source, so a quote there is not source-verified; PDFs with no extracted
text stay warnings.

## 1.3.0 — 2026-12-28 (submitted as attempt 185457; scored 71.0)

**Outcome:** the platform returned **71.0** (`partial`), one point below v1.2's
72.0 and below the then-public top of 74.33. The native-delivery hypothesis was
therefore not supported by the score; v1.4 treats it as unproven and changes course.

### Why this release

v1.2.0 (direct authoring + loose validator) scored **72.0/100, rank 7** at the time of
scoring, up from v1.1.0's 62.6667 and v1.0.0's 65.0. The direct-authoring decision was
therefore kept. Public high-version submissions and the task's Harbor runtime contract
suggest that **case-native delivery may be an important remaining gap**, not generic
scoring; this is a hypothesis, not an official finding. Fixed cases can carry organizer
`interface-example`/`execution-contract` resources,
multiple query exports (repeated occurrences of the same work), real/query inputs,
source PDFs, prior labels/conflicts and explicit shortlist/metric rules. Our v1.2
default was still one record per deduplicated work with a `ranking` array, no
`shortlist`, no occurrence-level rows and no query/source/metric protocol.

### Changed

- **Primary workflow rewritten** in `SKILL.md` (v1.3, shorter than v1.2): read all native
  resources/source files first; enumerate every input occurrence; write the native
  skeleton immediately; keep case labels verbatim; judge each occurrence; preserve
  prior labels/fixtures; bind PDF/source evidence by file+page/line; record query
  hits/omissions separately from screening; produce a deduplicated ordered
  `shortlist` of selected representatives in addition to the full ledger; apply
  case-defined ranking/tie/k, and explicit numeric metric/cutoff rules when given
  (`reported_mean` / `value` / `reduction_pct`, units, direction, cutoff, exact ties).
- **Occurrence vs work**: every input occurrence gets a row (original id/source/query
  location, decision, evidence); duplicate/version rows link to the canonical
  representative (`duplicate_of`/`canonical_id`/`relation`, `is_representative=false`)
  and never occupy shortlist slots. Version-scoped exclusions do not disqualify a
  separately eligible version; companion/secondary reports are linked unless the case
  asks for study-level merging.
- **Native interface fidelity**: `interface-example`/`execution-contract`/task/contract
  determine field names, labels, shortlist/ranking representation and required files.
  Example rows/labels/values are never treated as case answers. Strict schemas are not
  polluted with extra keys; fallback recommended fields are documented separately.
- **Queries, sources, metrics**: query ledger semantics, extracted-text/PDF source
  locators, and explicit metric ranking are now first-class instructions. Metrics are
  used only when the case/task explicitly defines them; values/units/statistics are
  extracted from the source, compared exactly, cutoff-filtered and evidenced.
- **Validator extension** (`validate_direct`): recognizes `shortlist`/`selected_*`
  lists, accepts `occurrence_id` ownership, and includes agent-extracted
  `work/extracted/` (and `sources/`) text when checking quotes so PDF-grounded
  evidence is not falsely rejected; expected evidence warning is disclosed. It still
  does not OCR PDFs or judge semantics.
- Optional audited pipeline/direct card code remains for reuse but is no longer part
  of the primary flow. References now include case-native interface, occurrence,
  query, source-file and metric-ranking guidance.

### Independent content review and post-review fixes

An independent read-only codex review (high effort) returned READY-WITH-FIXES with
5 findings. Fixed: (1) equal result arrays from distinct `queries.N` paths were
collapsed, and repeated occurrences sharing an id were under-counted while their
correct quotes could be rejected; (2) shortlist validation now rejects excluded,
duplicate/non-representative, over-k, numeric/unknown and empty-despite-eligible
entries; (3) explicit shared ranks/tie inclusion are accepted (with warnings) and
case tie/full-list rules are honored; (4) referenced `source_file`s must exist
under input/work; (5) README/method/CHANGELOG claims were narrowed and the
remaining-gap attribution is labeled a hypothesis. The reviewer's 11 reproduction
cases now behave as expected (3 valid pass; 8 invalid rejected), and all local
suites plus the 34-case v1.2 regression set pass. No second independent review was
run; shared extracted text is still not bound per candidate/page by the validator.

### Evidence boundary

The detailed public `zhangkaihua88` v1.8.0 interface (query runs, occurrences,
shortlist, prior-label pointers, source bindings, `rank_metric`) was used as design
evidence, not as an official contract: the organizer's `interface-example`/
`execution-contract` were not publicly retrievable. v1.3 is therefore a general
case-native adaptation, not a claim that those specific fields are hidden-case answer
keys. v1.3 ultimately scored 71.0; v1.2's 72.0 remained the best official result at
that point.

### Known limitations

- Native fields/metrics/queries are inferred at runtime from the actual resources. If
  the official examples use a shape not covered by our fallback fields, following the
  native example remains the intended path; the legacy validator can only check what
  it can recognize.
- Source PDF evidence depends on the provided PDF/OCR tools and extraction quality;
  unreadable material must remain pending/partial. No OCR is performed by the stdlib
  validator/scripts.
- No official per-component scores are exposed; improvements are judged from actual
  platform scores, which arrive asynchronously.

## 1.2.0 — 2026-12-28 (submitted as attempt 185145; scored 72.0, rank 7 at scoring)

### Why this release

- v1.0.0 (attempt 184904) scored **65.0/100, rank 50** with the mandatory
  `prepare → judgements → assemble → commit → check` pipeline. The public
  `wuhedfdfd/literature-screening-ranking` trajectory reports v1 65 → v2 64 →
  v3 69.67 → v4 **71** after deleting the `findings.json` intermediate layer,
  shrinking the main Skill and letting the agent write `result.json` directly;
  `jiang123asad/bohr-product-2026-12` likewise reports 72 with agent-authored
  judgments. This is evidence that the pipeline overhead and script-shaped result
  are plausible drags; it is not a controlled experiment (GitHub bonus, models,
  case mix and run variance also differ), and it does not mean evidence checking
  is useless.
- v1.1.0 retained the pipeline while hardening contract/evidence handling; its
  public attempt (185026) then scored **62.6667**, below v1.0.0's 65.0. v1.2
  keeps those improvements available but changes the **default** to direct
  authoring.

### Added / changed

- **Primary path rewritten** in `SKILL.md`: read case/task, write a full-coverage
  `result.json` skeleton immediately, apply the case's own labeling standard and
  `output_contract`, judge every record from title + abstract + metadata (three-part
  title-trap rationale; five 0–2 dimensions; default score formula), keep verbatim
  evidence + source locators, dedupe with a recall guard, rank by decision/role/score/
  evidence/year/title/input order, handle k and ties, record uncertainty/change
  history, and state honest status. Cast: `records`/`ranking` recommended structure;
  case-specific labels and contract field names take precedence; strict schemas are
  not polluted with extra keys.
- **New loose validator** (`scripts/screen.py validate`, implemented as
  `validate_direct` in `scripts/lit_output.py`): read-only against the final
  `result.json`; re-prepares input; checks case_id, contract required fields and
  scalar/nested types/enums, all input ids represented (original id, rid, DOI or
  title), ranking layers/ranks/duplicates/unknown ids, priority_zone vs k, verbatim
  quotes (context-aware candidate matching, disclosed warnings when a quote is from
  another input record/non-candidate material), unknown DOIs, and warns about missing
  uncertainty/change_record/research_question/evidence_log. Writes
  `work/direct_validate.json`; never writes or overwrites `result.json`. It accepts
  both the recommended direct schema and the independent 71-point example schema
  (verified locally against the public synthetic example).
- **Pipeline remains available** as an optional audited path (fixed weights, tier
  scoring, quote verification, stability audit, contract binding, `check`); README
  and `SKILL.md` no longer present it as mandatory. `check` is for that pipeline;
  `validate` is for direct results and also tolerates the pipeline's canonical output.
- Docs (README/SUBMISSION) reorganized around the two paths; version constants and
  config bumped to 1.2.0; synthetic example/selftest retained.

### Validation

- Existing `scripts/selftest.py` (128 assertions) and the development regression
  probes remain the audited-pipeline tests.
- New development probe suite `tests/direct_validate_test.py` exercises the loose
  validator on a coherent direct result, missing record, wrong case_id, fabricated
  quote, fabricated DOI, ranking-layer violation, missing contract field,
  priority-zone warning, strict JSON Schema type/enum failures and pass, missing
  result file, and `evidence_quote`; all pass. The public 71-point synthetic example
  also passes the loose validator (5/5 records, 3/3 quotes).
- All tests are synthetic/local; **no official hidden-case outcome is claimed** for
  v1.2.0. Official scores, when available, are reported in `SUBMISSION.md`.

### Independent codex read-only review and post-review fixes

An independent codex reviewer (`gpt-6.1-sol`, high effort) ran 34 synthetic
reproduction groups against a fixed snapshot and reported **2 P1 + 4 P2** issues
(source fingerprints and reproduction cases are in the reviewer's external report;
the repository was not modified by the reviewer). All were addressed:

- **P1 — fabricated records/ranking accepted**: record-like objects now need an
  input id/member id (or a title/DOI only for id-less input candidates); extra
  untraceable record objects and ranking ids are errors. Ranking identity maps
  aliases to the same work unit, catches the same work ranked under two aliases,
  and compares ranking decisions with record decisions.
- **P1 — gold/expected quote fallback**: the raw-input quote fallback no longer
  scans case.json, task.md, companion contracts/annotation standards or
  gold/expected/answer/whiteboard subtrees; source-locator paths into those
  subtrees are rejected.
- **P2 — case/task sorting**: the validator detects case-declared ranking rules and
  task.md sort wording (`rank/sort ... by`, `regardless of screening decision`,
  Chinese `按…排序`); default decision-layer order is then advisory (warning), not
  a hard error. New checks cover priority_zone overflow beyond k, explicit k
  ignored (with a true shortfall allowance), and record↔ranking decision
  disagreement.
- **P2 — JSON Schema example as a required filename**: schema `example`/`default`
  values are no longer treated as fixed companion filenames. Explicit
  const/file_hints contract values are still checked, and any file a result names
  as a report/deliverable must actually exist in the output directory.
- **P2 — prepare/packet messaging**: `prepare`, the CLI NEXT line and packet.md now
  put the v1.2 direct path first, explicitly label judgment cards/assemble/commit
  as optional, and explain that the pipeline k=10 default is not the direct-path
  default (which is top 20%, at least 1, when the case/task gives no k).
- **P2 — missing-info handling**: SKILL now distinguishes a missing abstract with
  supplied body text (judge from the body) from truly insufficient information
  (pending); missing year matters only where the standard/time window needs it;
  case standards override these defaults.

Additional validator hardening driven by the reproduction groups: empty snapshots
are accepted; strict-schema nulls and extra fields are reported; optional schema
properties are not required; required fields must use the contract's exact names;
parenthesised DOIs and non-DOI placeholders (`unknown`) are handled; swaps of DOIs
between records, wrong quote owners, source-locator indices/field mismatches and
include records lacking a verbatim quote are errors; record coverage only counts
record objects with a decision. The public 71-point example still validates
(5/5 records, 3/3 quotes), and all local validator probes pass.

### Known limitations

- Direct authoring is only as good as the agent's semantic judgments; the loose
  validator checks structure and grounding, not label correctness. The optional
  audited pipeline's fixed weights are a transparency device, not a learning or
  accuracy claim.
- The validator still emits advisory warnings for missing optional metadata fields
  (uncertainty/change_record/research_question/evidence_log), no priority_zone,
  and some unusual schemas (`oneOf`/`anyOf`/`$ref` combinators, non-candidate
  material locators). It is not a semantic or official grader.
- The reviewer's report distinguishes its fixed snapshot from later edits; the
  fixes above were made after that snapshot. A second independent pass over the
  final snapshot was not run; local tests and the reviewer's reproduction groups
  were re-run against the final edits (expected pass/fail), and the public
  71-point example still passes.

## 1.0.0 — 2026-12-27 (submitted as attempt 184904; scored 65.0)

First complete release of the SiftRank Skill (`literature-screening-ranking`).

### Added

- **Intake (`prepare`)**: recursive candidate discovery across JSON lists/keyed maps,
  nested search results, JSONL, CSV/TSV, RIS, BibTeX and Markdown/TXT tables; criteria
  extraction from inclusion/exclusion/criteria/PICO/timeframe/study-type keys; requiredness
  defaults; query and opinion/annotation extraction; `shape_report.json` with
  unrecognised top-level keys and ignored reference-like (gold/expected/answer) fields.
- **Conservative dedupe**: exact DOI/PMID/PMCID/arXiv/OpenAlex/S2/patent ids; identical
  title with author/abstract/year support; near-identical title with author support;
  preprint↔published versions; trial-registration/companion links (shared study unit,
  not merged); ambiguous pairs as review links; canonical selection; metadata conflicts.
  `links.json` confirmations/vetoes incl. splitting a 2-member auto-merged cluster with
  `different`.
- **Judgement cards**: per-criterion three-valued verdicts + verbatim quotes; optional
  holistic mode; label/relevance/study_type/evidence_strength/confidence/reason/flags;
  accepted from `work/judgments.d/*.json` (or `work/judgments.json`); tolerant synonyms
  and value types.
- **Evidence gate**: exact contiguous-substring verification after whitespace/case
  normalisation, field hints, char locators; ellipsis/non-contiguous rejected; no fuzzy
  repair; evidence strength capped by verified quotes; required criteria need verified
  `yes`; keep needs a verified abstract/body quote; unverified quotes never counted.
- **Decision engine**: rule exclusions (E criterion verified yes, required hard-facet
  contradiction, verified non-research type); fail-closed unverified excludes; review as
  background under primary-study questions; keep gating; opinion-conflict adjudication
  (resolved by evidence only when strong/moderate + confidence ≥0.65, else escalated);
  tier/label/relevance/reason codes/decision basis/required status.
- **Ranking**: tier-first; deterministic 8-part weighted score (weights in
  `assets/config.json`); fixed tie-break tier→score→year→title→rid; tie groups;
  boundary-tie disclosure; k from case/task else 10; shortfall; 8-variant weight
  perturbation stability audit.
- **Counts**: records_total = unique_works + duplicates; keep+maybe+exclude+duplicate =
  records_total; unique_studies over retained canonical works; unique_studies_all;
  quote counts; per-tier counts; review-queue/conflict counts.
- **Contract binding**: recursive discovery (dict/list/JSON Schema/nested/JSON-encoded
  string); exact → alias → heuristic → disclosed fallback; type coercion; status enum
  mapping; k/top_k overload handling; report-file hints and artifact writing; overrides
  via `work/contract_overrides.json`/`result_overrides.json`; unresolved fields flagged
  and status downgraded to partial until supplied.
- **Outputs**: `result.json` (canonical + contract fields), `report.md`, `review.csv`,
  `evidence.json`, `contract_report.json`, `audit.json`, any contract-named report file.
  `assemble` writes proposals only under work; `commit` writes outputs and refuses to
  overwrite an existing `result.json` without `--force`.
- **Independent `check`**: case_id, contract fields/types/enums/files, full-record
  coverage, metadata preservation, count identities, duplicate handling, rank order,
  k/top-k, tie flags, quote substrings, keep/exclude evidence rules, status honesty,
  embedded self-check / proposal difference.
- **Fallbacks and edge cases**: no judgements → conservative all-maybe lexical fallback
  with `partial`; empty snapshot → `empty`; unreadable case → `error`; malformed
  secondary files → `partial`/errors; CSV/RIS/JSONL/keyed maps; PDFs listed but not
  OCR-parsed (explicit partial when they are the only candidate source).
- **Tests**: `scripts/selftest.py` — 6 synthetic cases, 128 assertions, deterministic
  two-run byte comparison, bad-quote downgrade, fallback, missing input, tie boundary,
  JSON Schema + overrides, keyed map + conflict, CSV; local synthetic A/B illustration.
- **Documentation**: `SKILL.md` (workflow), `README.md`, `references/judgment-guide.md`,
  `references/method.md`, `references/output-contract.md`,
  `references/failure-modes.md`, `examples/README.md`, `SUBMISSION.md`.

### Design notes

- The agent owns semantic judgements and final contract content; scripts never silently
  invent a keep/exclude or replace an existing final result.
- Input labels/opinions are treated as fixtures/annotations, not gold; reference-like
  fields are detected and ignored.
- No official case data, prepared answers, platform scores or credentials are included;
  all example records/DOIs are synthetic (10.5555/…).
- Weight/threshold choices are fixed a priori and documented; the stability audit is a
  sensitivity illustration, not an accuracy estimate. No P@k/recall@k/nDCG is reported
  without a complete gold set.

## 1.1.0 — 2026-12-27 (submitted as attempt 185026; scored 62.6667)

### Post-review hardening (independent codex read-only review, before resubmission)

- Candidate discovery no longer mines annotation standards, criteria/PICO,
  gold/expected/answer/whiteboard subtrees or `interface-example`/`execution-contract`
  companion files; a single paper object under an explicit candidate key and a singleton
  bibliographic record under `materials` are recognised; material file descriptors are
  not mistaken for papers.
- Contract adaptation: canonical originals are retained in `canonical_values` when a
  contract coerces a name's type (`counts: integer`, `candidates: object`,
  `summary: object`, `top_k: number`); reporting and checks use the canonical overlay;
  a contract-adapted summary object is not overwritten; ordinary nested JSON-Schema
  constraints (`type`/`required`/`properties`/`items`/`enum`) are validated and missing
  nested fields are flagged unresolved + partial + `check` failure; unsupported schema
  keywords are flagged rather than claimed satisfied; top-level list-of-field-spec
  contracts are supported; compact rows expose `paper_id`/`record_id`/`candidate_id`.
- `commit` without `--force` keeps the complete new proposal in `result.proposed.json`
  + `proposed/` and leaves an existing result **and its report/evidence/audit**
  untouched.
- `check` now verifies every claimed quote and criteria-hit quote against the **input**
  records (not editable result-side text) and requires abstract/body text preservation;
  tampered result-side abstracts/quotes fail.
- Supplied body/full-text (`fulltext`/`full_text`/`body`/`content`/`text`/`markdown`/
  `pdf_text`) is preserved explicitly, available as `field=body` evidence, carried into
  candidates for re-verification, and can satisfy the keep gate when no abstract exists.
- Holistic mode no longer bypasses explicit year windows: an out-of-window year is
  excluded with a verified year quote, a missing year is pending, and a non-range time
  criterion is pending unless per-criterion verdicts are supplied. Keep/background 0.50
  and conflict 0.65 confidence thresholds remain.
- Near-identical title auto-merge now requires author overlap and year difference ≤2
  (or a missing year); same-author titles further apart become a review link, not a
  merge.

### Additional v1.1 improvements (post-score, targeted at actual-run quality)

- **General substantive-quote fallback for required criteria**: a required inclusion
  criterion with verdict `yes` can pass when the record has at least one verified
  abstract/body quote, even if the quote is attached to another criterion or supplied
  as general evidence. The per-criterion quote gap is disclosed via
  `general_quote_only_criteria` / `general_quote_supports`; `criteria_coverage` scores
  it below a fully criterion-anchored record.
- **Wrong-quote strictness retained**: if a required criterion supplies a claimed quote
  that fails verbatim verification, the record is still downgraded to pending (the
  leniency applies only to *missing* per-criterion quotes, not to false quotes).
- **Typographic quote normalisation**: curly quotes/dashes/ligatures/punctuation and
  spacing are normalised only as a fallback after the exact contiguous-substring check;
  word/number agreement is still required and no paraphrase is accepted. An ellipsis
  quote is accepted only as a disclosed multi-fragment fallback when every fragment
  verifies in order in the same field (`contiguous:false`).
- **Resource companions are read as hints, not candidates**: `interface-example` /
  `execution-contract` files are neither screened nor ignored; their text/JSON previews
  appear in the packet, contract fields in an `interface-example` are adopted when
  `case.json` lacks a usable contract, and field hints are merged into the report.
- **Expanded contract aliases + semantic fallbacks** for likely organizer names:
  `all_records_screened`, `exclusion_log`, `retained_records`, `pending_papers`,
  `duplicate_versions`, `query_summary`, `top_k_papers`, `ranking_method`,
  `total_records`, `evidence_quotes`, etc.; count-like fields asked as numbers map to
  the correct counter (`kept_count` → counts.keep, etc.); inclusion/exclusion criteria
  map to the correct side rather than a flat list; query fields adapt to string/object/
  array sensibly.
- **Explicit input duplicate markers**: `duplicate_of`/`duplicate_export_of`/`version_of`/
  `canonical_id`/`merged_into` and `is_duplicate`/`duplicate_export` fields are used as
  conservative duplicate evidence and mark the referenced record as explicitly
  canonical; `linked_report`/`companion_of`/`trial_id` extra fields are now read (not
  lost under `extra`).
- **Narrow keep-gap softening**: an explicit agent `keep` with a verified substantive
  abstract/body quote, moderate+ evidence, confidence ≥0.5, no contradicted required
  criterion and all explicit time gates satisfied may keep despite missing non-time
  required verdicts; it is disclosed as `REQUIRED_GAPS_SOFTENED` and capped at
  `B_method`/`C_background` (never `A_core`). Failed quotes and time-gate failures are
  never softened.
- **camelCase/kebab-case interfaces**: record and contract keys are normalised across
  `snake_case`, `camelCase` and `kebab-case` (`paperTitle`, `abstractText`,
  `publicationYear`, `inclusionCriteria`, `outputContract`, `requiredFields`,
  `statusEnum`, `rankedCandidates`, `topK`, `caseId`, `reportFile`, …).
- Documentation, examples and version strings updated to 1.1.0; 18 text files retained
  (the bundle remains within the 50-entry limit).

### Known limitations

- PDF-only candidate sets are not parsed by the deterministic intake.
- Criteria extraction/requiredness and contract binding are heuristic for unusual or
  prose-only shapes; `shape_report.json`/`contract_report.json` expose gaps.
- Single LLM rater; no human/dual screening or Cohen's kappa claim.
- No live search or global recall; no full-text verification beyond supplied body text.
