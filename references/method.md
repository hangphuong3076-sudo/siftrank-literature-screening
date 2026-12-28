> **v1.4 note:** the default path is direct evidence-first authoring described in `SKILL.md`; this
> document explains the shared rules and the optional deterministic pipeline
> (`prepare → cards → assemble → commit → check`). Direct results are checked by
> `screen.py validate`; case-provided standards/labels and output contracts always
> override these defaults.

# Method — SiftRank's rules, optional pipeline and boundaries

This document explains what the scripts and rules do, why, and where the limits are.
The task is not "rank a lot of papers" or "use many features"; it is: **make each
retain / pending / exclude decision evidence-grounded, put the genuinely useful papers
where a reader will actually look, and let a second person recompute both.** The design
follows the systematic-review tradition (explicit eligibility criteria, title/abstract
screening that over-includes when uncertain, conservative deduplication, audit trail)
and information-retrieval practice (tier-first ranking, deterministic tie-breaking,
metrics only when a gold set exists). It does not claim to replace a full systematic
review.

## 1. Why a semantic/deterministic split

Public evidence on this challenge shows two different ceilings: keyword/rule engines
that decide relevance themselves plateaued around 60–65, while solutions that made the
**agent** judge each abstract and write the result directly reached 71–72, with scripts
kept optional for validation. Our own v1.0 mandatory pipeline scored 65 and v1.3's
native-feature push scored 71; the public
`wuhedfdfd` trajectory reports 65 → 64 (more fields/scripts) → 69.67 (GitHub link) →
71 (delete the intermediate layer, shrink the main Skill, direct result.json). The
lesson is structural, not a
trick: relevance against a research question is semantic; quote verification, counts,
tiers, scores, ranks, ties and field mapping are mechanical and must be reproducible.
The **optional audited pipeline** therefore:

- makes the agent produce a small, fixed **judgement card** per record (semantic only);
- computes everything else in `scripts/lit_screen.py` / `lit_output.py`;
- generates a **proposed** result, never silently crossing into the final deliverable;
- re-reads the committed result and the input in an independent `check`.

The **v1.4 primary path** does not use this card pipeline: the agent authors the
case-native result directly and may optionally run `screen.py validate`; the legacy
pipeline remains available for cases that benefit from its fixed computation and
independent check. The pipeline's only escape hatch, when the agent has not judged some
records, is a **lexical
fallback** that labels everything `maybe` and marks the result `partial`. It never
keeps or excludes without a semantic judgement.

## 2. Input discovery and normalisation

`prepare` recursively inventories `/input` (bounded depth; hidden dirs skipped) and
loads JSON, JSONL/NDJSON, CSV/TSV, RIS, BibTeX, Markdown tables and TXT tables.
Candidate records are not tied to one key: any list (or keyed map) whose items look
like bibliographic records — a title/abstract, or an id plus DOI/year/authors/URL — is
a candidate array. Alias arrays in the same file are collapsed by content signature;
distinct arrays (e.g. per-query results or a duplicate-export list) are retained.
Top-level keys that are not recognised are listed in `shape_report.json`; they are not
silently dropped. `gold`/`expected`/`answer`/`whiteboard` fields are detected and
reported as ignored.

Records are normalised into title, abstract, authors, year, venue, DOI, PMID, PMCID,
arXiv/OpenAlex/S2 ids, patent/family ids, URL, type, keywords, language, source,
queries, query id, trial-registration ids and a conservative `kind`
(primary/preprint/review/protocol/patent/retracted/editorial/unknown). Original ids are
preserved in `id`; the deterministic working id is `rid` (`R001`…). Unknown scalar
fields are kept under `extra`; nothing is filled from memory.

Annotation standards, criteria/PICO, gold/expected/answer/whiteboard subtrees and
organizer companion files named `interface-example` / `execution-contract` are never
mined for candidates (the ignored resources are listed in `shape_report.json`). A
single paper object under an explicit candidate key and a singleton bibliographic record
under `materials` are also recognised; a material file descriptor without
abstract/DOI/year+authors is not treated as a paper.

