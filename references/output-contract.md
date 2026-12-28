# Output contract binding and result.json

> **v1.4 note:** the default path is direct evidence-first authoring; mirror `output_contract` as
> described in `SKILL.md`, then run `screen.py validate`. This document additionally
> describes the optional pipeline's binder, which maps or coerces canonical field names
> into the contract.

The task says the final `/app/output/result.json` must include the input `case_id` and
**all original `output_contract` fields**. The contract is not assumed to have one fixed
shape: this skill supports a field→type dict, a field list, a JSON Schema
(`properties` + `required`), nested forms (e.g. `result_json.required_fields`) and a
JSON-encoded string. The agent still owns the final shape; the scripts never silently
pretend an unknown field was understood.

## 1. Result structure (canonical fields, always present unless a contract overrides a name)

```
schema, skill_version, case_id, status, status_canonical, status_reason,
summary, research_question, scope, input_shape, queries, query_source,
k, k_source, criteria, criteria_list, counts,
candidates (full per-record audits), screening_results (compact all rows),
ranked_candidates (compact ranked keep/maybe), top_k (compact top-k),
kept_records, pending_records, excluded_records, duplicate_records,
duplicate_groups, companion_links, review_links, conflicts, review_queue,
evidence (object: quotes + summary), tie_groups, boundary_tie, top_k_tied_extra,
k_shortfall, stability, method, main_result, uncertainties, limitations,
warnings, errors, input_files, links_applied, change_records, contract,
determinism, contract_compliance, self_check
```

The three core answers a reviewer usually opens first are:
`case_id` + `status`, `ranked_candidates`/`top_k`, and `candidates[]` with
`criteria_hits`, `evidence`, `label`, `tier`, `score`, `rank`, `decision_basis`.
`contract_compliance` says which contract fields were mapped and which need review.
`status_canonical` is one of `complete` / `partial` / `empty` / `error`; `status` is
that value mapped into the contract's enum when one is present.

## 2. How fields are discovered

`extract_contract_from_raw` looks for `output_contract`, `result_contract`,
`output_schema`, `required_outputs` or `output_fields` anywhere in `case.json`
(recursing into wrappers `result_json`, `result`, `output`, `outputs`, `deliverables`,
`schema`, `contract`, `spec`, `payload`). It accepts:

- `{"case_id": "string", "status": {...}, ...}` — field→type/description dict;
- `{"required_fields": ["case_id", ...], "optional_fields": [...]}`;
- JSON Schema `{"type":"object","properties":{...},"required":[...]}`;
- a list of field names or list of `{name, ...}` objects;
- the same wrapped under `result_json`/`result`/`schema`/…;
- a JSON-encoded string of any of the above;
- a prose string: backticked/quoted name-like tokens are extracted only as hints; do not
  rely on this for a complex prose contract — read `task.md` and use overrides.

Contract field/container names are normalised across `snake_case`, `camelCase` and
`kebab-case` (`outputContract`, `requiredFields`, `rankedCandidates`, `topK`, `caseId`,
`statusEnum`, `reportFile`, … are accepted and mapped like their snake_case forms).

`task.md` is scanned for JSON examples containing `output_contract`/`required_fields`
and for field names on lines mentioning `result.json`/`output_contract`; these become
`contract.task_md_hints` / `contract_report.task_md_hints` and are shown in
`packet.md`. They are **not** auto-required; you decide whether they are real fields.

Organizer companion files named `interface-example` / `execution-contract` are read as
resources, never as candidate records. Their previews appear in `packet.md`; an
`output_contract` found inside a JSON `interface-example` is adopted when `case.json`
has no usable contract, and otherwise its fields are reported as non-binding
`resource_required_fields`. JSON code blocks in an `execution-contract` are scanned for
the same hints. This lets a runtime-provided interface example inform contract shape
without silently screening its illustrative candidates.

