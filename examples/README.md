# Synthetic example bundle

`example_bundle.json` is a **local test bundle**, not official organizer cases, not
benchmark data and not prepared answers. All authors, journals, titles, records and
DOIs are invented (DOIs start with `10.5555/`); the labels, duplicate exports and
conflicting opinions are synthetic fixtures used to test SiftRank's mechanics.

> **v1.4 note:** these examples and `scripts/selftest.py` exercise the original
> judgment-card + deterministic pipeline (now the optional audited path). The default
> v1.4 path is direct evidence-first authoring in `SKILL.md`, checked by `scripts/screen.py validate`;
> a direct `result.json` can also be validated against any of these synthetic inputs.

## Cases

| name | what it tests |
|---|---|
| `main_exercise_t2d` | 18 records: direct RCTs, a systematic review, a narrative review, title-keyword traps, preprint + published versions, an exact DOI duplicate export, companion reports sharing a trial registration, conflicting reviewer opinions, missing abstract, missing year, protocol, in-vitro, wrong intervention. k=4, nested `output_contract` with `result_json.required_fields` + `report_file` + `status_enum`. |
| `empty_snapshot` | readable case with zero candidates → honest `empty` result, no fabricated papers. |
| `all_tied_k_boundary` | three equal-score core records, k=2 → tie group + `boundary_tie=true` + `top_k_tied_extra=[R001]`; order by year↓/title↑/rid↑. |
| `json_schema_contract_plus_overrides` | JSON-Schema contract with numeric `top_k` and unknown string fields; first pass flags unresolved + partial; `contract_overrides.json` supplies them and status maps to `done`. |
| `keyed_map_conflict` | candidates as a keyed map; alternate criteria keys; `reviewer_opinions` conflict on duplicate-export group; k inside `search`; contract aliases (`duplicates`, `conflicts`, `evidence`). |
| `csv_material` | candidates only in a material CSV referenced by `case.json`; k shortfall after exclusions. |

The bundle also embeds `judgments` for each case (the synthetic agent cards), the
expected counts/status/top-k ids used by `scripts/selftest.py`, and (for the schema case)
the override fields.

## Run

```bash
python3 /skills/weekly-skill/scripts/selftest.py
# or, from the skill root:
python3 scripts/selftest.py
```

The test writes only to a temporary directory, prints per-case status and a **local
synthetic A/B** (naive title-keyword baseline vs SiftRank, using synthetic gold labels),
then exits 0 only if all 128 assertions pass. The A/B is an illustration of the
mechanism; it is **not** the official platform baseline, whiteboard or score.

Manual single-case run (bash syntax; on Windows use `selftest.py` or your own temp
paths):

```bash
python3 - <<'PY'
import json, pathlib
b = json.loads(pathlib.Path("examples/example_bundle.json").read_text(encoding="utf-8"))
c = next(x for x in b["cases"] if x["name"] == "main_exercise_t2d")
pathlib.Path("/tmp/sr/input").mkdir(parents=True, exist_ok=True)
pathlib.Path("/tmp/sr/input/case.json").write_text(json.dumps(c["case"], ensure_ascii=False, indent=2), encoding="utf-8")
pathlib.Path("/tmp/sr/judgments.json").write_text(json.dumps(c["judgments"], ensure_ascii=False, indent=2), encoding="utf-8")
PY
python3 scripts/screen.py prepare --input /tmp/sr/input --work /tmp/sr/work --out /tmp/sr/out
mkdir -p /tmp/sr/work/judgments.d && cp /tmp/sr/judgments.json /tmp/sr/work/judgments.d/001.json
python3 scripts/screen.py assemble --input /tmp/sr/input --work /tmp/sr/work --out /tmp/sr/out
python3 scripts/screen.py commit  --input /tmp/sr/input --work /tmp/sr/work --out /tmp/sr/out
python3 scripts/screen.py check   --input /tmp/sr/input --work /tmp/sr/work --out /tmp/sr/out
```

## What the main case should demonstrate

- R001 (direct RCT) → keep, `A_core`; R015 (direct RCT with conflicting input opinions)
  → keep, resolved by evidence; R005 published / R004 preprint → canonical R005 keep,
  R004 `duplicate` (no top-k slot); R013/R014 share a trial registration → both keep,
  same `study_unit`, `unique_studies` counts the study once; R002/R009 reviews → keep,
  `C_background` (not core); R008 (missing abstract), R010 (protocol), R016 (missing
  year) → `maybe`, `E_pending`; R003/R006/R007/R012/R017/R018 → exclude (type 1 only,
  title trap, out of window, wrong intervention, in-vitro, wrong intervention despite
  matching title words); R011 duplicate export → `duplicate` of R001.