Those companion files are still read as **resource hints**: text/JSON previews appear
in the packet; fields of an `interface-example` contract are adopted when `case.json`
has no usable output contract, and its field names are reported as non-binding hints
when a case contract already exists.

Supplied body/full-text fields (`fulltext`, `full_text`, `body`, `content`, `text`,
`markdown`, `pdf_text`) are preserved as `fulltext` (up to 30,000 chars) and are
available for evidence verification as `field=body`; they are carried into result
candidates so `check` can re-verify. A short body quote can satisfy the keep gate when
no abstract is present.

PDF files are listed but not OCR-parsed by the deterministic parser. If the only
candidate source is PDF, the result is `partial` with an explicit reason, not a
fabricated empty/complete result. (The runtime's PDF text tool can be used by the
agent, but the current intake does not ingest arbitrary extracted prose.)

## 3. Criteria extraction and requiredness

Structured criteria are taken from explicit inclusion/exclusion keys, a combined
`criteria` container, PICO fields, and timeframe/study-type/language fields. Missing
inclusion criteria yield one synthetic holistic criterion `I1` built from the research
question; the agent then uses holistic mode. Free text in `annotation_standard` /
`codebook` / `labeling_guide` is shown to the agent as normative guidance, but the
script does not pretend to parse every nuance into machine rules.

Each criterion gets a stable id (`I*` inclusion, `E*` exclusion, with their own ids kept
when supplied), a facet inferred from explicit fields or lexical cues
(population/object/intervention/method/outcome/study_type/time/context), and a
required flag:

- explicit `required`/`mandatory`/`hard` wins;
- "optional"/"preferred"/"优先"/"可选" → not required;
- hard facts (object, population, intervention, method, study type, relevance) default
  to required; outcome/comparison/time/context default to background evidence;
- an explicit year range is a hard time criterion;
- exclusion criteria are hard exclusions (an E `yes` excludes when verified);
- if nothing in inclusion is required, a gate-like criterion is promoted;
- a standalone timeframe is not duplicated if an inclusion criterion already states the
  date range.

Requiredness only controls the gate. All criteria still appear in `criteria_hits`, and
soft unknowns are reported (`soft_unknown`) rather than silently ignored.

## 4. Verdicts, quotes and evidence strength

Three-valued verdicts (`yes`/`no`/`unknown`) are normalised from booleans, `match`/
`mismatch`, numbers etc. `unknown` is never treated as `no`. For an E criterion, `yes`
means the exclusion condition applies. A quote is verified by exact contiguous substring
match after whitespace collapse and case folding; field hints are preferred, but the
script searches title, abstract, body/full-text extras, authors, year, venue, type, DOI,
URL, keywords, source and extra metadata. An ellipsis quote is accepted only as a
disclosed multi-fragment fallback when every fragment verifies in order in the same
field (`contiguous:false`); there is no fuzzy "repair". A second fallback allows typographic-only differences
(curly quotes/dashes, ligatures, punctuation/spacing); words and numbers must still
match. Unverified quotes remain visible with `verified: false` and are never counted as
evidence.

A required inclusion criterion passes with `yes` + a verified criterion-specific quote,
or — if no per-criterion quote was filed — with a `yes` + at least one verified
abstract/body quote elsewhere in the record (`general_quote_only_criteria`, scoring
below criterion-anchored evidence). A claimed quote that fails verification is *not*
covered by that leniency: that criterion fails and the record goes pending.

Evidence strength is derived from the verified quotes that support the decision and
**capped** by what is actually verified: strong needs ≥2 supporting verified quotes;
moderate needs ≥1; a keep with no verified abstract/body quote is capped at weak.
The agent may lower a strength, not raise it above the verified cap. This prevents
"confidently written" cards from outrunning the evidence.

## 5. Tier / label decision order (implemented in `derive_record_decision`)

1. **Rule exclusion**: E criterion `yes` with verified quote; a required hard-facet
   inclusion criterion (`object`, `population`, `intervention`, `method`, `relevance`,
   `time`) `no` with verified quote; or a verified retracted/editorial record type.
   Study type is deliberately *not* an auto-exclusion facet: a review can be background.
