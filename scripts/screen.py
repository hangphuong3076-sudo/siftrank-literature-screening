#!/usr/bin/env python3
"""SiftRank command line entry point.

v1.4 primary path: evidence-first direct authoring; read case-native resources/source files as needed, author `/app/output/result.json`
directly and optionally run
`validate`.  The original judgment-card pipeline remains available as an
optional audited path.

Usage (runtime defaults):
  # primary
  python3 /skills/weekly-skill/scripts/screen.py validate
  # optional audited pipeline
  python3 /skills/weekly-skill/scripts/screen.py prepare
  python3 /skills/weekly-skill/scripts/screen.py show --batch 1
  python3 /skills/weekly-skill/scripts/screen.py assemble
  python3 /skills/weekly-skill/scripts/screen.py commit
  python3 /skills/weekly-skill/scripts/screen.py check

All commands are offline, standard-library only.  `assemble` writes only
proposed artifacts under the work directory; `commit` is the only command that
writes /app/output/result.json, and refuses to overwrite an existing result
without --force.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

_THIS = Path(__file__).resolve().parent
if str(_THIS) not in sys.path:
    sys.path.insert(0, str(_THIS))

from lit_common import VERSION, atomic_write_text, load_json_file  # noqa: E402
from lit_screen import (  # noqa: E402
    format_packet,
    load_config,
    load_judgments,
    prepare_workspace,
    readiness,
    show_batch,
)
from lit_output import assemble, check, commit, extract_contract_from_raw, print_summary, validate_direct  # noqa: E402

DEFAULT_INPUT = "/input"
DEFAULT_WORK = "/app/work"
DEFAULT_OUT = "/app/output"


def _load_intake(work: Path) -> Optional[Dict[str, Any]]:
    p = Path(work) / "intake.json"
    if not p.exists():
        return None
    obj, err = load_json_file(p)
    return obj if isinstance(obj, dict) and not err else None


def cmd_prepare(args: argparse.Namespace) -> int:
    config = load_config()
    intake = prepare_workspace(Path(args.input), Path(args.work), config)
    print("SiftRank prepare — case_id=%s; files=%s; candidates=%s; k=%s (%s)" % (
        intake.get("case_id"), intake.get("counts", {}).get("files_total"), intake.get("counts", {}).get("records_total"),
        intake.get("k"), intake.get("k_source")))
    print("criteria: %d inclusion, %d exclusion; queries: %d; auto duplicate groups: %d; review links: %d" % (
        intake.get("counts", {}).get("criteria_inclusion"), intake.get("counts", {}).get("criteria_exclusion"),
        intake.get("counts", {}).get("queries_total"), len(intake.get("dedupe", {}).get("auto_groups", [])),
        len(intake.get("dedupe", {}).get("review_links", []))))
    cs = intake.get("contract_summary", {})
    print("contract: present=%s fields=%s status_enum=%s" % (
        cs.get("present"), cs.get("required_fields", []), cs.get("status_enum", [])))
    if intake.get("warnings"):
        print("warnings: " + "; ".join(intake["warnings"][:8]))
    if intake.get("errors"):
        print("errors: " + "; ".join(intake["errors"][:8]))
    print("")
    print("PRIMARY (v1.4): read %s and %s/packet.md (plus task.md and native resources); screen unique works once, keep every input occurrence, and write %s/result.json directly. Use source PDFs only where needed." % (
        Path(args.input) / "case.json", args.work, args.out))
    print("  The judgement cards / assemble / commit / check flow is OPTIONAL (audited pipeline); see README.md.")
    print("  Optional direct self-check: python3 %s validate --input %s --work %s --out %s" % (
        Path(__file__).resolve(), args.input, args.work, args.out))
    print("OPTIONAL audited pipeline: python3 %s show --work %s --batch 1  -> write cards -> assemble -> commit -> check" % (
        Path(__file__).resolve(), args.work))
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    config = load_config()
    intake = _load_intake(Path(args.work))
    if not intake:
        print("ERROR: no intake.json; run `prepare` first.", file=sys.stderr)
        return 2
    recs = [x.strip() for x in args.records.split(",")] if args.records else None
    text = show_batch(intake, Path(args.work), batch=args.batch, batch_size=args.batch_size, records=recs,
                      full=args.full, config=config, include_skeleton=not args.no_skeleton)
    print(text)
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    intake = _load_intake(Path(args.work))
    if not intake:
        print("No prepared intake at %s. Run `prepare`." % args.work, file=sys.stderr)
        return 2
    r = readiness(intake, Path(args.work))
    print("case_id=%s candidates=%s judged=%s missing=%s" % (intake.get("case_id"), r["candidates"], r["judged"], r["missing_count"]))
    if r["missing"]:
        print("missing rids: " + ", ".join(r["missing"][:50]))
    if r["judgment_files"]:
        print("judgement files: " + ", ".join(Path(x).name for x in r["judgment_files"]))
    if r["unmatched"]:
        print("unmatched judgement ids: " + json.dumps(r["unmatched"][:10], ensure_ascii=False))
    if r["errors"]:
        print("judgement errors: " + "; ".join(r["errors"][:5]))
    out_result = Path(args.out) / "result.json"
    print("out/result.json exists=%s; work/proposed_result.json exists=%s" % (
        out_result.exists(), (Path(args.work) / "proposed_result.json").exists()))
    return 0


def cmd_assemble(args: argparse.Namespace) -> int:
    config = load_config()
    try:
        bundle = assemble(Path(args.input), Path(args.work), Path(args.out), config)
    except SystemExit as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2
    print_summary(bundle, mode="assemble")
    return 0


def cmd_commit(args: argparse.Namespace) -> int:
    config = load_config()
    try:
        bundle = commit(Path(args.input), Path(args.work), Path(args.out), config, force=args.force)
    except SystemExit as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2
    print_summary(bundle, mode="commit")
    out = Path(args.out)
    print("result: %s" % (out / "result.json"))
    for name in ("report.md", "review.csv", "evidence.json", "contract_report.json", "audit.json"):
        if (out / name).exists():
            print("artifact: %s" % (out / name))
    if not bundle.get("wrote_result", False):
        print("NOTE: %s already existed and was NOT overwritten. New proposal bundle: %s + %s" % (
            out / "result.json", out / "result.proposed.json", out / "proposed"))
        print("Review it; re-run `commit --force` only if you intend to replace the existing result.json.")
    checks = bundle.get("checks", {})
    if checks.get("error_count", 0) > 0:
        print("CHECK ERRORS: fix judgements/overrides and re-run assemble + commit --force.")
        return 1
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    config = load_config()
    res = check(Path(args.input), Path(args.work), Path(args.out), config)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print("SiftRank check — pass=%s errors=%s warnings=%s" % (res.get("pass"), res.get("error_count", len(res.get("errors", []))), res.get("warning_count", len(res.get("warnings", [])))))
        ck = res.get("checks", {})
        if ck:
            for k, v in ck.items():
                print("  %-34s %s" % (k, v))
        for e in res.get("errors", []):
            print("ERROR: " + e)
        for w in res.get("warnings", []):
            print("WARN: " + w)
        if res.get("result_path"):
            print("result: " + str(res["result_path"]))
    return 0 if res.get("pass") else 1


def cmd_validate(args: argparse.Namespace) -> int:
    config = load_config()
    res = validate_direct(Path(args.input), Path(args.work), Path(args.out), config,
                          result_path=Path(args.result) if args.result else None)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print("SiftRank validate — pass=%s errors=%s warnings=%s" % (
            res.get("pass"), len(res.get("errors", [])), len(res.get("warnings", []))))
        print("case_id=%s; input_records=%s covered=%s; quotes verified=%s found=%s" % (
            res.get("case_id"), res.get("input_records"), res.get("covered_records"),
            (res.get("quotes") or {}).get("verified"), (res.get("quotes") or {}).get("found")))
        for e in res.get("errors", []):
            print("ERROR: " + e)
        for w in res.get("warnings", []):
            print("WARN: " + w)
        if res.get("result_path"):
            print("result: " + str(res["result_path"]))
        print("report: %s" % (Path(args.work) / "direct_validate.json"))
    return 0 if res.get("pass") else 1


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="screen.py", description="SiftRank — evidence-grounded literature screening and explainable ranking (%s)" % VERSION)
    parser.add_argument("--version", action="version", version="SiftRank " + VERSION)
    sub = parser.add_subparsers(dest="cmd")

    p = sub.add_parser("prepare", help="discover input shape, criteria, candidates, duplicates; write packet and intake")
    p.add_argument("--input", default=DEFAULT_INPUT)
    p.add_argument("--work", default=DEFAULT_WORK)
    p.add_argument("--out", default=DEFAULT_OUT)
    p.set_defaults(func=cmd_prepare)

    p = sub.add_parser("show", help="print one batch of candidates and a fill-in judgement skeleton")
    p.add_argument("--work", default=DEFAULT_WORK)
    p.add_argument("--batch", type=int, default=None)
    p.add_argument("--batch-size", type=int, default=None)
    p.add_argument("--records", default="")
    p.add_argument("--full", action="store_true")
    p.add_argument("--no-skeleton", action="store_true")
    p.set_defaults(func=cmd_show)

    p = sub.add_parser("status", help="show how many candidates already have judgement cards")
    p.add_argument("--work", default=DEFAULT_WORK)
    p.add_argument("--out", default=DEFAULT_OUT)
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("assemble", help="verify judgements, compute tiers/scores/ranking, bind contract; write work/proposed_result.json only")
    p.add_argument("--input", default=DEFAULT_INPUT)
    p.add_argument("--work", default=DEFAULT_WORK)
    p.add_argument("--out", default=DEFAULT_OUT)
    p.set_defaults(func=cmd_assemble)

    p = sub.add_parser("commit", help="write reviewed proposed result + report/review/evidence/audit to the output directory")
    p.add_argument("--input", default=DEFAULT_INPUT)
    p.add_argument("--work", default=DEFAULT_WORK)
    p.add_argument("--out", default=DEFAULT_OUT)
    p.add_argument("--force", action="store_true", help="replace an existing out/result.json")
    p.set_defaults(func=cmd_commit)

    p = sub.add_parser("check", help="independently re-check the committed result against input/contract/evidence")
    p.add_argument("--input", default=DEFAULT_INPUT)
    p.add_argument("--work", default=DEFAULT_WORK)
    p.add_argument("--out", default=DEFAULT_OUT)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("validate", help="loose input-grounded validation of a directly authored result.json (v1.4 focused path)")
    p.add_argument("--input", default=DEFAULT_INPUT)
    p.add_argument("--work", default=DEFAULT_WORK)
    p.add_argument("--out", default=DEFAULT_OUT)
    p.add_argument("--result", default="", help="optional explicit result.json path")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_validate)

    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
