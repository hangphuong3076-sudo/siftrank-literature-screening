# Judgment guide — how to fill the SiftRank cards

> **v1.4 note:** the default path is direct evidence-first authoring described in `SKILL.md`; this
> guide is for the optional audited pipeline (`prepare → cards → assemble → commit →
> check`). Card labels are `keep/maybe/exclude`, and case-provided standards/labels
> still override these defaults. Direct results are checked by `screen.py validate`,
> not by this card protocol.

This guide is the human/agent-facing decision book. The script (`scripts/lit_screen.py`)
implements the same rules; when prose and code disagree, **the code is the deterministic
gate** and `check` is the final arbiter. Everything here assumes the finite snapshot in
`/input`; never use outside memory as evidence.

## 1. What you are judging

For each canonical record decide:

- **label** — `keep` (retain), `maybe` (pending / needs human review), `exclude`
  (not eligible / not relevant), or `duplicate` (set automatically for merged duplicates).
- **relevance** — `direct` (object/population/intervention/outcome all fit),
  `indirect` (method/mechanism/related context), `background` (review/context only),
  `irrelevant`, or `unknown`.
- **study_type** — `primary`, `review`, `preprint`, `protocol`, `patent`, `other`,
  `unknown`.
- **evidence_strength** — `strong`, `moderate`, `weak`, `none`, `unknown`.
- **confidence** — 0–1, your calibrated confidence in the label.

The script turns these plus criterion verdicts into a tier:

| tier | meaning | typical label |
|---|---|---|
| `A_core` | all required inclusion criteria verified + verified abstract/body quote + direct relevance + at least moderate evidence | `keep` |
| `B_method` | method/intervention fit but population/outcome off, or indirect relevance | `keep` |
| `C_background` | review/context under a primary-study question (kept as background), or background only | `keep` |
| `E_pending` | required evidence unknown/unverified, missing abstract, conflict unresolved, low confidence, or `maybe` | `maybe` |
| `D_excluded` | E criterion satisfied, required hard-facet criterion contradicted, or verified non-research type | `exclude` |
| `V_duplicate` | duplicate/version merged into another record | `duplicate` |

Only tiers A/B/C/E are ranked; D and V never occupy top-k. `top_k` is the prefix of
ranked keep/maybe records; a boundary tie is disclosed, not hidden.

## 2. Three-valued verdicts

Each criterion gets `yes`, `no`, or `unknown`:

- `yes` — the supplied title/abstract/body/metadata **establish** the criterion.
- `no` — the supplied text **contradicts** it (give the contradicting quote).
- `unknown` — the supplied text is silent or insufficient. **Unknown is never no.**
  Unknown required evidence → `maybe`/`E_pending`, never exclusion.

For an **E (exclusion)** criterion, `yes` means *the exclusion condition applies*
(e.g. "Type 1 diabetes only" → yes when the record is type-1-only). For inclusion
criteria, `yes` means the record satisfies it.

A required inclusion criterion passes when its verdict is `yes` **and** either a quote
attached to that criterion passes verification, or the record has at least one verified
abstract/body quote elsewhere (general evidence). The latter is disclosed as
`general_quote_only_criteria` and scores below fully criterion-anchored evidence. A
claimed quote that **fails** verification is stricter: that criterion does not pass and
the record is downgraded to pending. A `yes` with no quote anywhere in the record still
blocks `keep`.

## 3. Evidence quotes

- Copy a **contiguous substring** of the supplied title, abstract, body/full-text field,
  or metadata (year, venue, DOI, authors, type). Prefer one contiguous span; no
  paraphrase, no invented words. An ellipsis (`...`/`…`) is accepted only as a disclosed
  multi-fragment fallback when every fragment verifies in order in the same field
  (`contiguous:false`), never silently.
- Prefer one short sentence/fragment that directly supports the criterion. You can give
  several quotes per criterion in an `evidence` list; each is verified separately.
- The script first checks an exact contiguous substring after whitespace/case folding,
  then allows a typographic-only fallback (curly quotes, dashes, ligatures, extra
  punctuation/spacing). Words and numbers must still match; no paraphrase is accepted.
  If a quote still fails, it is kept in the output as `verified: false`, **not** used as
  evidence; a required criterion with that failed quote is downgraded to pending. Do not
  try to "repair" a failed quote by editing the input.
- A quote from the title alone can support excluding (e.g. a retraction notice) but
  cannot justify `keep`; `keep` needs an abstract/body quote. If both abstract and any
  supplied body text are missing, do **not** label `keep` — label `maybe` with reason
  `missing abstract`.
- Metadata-only quotes are acceptable for metadata criteria (year, study type, DOI).

## 4. Judgment order (use this, it mirrors the code)

1. **Hard exclusions first** — does an E criterion apply with a verified quote? Does a
   required hard-facet inclusion criterion (object, population, intervention, method,
   relevance, time) have a verified `no`? Is the record a verified retraction/editorial
   (non-research) type? If yes → `exclude`.