2. **Lexical fallback**: pending (never keep/exclude).
3. **Agent exclusion**: requires a verified quote; an unverified exclude is downgraded
   to pending (fail-closed).
4. **Unverified exclusion claim / required non-hard contradiction / blocking
   `no`**: pending.
5. **Review as background**: a review under a primary-study question with a verified
   abstract/body quote, moderate+ evidence and confidence ≥0.5 is kept at
   `C_background`, even though it fails the primary-design gate. Under a synthesis
   question it is not treated as background and can be `A_core`.
6. **Keep**: all required inclusion criteria verified, abstract or supplied body text
   present, verified abstract/body quote, effective strength ≥ moderate, confidence ≥ 0.5, relevance not
   unknown/irrelevant. Tier is:
   - `A_core`: direct, primary/preprint (or review under a synthesis question), not a
     protocol; protocol → `B_method`.
   - `B_method`: indirect, or protocol.
   - `C_background`: background, or review under a primary-study question.
7. **Otherwise pending** (`E_pending`) with a reason code; `label=maybe`.
8. **Duplicates** are overridden to `label=duplicate`, `tier=V_duplicate`, with
   `duplicate_of` pointing to the canonical record; their own judgement is preferred as
   the canonical donor only if the canonical has none. Every input row remains; groups
   never lose members.

**Holistic cards** (no per-criterion verdicts) use `label`/`relevance`/`evidence`/
`confidence` directly, with the same verified abstract/body and confidence rules. They do
not bypass explicit time windows: a required range from a time criterion is checked
against `year` (out-of-window → excluded with a verified year quote; missing year →
pending; a non-range time wording → pending, requiring per-criterion verdicts).

**Narrow keep-gap softening:** an explicit agent `keep` with a verified substantive
abstract/body quote, moderate+ evidence, confidence ≥0.5, no contradicted required
criterion and all explicit time gates satisfied may keep when non-time required verdicts
are missing/unknown; it is disclosed as `REQUIRED_GAPS_SOFTENED` and capped at
`B_method`/`C_background` (never `A_core`). A failed quote or a time-gate failure is
never softened.

Tier priority is `A_core > B_method > C_background > E_pending`; excluded (`D`) and
duplicates (`V`) are not ranked. `counts.unique_studies` counts distinct study units
among retained canonical works; `unique_studies_all` includes excluded canonical works.

## 6. Ranking formula

Only keep/maybe canonical records are ranked. Within a tier:

```
score = 100 × Σ w_i × part_i

weights (sum 1.0, assets/config.json):
  criteria_coverage 0.28   verified required inclusion coverage
  relevance         0.17   direct 1.00 / indirect 0.55 / background 0.25 / unknown 0.10
  evidence          0.16   strong 1.00 / moderate 0.75 / weak 0.40 / none 0
  design            0.12   primary 1.00 / preprint 0.88 / patent 0.80 / protocol 0.55 /
                           review 0.45 (1.00 under a synthesis question) / other 0.25
  time              0.08   time criterion yes 1.0 / unknown 0.4 / no 0; no time criterion:
                           0.75 if year present, 0.5 if missing
  metadata          0.06   title .25, abstract .25, authors .15, year .15, venue .10, id/url .10
  confidence        0.07   agent confidence (fallback 0.3)
  verification      0.06   verified quotes / all claimed quotes (0.5 if none)
```

`criteria_coverage` is the mean over required inclusion criteria of 1.0 for a verified
`yes`, 0.65 for an unverified `yes`, 0 otherwise; it is 1.0/0.5/0 for keep/maybe/other
when there are no criteria (holistic mode). `design` uses the agent's study type when
given, else the normalised record kind. The score is only a **within-tier** ordering
device; the tier is the primary key. That guarantees a keyword-dense review or title
trap can never leapfrog a directly relevant core study, regardless of weights.

Order:
`tier_priority ascending → score descending → year descending → normalised title
ascending → rid ascending`. Every tie-break key is explicit and deterministic; no
reliance on input order or an unstable sort. Consecutive equal (tier, score) records get
a `tie_group` id. `top_k` is the first k of the ranked keep/maybe list. If the record at
rank k and rank k+1 share tier+score, `boundary_tie=true` and `top_k_tied_extra` lists
the equal-score records beyond k; `expanded_top_k_if_ties_included` is in counts. k is
read from case/task (`k`, `top_k`, `topk`, …; not `review_k`) and defaults to 10; if
fewer records are ranked, `k_shortfall` is reported honestly.

