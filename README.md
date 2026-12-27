# SiftRank — Evidence-Grounded Literature Screening & Explainable Ranking

**Skill name:** `literature-screening-ranking` · **Version:** 1.1.0 · **Status:** usable

SiftRank turns a **finite candidate literature snapshot** into an auditable shortlist:
every input record gets a keep / maybe / exclude decision (or is merged as a
duplicate/version), every decision is anchored to verbatim quotes, and a deterministic
tier-first score produces a stable ranking with explicit k and tie handling. The agent
does the semantic judgements; the scripts do parsing, quote verification, dedupe,
scoring, ranking, counts, contract mapping, reports and an independent re-check.

It is designed for a Skill-authoring task where the evaluator installs the Skill at
`/skills/weekly-skill`, runs official DeepSeek Harness on fixed cases under
`/input/case.json` + `/input/task.md`, and reads `/app/output/result.json` (with all
original `output_contract` fields and `case_id`).

> This repository contains **no official case answers or benchmark scores**. All
> example records/authors/journals/DOIs are synthetic (10.5555/…). Never cite them as
> real papers. Local A/B numbers in `SUBMISSION.md` are synthetic illustrations.

## Why SiftRank

The task names four failure modes of literature triage:

1. **Title-keyword bias** — a paper with the right words in its title can study the
   wrong population/object/design; SiftRank makes the agent judge the abstract and
   records per-criterion verdicts, quote-verifies them, and refuses to `keep` on
   title-only evidence.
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

What is fixed in scripts (so it is reproducible): input discovery, normalisation,
criteria extraction/requiredness defaults, quote substring verification, dedupe
candidates, evidence-strength caps, tier rules, scores/ranks/ties/k, counts,
contract discovery/mapping, report/CSV/evidence artifacts, self-check, synthetic
self-test. What only the agent does: read abstracts, decide relevance per criterion,
choose supporting quotes, assign confidence/reason, resolve messy semantic cases and
final contract content. A missing agent judgement becomes an explicit conservative
fallback (pending, `status=partial`), never a fabricated keep/exclude.

## Files

```
SKILL.md                     entry point + exact agent workflow
README.md                    this file
SUBMISSION.md                task-required 好任务 / 好作品 / 好效果 statement
CHANGELOG.md                 version history
LICENSE                      MIT
GITHUB_URL.txt               public repository link (first line) + relative entry
assets/config.json           weights, batch size, tier priority
scripts/screen.py            CLI: prepare / show / status / assemble / commit / check
scripts/lit_common.py        stdlib utilities + CSV/RIS/BibTeX/JSONL/Markdown readers
scripts/lit_screen.py        intake, criteria, records, opinions, dedupe, tiers, scoring, ranking
scripts/lit_output.py        contract binding, reports, independent checks, commit
scripts/selftest.py          synthetic end-to-end tests (128 assertions) + local A/B demo
references/judgment-guide.md how to fill judgement cards; boundary cases
references/method.md         algorithm, thresholds, rationale, limits, sources
references/output-contract.md contract discovery/mapping/overrides/check details
references/failure-modes.md  symptoms → recovery table
examples/example_bundle.json 6 synthetic cases (18-record main + empty + ties + schema + keyed + CSV)
examples/README.md           example notes / commands
```

18 text files, ~0.56 MB total, no binaries/symlinks, no `.jsonl` in the package. Python
3.9+ standard library only; no network, no model calls, no third-party packages.

## Quick start (runtime)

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

The full agent protocol, shortcuts, and failure handling are in **`SKILL.md`** and
`references/judgment-guide.md`. Default paths are `/input`, `/app/work`, `/app/output`;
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

- **`result.json`** — primary deliverable: `case_id`, `status` (contract enum mapped)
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

`status`: `complete` = all canonical records semantically judged, no fallback/unverified
claims counted, no input errors, contract fields resolved. `partial` = missing
judgements/fallback, unverified quotes, unreadable secondary files, unmatched cards or
unresolved contract fields; limits are listed. `empty` = valid zero-candidate snapshot.
`error` = case unreadable; still writes an honest result. Contract enums are mapped
(e.g. `answered`/`partial`/`insufficient_evidence`/`missing_input`) while
`status_canonical` stays truthful.

## Method in one page

- **Criteria:** stable IDs; explicit facets/requiredness when provided; heuristic
  facets/requiredness otherwise; explicit year range is a hard time gate; reviews are
  background under primary-study questions; a synthetic `I1` from the question is used
  when no inclusion criteria exist (holistic mode).
- **Judgement card:** per-criterion `yes/no/unknown` + contiguous verbatim quote;
  label/relevance/study_type/evidence_strength/confidence/reason; optional flags,
  duplicate/companion relation. Holistic card (label + evidence) supported.
- **Evidence:** exact substring after whitespace/case normalisation, then a typographic-
  only fallback (curly quotes/dashes/ligatures/punctuation); ellipsis/non-contiguous
  rejected; no paraphrase; evidence strength capped by verified quotes; keep needs a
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

- Version: `1.1.0` (contract-robustness and evidence-fallback hardening after the
  first scored submission; v1.0.0 scored 65.0/100, rank 50 at the time of scoring).
- `CHANGELOG.md` records changes; weights/batch size in `assets/config.json`; thresholds
  are constants in `scripts/lit_screen.py` (`dedupe_analysis`, `derive_record_decision`)
  and documented in `references/method.md`.
- Self-test after any change: `python3 scripts/selftest.py` (128 assertions).
- Known limitations and recovery are in `references/failure-modes.md`; do not tune
  thresholds to hidden cases or claim unverified performance.

## License

MIT — see `LICENSE`. The synthetic examples are CC0/MIT; references belong to their
authors. No official case data, prepared answers or platform-private data included.