2. **Agent exclusion** — if you label `exclude` for a reason not covered above, you
   must still give a verified quote; otherwise the script downgrades to pending.
   Unverified exclusions are not allowed.
3. **Pending** — any required inclusion criterion is `unknown` or unverified `yes`;
   abstract missing; evidence weak/none; confidence < 0.5; unresolved opinion conflict;
   or you label `maybe`.
4. **Keep** — all required inclusion criteria are verified `yes`, there is a verified
   abstract/body quote, evidence is at least moderate, confidence ≥ 0.5, and relevance
   is not unknown/irrelevant. Tier by relevance/design:
   - direct + primary (or evidence synthesis question) → `A_core`
   - direct + review under a primary-study question → `C_background` (reviews are
     legitimate background, not excluded)
   - indirect → `B_method`
   - background → `C_background`
   - protocol → `B_method` at best; it is not original results.
5. **Duplicates** are set by the deterministic dedupe/links; a `duplicate_of` claim in
   your card without a confirmed link leaves the record pending. Use `links.json` for
   ambiguous pairs.

### Holistic mode

If you omit `verdicts`, the card is treated as holistic: the `label`/`relevance`/
`evidence`/`confidence` are used directly, with the same evidence and missing-abstract
rules. This is the right fallback when you are confident from the abstract but cannot
attach a verified quote to every required criterion: a **holistic keep** needs a
verified abstract/body quote and at least moderate evidence, not a quote per criterion.
It is accepted, but per-criterion mode is preferred because it produces `criteria_hits`
that a reviewer can recompute. Never mix an incomplete `verdicts` map with a keep label —
missing required verdicts count as `unknown` and gate the record to pending; use
holistic mode (no `verdicts`) in that situation instead. Holistic mode still enforces
explicit year windows from required time criteria: a year outside the window is excluded
(`TIME_WINDOW_MISMATCH`), a missing year is pending (`MISSING_YEAR_FOR_TIME_WINDOW`),
and a non-range time wording is pending unless you use per-criterion verdicts.

A **non-time** required verdict may be missing while you still label `keep`, provided
there is a verified substantive abstract/body quote, moderate+ evidence, confidence
≥0.5, no contradicted required criterion and all explicit time gates pass. The script
then keeps the record at `B_method`/`C_background` (never `A_core`) and discloses
`REQUIRED_GAPS_SOFTENED` with the missing IDs. This is not a bypass for exclusions,
time windows or failed quotes.

## 5. Boundary cases (the ones the task names)

| situation | what to do |
|---|---|
| **Title matches, abstract is a different object/population/outcome** | Mark the mismatching criterion `no` with the abstract quote; label `exclude`. Do not keep because the title has keywords. (Example: R006 "exercise for low back pain", HbA1c not measured.) |
| **Survey/review vs primary study** | Under a primary-study question, mark the design criterion `no` (or `unknown`), label `keep`, `study_type=review`, `relevance=background` → tier `C_background`. Under a systematic-review/meta-analysis question, reviews can be core. |
| **Preprint + published version** | Judge both or just the published one; the deterministic cluster picks the published/formal version as canonical. Duplicate members get `label=duplicate`, `duplicate_of=<canonical>`, and do not occupy top-k. If you judge only the published version, the duplicate inherits it. |
| **Same study, multiple reports (companion / secondary analysis)** | Keep both records separate; mark `relation: companion` (or leave the automatic trial-registration link). They share one `study_unit`, so `unique_studies` does not double-count the study; both may be ranked. Never silently delete the secondary report. |
| **Missing abstract** | Label `maybe`, `relevance` as your best guess (often `direct` from title but unproven), `evidence_strength=none`; the required criteria are `unknown`. Do not invent an abstract. |
| **Missing year when a time window is required** | Verdict for the time criterion is `unknown` (no quote), label `maybe` or `keep`; the gate produces `E_pending`. Do not infer the year from memory or the journal name. |
| **Conflicting reviewer opinions** | Both opinions remain in the record/packet. Judge from the abstract. If you label keep/exclude with strong/moderate verified evidence and confidence ≥ 0.65, the script records `resolved_by_evidence`; otherwise it escalates to `pending` and the review queue. Do not copy a reviewer's label as the answer. |
| **Duplicate exports** | Every input row stays in `candidates`. Exact DOI/ID or conservative title+author/year merges create a cluster; duplicates are marked `duplicate` and excluded from ranking. If the pair is ambiguous, leave it in `review_links` / `links.json` rather than forcing a merge. |
| **Retraction / erratum / editorial** | If the type/title/metadata verifies it and the eligibility rules require research articles, exclude as non-research (`E` style reason) with the metadata quote. Do not treat a retracted report as valid evidence. |
| **Protocol / no results** | A protocol is not original results; `study_type=protocol`; label `maybe` (pending) or exclude only if the criteria explicitly require results. Do not infer results. |
| **In-vitro / animal / wrong intervention** | Mark the object or intervention criterion `no` with the abstract quote (e.g. "No exercise intervention was provided", "cultured muscle cells"); label `exclude`. |
| **Missing metadata (authors/DOI/venue)** | Do not fill from memory. Note `missing_*` flags; judge from what is present. Missing DOI alone does not force exclusion; missing abstract/year may force pending. |
| **Empty candidate list** | No judgements; `assemble`/`commit` produce `status=empty`, empty top-k, explicit limitations. Do not invent candidates. |
| **Unreadable / malformed input** | `assemble` still writes an `error` or `partial` result with `errors`/`status_reason`. Do not silently drop the failure. |