Stability audit: 8 deterministic weight perturbations (+20% / −15% alternating,
renormalised) recompute within-tier scores and compare top-k set/top-1. It reports how many variants
preserve them; it never changes tiers or deletes evidence. This is a sensitivity check,
not an accuracy estimate.

## 7. Duplicate / version / companion rules

Union-find over the deterministic working ids; only high-confidence evidence merges:

- exact normalised DOI, PMID, PMCID, arXiv id, OpenAlex id, S2 id, patent id → duplicate;
  shared patent family → `patent_family`;
- explicit input markers (`duplicate_of`, `duplicate_export_of`, `version_of`,
  `canonical_id`, `merged_into`; or `is_duplicate`/`duplicate_export`) are honoured as
  conservative duplicate evidence and mark the referenced record as explicitly
  canonical; `linked_report`/`companion_of`/`trial_id` extras are read as companion
  signals;
- identical normalised title (≥20 chars) with overlapping first-author surname or
  abstract similarity ≥0.6 (or both author-less and year-close) → duplicate;
- near-identical title (≥0.92, ≥25 chars) **with author overlap and year difference ≤2
  (or a missing year)** → duplicate; same-author titles further apart become a review
  link, not an auto-merge;
- preprint ↔ published with title similarity ≥0.86, author overlap, year difference ≤2
  → `preprint_version`;
- shared trial registration (NCT/ISRCTN/ACTRN/ChiCTR/EUDRACT/jRCT/…), explicit
  `linked_report`/`companion_of`, or companion wording + similar title + shared author
  → **companion link**, not a merge; companions share a study unit;
- high but not conclusive similarity (≥0.96 with year-close, or ≥0.86 with same author)
  → `review_links` for a human/agent decision, not an automatic merge.

Canonical selection prefers the formal published/article type over preprint, then
metadata completeness, explicit canonical flag, newest year and deterministic order.
Every member keeps its input id; duplicates are `label=duplicate`, `tier=V_duplicate`
and never ranked. `metadata_conflicts` inside a cluster are reported (year/title/venue/
first-author/DOI differences); the canonical values are kept and all member values are
preserved in the group. `links.json` can confirm a `duplicate`/`version` (merge),
`companion` (link study units only) or `different` (suppress a review link). Judgement
cards may also carry `duplicate_of`/`relation`.

## 8. Conflict handling

When a record has input opinions mapping to both include-like and exclude-like labels,
the script records an `opinion_conflict` with both sides. It is resolved by evidence only
when the record's own effective decision is keep/exclude, evidence is strong/moderate,
confidence ≥0.65, and (for keep) a verified abstract/body quote exists. Otherwise the
record becomes `E_pending` and enters the review queue (`escalated_to_human_review`).
Input opinions are never copied as gold; they are fixtures/annotations. The output keeps
both opinions, the adjudication, and the basis quote for resolved cases.

## 9. Counts and conservation identities

- `records_total = unique_works + duplicate_records`
- `unique_works = keep + maybe + exclude` (canonical works); and
  `records_total = unique_works + duplicate_records = keep + maybe + exclude + duplicate`
- `unique_studies` counts distinct study units among retained (keep+maybe) canonical
  works; `unique_studies_all` includes excluded canonical works.
- `ranked` = keep+maybe canonical records; `top_k_returned = min(k, ranked)`;
  `counts.duplicate` equals `duplicate_records`; per-tier counts (`core`, `method`,
  `background`, `pending`) are canonical counts.
- `quotes_total = quotes_verified + quotes_unverified`; per-record verified/unverified
  counts are also present.

`check` recomputes these from `result.json` and the input and treats a mismatch as an
error. This is the conservation guarantee: no input row is silently dropped, no
duplicate occupies a ranking slot, and no count is merely asserted.

## 10. Output contract