## 2b. Case-native Harbor interface (v1.3, retained conditionally in v1.4)

`interface-example` and `execution-contract` are organizer resources; if the case
actually supplies them, read the actual files under `/input` (including
`resources`/`environment`) rather than only their previews. If they are absent, proceed
from the case/task and do not burn turns searching `/app`. The output contract/JSON
Schema in the case/task is binding. Where the
contract is silent, an example result in `interface-example` can determine native field
names, nested shapes, label fields, shortlist/ranking representation and required
attributes. Its example rows/labels/values are illustrative and must never be screened
or copied as answers. If example and contract conflict, follow the explicit contract or
task requirement and record the choice in `assumptions`.

For a native case, prefer:

- one record per **input occurrence** (multiple search/query exports and duplicate
  versions keep their own row and original id), even when a shortlist names only
  deduplicated representative works;
- a `shortlist`/native selection list of ordered canonical ids (or native objects)
  containing only selected representatives, plus optional full `ranking`/ledger;
- preserved `prior_labels`/opinions with their source pointers, and a separate final
  decision per row;
- `query_runs` (or native query fields) recording exact query, scope, hits and
  omissions; query hits are independent from screening decisions;
- `evidence` objects with a verbatim quote and a field path or source file/page/line
  locator; numeric evidence includes the complete amount, unit and needed statistic;
- counts for input occurrences, unique works, selected works, duplicates, pending,
  excluded, query hits/omissions.

Use an ordered `shortlist` of canonical record ids when no native example specifies
otherwise. If a strict schema forbids extra keys, project into the contract's fields
and keep the broader audit information in a contract-permitted field or attached
audit file. The SDK's optional binder/validator are documented below; the primary
case-native result must still be checked against the actual contract and source files.

For v1.4's primary path, each unique version/work is screened once against required/priority
criteria, then the decision is propagated to its duplicate occurrences. A focused second
pass checks evidence-to-label consistency and the top-k/cutoff boundary. When no `k` is
given, do not invent a 20% cut: `shortlist` lists all eligible representatives in priority
order (or the full eligible list the task asks for). Only an explicit k may truncate it.
Evidence from a supplied/extracted source should name `source_file` and a page/line
locator; naming the file without matching content can be an attribution error, even if
the quote appears elsewhere.

## 2c. Fallback structure when the case defines no clear contract (v1.4)

Prefer the native fields whenever they exist; the fallback never overrides them.

- Top level: `case_id`, `status`, `status_reason`, `research_question`, `k`/`top_k` only
  when the case gives one, `records` (one row per input occurrence), `shortlist`
  (ordered, deduplicated eligible representative ids), optional full `ranking`,
  `query_runs` when queries were supplied/required, `rank_metric` when a metric order is
  explicitly defined, `counts`, `dedup_summary`, `duplicate_groups`,
  `prior_labels`/`conflicts`, `review_queue`, `uncertainty`, `limitations`, `assumptions`,
  `case_standard`, `evidence_log`, `change_record`.
- Per occurrence: `record_id`/`id` (original; same-id occurrences also carry
  `occurrence_id`), `work_unit_id`, `member_ids`, query/source position,
  `title`/`authors`/`year`/`venue`/`doi`, `source_file`, the case's label field(s),
  `decision`, `relevance_level`, `evidence_role`, `required_checks`, `priority_matches`,
  `scores`/`score`, `confidence`, `rationale`,
  `evidence[{quote,field|source_file,source_locator,page/line}]`, `prior_labels`/`opinions`,
  `duplicate_of`/`canonical_id`/`relation`, `is_representative`, `fixture`,
  `uncertainty_note`.
- Full `ranking[]` items: `rank`, `work_unit_id`/`id`, `decision`, `score`,
  `priority_zone` only when the case declares k, `tie_break_reason`.
- If a strict schema forbids extra keys, keep only native/permitted fields or move the
  audit to a contract-permitted field or separate attachment.