- All 18 input rows appear in `candidates`; `records_total = unique_works (16) +
  duplicate_records (2)`; `keep + maybe + exclude + duplicate = 18`.
- 81 verified quotes in the fixture (80 + 1 in the bad-quote selftest), 0 unverified
  in the clean run; every keep/exclude canonical has ≥1 verified quote.
- Contract fields mapped: 15 exact, status enum mapped to `answered`, `duplicates`
  alias → `duplicate_groups`, `report_file` → `screening-report.md`; unresolved none.

## Direct case-native minimal example (synthetic, v1.3/v1.4 primary path)

This is an **invented illustration** of the direct path; it is not an official
case, schema or answer. At runtime the actual `interface-example`/`output_contract`
decides field names; the example only shows the expected properties (case labels,
occurrence rows, deduplicated shortlist, query ledger, source-grounded evidence).

Input excerpt (`case.json`):

```json
{
  "case_id": "synthetic-direct-001",
  "research_question": "In adults with type 2 diabetes, does structured exercise improve HbA1c?",
  "annotation_guideline": "direct: original structured-exercise study in adults with type 2 diabetes reporting HbA1c; irrelevant: object/intervention mismatch or title-only match.",
  "candidates": [
    {"id": "c1", "title": "Structured exercise and HbA1c: a randomized trial",
     "abstract": "In this trial, 100 adults with type 2 diabetes received a 12-week structured exercise programme or usual care; HbA1c decreased by 0.6 percentage points.",
     "year": 2022, "doi": "10.5555/direct.1"},
    {"id": "c2", "title": "Stretching and HbA1c: a randomized trial",
     "abstract": "The trial evaluated a stretching programme only; no structured exercise programme was delivered.",
     "year": 2021, "doi": "10.5555/direct.2"}
  ],
  "queries": [{"id": "q1", "query": "structured exercise HbA1c", "source": "input snapshot"}],
  "output_contract": {"required_fields": ["case_id", "status", "records", "shortlist", "query_runs", "counts"]}
}
```

Illustrative output excerpt (`result.json`):

```json
{
  "case_id": "synthetic-direct-001",
  "status": "completed",
  "records": [
    {"occurrence_id": "q1:c1", "record_id": "c1", "work_unit_id": "W-001", "member_ids": ["c1"],
     "title": "Structured exercise and HbA1c: a randomized trial",
     "relevance": "direct", "decision": "include", "is_representative": true,
     "rationale": "摘要明确为成人2型糖尿病结构化运动随机试验并报告HbA1c下降，符合 direct 标准。",
     "evidence": [{"quote": "100 adults with type 2 diabetes received a 12-week structured exercise programme",
                   "field": "abstract", "source_locator": "case.json:candidates[0].abstract"}]},
    {"occurrence_id": "q1:c2", "record_id": "c2", "work_unit_id": "W-002", "member_ids": ["c2"],
     "title": "Stretching and HbA1c: a randomized trial",
     "relevance": "irrelevant", "decision": "exclude", "is_representative": true,
     "rationale": "题名命中 HbA1c/随机试验；摘要证据：“no structured exercise programme was delivered”；结论：干预不匹配，排除。",
     "evidence": [{"quote": "no structured exercise programme was delivered",
                   "field": "abstract", "source_locator": "case.json:candidates[1].abstract"}]}
  ],
  "shortlist": ["c1"],
  "query_runs": [{"id": "q1", "query": "structured exercise HbA1c", "source": "input snapshot",
                  "scope_keys": ["c1", "c2"], "hits": ["c1"],
                  "omissions": [{"key": "c2", "reason": "q1 did not return c2; c2 still screened and excluded"}]}],
  "counts": {"input_occurrences": 2, "unique_works": 2, "selected": 1, "duplicate_rows": 0}
}
```

The full synthetic bundle and `scripts/selftest.py` below exercise the older audited
pipeline; the direct path above is intentionally shown with only this minimal invented
example and the runtime `interface-example`.

## Not included / not claimed

- No official organizer case text, hidden inputs, whiteboard, gold labels, platform
  scores or other participants' results.
- No real bibliographic records; 10.5555 DOIs are deliberately non-resolvable.
- No claim that the local synthetic A/B predicts official performance. The platform
  runs the official comparison itself; this package reports only local synthetic tests.