The contract can be a dict of fields/types, a list of fields, a JSON Schema
(`properties`/`required`), or nested (`result_json.required_fields`, etc.). The script
collects the field names recursively, maps each by exact name → alias → semantic
heuristic → fallback, coerces the requested type, honours status enums, and writes any
contract-named report file. It never claims a mapping is better than it is: each field
is recorded in `contract_report.json` with source/quality, and unknown fields are marked
`unresolved` (status becomes partial until the agent supplies an override). The agent
owns the final decision about contract shape; `contract_overrides.json` is the
non-destructive way to supply content, and direct edits to `result.json` are allowed as
long as the canonical fields remain for `check`.

The binder validates ordinary nested JSON-Schema constraints (type/required/properties/
items/enum recursively) and lists unsupported structures (`oneOf`/`anyOf`/`allOf`/`$ref`/
`pattern`) as unresolved instead of silently claiming satisfaction. When a contract
coerces a canonical name to a different type (e.g. `counts: integer`, `candidates:
object`, `summary: object`, `top_k: number`), the original canonical value is preserved
under `canonical_values` for internal rendering and for `check`; the contract-facing
value stays in the requested type. `commit` protects an existing `result.json`: without
`--force` the whole new proposal goes to `result.proposed.json` + `proposed/`, leaving
the old result **and its companion report/evidence/audit untouched**. `check` verifies
evidence quotes against the **input** records (not against editable result-side text)
and compares title/DOI/year/abstract/body text with the input, so fabricated source
text or stale quotes fail the audit.

Alias/fallback coverage includes common organizer variants (`all_records_screened`,
`exclusion_log`, `retained_records`, `pending_papers`, `duplicate_versions`,
`query_summary`, `top_k_papers`, `ranking_method`, `total_records`, `evidence_quotes`,
etc.); count-like number fields use the matching counter (`kept_count` → `counts.keep`);
inclusion/exclusion criteria map to the correct side; query fields adapt to
string/object/array. A companion `interface-example` contract is adopted only when
`case.json` has no usable output contract; otherwise its fields are reported as
non-binding hints.

## 11. Metrics boundary and evaluation

No precision@k, recall@k or nDCG is reported because the snapshot is finite and no
complete, independent gold set is supplied. If a future case provides a **complete**
gold set, the appropriate computation would be P@k, recall@k, nDCG@k (with the gain
definition and tie handling stated) only on that gold; a partial gold must not be called
recall. Local synthetic A/B in `scripts/selftest.py` is explicitly an illustration, not
an official baseline or score. In this submission the platform runs the official
base/skill comparison itself; participants must not invent benchmark numbers.

## 12. Relation to established practice / sources

- PRISMA 2020 reporting and flow — Page et al., BMJ 2021;372:n71
  <https://www.bmj.com/content/372/bmj.n71>; explanation n160
  <https://www.bmj.com/content/372/bmj.n160>.
- Eligibility criteria / PICO — Cochrane Handbook Ch. 3
  <https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-03>;
  searching & selecting Ch. 4 <https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-04>.
  Title/abstract screening is intentionally over-inclusive; hard exclusion at
  title/abstract risks recall (Cochrane §4.6; MECIR C39–C42).
- Deduplication beyond exact identifiers — Bramer et al., J Med Libr Assoc
  2016;104(3):240–243 <https://pmc.ncbi.nlm.nih.gov/articles/PMC4915647/>.
- Include/exclude/maybe and conflict resolution — Rayyan help
  <https://help.rayyan.ai/hc/en-us/articles/45703234075281-How-to-Screen-References-in-Rayyan>.
- Prioritisation is not automatic inclusion — ASReview, Nature Machine Intelligence
  2021 <https://www.nature.com/articles/s42256-020-00287-7>.
- LLM screening has real sensitivity/specificity trade-offs and prompt/model
  sensitivity — Dennstädt et al., Systematic Reviews 2024
  <https://pmc.ncbi.nlm.nih.gov/articles/PMC11180407/>; Khraisha et al., Res Synth
  Methods 2024 <https://doi.org/10.1002/jrsm.1715>.