## 3. Mapping order per field

1. **Exact canonical key** — if the field is already in the canonical result and the
   type matches, use it (`quality: exact`).
2. **Explicit aliases** — e.g. `duplicates`→`duplicate_groups`, `human_review_queue`→
   `review_queue`, `evidence_records`→`evidence.quotes`, `ranking`→`ranked_candidates`,
   `counts`/`coverage`→`counts`, `inclusions`/`exclusions`→`criteria`, `sources`→
   `input_files`/`evidence`, `limitations`/`uncertainties`→the matching lists.
3. **Heuristics** — token patterns for count/rank/screen/evidence/review/duplicate/
   conflict/query/criteria/method/stability etc. (`quality: heuristic`).
4. **Fallback** — a generic value by requested type; marked `unresolved` and counted in
   `contract_compliance.unresolved`; the status becomes `partial` until fixed. This is
   intentional: a placeholder is visible, not passed off as a correct field.

Special cases:

- `k` vs `top_k` are overloaded. If a contract says `top_k: number`, it receives the
  cutoff (k); if it says an array, it receives the ranked/top-k records. Original
  canonical list values that had to be replaced are preserved under `canonical_values`.
- `status` is mapped into the contract's `status_enum` (e.g.
  `["answered","partial","insufficient_evidence","missing_input"]`): complete→`answered`,
  partial→`partial`, empty→`insufficient_evidence`, error→`missing_input`, with
  `status_canonical` retained. Unrecognised enums use the first allowed value only after
  documented equivalence attempts; `status_canonical` remains the truth.
- Requested type coercion: string ← joined/scalarised representation; array ← list or
  `[value]`/natural list key; object ← dict or `{items,count}`; number ← number/count;
  boolean ← boolean/parse. Type mismatch is reported in `check`.
- File hints: a field named `*_file`/`*_path`/`report` whose spec is a filename (or has
  `value`/`default`/`example` ending in `.md/.csv/.json/.txt`) receives that filename;
  the corresponding artifact is written beside `result.json` during `commit` (e.g.
  `report_file: "screening-report.md"`). `result.json` is not duplicated into another
  file name unless that is explicitly asked.
- `status`, `case_id`, `research_question`, `scope`, `criteria`, `candidates`,
  `ranked_candidates`, `top_k`, `k`, `counts`, `evidence`, `duplicates`, `conflicts`,
  `review_queue`, `uncertainties`, `limitations`, `method`, `queries`, `sources`,
  `human_review`, `limitations`, `report_file`, etc. have direct aliases.

`contract_report.json` contains: `present`, `contract_path`, `kind`, `required_fields`,
`optional_fields`, `field_specs`, `status_enum`, `file_hints`, `task_md_hints`,
`mapping` (per field: source, quality, desired_type, resolved, required),
`unresolved`, `nested_schema_issues`, `overrides_applied`, `contract_satisfied`.
`result.json.contract_compliance` mirrors the important parts for the reviewer.

### Nested JSON-Schema constraints

Ordinary nested constraints are validated recursively: `type`, `required`, `properties`,
`items`, `enum`. For example, a contract requiring
`screening_results[].paper_id` passes when every screening row has `paper_id` (compact
rows also expose `rid`, `id`, `paper_id`, `record_id`, `candidate_id`). A missing nested
field is listed as e.g. `screening_results[0].foobar missing` in `nested_schema_issues`
/ `unresolved`, sets status to `partial`, and makes `check` fail — never a false pass.
Structures using `oneOf`/`anyOf`/`allOf`/`not`/`$ref`/`pattern` are reported as
unsupported/unvalidated rather than treated as satisfied; the agent should resolve them
by overriding/editing the result and/or reporting the limitation.

### Canonical values under type coercion

