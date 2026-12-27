# Changelog — SiftRank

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

## 1.1.0 — 2026-12-27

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
  word/number agreement is still required and no paraphrase is accepted.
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