- Inter-rater agreement would be Cohen's kappa (Cohen 1960; Landis & Koch 1977;
  Hallgren 2012 <https://pmc.ncbi.nlm.nih.gov/articles/PMC3402032/>). SiftRank does not
  report kappa because it has one LLM rater and no independent human rater.
- Ranking/tie and IR metrics — Järvelin & Kekäläinen 2002
  <https://doi.org/10.1145/582415.582418>; trec_eval
  <https://github.com/usnistgov/trec_eval>; scikit-learn nDCG
  <https://scikit-learn.org/stable/modules/generated/sklearn.metrics.ndcg_score.html>;
  deterministic total order (PostgreSQL ORDER BY / Python sort stability).
- Retraction handling — Cochrane policy <https://www.cochranelibrary.com/cdsr/editorial-policies/problematic-studies-implementation-guidance>;
  Crossref Retraction Watch <https://crossref.org/blog/retraction-watch-retractions-now-in-the-crossref-api>.

## 13. Known limitations

- No live search, no global recall, no full-text verification; screening is only over
  the supplied title/abstract/metadata (and any supplied body text).
- Single LLM rater; no dual screening, no kappa, no human-confirmed gold. Input
  opinions are fixtures, not independent labels.
- Heuristic criteria extraction and facet/requiredness inference; an unusual schema or
  prose-only criteria may need agent overrides (the shape report says what was seen).
- Thresholds (title similarity 0.92/0.86, year windows, confidence 0.5/0.65) are fixed
  a priori; they are documented and conservative, not tuned to the hidden cases.
- Weights are fixed a priori and only perturbed for sensitivity; they are not learned
  from gold. With a labelled development set one could calibrate, but that would need a
  held-out evaluation to avoid self-confirmation.
- PDF-only candidate sets are not parsed; agent must use the provided PDF tool and the
  result must stay honest about the limitation.
- Contract binding covers common forms but cannot know an arbitrary semantic contract;
  unresolved fields are flagged for the agent, never silently invented.
- Source-file validation can bind a quote to the named document or a matching extracted
  file, but it cannot prove that the quoted words appear on the stated page, nor can it
  determine which candidate a sentence in a shared/combined transcript belongs to.
  Extraction should keep one file per source and retain page/line markers. An extracted
  filename with an unusual suffix may not be recognized and will remain an unverified
  warning rather than being guessed. A missing input source must be disclosed (or the
  result marked partial/failed); without extracted text a PDF cannot be checked.
  A `source_file` naming a JSON/CSV query export is treated as data/raw input, not a
  document source; such a quote is not counted as source-verified.

## 14. Case-native quantitative ranking, queries and source files (v1.3)

### 14.1 Metric ranking only when explicitly defined

When the case/task/native interface defines a quantitative ranking rule, that rule
overrides the default semantic priority order for eligible works. Read the label,
formula, direction, unit, cutoff and tie rule exactly. Extract the complete reported
amount and unit from the original text, with evidence. Do not treat a range as a mean.

- `reported_mean`: use the stated central value and spread (`mean ± SD`, `mean +/- SD`,
  or an equally explicit central value). A range alone does not supply a mean.
- `reduction_pct`: `100 × (baseline − value) / baseline`, requiring a positive baseline
  and evidence that both operands describe the same condition. Keep both numeric
  evidence anchors and the arithmetic.
- `value`: a single reported amount (with its stated units/conditions).
- Convert units only with exact declared equivalent scales (e.g. `GPa → ×1000 MPa`);
  do not invent conversions. Compare exact values before applying display rounding.
- Apply `>=`, `>`, `<=`, `<` cutoffs to eligible records; outside-cutoff records stay
  in the full ledger marked `outside_cutoff` and cannot take a shortlist slot.
- Missing, conflicting or unverifiable measures (or unclear which statistic/condition
  is reported) go to review/pending and are not ranked. Conflicting observations on
  the same edition are review items; separate editions keep their own measures.
- Sort in the stated direction. Exact equal metric values share a rank; use the case's
  secondary tie rule. Record values, unit, formula, operands, evidence and exact
  comparison/score in the output. Do not substitute a semantic score for the metric.

### 14.2 Query ledger and finite-snapshot coverage