If the contract reuses a canonical name with a different type, the contract-facing
value is coerced and the original canonical value is preserved under `canonical_values`
(e.g. `counts: integer` → count at top level, original dict under
`canonical_values.counts`; `candidates: object` → object view at top level, full
canonical list under `canonical_values.candidates`). Internal rendering, reports and
`check` use the canonical overlay, so type coercion does not break coverage/evidence/
ranking audits. A contract-adapted `summary` object and an agent override are not
overwritten by the binder's status-string reconstruction.

## 4. If fields are unresolved / missing / wrong

**Preferred: overrides.** Create `/app/work/contract_overrides.json`:

```json
{
  "fields": {
    "executive_summary": "Two or three honest sentences about the snapshot, criteria and top results.",
    "report_file": "screening-report.md",
    "screening_results": [ ... ]
  }
}
```

- Keys must be the exact contract field names. Values are used as-is (after type
  adaptation if the spec's type differs).
- Re-run `assemble`, then `commit --force` (if `result.json` already exists) and
  `check`. `contract_compliance.unresolved` should become empty; status can return to
  complete (mapped to the enum).
- You can also use `/app/work/result_overrides.json` as a plain top-level field patch
  (same idea, no `fields` wrapper).

`commit` without `--force` will not touch an existing `result.json` **or its companion
files**; the new proposal is kept as `result.proposed.json` + `proposed/` (and
`PROPOSAL_NOTE.txt`). This prevents an old result from sitting beside new reports.

**Alternative: edit the final result.** After `commit`, open `/app/output/result.json`
and add/fix the contract fields directly, preserving the canonical fields (`case_id`,
`candidates`, `ranked_candidates`, `top_k`, `counts`, `status`, `evidence`, …). Run
`check`; it will warn that the file differs from `proposed_result.json` (expected) and
will still verify coverage, counts, quotes and contract fields. Do **not** run
`commit --force` after a manual edit unless you intend to replace it.

If the contract is prose-only and `required_fields` is empty, read `/input/task.md` and
`/input/case.json` yourself, then either (a) put the explicit fields in
`contract_overrides.json`, or (b) author `result.json` from `proposed_result.json` while
keeping the canonical keys. `check` cannot guess a prose contract, so state in your
final answer which fields you added and why.

## 5. Status honesty

`complete` requires: all canonical records semantically judged (no fallback), no
unverified quote claims counted, no input errors, case_id known, no unmatched judgement
cards, and no unresolved contract fields. `partial` covers fallback records, unverified
quotes, unparsed input files, unmatched cards or unresolved contract fields; its reason
is written in `status_reason` and the limits are in `limitations`/`uncertainties`.
`empty` is a readable snapshot with no candidate records (not an error); `error` means
the case could not be read. `check` fails if a `complete` result hides any of those
conditions, or if an empty/error result is labelled `complete`.

## 6. Check matrix (what `check` recomputes)

- `case_id` equals input; contract required fields present; type matches; status is in
  enum; contract file fields exist; unresolved fields not hidden by `complete`.
- Every input record appears exactly once in result candidates (no missing/extra/duplicate
  `rid`); title, DOI and year equal the input (metadata not fabricated or altered).
- `records_total`, `unique_works`, `duplicate_records`, `keep`, `maybe`, `exclude` and
  the label partition are consistent; `unique_studies` is recomputed.
- Duplicates point to a real canonical, are not canonical, and do not appear in ranked
  or top-k.
- `ranked_candidates` equals the rule-based order (tier→score→year→title→rid), rank
  fields are contiguous, `top_k` is the prefix of length `min(k, ranked)`, boundary tie
  flag is consistent.
- Each evidence entry claimed verified is re-checked as a substring of the record's
  fields; keep must have a verified abstract/body quote and every required inclusion
  hit verified; exclude must have a verified quote (or a non-research type flag); pending
  needs a reason; status must be honest.
- Embedded `self_check` should be present and match (warnings if edited by hand).
- `determinism` digest is present; `selftest.py` additionally reruns and compares bytes.
