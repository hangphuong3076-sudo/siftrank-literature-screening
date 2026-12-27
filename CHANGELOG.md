# Changelog — SiftRank

## 1.0.0 — 2026-12-27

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

### Known limitations

- PDF-only candidate sets are not parsed by the deterministic intake.
- Criteria extraction/requiredness and contract binding are heuristic for unusual or
  prose-only shapes; `shape_report.json`/`contract_report.json` expose gaps.
- Single LLM rater; no human/dual screening or Cohen's kappa claim.
- No live search or global recall; no full-text verification beyond supplied body text.