## 6. Confidence calibration

- 0.85–1.0: explicit, unambiguous statement of every required element.
- 0.65–0.84: clear but one element is inferred from a single sentence or the study is
  slightly indirect.
- 0.45–0.64: mixed/partial evidence; label `maybe` unless other evidence is strong.
- < 0.45: thin/ambiguous → `maybe`, flag for review.

The script treats confidence < 0.5 as a block on `keep` and < 0.65 as insufficient to
resolve an opinion conflict on its own. High confidence never replaces a missing quote.

## 7. Worked card examples

Core, per-criterion:

```json
{
  "id": "R001", "verdicts": {"I1":"yes","I2":"yes","I3":"yes","I4":"yes","I5":"yes","E1":"no"},
  "quotes": {"I1":"adults with type 2 diabetes", "I2":"structured combined aerobic and resistance exercise programme",
             "I3":"HbA1c decreased by 0.9 percentage points", "I4":"randomized controlled trial", "I5":"2021",
             "E1":"No participants with type 1 diabetes were enrolled."},
  "label":"keep", "relevance":"direct", "study_type":"primary", "evidence_strength":"strong",
  "confidence":0.92, "reason":"Randomized trial in the target population; HbA1c outcome reported."
}
```

Title trap, exclusion:

```json
{
  "id": "R006", "verdicts": {"I1":"no","I2":"yes","I3":"no","I4":"yes","I5":"yes","E1":"no","E2":"no"},
  "quotes": {"I1":"adults with chronic low back pain", "I2":"structured exercise programme",
             "I3":"HbA1c was not measured", "I4":"randomized controlled trial", "I5":"2021"},
  "label":"exclude", "relevance":"irrelevant", "study_type":"primary", "evidence_strength":"strong",
  "confidence":0.94, "reason":"Title matches exercise, but the population is chronic low back pain and HbA1c was not measured."
}
```

Missing abstract:

```json
{
  "id": "R008", "verdicts": {"I1":"unknown","I2":"unknown","I3":"unknown","I4":"unknown","I5":"yes","E1":"unknown","E2":"unknown"},
  "quotes": {"I5":"2022"},
  "label":"maybe", "relevance":"direct", "study_type":"unknown", "evidence_strength":"none",
  "confidence":0.45, "reason":"No abstract in the snapshot; title-only evidence cannot establish relevance or design."
}
```

Conflict resolved by evidence (the input has reviewer_A=include and reviewer_B=exclude):

```json
{
  "id": "R015", "verdicts": {"I1":"yes","I2":"yes","I3":"yes","I4":"yes","I5":"yes","E1":"no","E2":"no"},
  "quotes": {"I1":"adults with type 2 diabetes", "I2":"structured aerobic and resistance exercise programme",
             "I3":"HbA1c decreased by 0.8 percentage points", "I4":"randomized controlled trial", "I5":"2022",
             "E1":"No participants had type 1 diabetes."},
  "label":"keep", "relevance":"direct", "study_type":"primary", "evidence_strength":"strong",
  "confidence":0.9, "reason":"The abstract directly establishes the population, intervention, outcome and design; the conflicting input opinions are fixtures, not gold."
}
```

Review as background:

```json
{
  "id": "R002", "verdicts": {"I1":"yes","I2":"yes","I3":"yes","I4":"no","I5":"yes","E1":"no","E2":"no"},
  "quotes": {"I1":"adults with type 2 diabetes", "I2":"Structured aerobic and resistance exercise",
             "I3":"mean reduction in HbA1c of 0.6 percentage points", "I4":"systematic review and meta-analysis", "I5":"2020"},
  "label":"keep", "relevance":"background", "study_type":"review", "evidence_strength":"moderate",
  "confidence":0.86, "reason":"Systematic review: background evidence; not an original comparative study, so tier C."
}
```

## 8. Never do these

- Do not use `gold`, `expected`, `answer`, `whiteboard` or "reference" fields as evidence
  or copy them as your judgement. The intake reports them as ignored.
- Do not use a candidate title's keyword count as the decision rule.
- Do not cite full text, authors, years or DOIs that are not in the supplied files.
- Do not resolve an opinion conflict by majority vote when no abstract evidence exists;
  mark pending and let the human review queue handle it.
- Do not delete rows, rename rids, or drop duplicate members.
- Do not claim known scores, benchmark ranks or that a human reviewed your result.
