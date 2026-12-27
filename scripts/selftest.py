#!/usr/bin/env python3
"""SiftRank self-test on bundled synthetic illustrations (no network, no official data).

Run:  python3 /skills/weekly-skill/scripts/selftest.py
The fixtures live in examples/example_bundle.json and are explicitly fake
(10.5555 DOIs).  This test verifies the deterministic, reusable parts of the
Skill; it is not a benchmark score and not a guarantee for unseen cases.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from lit_common import norm_space, sha256_text, text_tokens  # noqa: E402
from lit_output import assemble, check, commit, _topk_list  # noqa: E402
from lit_screen import load_config, prepare_workspace  # noqa: E402

BUNDLE_PATH = HERE.parent / "examples" / "example_bundle.json"
FAILURES: List[str] = []
CHECKS = 0


def ok(cond: bool, msg: str) -> None:
    global CHECKS
    CHECKS += 1
    if not cond:
        FAILURES.append(msg)
        print("  FAIL: " + msg)


def find_rid(result: Dict[str, Any], rid: str) -> Dict[str, Any]:
    for r in result.get("candidates", []):
        if r.get("rid") == rid:
            return r
    return {}


def write_case(input_dir: Path, case: Dict[str, Any], files: Optional[Dict[str, str]] = None) -> None:
    input_dir.mkdir(parents=True, exist_ok=True)
    (input_dir / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    for name, content in (files or {}).items():
        target = input_dir / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def write_judgments(work_dir: Path, judgments: Optional[Dict[str, Any]]) -> None:
    if judgments is None:
        return
    d = work_dir / "judgments.d"
    d.mkdir(parents=True, exist_ok=True)
    (d / "001.json").write_text(json.dumps(judgments, ensure_ascii=False, indent=2), encoding="utf-8")


def run_case(root: Path, name: str, case: Dict[str, Any], judgments: Optional[Dict[str, Any]],
             files: Optional[Dict[str, str]] = None, overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    base = root / name
    inp = base / "input"
    work = base / "work"
    out = base / "out"
    write_case(inp, case, files)
    prepare_workspace(inp, work, load_config())
    write_judgments(work, judgments)
    if overrides is not None:
        (work / "contract_overrides.json").write_text(json.dumps(overrides, ensure_ascii=False, indent=2), encoding="utf-8")
    assemble(inp, work, out, load_config())
    commit(inp, work, out, load_config(), force=True)
    chk = check(inp, work, out, load_config())
    result, err = json.loads((out / "result.json").read_text(encoding="utf-8")), None
    return {"result": result, "checks": chk, "input": inp, "work": work, "out": out}


def assert_common(tag: str, run: Dict[str, Any]) -> None:
    ok(run["checks"].get("pass") is True, "%s: independent check must pass; errors=%s" % (tag, run["checks"].get("errors")))
    res = run["result"]
    for artifact in ("report.md", "review.csv", "evidence.json", "contract_report.json", "audit.json"):
        ok((run["out"] / artifact).exists(), "%s: artifact %s missing" % (tag, artifact))
    ok(res.get("self_check", {}).get("pass") is True, "%s: embedded self_check should pass" % tag)


def main() -> int:
    if not BUNDLE_PATH.exists():
        print("ERROR: example bundle not found:", BUNDLE_PATH)
        return 2
    bundle = json.loads(BUNDLE_PATH.read_text(encoding="utf-8"))
    ok("SYNTHETIC" in bundle.get("notice", "").upper(), "example bundle must carry a synthetic notice")
    tmp_root = Path(tempfile.mkdtemp(prefix="siftrank-selftest-"))
    print("SiftRank selftest — temp dir:", tmp_root)
    by_name = {c["name"]: c for c in bundle["cases"]}

    # 1) main fixture: labels, dedupe, conflict, contract, reports, determinism
    c = by_name["main_exercise_t2d"]
    run = run_case(tmp_root, "main", c["case"], c["judgments"])
    res = run["result"]
    e = c["expect"]
    print("main: status=%s counts=%s top_k=%s" % (res.get("status_canonical"), res.get("counts", {}).get("records_total"), [x["rid"] for x in _topk_list(res)]))
    assert_common("main", run)
    ok(res.get("status_canonical") == e["status_canonical"], "main: status %r != %r" % (res.get("status_canonical"), e["status_canonical"]))
    for k, v in e["counts"].items():
        ok(res.get("counts", {}).get(k) == v, "main: counts.%s %r != %r" % (k, res.get("counts", {}).get(k), v))
    ok([x["rid"] for x in _topk_list(res)] == e["top_k_ids"], "main: top_k ids %s" % [x["rid"] for x in _topk_list(res)])
    ok(bool(res.get("boundary_tie")) == e["boundary_tie"], "main: boundary_tie mismatch")
    dups = sorted([[g["canonical"], sorted(g.get("duplicate_members", []))[0]] for g in res.get("duplicate_groups", [])])
    ok(dups == sorted(e["duplicate_pairs"]), "main: duplicate pairs %s" % dups)
    resolved = [x["rid"] for x in res.get("conflicts", []) if x.get("type") == "opinion_conflict" and x.get("adjudication") == "resolved_by_evidence"]
    ok(resolved == e["conflict_resolved"], "main: resolved conflicts %s" % resolved)
    ok((run["out"] / e["report_file"]).exists(), "main: requested report file missing")
    cc = res.get("contract_compliance", {})
    ok(cc.get("contract_satisfied") is True and not cc.get("unresolved"), "main: contract should be satisfied")
    # specific trap rows
    r6 = find_rid(res, "R006")
    ok(r6.get("label") == "exclude" and r6.get("tier") == "D_excluded", "main: title trap R006 must be excluded")
    r8 = find_rid(res, "R008")
    ok(r8.get("label") == "maybe" and r8.get("tier") == "E_pending", "main: missing-abstract R008 must be pending")
    r16 = find_rid(res, "R016")
    ok(r16.get("label") == "maybe" and r16.get("tier") == "E_pending", "main: missing-year R016 must be pending")
    r4 = find_rid(res, "R004")
    r5 = find_rid(res, "R005")
    ok(r4.get("label") == "duplicate" and r4.get("duplicate_of") == "R005", "main: preprint R004 must merge into published R005")
    ok(r5.get("label") == "keep" and r5.get("tier") == "A_core", "main: published R005 must be core")
    r2 = find_rid(res, "R002")
    ok(r2.get("label") == "keep" and r2.get("tier") == "C_background", "main: review R002 must be background, not core")
    r13 = find_rid(res, "R013")
    r14 = find_rid(res, "R014")
    ok(r13.get("study_unit") == r14.get("study_unit"), "main: companion reports must share a study unit")
    ok(all(x.get("rid") not in ("R004", "R011") for x in _topk_list(res)), "main: duplicates must not occupy top_k")
    # second assemble/commit must be byte-identical (no timestamps/random ids)
    b1 = (run["out"] / "result.json").read_bytes()
    assemble(run["input"], run["work"], run["out"], load_config())
    commit(run["input"], run["work"], run["out"], load_config(), force=True)
    b2 = (run["out"] / "result.json").read_bytes()
    ok(b1 == b2, "main: repeated run must be byte-identical (sha256 %s vs %s)" % (sha256_text(b1.decode("utf-8", "replace"))[:12], sha256_text(b2.decode("utf-8", "replace"))[:12]))

    # 1b) local synthetic A/B illustration (NOT the platform baseline/whiteboard)
    # A naive title/abstract keyword matcher is compared with the SiftRank run above.
    # Gold labels below exist only inside this synthetic illustration.
    gold_core = {"S01", "S05", "S13", "S14", "S15"}
    gold_traps = {"S03", "S06", "S07", "S12", "S17", "S18"}
    gold_dups = {"S04", "S11"}
    topic_terms = {"exercise", "hba1c", "type", "diabetes", "structured", "programme", "program", "randomized", "trial"}
    def base_score(rec: Dict[str, Any]) -> int:
        title = (rec.get("title") or "").lower()
        abstract = (rec.get("abstract") or "").lower()
        return sum(3 * title.count(t) + 1 * abstract.count(t) for t in topic_terms)
    baseline = sorted(c["case"]["candidates"], key=lambda r: (-base_score(r), r.get("id") or ""))
    base_ids = [r["id"] for r in baseline]
    skill_ids = [x["id"] for x in res.get("ranked_candidates", [])]
    def ab_metrics(ids: List[str]) -> Dict[str, Any]:
        top5, top10 = ids[:5], ids[:10]
        return {"top5": top5, "core_top5": len(set(top5) & gold_core),
                "precision_at_5_core": round(len(set(top5) & gold_core) / 5.0, 2),
                "duplicate_slots_top10": len(set(top10) & gold_dups),
                "exclude_traps_top10": len(set(top10) & gold_traps)}
    ab_base = ab_metrics(base_ids)
    ab_skill = ab_metrics(skill_ids)
    kept_excl = [r for r in res.get("candidates", []) if r.get("label") in {"keep", "exclude"}]
    ev_support = [r for r in kept_excl if r.get("verified_quote_count", 0) >= 1]
    print("LOCAL SYNTHETIC A/B (not official): baseline=%s skill=%s evidence=%d/%d" % (
        json.dumps(ab_base, ensure_ascii=False), json.dumps(ab_skill, ensure_ascii=False), len(ev_support), len(kept_excl)))
    ok(ab_skill["core_top5"] >= ab_base["core_top5"], "A/B: skill must not reduce gold-core top-5 hits")
    ok(ab_skill["core_top5"] == len(gold_core), "A/B: skill should place all five gold-core papers in the ranked top 5")
    ok(ab_skill["duplicate_slots_top10"] == 0 and ab_base["duplicate_slots_top10"] >= 1, "A/B: baseline should leak duplicates, skill should not")
    ok(ab_skill["exclude_traps_top10"] == 0, "A/B: skill should not put excluded traps in top 10")
    ok(ev_support == kept_excl and len(kept_excl) > 0, "A/B: every keep/exclude decision must have >=1 verified quote")

    # 2) empty snapshot
    c = by_name["empty_snapshot"]
    run = run_case(tmp_root, "empty", c["case"], c.get("judgments"))
    e = c["expect"]
    print("empty: status=%s" % run["result"].get("status_canonical"))
    assert_common("empty", run)
    ok(run["result"].get("status_canonical") == e["status_canonical"], "empty: status")
    ok(run["result"].get("counts", {}).get("records_total") == 0, "empty: records_total")
    ok(_topk_list(run["result"]) == [], "empty: top_k must be []")

    # 3) all tied at the k boundary
    c = by_name["all_tied_k_boundary"]
    run = run_case(tmp_root, "tied", c["case"], c["judgments"])
    res = run["result"]
    e = c["expect"]
    print("tied: boundary=%s top_k=%s extra=%s" % (res.get("boundary_tie"), [x["rid"] for x in _topk_list(res)], res.get("top_k_tied_extra")))
    assert_common("tied", run)
    ok(res.get("status_canonical") == e["status_canonical"], "tied: status")
    ok(bool(res.get("boundary_tie")) == e["boundary_tie"], "tied: boundary_tie")
    ok([x["rid"] for x in _topk_list(res)] == e["top_k_ids"], "tied: top_k order by deterministic tie-break")
    ok(res.get("top_k_tied_extra") == e["top_k_tied_extra"], "tied: top_k_tied_extra")
    ok(len(res.get("tie_groups", [])) == e["tie_groups"], "tied: tie_groups")

    # 4) JSON-Schema contract, unresolved fallback then override
    c = by_name["json_schema_contract_plus_overrides"]
    run = run_case(tmp_root, "schema", c["case"], c["judgments"])
    res = run["result"]
    assert_common("schema", run)
    first = c["expect"]["first"]
    ok(res.get("status_canonical") == first["status_canonical"], "schema: first status %r" % res.get("status_canonical"))
    ok(res.get("contract_compliance", {}).get("unresolved") == first["contract_unresolved"], "schema: unresolved fields")
    ok(res.get("top_k") == c["case"]["k"], "schema: numeric top_k alias must be k")
    # now supply overrides and re-assemble
    (run["work"] / "contract_overrides.json").write_text(json.dumps(c["overrides"], ensure_ascii=False, indent=2), encoding="utf-8")
    assemble(run["input"], run["work"], run["out"], load_config())
    commit(run["input"], run["work"], run["out"], load_config(), force=True)
    chk = check(run["input"], run["work"], run["out"], load_config())
    res = json.loads((run["out"] / "result.json").read_text(encoding="utf-8"))
    after = c["expect"]["after_overrides"]
    ok(chk.get("pass") is True, "schema+override: check must pass")
    ok(res.get("status_canonical") == after["status_canonical"], "schema+override: status canonical")
    ok(res.get("status") == after["status"], "schema+override: status enum mapped to 'done'")
    ok(res.get("contract_compliance", {}).get("unresolved") == after["contract_unresolved"], "schema+override: unresolved must be empty")
    ok(res.get("top_k") == after["top_k_field_value"] and isinstance(res.get("top_k"), (int, float)), "schema+override: numeric top_k field")
    print("schema+override: status=%s unresolved=%s top_k=%r" % (res.get("status"), res.get("contract_compliance", {}).get("unresolved"), res.get("top_k")))

    # 5) keyed map + opinions conflict + aliases
    c = by_name["keyed_map_conflict"]
    run = run_case(tmp_root, "keyed", c["case"], c["judgments"])
    res = run["result"]
    e = c["expect"]
    print("keyed: status=%s counts=%s top_k=%s" % (res.get("status_canonical"), res.get("counts"), [x["rid"] for x in _topk_list(res)]))
    assert_common("keyed", run)
    for k in ("records_total", "unique_works", "duplicate_records", "keep"):
        ok(res.get("counts", {}).get(k) == e[k], "keyed: counts.%s" % k)
    ok([x["rid"] for x in _topk_list(res)] == e["top_k_ids"], "keyed: top_k")
    resolved = [x["rid"] for x in res.get("conflicts", []) if x.get("type") == "opinion_conflict" and x.get("adjudication") == "resolved_by_evidence"]
    ok(resolved == e["conflict_resolved"], "keyed: conflict resolution")

    # 6) CSV material
    c = by_name["csv_material"]
    run = run_case(tmp_root, "csv", c["case"], c["judgments"], c.get("files"))
    res = run["result"]
    e = c["expect"]
    print("csv: status=%s counts=%s top_k=%s" % (res.get("status_canonical"), res.get("counts"), [x["rid"] for x in _topk_list(res)]))
    assert_common("csv", run)
    ok(res.get("counts", {}).get("records_total") == e["records_total"], "csv: records_total")
    ok(res.get("counts", {}).get("keep") == e["keep"], "csv: keep")
    ok(res.get("counts", {}).get("exclude") == e["exclude"], "csv: exclude")
    ok([x["rid"] for x in _topk_list(res)] == e["top_k_ids"], "csv: top_k")
    ok(res.get("k_shortfall") == e["k_shortfall"], "csv: k_shortfall")

    # 7) unverified quote -> downgraded, partial, not silently trusted
    main = by_name["main_exercise_t2d"]
    bad = json.loads(json.dumps(main["judgments"]))
    for r in bad["records"]:
        if r["id"] == "S01":
            r["quotes"]["I1"] = "adults with type 1 diabetes"
    run = run_case(tmp_root, "badquote", main["case"], bad)
    res = run["result"]
    print("badquote: status=%s R001=%s" % (res.get("status_canonical"), (find_rid(res, "R001") or {}).get("label")))
    assert_common("badquote", run)
    ok(res.get("status_canonical") == "partial", "badquote: must be partial")
    r1 = find_rid(res, "R001")
    ok(r1.get("label") == "maybe" and r1.get("tier") == "E_pending", "badquote: R001 must be downgraded to pending")
    ok(r1.get("unverified_quote_count", 0) >= 1, "badquote: unverified quote must be reported")
    ok(all(x["rid"] != "R001" for x in _topk_list(res)), "badquote: downgraded record must not be top-k")

    # 8) no judgments at all -> conservative lexical fallback, partial, never keep/exclude
    run = run_case(tmp_root, "fallback", main["case"], None)
    res = run["result"]
    print("fallback: status=%s keep=%s fallback=%s" % (res.get("status_canonical"), res.get("counts", {}).get("keep"), res.get("counts", {}).get("fallback_records")))
    assert_common("fallback", run)
    ok(res.get("status_canonical") == "partial", "fallback: must be partial")
    ok(res.get("counts", {}).get("fallback_records") == main["expect"]["counts"]["unique_works"], "fallback: all canonical works fallback")
    ok(res.get("counts", {}).get("keep") == 0 and res.get("counts", {}).get("exclude") == 0, "fallback: must not invent keep/exclude")

    # 9) missing / unreadable case -> honest error result still lands
    run = run_case(tmp_root, "missing", {}, {})
    res = run["result"]
    print("missing: status=%s" % res.get("status_canonical"))
    assert_common("missing", run)
    ok(res.get("status_canonical") == "error", "missing: status must be error")
    ok(res.get("counts", {}).get("records_total") == 0, "missing: no records fabricated")

    # cleanup
    try:
        shutil.rmtree(tmp_root, ignore_errors=True)
    except Exception:
        pass
    total = CHECKS
    if FAILURES:
        print("SELFTEST FAIL: %d failure(s) out of %d checks" % (len(FAILURES), total))
        for f in FAILURES:
            print("  - " + f)
        return 1
    print("SELFTEST PASS (%d checks) — synthetic fixtures only; not an official score." % total)
    return 0


if __name__ == "__main__":
    sys.exit(main())