For each actually supplied/required query record the exact query text, source,
field/filter scope, hits, omissions with reasons, and counts. Query hits and omissions
must account for the declared scope once each; every input record (including those not
returned by any query) still receives a screening judgement. Input-provided query
results are preserved as facts; do not rewrite them. If asked to apply a literal query
to the local snapshot, use a stated, reproducible field/filter method and mark syntax
that cannot be reproduced as unresolved/not executed. This is a finite snapshot:
never claim live database access or global recall, and never report omissions against
an unknown denominator.

### 14.3 Supplied source documents and PDFs

Inspect the declared source files and bind them to candidate records using original
paths/ids/line ranges. Use the environment's PDF text/render/OCR tools for PDFs without
a text layer; save extracted text under `/app/work/extracted/` (or another stated
location) and cite the original file plus page/line/table alongside any extracted copy.
Only text actually read is evidence. If extraction fails or permissions block access,
record the scope and keep affected conclusions pending/partial rather than guessing.
`screen.py validate` can read extracted `.txt`/`.md` files under `work/extracted/`
when checking quotes. In v1.4 it binds a declared `source_file` to the supplied text
or to an extracted file whose name corresponds to it, respecting paths and rejecting
same-prefix collisions (`paper` vs `paper-other`). An explicit per-item source is
used before any record-level source union. A quote absent from matching supplied or
extracted text is an error even if the same words occur elsewhere; a PDF-only source
with no extracted text is left as a page-level manual check. It does not OCR PDFs itself;
source-file and native-contract checks remain the primary authority.

## 15. Evidence-first two-pass screening (v1.4)

v1.2's direct-result workflow scored 72, while adding a large native-delivery checklist
in v1.3 scored 71. We therefore keep the native interface, occurrence ledger, shortlist,
query, prior-label and metric capabilities **only where the case actually defines them**,
and spend the saved effort on judgment quality:

1. **Criteria before labels.** Keep **all** required eligibility conditions from the
   case's own standard; only when none are stated, derive 2–6 from the research question
   and record that in `assumptions`. Priority conditions may be listed compactly but all
   count in ordering; never promote a priority condition to required or drop a required
   one. A required mismatch supported by a quote excludes; an unresolved required
   condition goes to review unless independent evidence excludes. Each unique version is
   checked once with an exact anchor; duplicate exports of the same version inherit the
   decision, while different versions (or different reports of one study) may have
   different labels and must show their differing evidence.
2. **One complete pass.** Produce a full-coverage draft using the case labels, case
   ranking/metric rules and source evidence.
3. **A focused adversarial pass, not a second rewrite.** Re-read each non-pending label
   against its criterion and quote, in both directions (does the excerpt really support
   the object/design/outcome, and did a title-keyword miss cause a false exclusion?).
   Check pending records against material already supplied, and re-check only the top-k
   boundary, cutoffs, ties and same-version duplicate groups (not different versions or
   different reports of one study). Record what changed.
4. **Default shortlist.** If the case gives k, obey it. If it asks for the full eligible
   list, or gives no k, include all eligible representatives in priority order instead
   of imposing an arbitrary 20% cap; state this in `assumptions`/`ranking_rules`.
5. **Fallback ranking.** When the case provides no ranking rule, use one stated order:
   eligibility/decision layer → `evidence_role` → priority matches → five-facet score
   descending → publication stage only if the case prefers it → year descending →
   normalized title → input order. The five 0–2 facets are
   `research_question_fit`, `population_fit`, `method_fit`, `evidence_fit`, `time_fit`
   (0 = contradicting/clearly out of scope, 1 = partial/indirect/unclear, 2 = explicit
   match; `time_fit` 2 means in window or no time limit). Set `conflict_flag=1` only for
   an **unresolved** standard/opinion conflict, not a disagreement resolved by evidence.
   The case's ordering, weights or metric always override this fallback.

The two-pass procedure is an agent protocol, not an automatic second rater or a claim of
inter-annotator agreement. Its visible record is `change_record` plus the per-record
criteria/evidence fields. It is intended to reduce title-bait and confirmation errors on
a small fixed case; it is not a guarantee of hidden-case correctness.
