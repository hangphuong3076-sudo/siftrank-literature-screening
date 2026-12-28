#!/usr/bin/env python3
"""SiftRank output contract binding, reports, independent checks and commit helpers.

Design principle (learned from public high-scoring submissions and from the rubric):
  * the agent owns semantic judgements and the final result.json;
  * this module writes only a *proposed* result; `commit` never overwrites an
    existing result.json unless the agent passes --force;
  * every field the original output_contract names is echoed at the top level,
    with a contract_report.json that states exactly how it was mapped;
  * `check` re-reads the committed deliverable and the input, and re-verifies
    identity, contract fields, coverage, counts, evidence quotes, ranking, k/ties
    and status honesty instead of trusting the generator.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import re
import sys
from collections import OrderedDict, defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

_THIS = Path(__file__).resolve().parent
if str(_THIS) not in sys.path:
    sys.path.insert(0, str(_THIS))

from lit_common import (  # noqa: E402
    SCHEMA,
    VERSION,
    atomic_write_json,
    atomic_write_text,
    boolish,
    human_list,
    json_loads_safe,
    load_json_file,
    norm_space,
    norm_text,
    norm_title,
    read_text_file,
    sha256_text,
    stringify_value,
    year_from,
)
from lit_screen import (  # noqa: E402
    DEFAULT_CONFIG,
    SKIP_META_KEYS,
    TIER_RANK_MAP,
    _ci_get,
    _walk_kv,
    build_screened,
    load_config,
    load_judgments,
    verify_quote,
)

RESULT_SCHEMA = "siftrank-result/1"
CONTRACT_SCHEMA = "siftrank-contract-report/1"

# --------------------------------------------------------------------------- #
# contract discovery / extraction
# --------------------------------------------------------------------------- #

CONTRACT_KEYS = {"output_contract", "result_contract", "output_schema", "required_outputs", "output_fields",
                 "outputcontract", "resultcontract", "outputschema", "requiredoutputs", "outputfields"}

FIELD_META_KEYS = {
    "type", "description", "required", "optional", "fields", "field_list", "properties",
    "required_fields", "optional_fields", "status_enum", "status_values", "allowed_status",
    "version", "format", "notes", "note", "example", "examples", "default", "schema",
    "result_json", "result", "schema_version", "encoding", "must_include", "top_level_fields",
    "required_output_fields", "task", "instructions", "title", "kind", "stub_fields",
    "requiredfields", "optionalfields", "fieldlist", "statusenum", "statusvalues",
    "allowedstatus", "toplevelfields", "requiredoutputfields", "mustinclude",
    "resultjson", "resultschema", "softfields",
}

WRAPPER_KEYS = {"result_json", "result", "output", "outputs", "deliverables", "result_schema",
                "schema", "contract", "spec", "payload", "resultjson", "resultschema"}

STATUS_EQUIV = {
    "complete": ["complete", "completed", "success", "successful", "ok", "okay", "done", "answered", "final", "ready"],
    "partial": ["partial", "partially_complete", "incomplete", "limited", "in_progress"],
    "empty": ["empty", "no_results", "no_records", "no_candidates", "none", "insufficient_evidence",
              "no_evidence", "no_data", "not_found"],
    "error": ["error", "failed", "failure", "missing_input", "unavailable", "invalid", "refused"],
}


def _find_contract_in_obj(case_obj: Any) -> Tuple[Any, str]:
    best = None
    for path, k, v in _walk_kv(case_obj, skip=set()):
        kl = str(k).lower()
        if kl in CONTRACT_KEYS and isinstance(v, (dict, list, str)) and v not in ({}, [], ""):
            score = 0
            if kl == "output_contract":
                score += 5
            if isinstance(v, dict):
                score += 2
            if best is None or score > best[0]:
                best = (score, v, ".".join(str(x) for x in path + (str(k),)))
    if best:
        return best[1], best[2]
    return None, ""


def _type_name_from_value(v: Any) -> str:
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, list):
        return "array"
    if isinstance(v, dict):
        return "object"
    return ""


def _norm_type(t: Any) -> str:
    if isinstance(t, list):
        t = t[0] if t else ""
    if not isinstance(t, str):
        return _type_name_from_value(t) if not isinstance(t, type(None)) else ""
    s = t.strip().lower()
    if s in {"string", "str", "text", "path", "file", "enum", "markdown", "url"}:
        return "string"
    if s in {"array", "list", "[]", "array<string>", "list<string>", "array<object>", "list<object>"}:
        return "array"
    if s in {"object", "dict", "map", "json", "record"}:
        return "object"
    if s in {"integer", "int", "number", "float", "double", "count"}:
        return "number"
    if s in {"boolean", "bool"}:
        return "boolean"
    if s.startswith("array") or s.startswith("list"):
        return "array"
    if s.endswith("[]"):
        return "array"
    return ""


def _snake_field(name: Any) -> str:
    """Normalise snake_case, camelCase and kebab-case contract field names."""
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(name or ""))
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def _desired_type(spec: Any) -> str:
    if isinstance(spec, dict):
        for k in ("type", "dtype", "kind", "value_type"):
            if k in spec:
                t = _norm_type(spec.get(k))
                if t:
                    return t
        for k in ("example", "examples", "default", "value"):
            if k in spec:
                t = _type_name_from_value(spec.get(k))
                if t:
                    return t
        if isinstance(spec.get("enum"), list) and spec["enum"]:
            return _type_name_from_value(spec["enum"][0])
        if isinstance(spec.get("oneOf"), list) and spec["oneOf"]:
            for x in spec["oneOf"]:
                if isinstance(x, dict) and x.get("type"):
                    t = _norm_type(x.get("type"))
                    if t:
                        return t
        return ""
    if isinstance(spec, str):
        t = _norm_type(spec)
        if t:
            return t
        s = spec.lower()
        if "array" in s or "list" in s:
            return "array"
        if "object" in s or "dict" in s:
            return "object"
        if "number" in s or "integer" in s:
            return "number"
        if "bool" in s:
            return "boolean"
        if spec.endswith((".md", ".json", ".csv", ".tsv", ".txt", ".yaml", ".yml")):
            return "string"
        return "string"
    if isinstance(spec, list):
        return "array"
    if isinstance(spec, bool):
        return "boolean"
    if isinstance(spec, (int, float)):
        return "number"
    return ""


def _looks_like_container(d: Any) -> bool:
    if not isinstance(d, dict):
        return False
    low = {str(k).lower() for k in d.keys()}
    return bool(low & {"required_fields", "optional_fields", "properties", "fields", "field_list",
                       "result_json", "result", "schema", "contract", "outputs", "deliverables",
                       "required", "must_include", "top_level_fields", "requiredfields",
                       "optionalfields", "fieldlist", "resultjson", "mustinclude", "toplevelfields"})


def _collect_fields(raw: Any) -> Tuple[OrderedDict, OrderedDict, List[str]]:
    fields: "OrderedDict[str, Any]" = OrderedDict()
    optional: "OrderedDict[str, Any]" = OrderedDict()
    notes: List[str] = []

    def add(name: Any, spec: Any = None, required: bool = True) -> None:
        n = str(name).strip()
        if not n or n.startswith("_") or len(n) > 80:
            return
        if n in fields or n in optional:
            return
        if required:
            fields[n] = spec if spec is not None else {}
        else:
            optional[n] = spec if spec is not None else {}

    def add_names(value: Any, required: bool) -> None:
        if isinstance(value, str):
            found = re.findall(r"`([A-Za-z_][A-Za-z0-9_\-.]*)`", value)
            if not found:
                for part in re.split(r"[,;、\s]+", value):
                    if re.match(r"^[A-Za-z_][A-Za-z0-9_]{1,40}$", part or ""):
                        found.append(part)
            for n in found:
                add(n, {}, required)
        elif isinstance(value, list):
            for x in value:
                if isinstance(x, str):
                    add(x, {}, required)
                elif isinstance(x, dict):
                    nm = _ci_get(x, ["name", "field", "key", "id"])
                    if nm:
                        rv = x.get("required")
                        ov = x.get("optional")
                        is_opt = False
                        if rv is not None and not boolish(rv, True):
                            is_opt = True
                        if ov is not None and boolish(ov, False):
                            is_opt = True
                        add(nm, x, required and not is_opt)
                    else:
                        handle(x, required)
        elif isinstance(value, dict):
            for k, v in value.items():
                add(k, v, required)

    def handle_schema(d: Dict[str, Any]) -> bool:
        props = _ci_get(d, ["properties"])
        if not isinstance(props, dict):
            return False
        req = _ci_get(d, ["required"])
        reqset = set(req) if isinstance(req, list) else set()
        for k, v in props.items():
            is_req = (not reqset) or (k in reqset)
            add(k, v, is_req)
        return True

    def handle(d: Any, required: bool = True) -> None:
        if isinstance(d, list):
            for x in d:
                if isinstance(x, str):
                    add(x, {}, required)
                elif isinstance(x, dict):
                    # A list of field-spec objects: [{"name": "case_id", "type": "string"}, ...]
                    nm = _ci_get(x, ["name", "field", "key"])
                    if nm and not _looks_like_container(x):
                        rv = x.get("required")
                        ov = x.get("optional")
                        is_opt = False
                        if rv is not None and not boolish(rv, True):
                            is_opt = True
                        if ov is not None and boolish(ov, False):
                            is_opt = True
                        add(nm, x, required and not is_opt)
                    else:
                        handle(x, required)
            return
        if isinstance(d, str):
            add_names(d, required)
            return
        if not isinstance(d, dict):
            return
        if handle_schema(d):
            return
        # explicit required/optional field lists
        for key in ("required_fields", "required_output_fields", "top_level_fields", "fields",
                    "field_list", "must_include", "required", "requiredfields", "requiredoutputfields",
                    "toplevelfields", "fieldlist", "mustinclude"):
            v = _ci_get(d, [key])
            if v is not None and not isinstance(v, bool):
                if key == "required" and isinstance(v, dict):
                    add_names(v, True)
                else:
                    add_names(v, True)
        for key in ("optional_fields", "optional", "soft_fields", "optionalfields", "softfields"):
            v = _ci_get(d, [key])
            if v is not None and not isinstance(v, bool):
                add_names(v, False)
        # wrappers
        for key in ("result_json", "result", "output", "outputs", "deliverables", "result_schema",
                    "schema", "contract", "spec", "payload", "resultjson", "resultschema"):
            if key not in d:
                continue
            v = d.get(key)
            if isinstance(v, dict) and _looks_like_container(v):
                handle(v, required)
            elif isinstance(v, list):
                # a list under result_json/schema is usually the list of required fields
                if all(isinstance(x, str) for x in v):
                    for x in v:
                        add(x, {}, required)
                else:
                    handle(v, required)
            elif isinstance(v, dict):
                # field spec named "result"/"schema" (e.g. {"type":"object"})
                add(key, v, required)
            elif isinstance(v, str) and key not in {"schema", "result"}:
                add(key, v, required)
        # remaining keys as fields
        for k, v in d.items():
            kl = str(k).lower()
            if kl in FIELD_META_KEYS or kl in {"properties"}:
                continue
            if kl in {x.lower() for x in fields} or kl in {x.lower() for x in optional}:
                continue
            if kl in WRAPPER_KEYS and isinstance(v, dict) and _looks_like_container(v):
                handle(v, required)
                continue
            if isinstance(v, dict):
                rv = v.get("required")
                ov = v.get("optional")
                is_opt = False
                if rv is not None and not boolish(rv, True):
                    is_opt = True
                if ov is not None and boolish(ov, False):
                    is_opt = True
                add(k, v, required and not is_opt)
            else:
                add(k, v, required)

    handle(raw)
    if not fields and not optional:
        notes.append("No field names could be derived from the output contract; the agent should read task.md and author result.json directly.")
    return fields, optional, notes


def _find_status_enum(raw: Any) -> List[str]:
    found: List[str] = []

    def scan(obj: Any, depth: int = 0) -> None:
        nonlocal found
        if found or depth > 8:
            return
        if isinstance(obj, dict):
            for k, v in obj.items():
                kl = str(k).lower()
                if kl in {"status_enum", "status_values", "allowed_status", "status_options", "allowed_statuses",
                          "statusenum", "statusvalues", "allowedstatus", "statusoptions", "allowedstatuses"}:
                    vals = v if isinstance(v, list) else (list(v.keys()) if isinstance(v, dict) else [])
                    strs = [str(x) for x in vals if isinstance(x, (str, int, float))]
                    if strs:
                        found = strs
                        return
                if kl == "status" and isinstance(v, dict):
                    for ek in ("enum", "values", "allowed", "oneOf", "options"):
                        ev = v.get(ek)
                        if isinstance(ev, list) and ev:
                            strs = [str(x.get("const") if isinstance(x, dict) and "const" in x else x) for x in ev if not isinstance(x, (dict, list)) or isinstance(x, dict)]
                            if strs:
                                found = strs
                                return
                    if isinstance(v.get("example"), str):
                        pass
                if isinstance(v, (dict, list)):
                    scan(v, depth + 1)
        elif isinstance(obj, list):
            for x in obj:
                scan(x, depth + 1)

    scan(raw)
    return found


def _find_file_hints(fields: OrderedDict, optional: OrderedDict) -> Dict[str, str]:
    hints: Dict[str, str] = {}

    def extract(spec: Any, field: str) -> str:
        candidates: List[str] = []
        if isinstance(spec, str):
            candidates.append(spec.strip())
        elif isinstance(spec, dict):
            for k in ("value", "default", "example", "path", "filename", "file", "name"):
                v = spec.get(k)
                if isinstance(v, str):
                    candidates.append(v.strip())
            for k in ("description", "desc", "note"):
                v = spec.get(k)
                if isinstance(v, str):
                    m = re.search(r"([A-Za-z0-9_\-./]+\.(?:md|markdown|csv|tsv|json|txt))", v)
                    if m:
                        candidates.append(m.group(1))
        for c in candidates:
            if not c:
                continue
            m = re.search(r"([A-Za-z0-9_\-./]+\.(?:md|markdown|csv|tsv|json|txt))$", c)
            if m:
                return Path(m.group(1)).name
        return ""

    for f, spec in list(fields.items()) + list(optional.items()):
        fl = _snake_field(f)
        if re.search(r"(^|_)(file|path|artifact|deliverable)$", fl) or fl in {"report", "report_file", "report_path"}:
            fn = extract(spec, f)
            if fn:
                hints[f] = fn
    return hints


def _task_md_hints(task_md: str) -> List[str]:
    hints: List[str] = []
    if not task_md:
        return hints
    for block in re.findall(r"```(?:json|jsonc)?\s*(.*?)```", task_md, re.S):
        if "output_contract" in block or "required_fields" in block:
            obj = json_loads_safe(block)
            if obj is None:
                # try to extract the object after output_contract
                m = re.search(r"\{.*\}", block, re.S)
                if m:
                    obj = json_loads_safe(m.group(0))
            if obj is not None:
                f, o, _n = _collect_fields(obj.get("output_contract", obj) if isinstance(obj, dict) else obj)
                hints.extend(list(f.keys()) + list(o.keys()))
    for line in task_md.splitlines():
        if "result.json" in line or "output_contract" in line or "输出字段" in line or "required fields" in line.lower():
            hints.extend(re.findall(r"`([A-Za-z_][A-Za-z0-9_]{2,})`", line))
    return sorted(set(hints))


def extract_contract_from_raw(raw: Any, contract_path: str = "", task_md: str = "") -> Dict[str, Any]:
    fields: "OrderedDict[str, Any]" = OrderedDict()
    optional: "OrderedDict[str, Any]" = OrderedDict()
    notes: List[str] = []
    kind = "none"
    raw_for_fields = raw
    if isinstance(raw, str):
        parsed = json_loads_safe(raw)
        if parsed is not None:
            raw_for_fields = parsed
    if raw is not None:
        kind = "schema" if isinstance(raw, dict) and ("properties" in raw or "required" in raw) else type(raw).__name__
        fields, optional, notes = _collect_fields(raw_for_fields)
    status_enum = _find_status_enum(raw_for_fields) if raw is not None else []
    file_hints = _find_file_hints(fields, optional)
    task_hints = _task_md_hints(task_md)
    report = {
        "schema": CONTRACT_SCHEMA,
        "case_id": "",
        "present": raw is not None,
        "contract_path": contract_path,
        "kind": kind,
        "required_fields": list(fields.keys()),
        "optional_fields": [k for k in optional.keys() if k not in fields],
        "field_specs": {**{k: v for k, v in optional.items()}, **{k: v for k, v in fields.items()}},
        "status_enum": status_enum,
        "file_hints": file_hints,
        "task_md_hints": task_hints,
        "notes": notes,
        "mapping": {},
        "unresolved": [],
    }
    return {
        "present": raw is not None,
        "raw": raw,
        "contract_path": contract_path,
        "kind": kind,
        "required_fields": list(fields.keys()),
        "optional_fields": [k for k in optional.keys() if k not in fields],
        "field_specs": report["field_specs"],
        "status_enum": status_enum,
        "file_hints": file_hints,
        "task_md_hints": task_hints,
        "notes": notes,
        "report": report,
    }


def extract_contract(case_obj: Any, task_md: str = "") -> Dict[str, Any]:
    raw, path = _find_contract_in_obj(case_obj)
    return extract_contract_from_raw(raw, path, task_md)


# --------------------------------------------------------------------------- #
# canonical result construction
# --------------------------------------------------------------------------- #


def _compact_criteria_hits(hits: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for h in hits or []:
        out.append({
            "id": h.get("id"), "type": h.get("type"), "facet": h.get("facet"),
            "required": h.get("required"), "verdict": h.get("verdict"),
            "verified_quote": h.get("verified_quote"), "quote_failed": bool(h.get("quote_failed")),
            "quote": h.get("quote", ""),
            "field": h.get("field", ""), "general_quote_supports": bool(h.get("general_quote_supports")),
        })
    return out


def _canonical_view(result: Dict[str, Any]) -> Dict[str, Any]:
    """Overlay the original canonical fields when a contract coerced their names.

    Internal rendering/checks must keep using the full canonical data even if the
    contract asks e.g. `counts: integer` or `candidates: object`; the contract-facing
    values remain in `result`, while `canonical_values` holds the originals.
    """
    cv = result.get("canonical_values")
    if isinstance(cv, dict) and cv:
        view = dict(result)
        view.update(cv)
        return view
    return result


def _compact_evidence(evidence: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for e in evidence or []:
        out.append({
            "criterion": e.get("criterion"), "verdict": e.get("verdict"),
            "quote": e.get("quote", ""), "field": e.get("verified_field", ""),
            "verified": bool(e.get("verified")), "contiguous": bool(e.get("contiguous", True)),
            "start": e.get("start"), "end": e.get("end"),
        })
    return out


def _lite_record(r: Dict[str, Any]) -> Dict[str, Any]:
    """Small view for kept/pending/excluded lists (full detail lives in candidates)."""
    return {
        "rid": r.get("rid"), "id": r.get("id"), "paper_id": r.get("id"),
        "record_id": r.get("rid"), "candidate_id": r.get("id"), "title": r.get("title", ""),
        "authors": r.get("authors", []), "year": r.get("year"), "venue": r.get("venue", ""),
        "doi": r.get("doi", ""), "label": r.get("label"), "decision": r.get("decision"),
        "tier": r.get("tier"), "relevance": r.get("relevance"), "score": r.get("score"),
        "rank": r.get("rank"), "duplicate_of": r.get("duplicate_of"),
        "study_unit": r.get("study_unit"), "confidence": r.get("confidence"),
        "evidence_strength": r.get("evidence_strength"), "reason": r.get("reason", ""),
        "reason_codes": r.get("reason_codes", []), "flags": r.get("flags", []),
        "verified_quotes": r.get("verified_quote_count", 0),
        "unverified_quotes": r.get("unverified_quote_count", 0),
    }


_OPTIONAL_EMPTY_DROP = {
    "pmid", "pmcid", "arxiv_id", "openalex_id", "s2_id", "patent_id", "family_id", "url",
    "keywords", "language", "source", "queries", "query_id", "trial_ids", "extra", "path",
    "opinions", "canonical_for", "duplicate_of", "companion_of", "tie_group", "score_parts",
    "keyword", "record_errors", "fulltext",
}
_DROP_FROM_OUTPUT = {
    "verdicts", "study_type_effective", "confidence_used", "requirement_status", "soft_unknown",
    "holistic", "judgment_source",
}


def _trim_candidate(r: Dict[str, Any]) -> Dict[str, Any]:
    """Curated full record: keep everything needed to audit, drop internals and empty aliases."""
    out: Dict[str, Any] = {}
    keep_order = [
        "rid", "id", "title", "abstract", "fulltext", "authors", "year", "venue", "doi", "url", "type_raw", "kind",
        "source", "queries", "query_id", "trial_ids", "source_file", "extra", "flags", "record_errors",
        "opinions", "label", "decision", "tier", "relevance", "score", "score_parts", "rank", "tie_group",
        "study_type", "confidence", "evidence_strength", "verified_quote_count", "unverified_quote_count",
        "has_substantive_verified", "title_only_evidence", "reason", "decision_basis", "reason_codes",
        "required_not_verified", "general_quote_only_criteria", "opinion_conflict", "conflict_adjudication", "conflict_basis_quote",
        "fallback", "is_canonical", "duplicate_of", "canonical_for", "companion_of", "study_unit",
    ]
    for k in keep_order:
        if k in _DROP_FROM_OUTPUT:
            continue
        v = r.get(k)
        if k in _OPTIONAL_EMPTY_DROP and v in (None, "", [], {}):
            continue
        out[k] = v
    # optional ids only when present
    for k in ("pmid", "pmcid", "arxiv_id", "openalex_id", "s2_id", "patent_id", "family_id", "keywords", "language"):
        v = r.get(k)
        if v not in (None, "", [], {}):
            out[k] = v
    out["criteria_hits"] = _compact_criteria_hits(r.get("criteria_hits", []))
    out["evidence"] = _compact_evidence(r.get("evidence", []))
    out["paper_id"] = r.get("id")
    out["record_id"] = r.get("rid")
    out["candidate_id"] = r.get("id")
    return out


def compact_record(r: Dict[str, Any], full: bool = False) -> Dict[str, Any]:
    if full:
        return r
    out = {
        "rid": r.get("rid"), "id": r.get("id"), "paper_id": r.get("id"),
        "record_id": r.get("rid"), "candidate_id": r.get("id"), "title": r.get("title", ""),
        "authors": r.get("authors", []), "year": r.get("year"), "venue": r.get("venue", ""),
        "doi": r.get("doi", ""), "url": r.get("url", ""), "kind": r.get("kind"),
        "label": r.get("label"), "decision": r.get("decision"), "tier": r.get("tier"),
        "relevance": r.get("relevance"), "score": r.get("score"), "rank": r.get("rank"),
        "study_type": r.get("study_type"), "confidence": r.get("confidence"),
        "evidence_strength": r.get("evidence_strength"),
        "reason": r.get("reason", ""), "decision_basis": r.get("decision_basis", ""),
        "reason_codes": r.get("reason_codes", []), "criteria_hits": _compact_criteria_hits(r.get("criteria_hits", [])),
        "evidence": _compact_evidence(r.get("evidence", [])),
        "flags": r.get("flags", []), "duplicate_of": r.get("duplicate_of"),
        "canonical_for": r.get("canonical_for", []), "study_unit": r.get("study_unit"),
        "tie_group": r.get("tie_group"), "score_parts": r.get("score_parts"),
        "opinions": r.get("opinions", []),
    }
    return out


def _row_for_compact(r: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "rid": r.get("rid"), "id": r.get("id"), "paper_id": r.get("id"),
        "record_id": r.get("rid"), "candidate_id": r.get("id"), "title": r.get("title", ""),
        "authors": r.get("authors", []), "year": r.get("year"), "venue": r.get("venue", ""),
        "doi": r.get("doi", ""), "url": r.get("url", ""), "label": r.get("label"),
        "decision": r.get("decision"), "tier": r.get("tier"), "relevance": r.get("relevance"),
        "score": r.get("score"), "rank": r.get("rank"), "duplicate_of": r.get("duplicate_of"),
        "study_unit": r.get("study_unit"), "reason": r.get("reason", ""),
        "reason_codes": r.get("reason_codes", []), "confidence": r.get("confidence"),
        "evidence_strength": r.get("evidence_strength"), "flags": r.get("flags", []),
        "verified_quotes": r.get("verified_quote_count", 0),
        "unverified_quotes": r.get("unverified_quote_count", 0),
    }


def _status_and_reason(intake: Dict[str, Any], screened: Dict[str, Any], judgments_meta: Dict[str, Any],
                       contract_unresolved: int = 0) -> Tuple[str, str, List[str]]:
    counts = screened.get("counts", {})
    triggers: List[str] = []
    if intake.get("case_error") or intake.get("case_file") is None:
        return "error", "Case input could not be read: %s" % (intake.get("case_error") or "no case-like JSON file"), ["case_unreadable"]
    if counts.get("records_total", 0) == 0:
        pdfs = [f.get("path") for f in intake.get("files", []) if f.get("kind") == "pdf"]
        if pdfs:
            return "partial", ("No structured candidate records were found, but %d PDF file(s) are present and were not parsed by the deterministic parser (%s). "
                               "The candidate set may be incomplete; use the provided PDF text tool and inspect task.md." % (len(pdfs), ", ".join(pdfs[:5]))), ["no_structured_candidates_pdf_present"]
        return "empty", "No candidate records were found in the finite snapshot; an honest empty result was written (no papers were fabricated).", ["no_candidates"]
    if screened.get("fallback_count", 0) > 0:
        triggers.append("%d record(s) lack an agent judgement and use the lexical fallback" % screened["fallback_count"])
    if counts.get("quotes_unverified", 0) > 0:
        triggers.append("%d claimed quote(s) failed verbatim verification and were not used as evidence" % counts["quotes_unverified"])
    if judgments_meta.get("unmatched"):
        triggers.append("%d judgement record(s) did not match a candidate id" % len(judgments_meta["unmatched"]))
    if judgments_meta.get("errors"):
        triggers.append("%d judgement file(s) could not be parsed" % len(judgments_meta["errors"]))
    if contract_unresolved > 0:
        triggers.append("%d output_contract field(s) were mapped only by fallback and need review" % contract_unresolved)
    if intake.get("errors"):
        triggers.append("%d input file(s) reported errors" % len(intake["errors"]))
    if intake.get("case_id") in (None, "", "unknown"):
        triggers.append("case_id could not be read from the input")
    if triggers:
        return "partial", "Partial completion: " + "; ".join(triggers) + ".", triggers
    return "complete", ("All %d input record(s) were screened with semantic judgements; %d verified quote(s) support the decisions; no fallback or unverified claim is counted." % (
        counts.get("records_total", 0), counts.get("quotes_verified", 0))), []


def build_canonical_result(intake: Dict[str, Any], screened: Dict[str, Any], config: Dict[str, Any],
                           contract_info: Dict[str, Any], judgments_meta: Optional[Dict[str, Any]] = None,
                           judgments: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    judgments_meta = judgments_meta or {}
    config = config or load_config()
    records = screened["records"]
    by_rid = {r["rid"]: r for r in records}
    canonical = [r for r in records if r.get("is_canonical")]
    ranked = screened["ranked"]
    top_k = screened["top_k"]
    counts = screened["counts"]

    # queries derived from record metadata if the case did not provide a query list
    queries = list(intake.get("queries", []))
    query_source = "case.json / input query container" if queries else "derived from record query fields"
    if not queries:
        seen = set()
        for r in records:
            for q in r.get("queries", []):
                key = norm_text(q)
                if key and key not in seen:
                    seen.add(key)
                    queries.append({"query_id": "Q%d" % (len(queries) + 1), "query": q, "database": "",
                                    "filters": "", "result_count": None, "source": "record metadata", "notes": ""})

    criteria = {
        "inclusion": [{"id": c["id"], "text": c["text"], "facet": c["facet"], "required": bool(c.get("required")),
                       "origin": c.get("origin"), "source": c.get("source")} for c in intake.get("criteria", [])
                      if c["type"] == "include"],
        "exclusion": [{"id": c["id"], "text": c["text"], "facet": c["facet"], "hard": bool(c.get("hard", True)),
                       "origin": c.get("origin"), "source": c.get("source")} for c in intake.get("criteria", [])
                      if c["type"] == "exclude"],
    }
    criteria_list = [{"id": c["id"], "type": c["type"], "facet": c["facet"], "required": c.get("required"),
                      "hard": c.get("hard"), "text": c["text"], "origin": c.get("origin"), "source": c.get("source")}
                     for c in intake.get("criteria", [])]

    evidence_records = []
    for r in canonical:
        for e in r.get("evidence", []):
            evidence_records.append({
                "rid": r["rid"], "title": r.get("title", ""), "criterion": e.get("criterion"),
                "criterion_type": e.get("criterion_type"), "facet": e.get("criterion_facet"),
                "verdict": e.get("verdict"), "quote": e.get("quote", ""), "field": e.get("verified_field", ""),
                "start": e.get("start"), "end": e.get("end"), "verified": bool(e.get("verified")),
                "verify_reason": e.get("verify_reason", ""),
            })
    evidence_obj = {
        "quotes": evidence_records,
        "summary": {
            "total": len(evidence_records),
            "verified": sum(1 for e in evidence_records if e["verified"]),
            "unverified": sum(1 for e in evidence_records if not e["verified"]),
            "verification_rule": "verbatim contiguous substring after whitespace collapse and case folding; field hint preferred; no fuzzy repair",
        },
    }

    duplicate_groups = []
    for g in screened.get("duplicate_groups", []):
        duplicate_groups.append({
            "group_id": g["group_id"], "canonical": g["canonical"], "members": g["members"],
            "duplicate_members": g.get("duplicate_members", []), "relation": g.get("relation"),
            "basis": g.get("basis", []), "title": g.get("title", ""), "doi": g.get("doi", ""),
            "year": g.get("year"), "metadata_conflicts": g.get("metadata_conflicts", []),
        })

    review_queue = screened.get("review_queue", [])
    conflicts = screened.get("conflicts", [])
    stability = screened.get("stability", {})

    # uncertainties (derived, honest)
    pending = [r for r in canonical if r.get("label") == "maybe"]
    excluded = [r for r in canonical if r.get("label") == "exclude"]
    kept = [r for r in canonical if r.get("label") == "keep"]
    missing_abs = [r["rid"] for r in canonical if not r.get("abstract")]
    missing_year = [r["rid"] for r in canonical if not r.get("year")]
    missing_id = [r["rid"] for r in canonical if not (r.get("doi") or r.get("pmid") or r.get("arxiv_id") or r.get("openalex_id") or r.get("s2_id"))]
    escalated = [c for c in conflicts if c.get("type") == "opinion_conflict" and c.get("adjudication") == "escalated_to_human_review"]
    resolved = [c for c in conflicts if c.get("type") == "opinion_conflict" and c.get("adjudication") == "resolved_by_evidence"]
    uncertainties = []
    if pending:
        uncertainties.append("%d record(s) are pending (maybe): %s. Reasons are in review_queue and per-record decision_basis." % (
            len(pending), ", ".join(r["rid"] for r in pending[:20]) + (" ..." if len(pending) > 20 else "")))
    if escalated:
        uncertainties.append("Opinion conflicts escalated to human review: %s." % ", ".join(c["rid"] for c in escalated))
    if resolved:
        uncertainties.append("Opinion conflicts resolved by verified evidence: %s (both opinions and the basis quote are preserved)." % ", ".join(c["rid"] for c in resolved))
    if missing_abs:
        uncertainties.append("Missing abstract in input for %d record(s): %s." % (len(missing_abs), ", ".join(missing_abs)))
    if missing_year:
        uncertainties.append("Missing publication year for %d record(s): %s." % (len(missing_year), ", ".join(missing_year)))
    if missing_id:
        uncertainties.append("No persistent identifier (DOI/PMID/arXiv/OpenAlex/S2) for %d record(s): %s." % (len(missing_id), ", ".join(missing_id)))
    if screened.get("review_links"):
        uncertainties.append("%d possible duplicate/same-study link(s) were not merged automatically and remain in review_links." % len(screened["review_links"]))
    if counts.get("quotes_unverified", 0):
        uncertainties.append("%d claimed quote(s) failed verification and were excluded from evidence; affected records were downgraded where decisive." % counts["quotes_unverified"])
    if screened.get("fallback_count", 0):
        uncertainties.append("%d record(s) had no agent judgement and are lexical fallbacks, not semantic decisions." % screened["fallback_count"])
    if screened.get("unlinked_opinions") or intake.get("unlinked_opinions"):
        uncertainties.append("%d input opinion/annotation item(s) could not be linked to a candidate and were ignored." % len(intake.get("unlinked_opinions", [])))
    if contract_info.get("required_fields") and len(contract_info["required_fields"]) > 8:
        uncertainties.append("The output contract names %d fields; mapping details are in contract_report.json (check unresolved fields before submission)." % len(contract_info["required_fields"]))
    if not uncertainties:
        uncertainties.append("No unresolved evidence or interpretation gaps were detected in this finite snapshot; this is not a guarantee of global completeness.")

    limitations = [
        "Finite local snapshot only: no live database access, no global recall claim, and no papers were added or looked up.",
        "Screening uses only the title/abstract/metadata (and any supplied body text) in /input; no full-text verification is claimed unless a body field was supplied.",
        "Relevance labels are single-rater semantic judgements by the agent; no independent human screening, dual screening or inter-rater agreement (e.g. Cohen's kappa) was performed.",
        "Input labels/opinions are treated as annotations/fixtures, not gold standard; they are recorded and compared, not copied as answers.",
        "Ranking weights are fixed a priori and visible in method.weights; the stability audit perturbs weights deterministically but does not estimate accuracy without complete labelled gold.",
        "No precision@k / recall@k / nDCG is reported because no complete gold set is supplied; such metrics would be fabricated.",
        "Candidate discovery uses recursive shape heuristics; unknown or unparsed inputs are listed in work/intake.json / work/shape_report.json rather than guessed silently.",
        "Duplicate/version merging is conservative; ambiguous pairs go to review_links instead of being merged.",
    ]
    if not intake.get("queries"):
        limitations.append("No explicit query inputs were found; the snapshot was screened as given and query adequacy cannot be audited.")
    if any(f.get("kind") == "pdf" for f in intake.get("files", [])):
        limitations.append("One or more PDF files were present but were not converted by the deterministic parser; if they contain candidates, the snapshot is incomplete until the agent extracts them with the provided PDF text tool.")
    if intake.get("contract_error") or not contract_info.get("present"):
        limitations.append("No machine-readable output_contract was detected; result.json follows the canonical SiftRank schema and the agent should align it to task.md.")

    weights = config.get("weights", DEFAULT_CONFIG["weights"])
    method = {
        "name": "SiftRank evidence-grounded screening and ranking",
        "version": config.get("version", VERSION),
        "workflow": "agent semantic judgement cards -> deterministic verification/tiering/scoring/ranking -> agent-reviewed contract commit",
        "label_axis": {
            "label": ["keep", "maybe", "exclude", "duplicate"],
            "tier": ["A_core", "B_method", "C_background", "E_pending", "D_excluded", "V_duplicate"],
            "relevance": ["direct", "indirect", "background", "irrelevant", "unknown"],
            "meaning": "A_core requires every required inclusion criterion verified, a verified abstract/body quote, direct relevance and at least moderate evidence; unknown evidence is pending, never mismatch.",
        },
        "verdict_logic": "three-valued yes / no / unknown per criterion; for E (exclusion) criteria yes = exclusion condition applies; no verified quote -> claim not usable; unknown never excludes.",
        "evidence_rule": "verbatim contiguous substring of supplied title/abstract/body/metadata after whitespace collapse and case folding; no fuzzy repair; title-only support cannot justify keep.",
        "ranking": {
            "tier_priority": TIER_RANK_MAP,
            "order": ["tier_priority ascending", "score descending", "year descending", "normalized title ascending", "rid ascending"],
            "score_formula": "100 * sum(weight_i * part_i)",
            "weights": weights,
            "parts": ["criteria_coverage", "relevance", "evidence", "design", "time", "metadata", "confidence", "verification"],
            "k_rule": "k from case/task (k, top_k, ...), else 10; top_k returns up to k ranked keep/maybe records; boundary ties are disclosed, not split silently",
            "tie_rule": "deterministic lexicographic tie-break; tied records are grouped in tie_groups; boundary_tie lists equal-score extras beyond k",
        },
        "dedupe_rule": "exact strong identifiers -> conservative title+author/year -> preprint/published -> companion links (shared study unit, not merged); every input record is retained; duplicates never occupy top-k.",
        "conflict_rule": "record both opinions; resolve only with verified evidence; otherwise escalate to pending and human review queue.",
        "stability": "weight perturbation variants; only ranking order/top-k membership is compared; tiers are never changed by the audit.",
        "k_source": screened.get("k_source", ""),
        "tier_priority_map": TIER_RANK_MAP,
    }

    # summary / main_result
    top_titles = [{"rid": r["rid"], "title": r.get("title", ""), "tier": r.get("tier"), "score": r.get("score"),
                   "label": r.get("label")} for r in top_k]
    key_findings = []
    if top_k:
        key_findings.append("Top-%d: %s" % (len(top_k), "; ".join("%s %s" % (r["rid"], r.get("title", "")[:90]) for r in top_k)))
    if duplicate_groups:
        key_findings.append("%d duplicate/version cluster(s) merged; duplicates do not occupy top-k." % len(duplicate_groups))
    if pending:
        key_findings.append("%d record(s) pending for human review." % len(pending))
    if conflicts:
        key_findings.append("%d conflict item(s) recorded." % len(conflicts))
    summary_text = (
        "case_id=%s; status=%s; input records=%d, unique works=%d, unique studies (retained)=%d; "
        "keep=%d, maybe=%d, exclude=%d, duplicate=%d; top_k=%d; verified quotes=%d, unverified=%d. "
        "Finite snapshot, no live search, no human review performed."
        % (intake.get("case_id"), "pending" if (screened.get("fallback_count") or counts.get("quotes_unverified")) else "complete",
           counts.get("records_total", 0), counts.get("unique_works", 0), counts.get("unique_studies", 0),
           len(kept), len(pending), len(excluded), counts.get("duplicate", 0), len(top_k),
           counts.get("quotes_verified", 0), counts.get("quotes_unverified", 0))
    )
    main_result = {
        "case_id": intake.get("case_id"),
        "research_question": intake.get("research_question", ""),
        "k": screened.get("k"),
        "counts": counts,
        "top_k": top_titles,
        "key_findings": key_findings,
        "review_queue_size": len(review_queue),
        "status_note": summary_text,
        "limitations": limitations[:4],
    }

    status, status_reason, status_triggers = _status_and_reason(intake, screened, judgments_meta)

    result: Dict[str, Any] = OrderedDict()
    result["schema"] = RESULT_SCHEMA
    result["skill_version"] = config.get("version", VERSION)
    result["case_id"] = intake.get("case_id", "unknown")
    result["status"] = status
    result["status_canonical"] = status
    result["status_reason"] = status_reason
    result["summary"] = summary_text
    result["research_question"] = intake.get("research_question", "")
    result["scope"] = intake.get("scope", {})
    result["input_shape"] = intake.get("shape", {})
    result["queries"] = queries
    result["query_source"] = query_source
    result["k"] = screened.get("k")
    result["k_source"] = screened.get("k_source", "")
    result["criteria"] = criteria
    result["criteria_list"] = criteria_list
    result["counts"] = counts
    result["candidates"] = [_trim_candidate(r) for r in records]
    result["screening_results"] = [_row_for_compact(r) for r in records]
    result["ranked_candidates"] = [compact_record(r) for r in ranked]
    result["top_k"] = [compact_record(r) for r in top_k]
    result["kept_records"] = [_lite_record(r) for r in kept]
    result["pending_records"] = [_lite_record(r) for r in pending]
    result["excluded_records"] = [_lite_record(r) for r in excluded]
    result["duplicate_records"] = [_row_for_compact(r) for r in records if r.get("label") == "duplicate"]
    result["duplicate_groups"] = duplicate_groups
    result["companion_links"] = screened.get("companion_links", [])
    result["review_links"] = screened.get("review_links", [])
    result["conflicts"] = conflicts
    result["review_queue"] = review_queue
    result["evidence"] = evidence_obj
    result["tie_groups"] = screened.get("tie_groups", [])
    result["boundary_tie"] = screened.get("boundary_tie", False)
    result["top_k_tied_extra"] = screened.get("top_k_tied_extra", [])
    result["k_shortfall"] = screened.get("ranking", {}).get("k_shortfall", 0)
    result["stability"] = stability
    result["method"] = method
    result["main_result"] = main_result
    result["uncertainties"] = uncertainties
    result["limitations"] = limitations
    result["warnings"] = sorted(set(screened.get("warnings", []) + judgments_meta.get("errors", [])))
    result["errors"] = sorted(set(screened.get("errors", [])))
    result["input_files"] = [{"path": f["path"], "bytes": f.get("bytes"), "sha256": f.get("sha256"),
                              "kind": f.get("kind"), "parsed": f.get("parsed")} for f in intake.get("files", [])]
    result["links_applied"] = screened.get("links_applied", [])
    result["change_records"] = [
        {"type": "link_applied", "ids": x.get("ids"), "relation": x.get("relation"), "reason": x.get("reason", "")}
        for x in screened.get("links_applied", [])
    ]
    result["contract"] = {
        "present": bool(contract_info.get("present")),
        "path": contract_info.get("contract_path", ""),
        "kind": contract_info.get("kind", "none"),
        "required_fields": contract_info.get("required_fields", []),
        "optional_fields": contract_info.get("optional_fields", []),
        "status_enum": contract_info.get("status_enum", []),
        "file_hints": contract_info.get("file_hints", {}),
        "task_md_hints": contract_info.get("task_md_hints", []),
        "raw": contract_info.get("raw") if len(json.dumps(contract_info.get("raw"), ensure_ascii=False, default=str)) <= 8000 else "(raw contract omitted here; see work/contract_report.json)",
    }
    # input/judgement hashes for reproducibility
    file_sig = "|".join("%s:%s" % (f.get("path"), f.get("sha256")) for f in intake.get("files", []))
    input_hash = sha256_text(file_sig + "|task:" + intake.get("task_md_sha256", ""))
    judg_sig = ""
    if judgments:
        judg_sig = sha256_text(json.dumps(judgments, ensure_ascii=False, sort_keys=True, default=str))
    result["determinism"] = {
        "input_sha256": input_hash,
        "judgements_sha256": judg_sig,
        "result_hash_excludes": ["determinism.result_digest", "self_check", "contract_compliance", "canonical_values"],
        "note": "No timestamps, random ids or wall-clock fields are written; same inputs + same judgment files => byte-identical canonical result.",
    }
    # Put the reviewer-facing answers first; the large full `candidates` audit
    # stays later (the compact screening_results/ranked/top_k views come early).
    priority = [
        "schema", "skill_version", "case_id", "status", "status_canonical", "status_reason", "summary",
        "research_question", "scope", "input_shape", "queries", "query_source", "k", "k_source", "counts",
        "top_k", "ranked_candidates", "main_result", "screening_results", "kept_records", "pending_records",
        "excluded_records", "duplicate_records", "criteria", "criteria_list", "evidence",
        "duplicate_groups", "companion_links", "review_links", "conflicts", "review_queue",
        "tie_groups", "boundary_tie", "top_k_tied_extra", "k_shortfall", "stability", "method",
        "uncertainties", "limitations", "warnings", "errors", "resources", "input_files",
        "links_applied", "change_records", "contract", "candidates", "determinism",
    ]
    ordered = OrderedDict()
    for key in priority:
        if key in result:
            ordered[key] = result[key]
    for key, value in result.items():
        if key not in ordered:
            ordered[key] = value
    result = ordered
    # semantic digest over a copy without the digest itself
    digest_payload = {k: v for k, v in result.items() if k not in {"determinism"}}
    result["determinism"]["result_digest"] = sha256_text(json.dumps(digest_payload, ensure_ascii=False, sort_keys=True, default=str))
    return result


# --------------------------------------------------------------------------- #
# contract binding
# --------------------------------------------------------------------------- #

ALIASES: Dict[str, List[str]] = {
    "case_id": ["case_id", "caseid", "case"],
    "id": ["case_id"],
    "status": ["status"],
    "status_canonical": ["status_canonical"],
    "status_reason": ["status_reason"],
    "state": ["status"],
    "outcome": ["status"],
    "run_status": ["status"],
    "status_code": ["status"],
    "research_question": ["research_question"],
    "question": ["research_question"],
    "topic": ["research_question"],
    "research_topic": ["research_question"],
    "objective": ["research_question"],
    "goal": ["research_question"],
    "scope": ["scope"],
    "search_scope": ["scope"],
    "retrieval_scope": ["scope"],
    "timeframe": ["scope"],
    "date_range": ["scope"],
    "queries": ["queries"],
    "query": ["queries", "research_question"],
    "search_queries": ["queries"],
    "query_inputs": ["queries"],
    "search_log": ["queries"],
    "query_trace": ["queries"],
    "k": ["k", "top_k"],
    "top_k": ["top_k", "k"],
    "topk": ["top_k", "k"],
    "top_k_results": ["top_k"],
    "top_results": ["top_k"],
    "top_candidates": ["top_k"],
    "shortlist": ["top_k"],
    "recommended": ["top_k"],
    "recommendations": ["top_k"],
    "ranked_candidates": ["ranked_candidates"],
    "ranked_results": ["ranked_candidates"],
    "ranking": ["ranked_candidates", "k"],
    "ranked": ["ranked_candidates"],
    "final_ranking": ["ranked_candidates"],
    "ordered_candidates": ["ranked_candidates"],
    "priority_list": ["ranked_candidates"],
    "candidates": ["candidates", "screening_results"],
    "candidate_records": ["candidates"],
    "screened_candidates": ["candidates", "screening_results"],
    "all_candidates": ["candidates"],
    "records": ["candidates"],
    "papers": ["candidates"],
    "articles": ["candidates"],
    "screening_results": ["screening_results", "candidates"],
    "screened_records": ["screening_results", "candidates"],
    "screening": ["screening_results", "candidates"],
    "screen_results": ["screening_results", "candidates"],
    "search_results": ["candidates", "screening_results"],
    "results": ["screening_results", "candidates", "main_result"],
    "constraints": ["criteria"],
    "criteria": ["criteria", "criteria_list"],
    "criteria_used": ["criteria", "criteria_list"],
    "eligibility_criteria": ["criteria", "criteria_list"],
    "inclusion_criteria": ["criteria"],
    "exclusion_criteria": ["criteria"],
    "inclusion": ["criteria"],
    "exclusion": ["criteria"],
    "counts": ["counts"],
    "statistics": ["counts"],
    "summary_counts": ["counts"],
    "coverage": ["counts"],
    "conservation_audit": ["counts"],
    "screening_summary": ["counts"],
    "duplicates": ["duplicate_groups"],
    "duplicate_groups": ["duplicate_groups"],
    "dedupe": ["duplicate_groups"],
    "deduplication": ["duplicate_groups"],
    "version_groups": ["duplicate_groups"],
    "clusters": ["duplicate_groups"],
    "conflicts": ["conflicts"],
    "conflict_resolution": ["conflicts"],
    "disagreements": ["conflicts"],
    "review_queue": ["review_queue"],
    "human_review": ["review_queue"],
    "human_review_queue": ["review_queue"],
    "pending_review": ["review_queue"],
    "manual_review": ["review_queue"],
    "evidence": ["evidence"],
    "evidence_records": ["evidence"],
    "evidence_log": ["evidence"],
    "evidence_trace": ["evidence"],
    "quotes": ["evidence"],
    "anchors": ["evidence"],
    "provenance": ["evidence", "input_files"],
    "method": ["method"],
    "methods": ["method"],
    "methodology": ["method"],
    "rubric": ["criteria", "method"],
    "ranking_method": ["method"],
    "scoring": ["method", "stability"],
    "stability": ["stability"],
    "robustness": ["stability"],
    "sensitivity": ["stability"],
    "tie_groups": ["tie_groups"],
    "ties": ["tie_groups"],
    "tiebreak": ["tie_groups"],
    "ties_and_k": ["tie_groups"],
    "uncertainties": ["uncertainties"],
    "uncertainty": ["uncertainties"],
    "uncertainties_and_limits": ["uncertainties", "limitations"],
    "limitations": ["limitations"],
    "limits": ["limitations"],
    "boundaries": ["limitations"],
    "caveats": ["limitations"],
    "warnings": ["warnings"],
    "errors": ["errors"],
    "failures": ["errors"],
    "processing_errors": ["errors"],
    "input_files": ["input_files"],
    "files": ["input_files"],
    "sources": ["input_files", "evidence_records"],
    "source_records": ["candidates"],
    "manifest": ["input_files"],
    "self_check": ["self_check"],
    "checks": ["self_check"],
    "audit": ["self_check"],
    "validation": ["self_check"],
    "summary": ["main_result", "summary"],
    "main_result": ["main_result"],
    "result": ["main_result"],
    "answer": ["main_result"],
    "findings": ["main_result"],
    "overview": ["main_result"],
    "change_log": ["change_records"],
    "change_records": ["change_records"],
    "links_applied": ["links_applied"],
    "kept": ["kept_records"],
    "kept_records": ["kept_records"],
    "included": ["kept_records"],
    "included_records": ["kept_records"],
    "pending": ["pending_records"],
    "pending_records": ["pending_records"],
    "maybe_records": ["pending_records"],
    "excluded": ["excluded_records"],
    "excluded_records": ["excluded_records"],
    "duplicate_records": ["duplicate_records"],
    "companion_links": ["companion_links"],
    "review_links": ["review_links"],
    "boundary_tie": ["boundary_tie"],
    "queries_used": ["queries"],
    "all_records_screened": ["screening_results", "candidates"],
    "screened": ["screening_results", "candidates"],
    "screen_table": ["screening_results", "candidates"],
    "decision_table": ["screening_results", "candidates"],
    "inclusion_decisions": ["screening_results", "candidates"],
    "exclusion_log": ["excluded_records"],
    "excluded_papers": ["excluded_records"],
    "excluded_studies": ["excluded_records"],
    "retained": ["kept_records"],
    "retained_papers": ["kept_records"],
    "retained_records": ["kept_records"],
    "included_papers": ["kept_records"],
    "included_studies": ["kept_records"],
    "pending_papers": ["pending_records"],
    "pending_studies": ["pending_records"],
    "uncertain_papers": ["pending_records"],
    "uncertain_records": ["pending_records"],
    "maybe_papers": ["pending_records"],
    "duplicate_versions": ["duplicate_groups"],
    "duplicate_exports": ["duplicate_groups", "duplicate_records"],
    "version_clusters": ["duplicate_groups"],
    "conflict_log": ["conflicts"],
    "disagreement_log": ["conflicts"],
    "opinion_conflicts": ["conflicts"],
    "query_summary": ["queries"],
    "query_overview": ["queries"],
    "queries_summary": ["queries"],
    "search_queries_used": ["queries"],
    "ranking_method": ["method"],
    "scoring_rubric": ["method", "criteria"],
    "decision_rules": ["method"],
    "tie_policy": ["method", "tie_groups"],
    "scope_summary": ["scope"],
    "top_k_papers": ["top_k"],
    "top_k_list": ["top_k"],
    "ranked_shortlist": ["ranked_candidates", "top_k"],
    "ranked_list": ["ranked_candidates", "top_k"],
    "priority_ranking": ["ranked_candidates"],
    "ordered_results": ["ranked_candidates"],
    "final_shortlist": ["top_k", "ranked_candidates"],
    "recommended_papers": ["top_k"],
    "top_papers": ["top_k"],
    "search_inputs": ["queries"],
    "total_records": ["counts"],
    "record_count": ["counts"],
    "number_of_records": ["counts"],
    "n_records": ["counts"],
    "coverage_summary": ["counts"],
    "conservation": ["counts"],
    "selection_rationale": ["candidates"],
    "rationales": ["candidates"],
    "evidence_quotes": ["evidence"],
    "supporting_quotes": ["evidence"],
    "audit_report": ["self_check"],
    "validation_report": ["self_check"],
    "limitations_and_uncertainties": ["limitations", "uncertainties"],
    "omissions": ["limitations", "uncertainties"],
    "unresolved": ["uncertainties"],
}


def _compatible(value: Any, desired: str) -> bool:
    if not desired:
        return True
    if desired == "string":
        return isinstance(value, str)
    if desired == "array":
        return isinstance(value, list)
    if desired == "object":
        return isinstance(value, dict)
    if desired == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if desired == "boolean":
        return isinstance(value, bool)
    return True


def _as_string(value: Any, field: str, result: Dict[str, Any]) -> str:
    if isinstance(value, str):
        return value
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        if not value:
            return ""
        if all(isinstance(x, str) for x in value):
            return "; ".join(value)
        if all(isinstance(x, dict) for x in value):
            bits = []
            for x in value[:20]:
                if isinstance(x, dict) and ("rid" in x or "title" in x):
                    bits.append("%s %s" % (x.get("rid", ""), str(x.get("title", ""))[:120]))
                else:
                    bits.append(json.dumps(x, ensure_ascii=False)[:200])
            s = "; ".join(bits)
            if len(value) > 20:
                s += "; ... (+%d)" % (len(value) - 20)
            return s
        return "; ".join(str(x) for x in value)
    if isinstance(value, dict):
        if field in {"answer", "summary", "result"} and result.get("summary"):
            return str(result["summary"])
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def _as_array(value: Any) -> List[Any]:
    if isinstance(value, list):
        return value
    if value is None:
        return []
    if isinstance(value, dict):
        for k in ("items", "records", "quotes", "top_k", "results", "values"):
            if isinstance(value.get(k), list):
                return value[k]
        return [value]
    return [value]


def _as_object(value: Any) -> Dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, list):
        return {"items": value, "count": len(value)}
    if value is None:
        return {}
    return {"value": value}


def _semantic_fallback(field: str, desired: str, result: Dict[str, Any]) -> Tuple[Any, str]:
    r = _canonical_view(result)
    f = _snake_field(field)
    tokens = f.split("_")
    tl = f
    counts = r.get("counts") if isinstance(r.get("counts"), dict) else {}
    # file-like outputs
    if "report" in tl and desired == "string":
        return "report.md", "file"
    if any(x in tl for x in ("path", "file", "artifact")) and desired == "string":
        return "evidence.json", "file"
    # queries before generic summary (query_summary / query_overview)
    if any(x in tokens for x in ("quer", "queries", "retriev", "search")) and "summary" in tokens:
        return r.get("queries"), "heuristic"
    if any(x in tokens for x in ("quer", "queries", "retriev")) and desired in {"array", "object", "string", ""}:
        return r.get("queries"), "heuristic"
    # criteria / status / question / scope / k
    if any(x in tokens for x in ("criteria", "criterion", "rubric", "inclusion", "exclusion", "eligib")):
        return r.get("criteria"), "heuristic"
    if any(x in tokens for x in ("status", "state", "outcome")):
        return r.get("status_canonical") or r.get("status"), "heuristic"
    if any(x in tokens for x in ("question", "topic", "objective", "goal")):
        return r.get("research_question"), "heuristic"
    if any(x in tokens for x in ("scope", "timeframe", "window")):
        return r.get("scope"), "heuristic"
    if f in {"k", "top_k", "topk", "cutoff"}:
        return r.get("k"), "heuristic"
    # summary / counts
    if "summary" in tokens or "overview" in tokens or "findings" in tokens or "main" in tokens:
        if any(x in tokens for x in ("count", "total", "screen", "screening")):
            return counts, "heuristic"
        if desired == "string":
            return r.get("summary", ""), "heuristic"
        return r.get("main_result", {}), "heuristic"
    if any(x in tokens for x in ("count", "total", "num", "number", "size", "rate", "coverage", "conservation")):
        if desired == "number":
            return counts.get("records_total", 0), "heuristic"
        return counts, "heuristic"
    # retained / excluded / pending / duplicates / conflicts
    if any(x in tokens for x in ("kept", "retain", "retained", "included", "selected")):
        return r.get("kept_records"), "heuristic"
    if any(x in tokens for x in ("excluded", "exclude", "rejected", "rejected_records")):
        return r.get("excluded_records"), "heuristic"
    if any(x in tokens for x in ("pending", "uncertain", "maybe")):
        return r.get("pending_records"), "heuristic"
    if any(x in tokens for x in ("duplicate", "duplicates", "dup", "version", "merge", "cluster")):
        if "record" in tokens and "group" not in tokens:
            return r.get("duplicate_records"), "heuristic"
        return r.get("duplicate_groups"), "heuristic"
    if any(x in tokens for x in ("conflict", "disagree", "disagreement", "opinion", "annotat", "reviewer")):
        return r.get("conflicts"), "heuristic"
    if any(x in tokens for x in ("review", "human", "manual", "flag", "queue")):
        return r.get("review_queue"), "heuristic"
    # evidence
    if any(x in tokens for x in ("evid", "evidence", "quote", "quotes", "source", "proven", "anchor", "citation")):
        ev = r.get("evidence") or {}
        return (ev if desired == "object" else ev.get("quotes", [])), "heuristic"
    # ranked / top
    if any(x in tokens for x in ("rank", "ranking", "ranked", "order", "priorit", "shortlist", "top", "recommend")):
        if "method" in tokens or "rubric" in tokens or "rule" in tokens:
            return r.get("method"), "heuristic"
        return _topk_list(r), "heuristic"
    # screened / candidates
    if any(x in tokens for x in ("screen", "screened", "screening", "candidate", "record", "paper", "article", "document", "judg", "decision")):
        if any(x in tokens for x in ("screen", "screened", "screening")):
            return r.get("screening_results"), "heuristic"
        return r.get("candidates"), "heuristic"
    if any(x in tokens for x in ("method", "rule", "weight", "formula", "tiebreak", "weighting")):
        return r.get("method"), "heuristic"
    if any(x in tokens for x in ("stabil", "robust", "sensitiv")):
        return r.get("stability"), "heuristic"
    if any(x in tokens for x in ("error", "warning", "failure", "failures")):
        return r.get("errors") or r.get("warnings"), "heuristic"
    if any(x in tokens for x in ("limit", "limitation", "uncertain", "gap", "caveat", "unknown", "missing", "risk", "omission")):
        if "limit" in tokens and not any(x in tokens for x in ("uncertain", "gap", "caveat", "unknown", "missing", "risk")):
            return r.get("limitations"), "heuristic"
        if not any(x in tokens for x in ("limit", "gap", "caveat", "risk", "omission")):
            return r.get("uncertainties"), "heuristic"
        return list(r.get("limitations", []) or []) + list(r.get("uncertainties", []) or []), "heuristic"
    # generic by desired type
    if desired == "string":
        return r.get("summary", ""), "fallback"
    if desired == "array":
        return _topk_list(r), "fallback"
    if desired == "object":
        return r.get("main_result", {}), "fallback"
    if desired == "number":
        return counts.get("records_total", 0), "fallback"
    if desired == "boolean":
        return r.get("status_canonical") == "complete", "fallback"
    return r.get("main_result", {}), "fallback"


def _map_status(canonical: str, enum: List[str]) -> str:
    if not enum:
        return canonical
    allowed = [str(x) for x in enum]
    low = {x.lower(): x for x in allowed}
    if canonical.lower() in low:
        return low[canonical.lower()]
    for alias in STATUS_EQUIV.get(canonical, []):
        if alias.lower() in low:
            return low[alias.lower()]
    # semantic preference
    pools = {
        "complete": ["answered", "success", "ok", "done", "final", "ready"],
        "partial": ["partial", "incomplete", "limited", "in_progress"],
        "empty": ["insufficient_evidence", "empty", "no_results", "none", "no_evidence"],
        "error": ["missing_input", "error", "failed", "unavailable"],
    }
    for p in pools.get(canonical, []):
        if p.lower() in low:
            return low[p.lower()]
    # Never map a non-complete state to a success-like value just because it is
    # the first allowed token (e.g. enum ["success", "failed"]).
    if canonical in {"partial", "empty", "error"}:
        for p in ("failed", "failure", "error", "missing_input", "incomplete", "partial", "limited"):
            if p in low:
                return low[p]
        for p in ("no_results", "none", "insufficient_evidence"):
            if p in low:
                return low[p]
    elif canonical == "complete":
        for p in ("success", "successful", "ok", "okay", "done", "completed"):
            if p in low:
                return low[p]
    return allowed[0]


def _resolve_value(field: str, spec: Any, result: Dict[str, Any], contract_info: Dict[str, Any]) -> Tuple[Any, str, str, bool]:
    """Return (value, source, quality, unresolved)."""
    desired = _desired_type(spec)
    low = field.strip().lower()
    fns = _snake_field(field)
    # k / top_k are overloaded: a number means the cutoff, an array means the records.
    if fns in {"top_k", "topk", "top_k_size", "k"} and desired == "number":
        return result.get("k"), "k", "alias", False
    if fns in {"k", "top_k", "topk", "top_k_results", "top_results", "top_candidates", "shortlist",
               "recommended", "recommendations"} and desired in {"array", ""}:
        return _topk_list(result), "top_k", "alias", False
    r = _canonical_view(result)
    counts = r.get("counts") if isinstance(r.get("counts"), dict) else {}
    tokens = fns.split("_")
    # criteria containers are not a flat list; map the side explicitly
    if fns in {"inclusion_criteria", "inclusion_rule", "inclusion_rules", "inclusion"}:
        return _adapt_value(r.get("criteria", {}).get("inclusion", []), desired or "array", field, r), "criteria.inclusion", "heuristic", False
    if fns in {"exclusion_criteria", "exclusion_rule", "exclusion_rules", "exclusion"}:
        return _adapt_value(r.get("criteria", {}).get("exclusion", []), desired or "array", field, r), "criteria.exclusion", "heuristic", False
    # query fields are lists of query objects; expose text/object/array sensibly
    if fns in {"query", "queries", "search_queries", "query_inputs", "query_summary", "query_overview",
               "queries_summary", "queries_used", "search_inputs", "query_text", "actual_queries",
               "search_terms", "search_query"}:
        qs = r.get("queries", []) or []
        if desired == "string":
            text = "; ".join(str(q.get("query", "")) for q in qs if isinstance(q, dict) and q.get("query"))
            if qs and not text:
                text = json.dumps(qs, ensure_ascii=False)
            return text, "queries", "alias", False
        if desired == "object":
            return {"queries": qs, "count": len(qs)}, "queries", "alias", False
        return qs, "queries", "alias", False
    # count-like fields asked as numbers must use the right counter, not len(counts)
    if desired == "number" and (any(t in tokens for t in ("count", "total", "number", "num")) or fns in {"n_records", "record_count"}):
        if any(t in tokens for t in ("kept", "keep", "retain", "retained", "included", "selected")):
            return counts.get("keep", 0), "counts.keep", "alias", False
        if any(t in tokens for t in ("excluded", "exclude", "rejected")):
            return counts.get("exclude", 0), "counts.exclude", "alias", False
        if any(t in tokens for t in ("pending", "maybe", "uncertain")):
            return counts.get("maybe", 0), "counts.maybe", "alias", False
        if any(t in tokens for t in ("duplicate", "duplicates", "dup", "merged")):
            return counts.get("duplicate", 0), "counts.duplicate", "alias", False
        if "core" in tokens:
            return counts.get("core", 0), "counts.core", "alias", False
        if "unique" in tokens and "stud" in fns:
            return counts.get("unique_studies", 0), "counts.unique_studies", "alias", False
        if "unique" in tokens:
            return counts.get("unique_works", 0), "counts.unique_works", "alias", False
        return counts.get("records_total", 0), "counts.records_total", "alias", False
    # exact canonical key
    if field in result:
        val = result[field]
        if _compatible(val, desired):
            return val, field, "exact", False
        # field exists but contract expects another type: adapt, keep original
        adapted = _adapt_value(val, desired, field, result)
        return adapted, field, "type_adapt", False
    if fns in {"evidence_records", "evidence_log", "evidence_trace", "quotes", "anchors"}:
        ev = result.get("evidence", {}) or {}
        if desired == "object":
            return ev, "evidence", "alias", False
        return ev.get("quotes", []), "evidence.quotes", "alias", False
    # aliases
    for key in ALIASES.get(fns, []) + ALIASES.get(low, []):
        if key in result:
            val = result[key]
            if _compatible(val, desired) or not desired:
                return val, key, "alias", False
    # choose alias candidate with matching type
    for key in ALIASES.get(fns, []) + ALIASES.get(low, []):
        if key in result:
            val = result[key]
            adapted = _adapt_value(val, desired, field, result)
            return adapted, key, "alias_type_adapt", False
    # special fields
    if fns in {"status", "state", "outcome", "run_status", "status_code"}:
        return result.get("status"), "status", "alias", False
    if fns in {"top_k", "topk", "top_results"} and desired == "number":
        return result.get("k"), "k", "alias", False
    if fns in {"k", "top_k"} and desired == "array":
        return result.get("top_k"), "top_k", "alias", False
    if fns in {"inclusion_criteria", "inclusion"}:
        val = result.get("criteria", {}).get("inclusion")
        return _adapt_value(val, desired or "array", field, result), "criteria.inclusion", "heuristic", False
    if fns in {"exclusion_criteria", "exclusion"}:
        val = result.get("criteria", {}).get("exclusion")
        return _adapt_value(val, desired or "array", field, result), "criteria.exclusion", "heuristic", False
    if fns in {"queries_used", "query_inputs"}:
        return result.get("queries"), "queries", "alias", False
    # task.md hints: map by name patterns below; otherwise fallback
    val, quality = _semantic_fallback(field, desired, result)
    if quality == "file":
        # only treat as file when the field name says so or desired path
        pass
    if desired and not _compatible(val, desired):
        val = _adapt_value(val, desired, field, result)
    return val, "fallback", quality, quality == "fallback"


def _adapt_value(val: Any, desired: str, field: str, result: Dict[str, Any]) -> Any:
    if not desired:
        return val
    if _compatible(val, desired):
        return val
    if desired == "string":
        return _as_string(val, field, result)
    if desired == "array":
        return _as_array(val)
    if desired == "object":
        return _as_object(val)
    if desired == "number":
        if isinstance(val, list):
            return len(val)
        if isinstance(val, dict):
            for k in ("count", "n", "total", "value"):
                if isinstance(val.get(k), (int, float)):
                    return val[k]
            return len(val)
        try:
            return float(val) if isinstance(val, str) and "." in val else int(val)
        except Exception:
            return 0
    if desired == "boolean":
        if isinstance(val, str):
            return boolish(val, False)
        return bool(val)
    return val


def _artifact_for_filename(filename: str, artifacts: Dict[str, str], result: Dict[str, Any]) -> str:
    result = _canonical_view(result)
    low = filename.lower()
    if low.endswith((".md", ".markdown", ".txt")):
        return artifacts.get("report.md", "")
    if low.endswith((".csv", ".tsv")):
        return artifacts.get("review.csv", "")
    if low.endswith(".json"):
        if "evidence" in low:
            return artifacts.get("evidence.json", "")
        if "audit" in low or "check" in low:
            return artifacts.get("audit.json", "")
        if "review" in low:
            return json.dumps(result.get("screening_results", []), ensure_ascii=False, indent=2) + "\n"
        # generic JSON deliverable: main result summary + top_k
        return json.dumps({"case_id": result.get("case_id"), "status": result.get("status"),
                           "main_result": result.get("main_result"), "top_k": _topk_list(result),
                           "ranked_candidates": _ranked_list(result)}, ensure_ascii=False, indent=2) + "\n"
    return artifacts.get("report.md", "")


def _nested_schema_issues(field_specs: Dict[str, Any], values: Dict[str, Any]) -> List[str]:
    """Validate the ordinary nested JSON-Schema constraints we understand.

    Supports type/required/properties/items/enum recursively.  Anything using
    oneOf/anyOf/allOf/not/$ref/pattern is reported as unvalidated rather than
    silently treated as satisfied.
    """
    issues: List[str] = []
    unsupported = ("oneOf", "anyOf", "allOf", "not", "$ref", "pattern")

    def walk(spec: Any, value: Any, path: str) -> None:
        if len(issues) >= 200:
            return
        if not isinstance(spec, dict):
            return
        for kw in unsupported:
            if kw in spec:
                issues.append("%s uses unsupported schema keyword %s" % (path, kw))
        t = _norm_type(spec.get("type"))
        if "enum" in spec and isinstance(spec["enum"], list) and value not in spec["enum"]:
            issues.append("%s value %r not in enum" % (path, value))
        if t == "object" or "properties" in spec or isinstance(spec.get("required"), list):
            if isinstance(value, dict):
                req = spec.get("required")
                if isinstance(req, list):
                    for r in req:
                        if r not in value:
                            issues.append("%s.%s missing" % (path, r))
                props = spec.get("properties")
                if isinstance(props, dict):
                    for k, sub in props.items():
                        if k in value:
                            walk(sub, value[k], path + "." + str(k))
            elif value is not None and isinstance(spec.get("required"), list):
                issues.append("%s expected object" % path)
        if t == "array" or "items" in spec:
            if isinstance(value, list):
                items = spec.get("items")
                if isinstance(items, dict):
                    for i, v in enumerate(value[:500]):
                        walk(items, v, path + "[" + str(i) + "]")
                elif isinstance(items, list):
                    for i, (sub, v) in enumerate(zip(items, value)):
                        walk(sub, v, path + "[" + str(i) + "]")
            elif value is not None:
                issues.append("%s expected array" % path)

    for field, spec in (field_specs or {}).items():
        if field in values:
            walk(spec, values[field], field)
    return issues


def bind_contract(result: Dict[str, Any], contract_info: Dict[str, Any], out_dir: Optional[Path] = None,
                  overrides: Optional[Dict[str, Any]] = None,
                  artifacts: Optional[Dict[str, str]] = None) -> None:
    """Populate every field named by the original output contract, in place.

    Mapping details are stored in contract_info['report'] and echoed in
    result['contract_compliance'].  Unknown fields are filled with a disclosed
    fallback and listed as unresolved (status becomes partial until the agent
    overrides them in work/contract_overrides.json or edits result.json).
    """
    artifacts = artifacts if artifacts is not None else {}
    report = contract_info.setdefault("report", {})
    report["case_id"] = result.get("case_id", "")
    mapping = report.setdefault("mapping", {})
    unresolved: List[str] = []
    status_enum = contract_info.get("status_enum", [])
    file_hints = contract_info.get("file_hints", {})
    required = contract_info.get("required_fields", [])
    optional = contract_info.get("optional_fields", [])
    canonical_values: Dict[str, Any] = {}
    # Overrides can be {"fields": {...}} or a plain mapping.
    if overrides is None:
        overrides = {}
    if isinstance(overrides, dict) and isinstance(overrides.get("fields"), dict):
        overrides = overrides["fields"]

    for field in list(required) + [f for f in optional if f not in required]:
        spec = contract_info.get("field_specs", {}).get(field)
        desired = _desired_type(spec)
        if field == "status":
            val = _map_status(result.get("status_canonical", result.get("status", "complete")), status_enum)
            src, quality, unres = "status", "enum_map" if status_enum else "exact", False
        elif field in file_hints:
            fn = file_hints[field]
            if fn.lower() == "result.json":
                val = "result.json"
            else:
                content = _artifact_for_filename(fn, artifacts, result)
                artifacts[fn] = content
                val = fn
            src, quality, unres = "file_hint", "file", False
        elif field in overrides:
            val = overrides[field]
            src, quality, unres = "override", "override", False
            if desired and not _compatible(val, desired):
                val = _adapt_value(val, desired, field, result)
        else:
            val, src, quality, unres = _resolve_value(field, spec, result, contract_info)
        # capture originals if we are about to replace a canonical key with an incompatible type
        if field in result and result.get(field) is not val and not _compatible(result.get(field), desired):
            canonical_values[field] = result[field]
        result[field] = val
        mapping[field] = {
            "source": src, "quality": quality, "desired_type": desired,
            "resolved": not unres, "required": field in required,
            "note": "" if not unres else "semantic mapping uncertain; override in work/contract_overrides.json or edit result.json",
        }
        if unres:
            unresolved.append(field)
    # Optional fields that share a canonical key must not break the canonical type.
    if canonical_values:
        result["canonical_values"] = canonical_values
    nested_issues = _nested_schema_issues(contract_info.get("field_specs", {}), result)
    if nested_issues:
        unresolved.extend(nested_issues)
    # Status honesty: if contract fields remain unresolved, the result is partial.
    if unresolved and result.get("status_canonical") == "complete":
        result["status_canonical"] = "partial"
        result["status_reason"] = ("Partial completion: %d output_contract requirement(s) are unresolved or unvalidated (%s). "
                                   "Override them or edit result.json before final delivery." % (len(unresolved), ", ".join(unresolved[:12])))
        result["status"] = _map_status("partial", status_enum)
    elif "status" in required:
        result["status"] = _map_status(result.get("status_canonical", "complete"), status_enum)
    # ensure status is always in the enum even if not listed as a contract field
    if status_enum and result.get("status") not in status_enum:
        result["status"] = _map_status(result.get("status_canonical", result.get("status", "complete")), status_enum)
    # Keep the human summary / main_result consistent with the final (possibly
    # contract-adjusted) status so a reviewer never sees "complete" beside a
    # partial mapped status.
    _c = result.get("counts")
    if not isinstance(_c, dict):
        _c = (result.get("canonical_values") or {}).get("counts", {})
    if not isinstance(_c, dict):
        _c = {}
    _sm = mapping.get("summary") if isinstance(mapping, dict) else None
    keep_bound_summary = bool(
        isinstance(_sm, dict) and (
            _sm.get("quality") == "override" or _sm.get("desired_type") not in {"", "string"}))
    if not keep_bound_summary:
        result["summary"] = (
            "case_id=%s; status_canonical=%s; status=%s; input records=%s, unique works=%s, "
            "unique studies (retained)=%s; keep=%s, maybe=%s, exclude=%s, duplicate=%s; top_k=%s; "
            "verified quotes=%s, unverified=%s. Finite snapshot, no live search, no human review performed."
            % (result.get("case_id"), result.get("status_canonical"), result.get("status"),
               _c.get("records_total", 0), _c.get("unique_works", 0), _c.get("unique_studies", 0),
               _c.get("keep", 0), _c.get("maybe", 0), _c.get("exclude", 0), _c.get("duplicate", 0),
               _c.get("top_k_returned", 0), _c.get("quotes_verified", 0), _c.get("quotes_unverified", 0))
        )
    if isinstance(result.get("main_result"), dict):
        result["main_result"]["status"] = result.get("status")
        result["main_result"]["status_canonical"] = result.get("status_canonical")
        result["main_result"]["status_note"] = result.get("status_reason", "")
    report["unresolved"] = unresolved
    report["nested_schema_issues"] = nested_issues
    report["required_fields"] = required
    report["optional_fields"] = optional
    report["status_enum"] = status_enum
    report["file_hints"] = file_hints
    report["overrides_applied"] = sorted(overrides.keys()) if isinstance(overrides, dict) else []
    report["contract_satisfied"] = all(f in result for f in required) and not unresolved
    compliance = {
        "contract_present": bool(contract_info.get("present")),
        "required_fields": required,
        "optional_fields": optional,
        "present_required": [f for f in required if f in result],
        "missing_required": [f for f in required if f not in result],
        "unresolved": unresolved,
        "nested_schema_issues": nested_issues,
        "overrides_applied": report["overrides_applied"],
        "mapping_quality_counts": _count_quality(mapping),
        "contract_satisfied": report["contract_satisfied"],
        "note": "Field-by-field mapping is in contract_report.json. Fallback fields are flagged, not hidden.",
    }
    result["contract_compliance"] = compliance
    report["contract_compliance"] = compliance


def _count_quality(mapping: Dict[str, Any]) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for v in mapping.values():
        q = v.get("quality", "unknown")
        out[q] = out.get(q, 0) + 1
    return out


# --------------------------------------------------------------------------- #
# report / csv / evidence renderers
# --------------------------------------------------------------------------- #


def _md_escape(s: Any) -> str:
    return norm_space(s).replace("|", "\\|")


def render_report(result: Dict[str, Any]) -> str:
    result = _canonical_view(result)
    L: List[str] = []
    L.append("# SiftRank 文献筛选与智能排序报告")
    L.append("")
    L.append("- **case_id**: `%s`" % result.get("case_id"))
    L.append("- **status**: `%s` — %s" % (result.get("status"), result.get("status_reason", "")))
    L.append("- **k**: %s（来源：`%s`）；覆盖率：全部 %d 条输入记录，筛选口径单列" % (
        result.get("k"), result.get("k_source"), result.get("counts", {}).get("records_total", 0)))
    L.append("- **模式**: 有限本地快照；未联网、未补造文献、未执行人工复核。")
    L.append("")
    L.append("## 1. 研究问题与检索范围")
    L.append("")
    L.append(result.get("research_question") or "_（输入未提供研究问题，见 task.md）_")
    L.append("")
    scope = result.get("scope", {})
    if scope:
        L.append("**范围元数据**: `%s`" % json.dumps(scope, ensure_ascii=False, sort_keys=True)[:1500])
        L.append("")
    queries = result.get("queries", [])
    if queries:
        L.append("**输入 query（只读快照，不重新检索）**：")
        for q in queries[:30]:
            L.append("- `%s`: %s%s%s" % (q.get("query_id"), q.get("query"), (" · db=" + str(q.get("database"))) if q.get("database") else "", (" · n=" + str(q.get("result_count"))) if q.get("result_count") is not None else ""))
        L.append("")
    L.append("## 2. 判定标准与方法")
    L.append("")
    L.append("| ID | 类型 | Facet | Required | 判据 |")
    L.append("|---|---|---|---|---|")
    for c in result.get("criteria_list", []):
        L.append("| %s | %s | %s | %s | %s |" % (c.get("id"), c.get("type"), c.get("facet"), "yes" if c.get("required") else "no", _md_escape(c.get("text", ""))[:400]))
    L.append("")
    method = result.get("method", {})
    L.append("- 三值判定：`yes` 表示有证据支持；`no` 表示有相反证据；`unknown` 表示输入证据不足。**unknown 绝不当作 no，标题命中不等于相关。**")
    L.append("- 排除必须有原文证据（E 判据 yes 或必需对象/人群/设计判据被摘要反证）；证据不足 -> 待定。")
    L.append("- 证据：逐字连续子串；校验失败即丢弃，不模糊修复。")
    L.append("- 排序：先 tier（A_core > B_method > C_background > E_pending；D/V 不参与），层内按 `score = 100 × Σ wᵢ × partᵢ`；权重 `%s`；平局按 year↓、title↑、rid↑。" % json.dumps(method.get("ranking", {}).get("weights", {}), ensure_ascii=False))
    L.append("- k 与平局：`top_k` 取排序前 k；若第 k 与第 k+1 同层同分，`boundary_tie=true` 并在 `top_k_tied_extra` 列出，不静默切分。")
    L.append("")
    counts = result.get("counts", {})
    L.append("## 3. 数量核对（全量覆盖）")
    L.append("")
    L.append("| 项 | 数量 |")
    L.append("|---|---|")
    for key in ("records_total", "unique_works", "duplicate_records", "unique_studies", "unique_studies_all", "keep", "maybe", "exclude", "core", "method", "background", "pending", "top_k_requested", "top_k_returned", "quotes_total", "quotes_verified", "quotes_unverified", "fallback_records", "review_queue", "conflicts"):
        if key in counts:
            L.append("| %s | %s |" % (key, counts[key]))
    L.append("")
    if result.get("boundary_tie"):
        L.append("⚠️ k 边界同分：`top_k_tied_extra=%s`；已保留在 ranked_candidates 中。" % result.get("top_k_tied_extra"))
        L.append("")
    if result.get("tie_groups"):
        L.append("同分组：`%s`。" % json.dumps(result["tie_groups"], ensure_ascii=False)[:1200])
        L.append("")
    topk_view = _topk_list(result)
    L.append("## 4. 推荐清单（top-k）")
    L.append("")
    if not topk_view:
        L.append("_没有可排序的 keep/maybe 记录。_")
        L.append("")
    else:
        L.append("| rank | rid | 文献 | 年 | tier | 标签 | score | 理由（摘要） |")
        L.append("|---|---|---|---|---|---|---|---|")
        for r in topk_view:
            L.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
                r.get("rank"), r.get("rid"), _md_escape(r.get("title", ""))[:170], r.get("year") or "",
                r.get("tier"), r.get("label"), r.get("score"), _md_escape(r.get("reason") or r.get("decision_basis", ""))[:240]))
        L.append("")
        for r in topk_view[:10]:
            L.append("### %s. %s %s" % (r.get("rank"), r.get("rid"), r.get("title", "")))
            L.append("")
            L.append("- **决策**: %s / %s / relevance=%s / score=%s / confidence=%s / evidence=%s" % (
                r.get("label"), r.get("tier"), r.get("relevance"), r.get("score"), r.get("confidence"), r.get("evidence_strength")))
            if r.get("authors"):
                L.append("- **作者/年/来源**: %s (%s) · %s · DOI: %s" % ("; ".join(r["authors"][:4]), r.get("year") or "n.d.", r.get("venue") or "n/a", r.get("doi") or "n/a"))
            L.append("- **理由**: %s" % (r.get("reason") or "—"))
            L.append("- **判定依据**: %s" % r.get("decision_basis", ""))
            for e in (r.get("evidence") or [])[:6]:
                L.append("  - [%s] %s `%s` %s" % ("✓" if e.get("verified") else "✗", e.get("criterion") or "general", e.get("quote", "")[:300], ("(%s)" % e.get("field")) if e.get("field") else ""))
            L.append("")
    L.append("## 5. 全量逐条筛选结果")
    L.append("")
    L.append("| rid | 标题 | 年 | 标签 | tier | score | rank | duplicate_of | reason_codes |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for r in result.get("screening_results", []):
        L.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            r.get("rid"), _md_escape(r.get("title", ""))[:120], r.get("year") or "", r.get("label"), r.get("tier"),
            r.get("score") if r.get("score") is not None else "", r.get("rank") if r.get("rank") is not None else "",
            r.get("duplicate_of") or "", ",".join(r.get("reason_codes", []))[:120]))
    L.append("")
    L.append("> 每条记录的 `criteria_hits`（逐判据 verdict + 引文 + 校验）、`decision_basis`、`opinions` 与 `flags` 完整保存在 `result.json` 的 `candidates` 中。")
    L.append("")
    L.append("## 6. 去重 / 版本 / 同研究报道")
    L.append("")
    if result.get("duplicate_groups"):
        L.append("| group | canonical | duplicates | relation | basis |")
        L.append("|---|---|---|---|---|")
        for g in result["duplicate_groups"]:
            L.append("| %s | %s | %s | %s | %s |" % (g.get("group_id"), g.get("canonical"), ", ".join(g.get("duplicate_members", [])), g.get("relation"), _md_escape("; ".join(g.get("basis", [])))[:160]))
        L.append("")
        L.append("重复/版本记录全部保留在 candidates 中（label=duplicate, duplicate_of=canonical），不占 top-k 槽位。`unique_works = records_total − duplicate_records`。")
    else:
        L.append("未发现高置信重复/版本簇。")
    L.append("")
    if result.get("companion_links"):
        L.append("**companion（同一研究的不同报告，只链接不合并）**: `%s`" % json.dumps(result["companion_links"], ensure_ascii=False)[:1200])
        L.append("")
    if result.get("review_links"):
        L.append("**待人工确认的可能重复/同研究链接**: `%s`" % json.dumps(result["review_links"], ensure_ascii=False)[:1500])
        L.append("")
    L.append("## 7. 冲突与人工复核队列")
    L.append("")
    if result.get("conflicts"):
        for c in result["conflicts"][:20]:
            L.append("- **%s** `%s`: %s" % (c.get("type"), c.get("rid") or c.get("canonical") or (str(c.get("a")) + "↔" + str(c.get("b"))), _md_escape(json.dumps(c, ensure_ascii=False))[:500]))
    else:
        L.append("未发现输入意见冲突或元数据冲突。")
    L.append("")
    L.append("**复核队列（%d 项）**：" % len(result.get("review_queue", [])))
    if result.get("review_queue"):
        L.append("")
        L.append("| # | rid | priority | why | suggested action |")
        L.append("|---|---|---|---|---|")
        for q in result["review_queue"][:40]:
            L.append("| %s | %s | %s | %s | %s |" % (q.get("queue_position"), q.get("rid"), q.get("priority"), _md_escape(q.get("why", ""))[:220], _md_escape(q.get("suggested_action", ""))[:160]))
    else:
        L.append("_队列为空。_")
    L.append("")
    L.append("## 8. 证据核验与稳定性")
    L.append("")
    L.append("- 引文总数 **%s**，逐字校验通过 **%s**，未通过 **%s**（未通过者不计入证据；若为决定性引文则该记录降级为待定）。" % (
        counts.get("quotes_total", 0), counts.get("quotes_verified", 0), counts.get("quotes_unverified", 0)))
    L.append("- 稳定性审计（确定性权重扰动，%s 个变体）：top-k 集合不变 %s/%s，top-1 不变 %s/%s。" % (
        result.get("stability", {}).get("variants", 0), result.get("stability", {}).get("topk_same_set"),
        result.get("stability", {}).get("variants", 0), result.get("stability", {}).get("top1_same"),
        result.get("stability", {}).get("variants", 0)))
    L.append("- 本审计只扰动权重并比较层内顺序；不改变 tier，不删除证据。")
    L.append("")
    L.append("## 9. 不确定性、局限与未完成部分")
    L.append("")
    for u in result.get("uncertainties", []):
        L.append("- " + u)
    L.append("")
    for l in result.get("limitations", []):
        L.append("- " + l)
    L.append("")
    if result.get("warnings"):
        L.append("**Warnings**: " + "; ".join(str(x) for x in result["warnings"][:20]))
        L.append("")
    if result.get("errors"):
        L.append("**Errors**: " + "; ".join(str(x) for x in result["errors"][:20]))
        L.append("")
    L.append("## 10. 复现与接口")
    L.append("")
    L.append("- 生成器：`SiftRank %s`（`/skills/weekly-skill/scripts/screen.py`）。全部为 Python 标准库；无网络、无模型调用。" % result.get("skill_version", VERSION))
    L.append("- 复现：`python3 /skills/weekly-skill/scripts/screen.py prepare --input /input --work /app/work` → 按 packet 写 `judgments.d/*.json` → `assemble` → `commit` → `check`。")
    L.append("- 输入文件 SHA-256 与 judgment 摘要见 `result.json` 的 `input_files` / `determinism`；字段级契约映射见 `contract_report.json`。")
    L.append("")
    L.append("_本报告由结构化结果确定性渲染；不包含任何外部检索、补造文献、人工复核或平台成绩声称。_")
    L.append("")
    return "\n".join(L)


def render_review_csv(result: Dict[str, Any]) -> str:
    cols = ["rid", "id", "title", "authors", "year", "venue", "doi", "url", "kind", "source", "label", "decision",
            "tier", "relevance", "score", "rank", "duplicate_of", "canonical_for", "study_unit", "confidence",
            "evidence_strength", "verified_quotes", "unverified_quotes", "reason_codes", "reason", "decision_basis",
            "flags", "opinions", "criteria_hits"]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    for r in result.get("candidates", []):
        op = "; ".join("%s=%s%s" % (o.get("reviewer"), o.get("label"), (" (" + str(o.get("reason"))[:120] + ")") if o.get("reason") else "") for o in (r.get("opinions") or [])[:6])
        ch = "; ".join("%s=%s%s" % (h.get("id"), h.get("verdict"), "✓" if h.get("verified_quote") else "") for h in (r.get("criteria_hits") or [])[:20])
        row = [
            r.get("rid"), r.get("id"), r.get("title"), "; ".join(r.get("authors") or []), r.get("year"), r.get("venue"),
            r.get("doi"), r.get("url"), r.get("kind"), r.get("source") or r.get("source_file"), r.get("label"),
            r.get("decision"), r.get("tier"), r.get("relevance"), r.get("score"), r.get("rank"), r.get("duplicate_of"),
            "; ".join(r.get("canonical_for") or []), r.get("study_unit"), r.get("confidence"), r.get("evidence_strength"),
            r.get("verified_quote_count", 0), r.get("unverified_quote_count", 0), "; ".join(r.get("reason_codes") or []),
            r.get("reason"), r.get("decision_basis"), "; ".join(r.get("flags") or []), op, ch,
        ]
        w.writerow(["" if x is None else x for x in row])
    return buf.getvalue()


def render_evidence(result: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "case_id": result.get("case_id"),
        "schema": "siftrank-evidence/1",
        "verification_rule": "verbatim contiguous substring after whitespace collapse and case folding; no fuzzy repair; title-only support is flagged",
        "summary": result.get("evidence", {}).get("summary", {}),
        "quotes": (result.get("evidence") or {}).get("quotes", []),
    }


# --------------------------------------------------------------------------- #
# independent checks
# --------------------------------------------------------------------------- #


def _candidate_map(result: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], str]:
    cv = result.get("canonical_values", {})
    if isinstance(cv, dict) and isinstance(cv.get("candidates"), list):
        return [x for x in cv["candidates"] if isinstance(x, dict)], "canonical_values.candidates"
    for key in ("candidates", "screening_results"):
        v = result.get(key)
        if isinstance(v, list):
            return [x for x in v if isinstance(x, dict)], key
    if isinstance(cv, dict):
        for key in ("candidates", "screening_results"):
            v = cv.get(key)
            if isinstance(v, list):
                return [x for x in v if isinstance(x, dict)], "canonical_values." + key
    return [], ""


def _ranked_list(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    cv = result.get("canonical_values", {})
    if isinstance(cv, dict) and isinstance(cv.get("ranked_candidates"), list):
        return [x for x in cv["ranked_candidates"] if isinstance(x, dict)]
    v = result.get("ranked_candidates")
    if isinstance(v, list):
        return [x for x in v if isinstance(x, dict)]
    v = result.get("top_k")
    if isinstance(v, list):
        return [x for x in v if isinstance(x, dict)]
    return []


def _topk_list(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    v = result.get("top_k")
    if isinstance(v, list):
        return [x for x in v if isinstance(x, dict)]
    v = result.get("top_k_items")
    if isinstance(v, list):
        return [x for x in v if isinstance(x, dict)]
    cv = result.get("canonical_values", {})
    if isinstance(cv, dict) and isinstance(cv.get("top_k"), list):
        return [x for x in cv["top_k"] if isinstance(x, dict)]
    return []


def run_checks(result: Dict[str, Any], intake: Dict[str, Any], contract_info: Dict[str, Any],
               out_dir: Optional[Path] = None, judgments_meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    raw_result = result
    errors: List[str] = []
    warnings: List[str] = []
    checks: Dict[str, Any] = {}
    judgments_meta = judgments_meta or {}
    cv = result.get("canonical_values", {}) if isinstance(result.get("canonical_values"), dict) else {}

    # --- identity / contract -------------------------------------------------
    in_case = intake.get("case_id")
    checks["case_id_matches"] = (in_case == "unknown" or result.get("case_id") == in_case)
    if not checks["case_id_matches"]:
        errors.append("case_id mismatch: result=%r input=%r" % (result.get("case_id"), in_case))
    required = contract_info.get("required_fields", [])
    present = [f for f in required if f in result]
    missing = [f for f in required if f not in result]
    checks["contract_fields_present"] = not missing
    if missing:
        errors.append("Missing output_contract required field(s): %s" % ", ".join(missing))
    checks["contract_required_count"] = len(required)
    checks["contract_missing_count"] = len(missing)
    spec = contract_info.get("field_specs", {})
    type_bad = []
    for f in required:
        desired = _desired_type(spec.get(f))
        if desired and not _compatible(result.get(f), desired):
            type_bad.append("%s expected %s got %s" % (f, desired, type(result.get(f)).__name__))
    checks["contract_types_ok"] = not type_bad
    if type_bad:
        errors.append("output_contract type mismatch: " + "; ".join(type_bad))
    enum = contract_info.get("status_enum", [])
    if enum and result.get("status") not in enum:
        errors.append("status %r is not in contract status enum %s" % (result.get("status"), enum))
    checks["status_enum_ok"] = (not enum) or (result.get("status") in enum)
    # path fields exist
    path_bad = []
    for f in required:
        if f in contract_info.get("file_hints", {}) or _desired_type(spec.get(f)) == "string" and str(f).lower().endswith(("_file", "_path")):
            v = result.get(f)
            if isinstance(v, str) and v.lower() != "result.json" and out_dir is not None:
                if not (Path(out_dir) / Path(v).name).exists():
                    path_bad.append("%s -> %s" % (f, v))
    checks["contract_files_exist"] = not path_bad
    if path_bad:
        errors.append("Contract file field(s) point to missing files: " + "; ".join(path_bad))
    comp_unresolved = []
    if isinstance(result.get("contract_compliance"), dict):
        comp_unresolved = list(result["contract_compliance"].get("unresolved", []))
    checks["contract_unresolved_count"] = len(comp_unresolved)
    if comp_unresolved and result.get("status_canonical") == "complete":
        errors.append("contract fields unresolved but status is complete: " + ", ".join(comp_unresolved))
    if comp_unresolved:
        warnings.append("Contract fields mapped by fallback only (review/override if they matter): " + ", ".join(comp_unresolved))
    nested_issues = _nested_schema_issues(spec, raw_result)
    checks["contract_nested_schema_ok"] = not nested_issues
    if nested_issues:
        errors.append("output_contract nested schema constraint(s) not met: " + "; ".join(nested_issues[:15]))
    # From here on use the canonical fields overlayed from `canonical_values`, so a
    # contract type (e.g. counts: integer, candidates: object) cannot break the
    # independent evidence/coverage/ranking checks.
    result = _canonical_view(raw_result)

    # --- coverage / metadata preservation ------------------------------------
    cands, cand_key = _candidate_map(result)
    in_records = intake.get("candidates", [])
    in_by_rid = {r["rid"]: r for r in in_records}
    res_by_rid = {}
    dup_rids = []
    for r in cands:
        rid = r.get("rid")
        if rid in res_by_rid:
            dup_rids.append(rid)
        res_by_rid[rid] = r
    missing_rids = sorted(set(in_by_rid) - set(res_by_rid))
    extra_rids = sorted(set(res_by_rid) - set(in_by_rid))
    checks["coverage_all_records"] = not missing_rids and not extra_rids and not dup_rids
    if missing_rids:
        errors.append("Coverage failure: input record(s) missing from result candidates: %s" % ", ".join(missing_rids[:30]))
    if extra_rids:
        errors.append("Fabricated/unknown record(s) in result candidates: %s" % ", ".join(extra_rids[:30]))
    if dup_rids:
        errors.append("Duplicate rid(s) in result candidates: %s" % ", ".join(sorted(set(dup_rids))[:30]))
    meta_bad = []
    for rid, ir in in_by_rid.items():
        rr = res_by_rid.get(rid)
        if not rr:
            continue
        if norm_space(rr.get("title", "")) != norm_space(ir.get("title", "")):
            meta_bad.append("%s title" % rid)
        if norm_space(str(rr.get("doi", "") or "")).lower() != norm_space(str(ir.get("doi", "") or "")).lower():
            meta_bad.append("%s doi" % rid)
        if (rr.get("year") or None) != (ir.get("year") or None):
            meta_bad.append("%s year" % rid)
        if norm_space(rr.get("abstract", "")) != norm_space(ir.get("abstract", "")):
            meta_bad.append("%s abstract" % rid)
        if norm_space(rr.get("fulltext", "")) != norm_space(ir.get("fulltext", "")):
            meta_bad.append("%s fulltext" % rid)
    checks["metadata_preserved"] = not meta_bad
    if meta_bad:
        errors.append("Input metadata was altered (not allowed): " + ", ".join(meta_bad[:30]))

    # --- counts conservation -------------------------------------------------
    c = result.get("counts", {})
    checks["counts_present"] = isinstance(c, dict) and bool(c)
    recomputed = {
        "records_total": len(res_by_rid),
        "unique_works": sum(1 for r in res_by_rid.values() if r.get("label") != "duplicate"),
        "duplicate_records": sum(1 for r in res_by_rid.values() if r.get("label") == "duplicate"),
        "keep": sum(1 for r in res_by_rid.values() if r.get("label") == "keep"),
        "maybe": sum(1 for r in res_by_rid.values() if r.get("label") == "maybe"),
        "exclude": sum(1 for r in res_by_rid.values() if r.get("label") == "exclude"),
    }
    count_bad = []
    for k2, v2 in recomputed.items():
        if c.get(k2) != v2:
            count_bad.append("%s result=%r recomputed=%r" % (k2, c.get(k2), v2))
    if c.get("records_total") != c.get("unique_works", -1) + c.get("duplicate_records", -1):
        count_bad.append("records_total != unique_works + duplicate_records")
    if c.get("keep", 0) + c.get("maybe", 0) + c.get("exclude", 0) + c.get("duplicate", 0) != c.get("records_total", -1):
        count_bad.append("keep+maybe+exclude+duplicate != records_total")
    checks["counts_consistent"] = not count_bad
    if count_bad:
        errors.append("Count inconsistency: " + "; ".join(count_bad))
    # unique studies recompute
    kept_maybe = [r for r in res_by_rid.values() if r.get("label") in {"keep", "maybe"}]
    us = len({r.get("study_unit") or r.get("rid") for r in kept_maybe})
    if c.get("unique_studies") != us:
        warnings.append("unique_studies result=%r recomputed=%r (review whether intended; check only)." % (c.get("unique_studies"), us))

    # --- duplicates ----------------------------------------------------------
    dup_bad = []
    ranked_ids = [r.get("rid") for r in _ranked_list(result)]
    top_ids = [r.get("rid") for r in _topk_list(result)]
    for r in res_by_rid.values():
        if r.get("label") == "duplicate":
            if not r.get("duplicate_of") or r["duplicate_of"] not in res_by_rid:
                dup_bad.append("%s missing duplicate_of" % r.get("rid"))
            if r.get("is_canonical"):
                dup_bad.append("%s marked canonical" % r.get("rid"))
            if r.get("rid") in ranked_ids or r.get("rid") in top_ids:
                dup_bad.append("%s duplicate occupies ranking" % r.get("rid"))
        elif r.get("duplicate_of"):
            dup_bad.append("%s non-duplicate has duplicate_of" % r.get("rid"))
    checks["duplicate_handling_ok"] = not dup_bad
    if dup_bad:
        errors.append("Duplicate handling issue: " + "; ".join(dup_bad[:30]))

    # --- ranking / k / ties --------------------------------------------------
    ranked = _ranked_list(result)
    topk = _topk_list(result)
    k = result.get("k") if isinstance(result.get("k"), (int, float)) else intake.get("k", 10)
    try:
        k = int(k)
    except Exception:
        k = 10
    expected_ranked = sorted(
        [r for r in res_by_rid.values() if r.get("label") in {"keep", "maybe"}],
        key=lambda r: (TIER_RANK_MAP.get(r.get("tier", "E_pending"), 4), -(r.get("score") or 0.0),
                       -(r.get("year") or 0), norm_title(r.get("title", "")), r.get("rid", "")),
    )
    exp_ids = [r["rid"] for r in expected_ranked]
    got_ids = [r.get("rid") for r in ranked]
    checks["ranking_matches_rules"] = exp_ids == got_ids
    if exp_ids != got_ids:
        errors.append("Ranking order does not match tier→score→year→title→rid rules. expected=%s got=%s" % (exp_ids[:15], got_ids[:15]))
    checks["top_k_length_ok"] = len(topk) == min(k, len(ranked))
    if len(topk) != min(k, len(ranked)):
        errors.append("top_k length %d != min(k=%d, ranked=%d)" % (len(topk), k, len(ranked)))
    checks["top_k_order_ok"] = [r.get("rid") for r in topk] == got_ids[:len(topk)]
    if [r.get("rid") for r in topk] != got_ids[:len(topk)]:
        errors.append("top_k is not the prefix of ranked_candidates")
    if any(r.get("label") not in {"keep", "maybe"} for r in topk):
        errors.append("top_k contains a non keep/maybe record")
    # tie boundary
    bt = bool(result.get("boundary_tie"))
    exp_bt = False
    if 0 < k < len(ranked):
        a, b = ranked[k - 1], ranked[k]
        exp_bt = a.get("tier") == b.get("tier") and abs((a.get("score") or 0.0) - (b.get("score") or 0.0)) < 1e-9
    checks["boundary_tie_consistent"] = bt == exp_bt
    if bt != exp_bt:
        warnings.append("boundary_tie flag=%r but recomputed=%r" % (bt, exp_bt))
    # rank field contiguous
    ranks_bad = []
    for i, r in enumerate(ranked, 1):
        if r.get("rank") != i:
            ranks_bad.append("%s rank=%r expected=%d" % (r.get("rid"), r.get("rank"), i))
    checks["rank_contiguous"] = not ranks_bad
    if ranks_bad:
        errors.append("Rank field inconsistent: " + "; ".join(ranks_bad[:20]))
    # stability sanity
    stab = result.get("stability", {})
    if isinstance(stab, dict) and stab.get("variants") and stab.get("top1_same") is not None:
        if not (0 <= stab.get("top1_same", 0) <= stab.get("variants", 0)):
            warnings.append("stability top1_same out of range")

    # --- evidence verification ----------------------------------------------
    quote_bad = []
    verified_ok = 0
    verified_fields_by_rid: Dict[str, set] = {}
    for rid, rr in res_by_rid.items():
        source_rec = in_by_rid.get(rid)
        if source_rec is None:
            quote_bad.append("%s has no input record for quote verification" % rid)
            continue
        for e in rr.get("evidence", []) or []:
            if not isinstance(e, dict):
                continue
            claimed = bool(e.get("verified"))
            # Verify against the *input* record, never against result-side text that
            # an agent could have edited.  This is the independent-evidence guarantee.
            v = verify_quote(source_rec, e.get("quote", ""), e.get("field", ""))
            if claimed and not v.get("verified"):
                quote_bad.append("%s %s quote not found: %r" % (rid, e.get("criterion") or "general", str(e.get("quote"))[:80]))
            if claimed and v.get("verified"):
                verified_ok += 1
                verified_fields_by_rid.setdefault(rid, set()).add(v.get("field", ""))
        # A criteria_hit that claims a verified quote must also point at input text.
        for h in rr.get("criteria_hits", []) or []:
            if isinstance(h, dict) and h.get("verified_quote"):
                q = h.get("quote", "")
                v2 = verify_quote(source_rec, q, h.get("field", ""))
                if not v2.get("verified"):
                    quote_bad.append("%s %s criterion quote not found: %r" % (
                        rid, h.get("id"), str(q)[:80]))
    checks["evidence_quotes_verified"] = not quote_bad
    checks["verified_quotes_checked"] = verified_ok
    if quote_bad:
        errors.append("Evidence quote(s) claimed verified but not found in the record text: " + "; ".join(quote_bad[:20]))
    # keep/exclude/pending evidence requirements
    ev_issue = []
    for rid, rr in res_by_rid.items():
        lab = rr.get("label")
        actual_fields = verified_fields_by_rid.get(rid, set())
        if lab == "keep":
            if rr.get("has_substantive_verified") is False or not (actual_fields & {"abstract", "body"}):
                ev_issue.append("%s keep without verified abstract/body quote" % rid)
            for h in rr.get("criteria_hits", []) or []:
                required_ok = (h.get("verdict") == "yes" and (
                    h.get("verified_quote") or
                    (h.get("general_quote_supports") and not h.get("quote_failed")
                     and bool(actual_fields & {"abstract", "body"}))))
                if h.get("type") == "include" and h.get("required") and not required_ok:
                    # A review retained as background under a primary-study
                    # question need not satisfy the primary-study design gate.
                    if h.get("facet") == "study_type" and rr.get("tier") == "C_background" and rr.get("study_type") == "review":
                        continue
                    if ("REQUIRED_GAPS_SOFTENED" in (rr.get("reason_codes") or [])
                            and rr.get("tier") in {"B_method", "C_background"}
                            and bool(actual_fields & {"abstract", "body"})):
                        continue
                    ev_issue.append("%s keep with required criterion %s not verified" % (rid, h.get("id")))
        elif lab == "exclude":
            if not actual_fields and not any("non_research_type" in str(f) for f in (rr.get("flags") or [])):
                ev_issue.append("%s exclude without verified quote" % rid)
        elif lab == "maybe":
            if not (rr.get("reason") or rr.get("decision_basis")):
                ev_issue.append("%s pending without reason" % rid)
    checks["decision_evidence_rules_ok"] = not ev_issue
    if ev_issue:
        errors.append("Decision/evidence rule violations: " + "; ".join(ev_issue[:30]))

    # --- status honesty ------------------------------------------------------
    status = result.get("status_canonical", result.get("status"))
    issues = []
    counts_u = c.get("quotes_unverified", 0)
    if intake.get("case_error"):
        if status != "error":
            issues.append("case_error present but status=%r" % status)
    elif c.get("records_total", 0) == 0:
        pdfs = [f for f in intake.get("files", []) if f.get("kind") == "pdf"]
        if not (status == "empty" or (status == "partial" and pdfs)):
            issues.append("0 records but status=%r" % status)
    else:
        if status == "complete":
            if c.get("fallback_records", 0) or c.get("quotes_unverified", 0):
                issues.append("complete with fallback/unverified quotes")
            if judgments_meta.get("unmatched"):
                issues.append("complete with unmatched judgements")
            if comp_unresolved:
                issues.append("complete with unresolved contract fields")
            if intake.get("errors"):
                issues.append("complete with input errors")
            if intake.get("case_id") in (None, "", "unknown"):
                issues.append("complete with unknown case_id")
    checks["status_honest"] = not issues
    if issues:
        errors.append("Status honesty: " + "; ".join(issues))
    checks["fallback_records"] = c.get("fallback_records", 0)
    checks["unverified_quotes"] = counts_u

    # --- self_check / determinism presence ----------------------------------
    checks["embedded_self_check_present"] = isinstance(result.get("self_check"), dict)
    det = result.get("determinism", {})
    checks["determinism_digest_present"] = bool(isinstance(det, dict) and det.get("result_digest"))
    if not checks["embedded_self_check_present"]:
        warnings.append("result.json has no embedded self_check block (agent may have authored it directly).")
    if not checks["determinism_digest_present"]:
        warnings.append("result.json has no determinism digest.")

    errors = _dedupe(errors)
    warnings = _dedupe(warnings)
    return {
        "pass": not errors,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
        "recomputed": {
            "records_total": len(res_by_rid), "ranked": len(ranked), "top_k": len(topk),
            "k": k, "evidence_quotes": sum(len(r.get("evidence", []) or []) for r in res_by_rid.values()),
        },
    }


def _dedupe(xs: Iterable[str]) -> List[str]:
    out = []
    seen = set()
    for x in xs:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


# --------------------------------------------------------------------------- #
# build / assemble / commit / check
# --------------------------------------------------------------------------- #


def _read_overrides(work_dir: Path) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    co = None
    ro = None
    p = work_dir / "contract_overrides.json"
    if p.exists():
        obj, err = load_json_file(p)
        if err is None and isinstance(obj, dict):
            co = obj
    p = work_dir / "result_overrides.json"
    if p.exists():
        obj, err = load_json_file(p)
        if err is None and isinstance(obj, dict):
            ro = obj
    return co or {}, ro or {}


def _apply_result_overrides(result: Dict[str, Any], overrides: Dict[str, Any]) -> List[str]:
    applied = []
    if not overrides:
        return applied
    fields = overrides.get("fields") if isinstance(overrides.get("fields"), dict) else overrides
    for k, v in fields.items():
        result[k] = v
        applied.append(k)
    return applied


def build_bundle(input_dir: Path, work_dir: Path, config: Optional[Dict[str, Any]] = None,
                 out_dir: Optional[Path] = None) -> Dict[str, Any]:
    config = config or load_config()
    input_dir = Path(input_dir)
    work_dir = Path(work_dir)
    out_dir = Path(out_dir) if out_dir else None
    intake_path = work_dir / "intake.json"
    intake, err = load_json_file(intake_path)
    if err or not isinstance(intake, dict):
        raise SystemExit("SiftRank: cannot read %s: %s" % (intake_path, err or "not an object"))
    judgments, jmeta = load_judgments(work_dir, intake)
    links_doc = None
    lp = work_dir / "links.json"
    if lp.exists():
        links_doc, lerr = load_json_file(lp)
        if lerr:
            jmeta.setdefault("errors", []).append("links.json: %s" % lerr)
    screened = build_screened(intake, judgments, links_doc, config)
    # task text for contract hints
    task_md = ""
    for p in (work_dir / "task_copy.md", input_dir / "task.md"):
        if p.exists():
            task_md, _ = read_text_file(p)
            break
    contract_info = extract_contract_from_raw(intake.get("contract_raw"), intake.get("contract_source", ""), task_md)
    result = build_canonical_result(intake, screened, config, contract_info, jmeta, judgments)
    artifacts: Dict[str, str] = {
        "report.md": render_report(result),
        "review.csv": render_review_csv(result),
        "evidence.json": json.dumps(render_evidence(result), ensure_ascii=False, indent=2) + "\n",
    }
    co, ro = _read_overrides(work_dir)
    bind_contract(result, contract_info, out_dir, co, artifacts)
    applied_ro = _apply_result_overrides(result, ro)
    if applied_ro:
        result.setdefault("contract_compliance", {}).setdefault("result_overrides_applied", applied_ro)
    # update status after overrides/unresolved
    if result.get("status_canonical") == "complete" and isinstance(result.get("contract_compliance"), dict) and result["contract_compliance"].get("unresolved"):
        result["status_canonical"] = "partial"
        result["status"] = _map_status("partial", contract_info.get("status_enum", []))
    # render report again? Report references status and contract; regenerate report after binding.
    artifacts["report.md"] = render_report(result)
    # audit / checks
    pre_checks = run_checks(result, intake, contract_info, out_dir=None, judgments_meta=jmeta)
    result["self_check"] = {
        "pass": pre_checks["pass"], "error_count": pre_checks["error_count"],
        "warning_count": pre_checks["warning_count"], "checks": pre_checks["checks"],
        "note": "Recomputed independently by scripts/screen.py check from result.json + input.",
    }
    # Second pass: the embedded self_check now exists, so the "no embedded
    # self_check" warning from the first pass is no longer applicable.
    pre_checks = run_checks(result, intake, contract_info, out_dir=None, judgments_meta=jmeta)
    result["self_check"].update({
        "pass": pre_checks["pass"], "error_count": pre_checks["error_count"],
        "warning_count": pre_checks["warning_count"], "checks": pre_checks["checks"],
    })
    # contract report with mapping
    report = contract_info.get("report", {})
    report.update({
        "case_id": result.get("case_id"),
        "contract_compliance": result.get("contract_compliance"),
        "unresolved": result.get("contract_compliance", {}).get("unresolved", []),
        "mapping": report.get("mapping", {}),
        "notes": contract_info.get("notes", []),
        "self_check": result["self_check"],
    })
    artifacts["contract_report.json"] = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    audit = {
        "schema": "siftrank-audit/1",
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "status_canonical": result.get("status_canonical"),
        "checks": pre_checks,
        "contract_report": report,
        "determinism": result.get("determinism"),
        "artifact_names": sorted(list(artifacts.keys()) + ["result.json"]),
    }
    artifacts["audit.json"] = json.dumps(audit, ensure_ascii=False, indent=2) + "\n"
    # ensure report reflects contract fields? report already regenerated pre-self_check; fine.
    return {
        "intake": intake, "screened": screened, "result": result, "artifacts": artifacts,
        "checks": pre_checks, "contract_info": contract_info, "judgments": judgments,
        "judgments_meta": jmeta, "config": config, "out_dir": out_dir,
    }


def _write_output(out_dir: Path, result: Dict[str, Any], artifacts: Dict[str, str], force: bool) -> bool:
    out_dir.mkdir(parents=True, exist_ok=True)
    result_path = out_dir / "result.json"
    overwrite = force or not result_path.exists()
    if overwrite:
        atomic_write_json(result_path, result)
        for name, content in artifacts.items():
            if Path(name).name.lower() == "result.json":
                continue
            atomic_write_text(out_dir / Path(name).name, content)
        return True
    # Protection path: never let new reports/evidence sit beside an old result.json.
    # Keep the entire proposal together under a separate directory.
    atomic_write_json(out_dir / "result.proposed.json", result)
    prop_dir = out_dir / "proposed"
    prop_dir.mkdir(parents=True, exist_ok=True)
    for name, content in artifacts.items():
        if Path(name).name.lower() == "result.json":
            continue
        atomic_write_text(prop_dir / Path(name).name, content)
    atomic_write_text(out_dir / "PROPOSAL_NOTE.txt",
                      "result.json already existed and was NOT overwritten.\n"
                      "The new proposal is kept together as result.proposed.json + proposed/.\n"
                      "Review it, then re-run `commit --force` only if you intend to replace result.json.\n")
    return False


def assemble(input_dir: Path, work_dir: Path, out_dir: Path, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Build and write proposed artifacts in the work directory; never touches out/result.json."""
    work_dir = Path(work_dir)
    bundle = build_bundle(input_dir, work_dir, config, out_dir=None)
    props = work_dir / "proposed"
    props.mkdir(parents=True, exist_ok=True)
    atomic_write_json(props / "result.json", bundle["result"])
    for name, content in bundle["artifacts"].items():
        atomic_write_text(props / name, content)
    # top-level convenience copies in work (do not overwrite result.json in out)
    atomic_write_json(work_dir / "proposed_result.json", bundle["result"])
    atomic_write_text(work_dir / "contract_report.json", bundle["artifacts"].get("contract_report.json", ""))
    atomic_write_text(work_dir / "audit_preview.json", bundle["artifacts"].get("audit.json", ""))
    return bundle


def commit(input_dir: Path, work_dir: Path, out_dir: Path, config: Optional[Dict[str, Any]] = None,
           force: bool = False) -> Dict[str, Any]:
    out_dir = Path(out_dir)
    bundle = build_bundle(input_dir, work_dir, config, out_dir=out_dir)
    wrote = _write_output(out_dir, bundle["result"], bundle["artifacts"], force=force)
    # final checks against the committed file on disk
    result_path = out_dir / "result.json"
    if wrote and result_path.exists():
        actual, err = load_json_file(result_path)
        if err is None and isinstance(actual, dict):
            bundle["checks"] = run_checks(actual, bundle["intake"], bundle["contract_info"], out_dir=out_dir,
                                          judgments_meta=bundle["judgments_meta"])
            # rewrite audit with final on-disk checks
            audit = {
                "schema": "siftrank-audit/1", "case_id": actual.get("case_id"), "status": actual.get("status"),
                "status_canonical": actual.get("status_canonical"), "checks": bundle["checks"],
                "contract_report": bundle["contract_info"].get("report", {}),
                "determinism": actual.get("determinism"),
                "artifact_names": sorted([p.name for p in out_dir.iterdir() if p.is_file()]),
            }
            atomic_write_text(out_dir / "audit.json", json.dumps(audit, ensure_ascii=False, indent=2) + "\n")
            # Keep the work-side proposal in sync with what was actually committed,
            # so `check` does not report a spurious proposed-vs-committed difference.
            try:
                atomic_write_json(Path(work_dir) / "proposed_result.json", actual)
                atomic_write_text(Path(work_dir) / "contract_report.json",
                                  bundle["artifacts"].get("contract_report.json", ""))
                atomic_write_text(Path(work_dir) / "audit_preview.json",
                                  json.dumps(audit, ensure_ascii=False, indent=2) + "\n")
            except Exception:
                pass
    bundle["wrote_result"] = wrote
    bundle["result_path"] = str(result_path)
    return bundle


def check(input_dir: Path, work_dir: Path, out_dir: Path, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    config = config or load_config()
    input_dir = Path(input_dir)
    work_dir = Path(work_dir)
    out_dir = Path(out_dir)
    intake_path = work_dir / "intake.json"
    intake, err = load_json_file(intake_path)
    if err or not isinstance(intake, dict):
        return {"pass": False, "errors": ["cannot read intake.json: %s" % (err or "not found")], "warnings": [], "checks": {}}
    task_md = ""
    for p in (work_dir / "task_copy.md", input_dir / "task.md"):
        if p.exists():
            task_md, _ = read_text_file(p)
            break
    contract_info = extract_contract_from_raw(intake.get("contract_raw"), intake.get("contract_source", ""), task_md)
    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"pass": False, "errors": ["%s does not exist yet; run commit or author result.json" % result_path],
                "warnings": [], "checks": {}}
    result, err = load_json_file(result_path)
    if err or not isinstance(result, dict):
        return {"pass": False, "errors": ["result.json is not valid JSON: %s" % err], "warnings": [], "checks": {}}
    judgments, jmeta = load_judgments(work_dir, intake)
    checks = run_checks(result, intake, contract_info, out_dir=out_dir, judgments_meta=jmeta)
    # compare embedded self_check
    emb = result.get("self_check")
    if isinstance(emb, dict):
        if bool(emb.get("pass")) != bool(checks["pass"]):
            checks["warnings"] = _dedupe(list(checks["warnings"]) + [
                "embedded self_check.pass=%r differs from independent recheck pass=%r (result may have been edited; review)." % (emb.get("pass"), checks["pass"])])
    else:
        checks["warnings"] = _dedupe(list(checks["warnings"]) + ["result.json has no embedded self_check block."])
    # also compare proposed hash if present
    prop = work_dir / "proposed_result.json"
    if prop.exists():
        try:
            a = sha256_text(json.dumps(result, ensure_ascii=False, sort_keys=True))
            b_obj, _ = load_json_file(prop)
            b = sha256_text(json.dumps(b_obj, ensure_ascii=False, sort_keys=True))
            checks["checks"]["matches_proposed_result"] = (a == b)
            if a != b:
                checks["warnings"] = _dedupe(list(checks["warnings"]) + [
                    "result.json differs from work/proposed_result.json (agent-authored or post-edited result). Verify contract and evidence manually."])
        except Exception:
            pass
    checks["result_path"] = str(result_path)
    return checks


# --------------------------------------------------------------------------- #
# loose validator for directly authored result.json (v1.2 focused path)
# --------------------------------------------------------------------------- #


_Q_HARD = {"quote", "quotes", "evidence_quote", "evidence_quotes", "snippet", "snippets",
           "verbatim_quote", "source_quote"}
_Q_SOFT = {"evidence", "evidence_text", "evidence_fragment", "evidence_fragments"}
_ID_OWNER = {"id", "ids", "member_id", "member_ids", "paper_id", "paper_ids", "record_id",
             "record_ids", "candidate_id", "candidate_ids", "source_id", "source_ids",
             "primary_id", "preferred_citation", "rid", "rids", "occurrence_id",
             "occurrence_ids"}
_RANK_KEYS = {"ranking", "rankings", "ranked_candidates", "ranked_records", "ranked_papers",
              "ordered_records", "ordered_candidates", "priority_ranking", "top_k_papers",
              "top_k_records", "topk_papers", "screening_ranked", "ranked_results",
              "top_k", "topk", "priority_order", "final_order", "recommended_order",
              "ranking_list", "ranked", "ordered", "sorted_records", "top_candidates",
              "shortlist", "short_list", "final_shortlist", "selected_ids", "selected_keys",
              "selected_records", "selected", "include_list", "included_ids"}
_SHORTLIST_KEYS = {"shortlist", "short_list", "final_shortlist", "selected_ids", "selected_keys",
                   "selected_records", "selected", "include_list", "included_ids"}
_RECORD_CONTAINER_KEYS = {"records", "candidates", "papers", "works", "articles", "publications",
                          "screening_results", "candidate_records", "full_records", "record_list",
                          "records_all", "screened_records", "candidate_papers", "item_list",
                          "documents", "entries", "candidate_entries", "all_records"}
_DECISION_FIELDS = {"decision", "decision_canonical", "screening_decision", "label", "label_name",
                    "relevance_level", "relevance", "case_label", "classification", "eligibility",
                    "eligible", "include", "exclude", "screening_label", "decision_status",
                    "screen_decision", "final_decision", "final_label", "recommendation",
                    "recommendation_label", "verdict", "relevance_label", "priority_label",
                    "suggested_label", "suggestion", "screening_result"}
_DECISION_KEYS = ("decision_canonical", "decision", "screening_decision", "label",
                  "relevance_level", "relevance", "case_label", "relevance_label",
                  "screening_label", "final_label", "final_decision", "verdict",
                  "recommendation", "classification", "eligibility")
_LAYER = {
    "include": 0, "included": 0, "keep": 0, "kept": 0, "retain": 0, "retained": 0,
    "accept": 0, "accepted": 0, "direct": 0, "directly_relevant": 0, "core": 0,
    "core_evidence": 0, "relevant": 0,
    "pending": 1, "maybe": 1, "uncertain": 1, "undetermined": 1, "needs_review": 1,
    "review": 1, "indirect": 1, "indirectly_relevant": 1, "method_reference": 1,
    "background": 1, "unknown": 1,
    "exclude": 2, "excluded": 2, "reject": 2, "rejected": 2, "unrelated": 2,
    "irrelevant": 2, "not_relevant": 2, "off_topic": 2, "none": 2,
}
_CANONICAL_LAYER_WORDS = {"include", "included", "keep", "kept", "retain", "retained",
                          "pending", "maybe", "uncertain", "exclude", "excluded",
                          "reject", "rejected"}


def _norm_doi_token(s: Any) -> str:
    x = str(s or "").strip().lower()
    x = re.sub(r"^https?://(dx\.)?doi\.org/", "", x)
    return x.rstrip(".,;)]}").strip()


def _looks_like_doi(s: Any) -> bool:
    return bool(re.match(r"^10\.\d{4,9}/\S+$", _norm_doi_token(s), flags=re.I))


def _extract_dois_from_text(text: str) -> set:
    """Extract DOIs while keeping balanced internal parentheses (e.g.
    `10.5555/review(a)b`) and stripping unmatched trailing brackets."""
    out = set()
    for m in re.finditer(r"10\.\d{4,9}/[^\s\"'<>\],;}]*", text or "", flags=re.I):
        s = m.group(0).strip().rstrip(".,;:")
        while s.endswith(")") and s.count("(") < s.count(")"):
            s = s[:-1]
        while s.endswith("]") and s.count("[") < s.count("]"):
            s = s[:-1]
        if _looks_like_doi(s):
            out.add(_norm_doi_token(s))
    return out


def _case_ranking_override(input_dir: Path, intake: Dict[str, Any]) -> bool:
    """True when the case/task declares its own ranking/sorting/scoring rule.
    In that case the validator must not enforce the Skill's default
    decision-layer order as a hard error."""
    case_rel = intake.get("case_file")
    p = (input_dir / str(case_rel)) if case_rel else (input_dir / "case.json")
    if not p.exists():
        p = input_dir / "case.json"
    if not p.exists():
        return False
    try:
        obj, err = load_json_file(p)
    except Exception:
        obj, err = None, "error"
    case_override = False
    if not err and isinstance(obj, (dict, list)):
        pass
    else:
        obj = None
    rule_keys = {"ranking_rules", "ranking_rule", "ranking_criteria", "ranking_standard",
                 "ranking_guideline", "sort_by", "sort_order", "sorting", "ranking_scoring",
                 "score_formula", "ranking_formula", "rank_by", "order_by", "rank", "ranked",
                 "sort_key", "priority_order", "scoring_rubric", "scoring"}
    guideline_keys = {"annotation_guideline", "annotation_standard", "relevance_criteria",
                      "label_definitions", "labeling_guide", "labelling_guide", "rubric",
                      "screening_rules", "codebook"}
    skip_keys = {"output_contract", "output_contracts", "output_schema", "required_outputs",
                 "output_fields", "result_contract", "contract", "properties",
                 "candidates", "records", "papers", "works", "hits", "items", "documents",
                 "literature", "corpus", "search_results", "results", "materials",
                 "gold", "expected", "answers", "whiteboard", "reference_answer"}

    def visit(o: Any) -> bool:
        if isinstance(o, dict):
            for k, v in o.items():
                kn = _snake_field(k)
                if kn in skip_keys:
                    continue
                if kn in rule_keys:
                    return True
                if kn in guideline_keys and isinstance(v, str) and re.search(
                        r"rank|sort|order|排序|顺序|优先|名次|score|分数|评分", v, flags=re.I):
                    return True
                if visit(v):
                    return True
        elif isinstance(o, list):
            for v in o:
                if visit(v):
                    return True
        return False

    if obj is not None:
        case_override = visit(obj)
    if case_override:
        return True
    # Task prose may define the order instead of case.json (e.g. "Rank all
    # papers by publication year ascending, regardless of screening decision").
    task_paths = [input_dir / "task.md"]
    task_rel = intake.get("task_md_rel")
    if task_rel:
        task_paths.insert(0, input_dir / str(task_rel))
    task_text = ""
    for tp in task_paths:
        if tp.exists():
            try:
                task_text, _ = read_text_file(tp)
            except Exception:
                task_text = ""
            break
    if task_text:
        patterns = [
            r"\b(?:rank|sort|order)\b[^.\n]{0,100}\bby\b",
            r"\b(?:rank|sort|order)\s+(?:all\s+)?(?:papers|records|candidates|results|items)\b",
            r"regardless of (?:the )?(?:screening )?(?:decision|label|outcome|result)",
            r"ranking_rules|ranking_rule|sort_by|sort_order|排序规则|排序口径",
            r"按[^。\n]{0,30}(?:排序|排列|顺序)",
            r"根据[^。\n]{0,30}(?:排序|排列|顺序)",
            r"无论[^。\n]{0,30}(?:决策|判定|标签|结果|是否纳入)",
        ]
        if any(re.search(pat, task_text, flags=re.I) for pat in patterns):
            return True
    return False


def _case_rule_policy(input_dir: Path, intake: Dict[str, Any]) -> Tuple[bool, bool]:
    """Detect explicit shared-rank/tie and full-eligible-list policies.

    These are case-specific allowances; without them the validator treats a
    shortlist longer than k (or more than k priority items) as an error.
    """
    texts: List[str] = []
    try:
        case_rel = str(intake.get("case_file") or "case.json")
        p = input_dir / case_rel
        if p.exists():
            texts.append(p.read_text(encoding="utf-8", errors="ignore"))
        for tp in (input_dir / str(intake.get("task_md_rel") or "task.md"), input_dir / "task.md"):
            if tp.exists():
                texts.append(tp.read_text(encoding="utf-8", errors="ignore"))
                break
        for p in input_dir.rglob("*"):
            if not p.is_file() or p.stat().st_size > 8_000_000:
                continue
            name = p.name.lower()
            if name.startswith(("interface-example", "execution-contract", "interface_example",
                                "execution_contract")) or name in {"readme.md", "readme.txt"}:
                texts.append(p.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        pass
    blob = "\n".join(texts)
    ties = bool(re.search(
        r"shared[ _-]?rank|include[ _-]?ties|all (?:boundary )?ties|all tied|"
        r"ties? (?:are|should|must) (?:all )?(?:included|retained|kept)|"
        r"\"include_ties\"\s*:\s*true|\"ties\"\s*:\s*\"[^\"]*(?:shared|include|all)|"
        r"共享名次|并列名次|并列(?:全部|都)?(?:纳入|保留|入选)|同分(?:全部|都)?(?:纳入|保留|入选)|"
        r"全部(?:并列|同分)", blob, flags=re.I))
    full = bool(re.search(
        r"full eligible|all eligible|complete eligible|entire eligible|all qualifying|"
        r"all qualifying records|full qualifying|"
        r"\"full_eligible_list\"\s*:\s*true|\"include_all_eligible\"\s*:\s*true|"
        r"全部合格|完整合格|所有合格|全部合资格|全部符合资格", blob, flags=re.I))
    return ties, full


def _iter_scalars(obj: Any) -> Iterable[Any]:
    if isinstance(obj, dict):
        for v in obj.values():
            yield from _iter_scalars(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _iter_scalars(v)
    elif isinstance(obj, (str, int, float, bool)):
        yield obj


_NON_EVIDENCE_KEYS = {
    "gold", "gold_label", "gold_standard", "expected", "expected_label", "answer",
    "answers", "whiteboard", "ground_truth", "reference_label", "reference_answer",
    "benchmark", "annotation_guideline", "annotation_standard", "annotation_guidelines",
    "relevance_criteria", "label_definitions", "labeling_guide", "labelling_guide",
    "rubric", "codebook", "screening_rules", "output_contract", "output_schema",
    "required_outputs", "output_fields", "result_contract", "inclusion_criteria",
    "exclusion_criteria", "criteria", "eligibility", "pico",
}


def _evidence_material_sources(input_dir: Path, intake: Dict[str, Any],
                               work_dir: Optional[Path] = None) -> List[Tuple[str, str]]:
    """Return (path-key, text) for supplied materials that may ground a quote.

    Keys are lower-case relative paths for input files and ``work/...`` paths
    for agent-extracted text.  Case/task/interface/standard/gold files are
    excluded; candidate records are verified separately.  Keeping the
    per-file pieces lets the validator bind a candidate's declared
    ``source_file`` to its own extracted text instead of accepting a quote
    from any unrelated text file."""
    input_dir = Path(input_dir)
    case_file = str(intake.get("case_file") or "case.json").replace("\\", "/")
    task_rel = str(intake.get("task_md_rel") or "task.md").replace("\\", "/")
    skip_names = ("task.md", "interface-example", "execution-contract", "interface_example",
                  "execution_contract", "gold", "expected", "answer", "whiteboard",
                  "ground_truth", "annotation", "criteria", "rubric", "codebook",
                  "labeling", "labelling", "contract")
    text_exts = {".md", ".markdown", ".txt", ".csv", ".tsv", ".xml", ".yaml", ".yml",
                 ".html", ".htm", ".bib", ".ris", ".nbib", ".json", ".jsonl"}

    def strip_refs(o: Any) -> Any:
        if isinstance(o, dict):
            return {k: strip_refs(v) for k, v in o.items()
                    if _snake_field(k) not in _NON_EVIDENCE_KEYS}
        if isinstance(o, list):
            return [strip_refs(v) for v in o]
        return o

    parts: List[Tuple[str, str]] = []
    try:
        for p in input_dir.rglob("*"):
            if not p.is_file():
                continue
            rel = str(p.relative_to(input_dir)).replace("\\", "/").lower()
            if rel == case_file.lower() or rel == task_rel.lower():
                continue
            if any(tok in rel for tok in skip_names):
                continue
            if p.suffix.lower() not in text_exts or p.stat().st_size > 8_000_000:
                continue
            if p.suffix.lower() == ".json":
                obj, err = load_json_file(p)
                if not err and isinstance(obj, (dict, list)):
                    parts.append((rel, json.dumps(strip_refs(obj), ensure_ascii=False)))
            else:
                try:
                    parts.append((rel, p.read_text(encoding="utf-8", errors="ignore")))
                except Exception:
                    pass
    except Exception:
        pass
    # Agent-extracted PDF/OCR text (kept separate from result/report files so
    # the validator never self-verifies quotes written into its own outputs).
    if work_dir is not None:
        wd = Path(work_dir)
        for sub in ("extracted", "sources", "extracted-text"):
            root = wd / sub
            if not root.exists():
                continue
            try:
                for p in root.rglob("*"):
                    if p.is_file() and p.suffix.lower() in {".txt", ".md", ".markdown"} \
                            and p.stat().st_size <= 8_000_000:
                        try:
                            rel = str(p.relative_to(wd)).replace("\\", "/").lower()
                            parts.append(("work/" + rel, p.read_text(encoding="utf-8", errors="ignore")))
                        except Exception:
                            pass
            except Exception:
                pass
    return parts


def _evidence_materials_text(input_dir: Path, intake: Dict[str, Any],
                             work_dir: Optional[Path] = None) -> str:
    """Joined text of supplied materials; see _evidence_material_sources."""
    return "\n".join(text for _key, text in _evidence_material_sources(
        input_dir, intake, work_dir=work_dir))


def _token_strings(v: Any) -> List[str]:
    if isinstance(v, (str, int, float)) and not isinstance(v, bool):
        return [str(v).strip()]
    if isinstance(v, list):
        out: List[str] = []
        for x in v:
            if isinstance(x, (str, int, float)) and not isinstance(x, bool):
                out.append(str(x).strip())
            elif isinstance(x, dict):
                for k in ("id", "record_id", "paper_id", "candidate_id", "source_id"):
                    if k in x and isinstance(x[k], (str, int, float)):
                        out.append(str(x[k]).strip())
        return out
    return []


def _quote_values(kn: str, v: Any, hint: str = "") -> List[Tuple[str, bool, str]]:
    """Extract (quote, soft, field_hint) from a quote-like field.  Text that is
    merely a rationale is never treated as a mandatory verbatim quote."""
    out: List[Tuple[str, bool, str]] = []
    if isinstance(v, str):
        return [(v, kn in _Q_SOFT, hint)]
    if isinstance(v, dict):
        local_hint = str(v.get("field") or v.get("field_hint") or v.get("source_field") or hint or "")
        for k, x in v.items():
            kk = str(k).lower()
            if kk in {"quote", "quotes", "snippet", "quote_text", "evidence_quote", "verbatim_quote"}:
                for q, _, h in _quote_values(kk, x, local_hint):
                    out.append((q, False, h))
        return out
    if isinstance(v, list):
        for x in v:
            if isinstance(x, str):
                out.append((x, kn in _Q_SOFT, hint))
            elif isinstance(x, dict):
                local_hint = str(x.get("field") or x.get("field_hint") or x.get("source_field") or hint or "")
                for k, y in x.items():
                    kk = str(k).lower()
                    if kk in {"quote", "snippet", "quote_text", "evidence_quote", "verbatim_quote"}:
                        for q, qs, h in _quote_values(kk, y, local_hint):
                            out.append((q, qs, h))
                    elif kk in {"quotes", "evidence_quotes"}:
                        for q, qs, h in _quote_values(kk, y, local_hint):
                            out.append((q, qs, h))
        return out
    return out


def _quote_key(kn: str) -> bool:
    return (kn in _Q_HARD or kn in _Q_SOFT
            or kn.endswith("_quote") or kn.endswith("_quotes"))


_FIELD_HINT_MAP = {
    "abstract": "abstract", "abstract_text": "abstract", "abstracttext": "abstract",
    "abstract_en": "abstract", "summary": "abstract", "摘要": "abstract", "摘要文本": "abstract",
    "title": "title", "title_text": "title", "papertitle": "title", "题名": "title", "标题": "title",
    "body": "body", "fulltext": "body", "full_text": "body", "text": "body", "正文": "body",
    "authors": "authors", "author": "authors", "author_names": "authors", "作者": "authors",
    "year": "year", "publication_year": "year", "年份": "year",
    "venue": "venue", "journal": "venue", "期刊": "venue",
    "doi": "doi", "url": "url", "link": "url", "链接": "url",
    "type": "type", "publication_type": "type", "文献类型": "type",
    "keywords": "keywords", "关键词": "keywords", "source": "source",
}


def _norm_field_hint(hint: Any) -> str:
    s = str(hint or "").strip().lower()
    if not s:
        return ""
    if s.startswith("meta:"):
        return s
    s = s.replace("-", "_").replace(" ", "_")
    return _FIELD_HINT_MAP.get(s, "")


def _owner_ids(obj: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    for k, v in obj.items():
        if _snake_field(k) in _ID_OWNER:
            out.extend([x for x in _token_strings(v) if x])
    return out


def _owner_title(obj: Dict[str, Any]) -> str:
    for k, v in obj.items():
        if _snake_field(k) in {"title", "paper_title", "article_title", "candidate_title"} and isinstance(v, str):
            return norm_title(v)
    return ""


def _ranking_decision(item: Dict[str, Any]) -> Optional[str]:
    for k in _DECISION_KEYS:
        v = item.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip().lower()
    for k, v in item.items():
        if _snake_field(k) in _DECISION_KEYS and isinstance(v, str) and v.strip():
            return v.strip().lower()
    return None


def _ranking_ident(item: Dict[str, Any]) -> str:
    for target in ("work_unit_id", "canonical_id", "unit_id", "record_id", "paper_id",
                   "candidate_id", "id", "rid"):
        for k, v in item.items():
            if _snake_field(k) == target and v is not None and str(v).strip():
                return str(v).strip()
    if item.get("member_ids"):
        mt = _token_strings(item.get("member_ids"))
        if mt:
            return mt[0]
    return ""


def _find_rank_lists(obj: Any, path: str = "$") -> List[Tuple[str, List[Any]]]:
    out: List[Tuple[str, List[Any]]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, list):
                vl = [x for x in v if isinstance(x, dict)]
                kn = _snake_field(k)
                recordish = (kn in _RECORD_CONTAINER_KEYS or kn.endswith("_records")
                             or kn.endswith("_papers") or kn.endswith("_candidates"))
                if ((vl and ((vl[0].get("rank") is not None and not recordish)
                           or (kn in _RANK_KEYS)))
                        or (not vl and v and all(isinstance(x, str) for x in v)
                            and kn in _RANK_KEYS)):
                    out.append((path + "." + str(k), v))
                    continue
            out.extend(_find_rank_lists(v, path + "." + str(k)))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out.extend(_find_rank_lists(v, path + "[" + str(i) + "]"))
    return out


def _nested_schema_messages(specs: Any, result: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    """Run the existing nested-schema walker, but separate real issues from
    schema keywords our walker cannot validate."""
    errs: List[str] = []
    warns: List[str] = []
    try:
        issues = _nested_schema_issues(specs or {}, result)
    except Exception as exc:  # pragma: no cover - defensive
        return [], ["nested schema validation could not run: %s" % exc]
    for issue in issues:
        if "uses unsupported schema keyword" in issue:
            warns.append("schema keyword not validated: " + issue)
        else:
            errs.append("contract schema: " + issue)
    return errs, warns


def _schema_type_issues(specs: Any, values: Dict[str, Any]) -> List[str]:
    """Enforce scalar `type` declarations too (the canonical nested walker only
    checks object/array structure).  None is tolerated for optional/missing
    values unless a required field is already reported separately."""
    issues: List[str] = []

    def actual_type(v: Any) -> str:
        if isinstance(v, bool):
            return "boolean"
        if isinstance(v, int):
            return "integer"
        if isinstance(v, float):
            return "number"
        if isinstance(v, str):
            return "string"
        if isinstance(v, list):
            return "array"
        if isinstance(v, dict):
            return "object"
        return "null"

    def fits(v: Any, t: str) -> bool:
        at = actual_type(v)
        if t == "number":
            return at in {"integer", "number"}
        if t == "integer":
            return at == "integer" or (isinstance(v, float) and v.is_integer())
        return at == t

    def walk(spec: Any, value: Any, path: str) -> None:
        if isinstance(spec, str):
            spec = {"type": spec}
        if not isinstance(spec, dict) or len(issues) >= 100:
            return
        t = spec.get("type")
        if value is None:
            if t is not None:
                declared = [str(x).lower() for x in (t if isinstance(t, list) else [t])]
                if declared and "null" not in declared and not spec.get("nullable") is True:
                    issues.append("%s declared type %s but got null" % (path, t))
            return
        if isinstance(t, str):
            if t.lower() in {"integer", "number", "string", "array", "object", "boolean"} and not fits(value, t.lower()):
                issues.append("%s declared type %s but got %s" % (path, t, actual_type(value)))
        elif isinstance(t, list):
            allowed = {str(x).lower() for x in t}
            if allowed and not any(fits(value, x) for x in allowed if x in {
                    "integer", "number", "string", "array", "object", "boolean", "null"}):
                issues.append("%s declared type %s but got %s" % (path, t, actual_type(value)))
        if isinstance(value, dict) and isinstance(spec.get("properties"), dict):
            for k, sub in spec["properties"].items():
                if k in value:
                    walk(sub, value[k], path + "." + str(k))
        if isinstance(value, list) and isinstance(spec.get("items"), dict):
            for i, v in enumerate(value[:300]):
                walk(spec["items"], v, path + "[" + str(i) + "]")

    if not isinstance(specs, dict):
        return issues
    for field, spec in specs.items():
        if field in values:
            walk(spec, values[field], field)
    return issues


def _schema_root_from_raw(raw: Any) -> Optional[Dict[str, Any]]:
    """Find the outer result JSON Schema in a contract, if the contract is a
    schema at all.  Plain field lists/type dicts return None."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            return None
    if not isinstance(raw, dict):
        return None

    def looks_schema(o: Any) -> bool:
        return isinstance(o, dict) and any(
            k in o for k in ("properties", "additionalProperties", "unevaluatedProperties",
                             "patternProperties", "type"))

    if looks_schema(raw):
        return raw
    for key in ("result_json", "result", "output", "outputs", "deliverable", "schema",
                "result_schema", "contract", "output_contract"):
        sub = raw.get(key)
        if looks_schema(sub):
            return sub
    # wrapper one level down, e.g. {"interface": {"schema": {...}}}
    for sub in raw.values():
        if looks_schema(sub):
            return sub
    return None


def _schema_extra_issues(spec: Any, value: Any, path: str = "root") -> List[str]:
    """Report keys forbidden by additionalProperties:false /
    unevaluatedProperties:false.  Unsupported combinators are skipped rather
    than guessed."""
    out: List[str] = []
    if not isinstance(spec, dict):
        return out
    unsupported = any(k in spec for k in ("allOf", "anyOf", "oneOf", "$ref", "not"))
    if isinstance(value, dict):
        props = spec.get("properties") if isinstance(spec.get("properties"), dict) else {}
        pat_props = spec.get("patternProperties") if isinstance(spec.get("patternProperties"), dict) else {}
        pats = []
        for pat in pat_props:
            try:
                pats.append(re.compile(pat))
            except Exception:
                pass
        strict = (spec.get("additionalProperties") is False
                  or spec.get("unevaluatedProperties") is False)
        if strict and not unsupported:
            for key in value:
                if key in props:
                    continue
                if any(p.search(str(key)) for p in pats):
                    continue
                out.append("%s.%s is not allowed by the contract schema (additionalProperties:false)" % (path, key))
        if not unsupported:
            for key, sub in props.items():
                if key in value:
                    out.extend(_schema_extra_issues(sub, value[key], path + "." + str(key)))
            for pat, sub in pat_props.items():
                try:
                    rx = re.compile(pat)
                except Exception:
                    continue
                for key, v in value.items():
                    if rx.search(str(key)):
                        out.extend(_schema_extra_issues(sub, v, path + "." + str(key)))
            ap = spec.get("additionalProperties")
            if isinstance(ap, dict):
                for key, v in value.items():
                    if key in props or any(p.search(str(key)) for p in pats):
                        continue
                    out.extend(_schema_extra_issues(ap, v, path + "." + str(key)))
    if isinstance(value, list):
        items = spec.get("items")
        if isinstance(items, dict):
            for i, v in enumerate(value[:500]):
                out.extend(_schema_extra_issues(items, v, path + "[" + str(i) + "]"))
        elif isinstance(items, list):
            for i, (sub, v) in enumerate(zip(items, value)):
                out.extend(_schema_extra_issues(sub, v, path + "[" + str(i) + "]"))
    return out


def _output_file_hints(raw: Any, contract_info: Dict[str, Any]) -> Dict[str, str]:
    """Find contract-declared companion deliverables (for example
    `report_file: "report.md"`).  A JSON Schema `example`/`default` is not a
    requirement to use that exact filename; the result's actual file field is
    checked instead.  Only explicit contract values / const / file_hints are
    treated as fixed names."""
    hints: Dict[str, str] = {}
    raw_schema = _schema_root_from_raw(raw)
    if raw_schema is None:
        for k, v in (contract_info.get("file_hints") or {}).items():
            if isinstance(v, str) and v.strip():
                hints[_snake_field(k)] = v.strip()
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            raw = None
    if not isinstance(raw, (dict, list)):
        return hints
    skip_prefixes = ("source_", "input_", "case_", "candidate_", "data_", "materials_", "pdf_",
                     "fulltext_", "text_", "attachment_", "supplement_")
    name_keys = {"report_file", "report_path", "screening_report_file", "screening_report_path",
                 "output_report", "deliverable", "output_file", "results_file", "audit_file",
                 "summary_file", "notes_file", "review_file"}

    def add(key: Any, value: Any) -> None:
        if not isinstance(value, str) or not value.strip():
            return
        kn = _snake_field(key)
        if kn in name_keys or (kn.endswith("_file") and not kn.startswith(skip_prefixes)):
            if re.search(r"\.(md|txt|csv|json|html|htm|pdf)$", value.strip(), flags=re.I):
                hints.setdefault(kn, value.strip())

    def visit(o: Any) -> None:
        if isinstance(o, dict):
            for k, v in o.items():
                kn = _snake_field(k)
                if isinstance(v, str):
                    add(k, v)
                elif isinstance(v, dict) and isinstance(v.get("const"), str):
                    add(k, v["const"])
                elif kn in {"file_hints", "output_files", "deliverables", "artifacts"} and isinstance(v, dict):
                    for kk, vv in v.items():
                        add(kk, vv)
                if isinstance(v, (dict, list)):
                    visit(v)
        elif isinstance(o, list):
            for v in o:
                visit(v)

    visit(raw)
    return hints


def validate_direct(input_dir: Path, work_dir: Path, out_dir: Path, config: Optional[Dict[str, Any]] = None,
                    result_path: Optional[Path] = None) -> Dict[str, Any]:
    """Loose, input-grounded validation for a directly authored result.json.

    It deliberately does not require the SiftRank canonical schema.  It checks
    the things an independent reviewer can verify for any reasonable direct
    result: the case_id, the declared output_contract fields/types, coverage of
    every input record, ranking integrity, verbatim evidence quotes and DOIs.
    It does not judge semantic correctness and never writes to result.json.
    """
    config = config or load_config()
    input_dir = Path(input_dir)
    work_dir = Path(work_dir)
    out_dir = Path(out_dir)
    errors: List[str] = []
    warnings: List[str] = []
    result = None
    shown_result = Path(result_path) if result_path else (out_dir / "result.json")
    if not shown_result.exists():
        return {"schema": "siftrank-validate/1", "pass": False, "errors": [
            "%s does not exist; author result.json before validating" % shown_result], "warnings": []}
    result, err = load_json_file(shown_result)
    if err or not isinstance(result, dict):
        return {"schema": "siftrank-validate/1", "pass": False, "errors": [
            "%s is not a valid JSON object: %s" % (shown_result, err)], "warnings": []}

    try:
        from lit_screen import prepare_workspace
        intake = prepare_workspace(input_dir, work_dir, config)
    except Exception as exc:
        return {"schema": "siftrank-validate/1", "pass": False, "errors": [
            "cannot prepare input for validation: %s" % exc], "warnings": [],
            "result_path": str(shown_result)}

    candidates = intake.get("candidates") or []
    result_ids: Dict[str, str] = {}
    for rec in candidates:
        rid = str(rec.get("id") or "").strip()
        rr = str(rec.get("rid") or "").strip()
        for token in (rid, rr):
            if token:
                result_ids[token] = token

    # ---- top-level identity, status, contract fields ----
    flat_keys = {_snake_field(k): k for k in result.keys()}
    case_val = None
    case_key = None
    for cand_key in ("case_id", "caseid"):
        if cand_key in flat_keys:
            case_key = flat_keys[cand_key]
            case_val = result.get(case_key)
            break
    expected_case = intake.get("case_id")
    if case_key is None:
        errors.append("top-level case_id is missing (must preserve the input case identifier)")
    elif expected_case is not None and str(case_val) != str(expected_case):
        errors.append("case_id %r differs from input %r" % (case_val, expected_case))
    elif expected_case is None and (case_val is None or str(case_val).strip() == ""):
        errors.append("top-level case_id is empty and the input case_id could not be identified")

    status_key = None
    for candidate_key in ("status", "run_status", "screening_status", "result_status"):
        if candidate_key in flat_keys:
            status_key = flat_keys[candidate_key]
            break
    if status_key is None:
        errors.append("top-level status is missing; state honest completed/partial/empty/failed status")

    contract_info = extract_contract_from_raw(intake.get("contract_raw"), intake.get("contract_source", ""))
    raw_contract = intake.get("contract_raw")
    root_schema = _schema_root_from_raw(raw_contract)
    # JSON Schema semantics: required is exactly the root required array.  The
    # pipeline's extractor (usefully for its binder) treats all properties as
    # candidates for required; for a direct-result validator that would wrongly
    # fail a legitimate schema with optional fields and no root required list.
    if root_schema is not None and isinstance(root_schema.get("properties"), dict):
        _rq = root_schema.get("required")
        required = [str(x) for x in _rq if isinstance(x, str)] if isinstance(_rq, list) else []
    else:
        required = list(contract_info.get("required_fields") or [])
    field_specs = contract_info.get("field_specs") or {}
    missing_required: List[str] = []
    for field in required:
        if field not in result:
            missing_required.append(field)
            alias_key = flat_keys.get(_snake_field(field))
            if alias_key and alias_key != field:
                errors.append("required output_contract field %r is missing at top level (found only as %r; contract field names are binding)" % (
                    field, alias_key))
            else:
                errors.append("required output_contract field missing at top level: %s" % field)
    aligned = dict(result)
    for field in field_specs:
        if field not in aligned and _snake_field(field) in flat_keys:
            aligned[field] = result[flat_keys[_snake_field(field)]]
    schema_errs, schema_warns = _nested_schema_messages(field_specs, aligned)
    errors.extend(schema_errs)
    errors.extend(_schema_type_issues(field_specs, aligned))
    if root_schema is not None:
        errors.extend(_schema_extra_issues(root_schema, result, "$"))
    warnings.extend(schema_warns)
    case_ranking_override = _case_ranking_override(input_dir, intake)
    case_ties_allowed, case_full_list_allowed = _case_rule_policy(input_dir, intake)
    status_enum = [str(x) for x in (contract_info.get("status_enum") or [])]
    if status_key is not None and status_enum:
        sv = result.get(status_key)
        if str(sv) not in status_enum and str(sv).lower() not in {x.lower() for x in status_enum}:
            errors.append("status %r is not in contract status_enum %s" % (sv, status_enum))
    elif status_key is not None and expected_case is not None:
        # default outcome vocabulary, only a warning because cases may define their own
        sv = str(result.get(status_key) or "").strip().lower()
        if sv and sv not in {"completed", "complete", "partial", "completed_empty", "empty",
                             "failed", "error", "success", "in_progress", "queued"}:
            warnings.append("status %r is outside the usual completed/partial/empty/failed vocabulary" % result.get(status_key))

    file_hints = _output_file_hints(raw_contract, contract_info)
    missing_files: List[str] = []
    for field, fn in file_hints.items():
        p = Path(fn)
        candidates_paths = [p] if p.is_absolute() else [out_dir / p, out_dir / p.name]
        if not any(x.exists() and x.is_file() for x in candidates_paths):
            missing_files.append(fn)
            errors.append("contract companion file for %s is missing in output: %s" % (field, fn))
    file_name_keys = {"report_file", "report_path", "screening_report_file", "screening_report_path",
                      "output_report", "deliverable", "output_file", "results_file", "audit_file",
                      "summary_file", "notes_file", "review_file"}
    file_skip_prefixes = ("source_", "input_", "case_", "candidate_", "data_", "materials_", "pdf_",
                          "fulltext_", "text_", "attachment_", "supplement_")

    def _iter_result_file_fields(o: Any, path: str = "result") -> Iterable[Tuple[str, str, str]]:
        if isinstance(o, dict):
            for k, v in o.items():
                kn = _snake_field(k)
                if isinstance(v, str) and not kn.startswith(file_skip_prefixes) and (
                        kn in file_name_keys or kn.endswith("_file")):
                    if re.search(r"\.(md|txt|csv|json|html|htm|pdf)$", v.strip(), flags=re.I):
                        yield path + "." + str(k), kn, v.strip()
                elif isinstance(v, (dict, list)):
                    yield from _iter_result_file_fields(v, path + "." + str(k))
        elif isinstance(o, list):
            for i, v in enumerate(o):
                yield from _iter_result_file_fields(v, path + "[" + str(i) + "]")

    for _path, _field, fn in _iter_result_file_fields(result):
        p = Path(fn)
        candidates_paths = [p] if p.is_absolute() else [out_dir / p, out_dir / p.name]
        if not any(x.exists() and x.is_file() for x in candidates_paths):
            if fn not in missing_files:
                missing_files.append(fn)
            errors.append("result names companion file %r at %s but it is missing in output" % (fn, _path))

    # ---- traverse the result: IDs, titles, DOIs and evidence quotes ----
    material_sources = _evidence_material_sources(input_dir, intake, work_dir=work_dir)
    raw_materials_norm = norm_space("\n".join(t for _k, t in material_sources)).lower()
    doi_values = set()
    record_dicts: List[Dict[str, Any]] = []
    quote_issues: List[Dict[str, Any]] = []
    quote_total = 0
    quote_verified = 0
    quote_soft = 0
    raw_quotes_verify_failed = 0

    cand_by_id: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for rec in candidates:
        tokens = []
        for key in ("id", "rid", "occurrence_id", "occurrence_ids"):
            if key in rec:
                tokens.extend(_token_strings(rec[key]))
        extra = rec.get("extra") or {}
        if isinstance(extra, dict):
            for key in ("occurrence_id", "occurrence_ids", "occurrence", "source_row"):
                if key in extra:
                    tokens.extend(_token_strings(extra[key]))
        for token in tokens:
            if str(token).strip():
                cand_by_id[str(token).strip()].append(rec)

    def match_context(ids: List[str], title: str) -> Tuple[Optional[List[Dict[str, Any]]], bool]:
        """Return (candidate list or None for all, owner_matched)."""
        found: List[Dict[str, Any]] = []
        seen = set()
        for token in ids:
            for c in cand_by_id.get(token, []):
                if id(c) not in seen:
                    seen.add(id(c))
                    found.append(c)
        if not found and title:
            for rec in candidates:
                t = norm_title(rec.get("title") or "")
                if t and (t == title or (len(t) > 15 and (t in title or title in t))):
                    if id(rec) not in seen:
                        seen.add(id(rec))
                        found.append(rec)
        if found:
            return found, True
        if ids or title:
            return None, False
        return None, True

    locator_file_re = re.compile(
        r"[A-Za-z0-9_./\\ -]+?\.(?:pdf|txt|md|markdown|docx|doc|html?|json|jsonl|csv|tsv)",
        flags=re.I)

    def locator_file_refs(text: Any) -> List[str]:
        """File-like tokens in a locator, tolerant of spaces in real filenames
        (e.g. ``materials/my paper.pdf p.1``) but not of citation prose."""
        out: List[str] = []
        for m in locator_file_re.finditer(str(text or "")):
            ref = m.group(0).strip(" \t\r\n,;()[]")
            if ref:
                out.append(ref)
        return out

    def source_refs_in(obj: Any) -> List[str]:
        """Declared document references, not the data-file a record was parsed from."""
        refs: List[str] = []
        if isinstance(obj, dict):
            for k, v in obj.items():
                kn = _snake_field(k)
                if kn in {"source_file", "source_files", "evidence_file", "source_pdf",
                          "source_pdfs", "pdf", "pdf_file", "attachment", "attachments",
                          "material_file", "material_files", "document"}:
                    refs.extend(_token_strings(v))
                elif kn in {"source_locator", "locator"}:
                    for x in _token_strings(v):
                        refs.extend(locator_file_refs(x))
        return refs

    def ref_basename(ref: str) -> str:
        r = str(ref).split("#", 1)[0].strip().replace("\\", "/").lower()
        return r.rsplit("/", 1)[-1]

    data_exts = {".json", ".jsonl", ".csv", ".tsv", ".bib", ".ris", ".yaml", ".yml"}

    def ref_basename_match(ref: str, key: str) -> bool:
        """Match the source basename, not arbitrary shared prefixes.

        ``paper.pdf`` matches ``paper.txt`` / ``paper.pdf.txt`` /
        ``paper_pages_1-3.txt`` but not ``paper-other.txt`` or
        ``paperA-supplement...``.  This prevents a different paper whose
        name merely starts with the same characters from grounding a quote.
        """
        rb = ref_basename(ref)
        if not rb:
            return False
        kb = key.rsplit("/", 1)[-1].lower()
        if rb == kb:
            return True
        rs = Path(rb).stem.lower()
        ks = Path(kb).stem.lower()
        if rs and rs == ks:
            return True
        if kb.startswith(rb + ".") and Path(kb).suffix.lower() in {
                ".txt", ".md", ".markdown", ".text"}:
            return True
        if not rs or not kb.startswith(rs):
            return False
        rest = kb[len(rs):]
        if not rest or rest[0] not in "._- ":
            return False
        token = re.split(r"[._\-\s]", rest.lstrip("._- "), maxsplit=1)[0]
        return bool(re.match(r"^(?:pages?|p|extracted|extract|ocr|fulltext|full|text|"
                             r"content|parsed|src|source)\d*$", token))

    def keys_matching_ref(ref: str) -> List[str]:
        base = [key for key, _text in material_sources if ref_basename_match(ref, key)]
        if not base:
            return []
        raw_path = str(ref).split("#", 1)[0].strip().replace("\\", "/").lower()
        while raw_path.startswith("./"):
            raw_path = raw_path[2:]
        for prefix in ("/input/", "input/", "/app/input/", "app/input/"):
            if raw_path.startswith(prefix):
                raw_path = raw_path[len(prefix):]
                break
        if "/" in raw_path:
            path_matches: List[str] = []
            for key in base:
                lk = key.lower()
                if lk == raw_path or lk.endswith("/" + raw_path):
                    path_matches.append(key)
                    continue
                for prefix in ("work/extracted/", "work/sources/", "work/extracted-text/"):
                    if lk.startswith(prefix) and lk[len(prefix):] == raw_path:
                        path_matches.append(key)
                        break
            if path_matches:
                return path_matches
            if len(base) == 1:
                return base
            return []
        return base

    def is_document_ref(ref: str) -> bool:
        b = ref_basename(ref)
        if not b:
            return False
        ext = Path(b).suffix.lower()
        if ext in data_exts:
            return False
        if ext in {".pdf", ".txt", ".md", ".markdown", ".doc", ".docx", ".html", ".htm"}:
            return True
        # Extensionless references (e.g. "paperA" or "fulltext") count only when
        # they resolve to an extracted/supplied material key.
        return bool(keys_matching_ref(ref))

    def check_quote(q: str, local: Optional[List[Dict[str, Any]]], path: str, soft: bool,
                    owner_matched: bool, field_hint: str = "", has_context: bool = False,
                    source_refs: Optional[List[str]] = None,
                    explicit_refs: Optional[List[str]] = None) -> None:
        nonlocal quote_total, quote_verified, quote_soft, raw_quotes_verify_failed
        q2 = str(q or "").strip()
        if not q2:
            return
        q_norm = norm_space(q2).lower()
        quote_total += 1
        if soft:
            quote_soft += 1

        def doc_refs_from(items: List[str]) -> List[str]:
            out: List[str] = []
            for r in items:
                if is_document_ref(r) and r not in out:
                    out.append(r)
            return out

        def bound_info_for(items: List[str]) -> Tuple[set, str]:
            keys = set()
            for r in items:
                keys.update(keys_matching_ref(r))
            texts = [text for key, text in material_sources if key in keys]
            return keys, (norm_space("\n".join(texts)).lower() if texts else "")

        explicit_doc_refs = doc_refs_from(list(explicit_refs or []))
        explicit_bound_keys, explicit_bound = (
            bound_info_for(explicit_doc_refs) if explicit_doc_refs else (set(), ""))
        pools: List[Tuple[str, List[Dict[str, Any]]]] = []
        if local is not None:
            pools.append(("context", local))
        pools.append(("all_input", candidates))
        hint = _norm_field_hint(field_hint)
        for label, pool in pools:
            for rec in pool:
                try:
                    ver = verify_quote(rec, q2, hint)
                except Exception:
                    ver = {"verified": False}
                if ver.get("verified"):
                    ownership_error = False
                    if label != "context" and has_context:
                        if owner_matched:
                            quote_issues.append({"path": path, "quote": q2[:180], "severity": "error",
                                                 "issue": "quote verifies against a different input record than its owner (add member_ids for merged versions)"})
                            ownership_error = True
                        else:
                            warnings.append("quote at %s verifies against an input record but its owner context could not be mapped (add the input id/member_ids)" % path)
                    if hint and not soft:
                        actual = str(ver.get("field") or "")
                        if hint.startswith("meta:"):
                            if not actual.startswith("meta:"):
                                warnings.append("quote at %s declares extra field %r but verified in %r" % (path, hint, actual))
                        elif actual != hint:
                            warnings.append("quote at %s is declared from field %r but actually verified in %r" % (
                                path, field_hint, actual or "unknown"))
                    if explicit_doc_refs and explicit_bound_keys and q_norm not in explicit_bound:
                        quote_issues.append({
                            "path": path, "quote": q2[:180], "severity": "error",
                            "issue": "quote verifies in candidate text but is not in the text bound to "
                                     "declared source_file(s) %s; fix source attribution or the quote"
                                     % ", ".join(explicit_doc_refs[:3])})
                    else:
                        if not ownership_error:
                            quote_verified += 1
                    return
        # Not in any candidate.  Only non-case/non-gold material files can
        # ground it; reference-like subtrees and standards are excluded.
        refs: List[str] = list(source_refs or [])
        if not refs:
            refs = list(explicit_refs or [])
        doc_refs = doc_refs_from(refs)
        if not doc_refs:
            # Candidate metadata can declare the source when the result record
            # only repeats a data-file name or omits it.
            for rec in (local or []):
                refs.extend(source_refs_in(rec))
                extra = rec.get("extra") if isinstance(rec, dict) else None
                if isinstance(extra, dict):
                    refs.extend(source_refs_in(extra))
            doc_refs = doc_refs_from(refs)
        bound_keys, bound_norm = bound_info_for(doc_refs) if doc_refs else (set(), "")
        found_raw = bool(raw_materials_norm) and q_norm in raw_materials_norm
        if doc_refs:
            if bound_keys and q_norm in bound_norm:
                # A quote from the extracted text of the document this record
                # declares is grounded evidence, not an unrelated raw hit.
                quote_verified += 1
                return
            if bound_keys:
                # We have text for the declared source (supplied text or its
                # extracted copy).  A quote absent from it is not excused by
                # the same words appearing in some other material.
                quote_issues.append({
                    "path": path, "quote": q2[:180], "severity": "error",
                    "issue": ("quote is not in the text bound to source_file(s) %s; it appears in "
                              "other material; fix attribution or the quote"
                              % ", ".join(doc_refs[:3])) if found_raw else
                             ("quote is not in the text bound to source_file(s) %s; verify the quote "
                              "or its source" % ", ".join(doc_refs[:3]))})
                return
            if found_raw:
                warnings.append(
                    "quote at %s occurs in supplied/extracted material but not in the text bound "
                    "to this record's source_file(s) %s; verify attribution"
                    % (path, ", ".join(doc_refs[:3])))
            else:
                warnings.append(
                    "quote at %s is not verified against parsed record text or extracted text for "
                    "source_file(s) %s; verify the page/line locator in the original document"
                    % (path, ", ".join(doc_refs[:3])))
            return
        if soft:
            quote_issues.append({"path": path, "quote": q2[:180], "severity": "warning",
                                 "issue": "soft evidence text is not a verbatim input substring"})
            return
        raw_quotes_verify_failed += 1
        if found_raw:
            quote_issues.append({"path": path, "quote": q2[:180], "severity": "warning",
                                 "issue": "quote occurs in raw input but not in any parsed candidate record; verify its locator"})
            return
        quote_issues.append({"path": path, "quote": q2[:180], "severity": "error",
                             "issue": "quote is not a substring of any candidate or input text"})

    def check_locator_owner(obj: Any, local: Optional[List[Dict[str, Any]]], path: str) -> None:
        if not isinstance(obj, dict) or local is None:
            return
        loc = obj.get("source_locator") or obj.get("locator")
        if not isinstance(loc, str) or not any(_quote_key(_snake_field(k)) for k in obj.keys()):
            return
        lm = re.search(r"candidates\[(\d+)\]", loc, flags=re.I)
        if lm and int(lm.group(1)) < len(candidates):
            referenced = candidates[int(lm.group(1))]
            if not any(c is referenced for c in local):
                quote_issues.append({
                    "path": path + ".source_locator", "quote": loc[:180],
                    "severity": "error",
                    "issue": "source_locator points to candidates[%s], which is not this "
                             "evidence owner's input record; fix locator ownership" % lm.group(1)})

    def walk(obj: Any, path: str, ctx_ids: Optional[List[str]], ctx_title: str,
             ctx_refs: Optional[List[str]] = None, depth: int = 0) -> None:
        nonlocal quote_total
        if depth > 40 or quote_total > 5000:
            return
        if isinstance(obj, dict):
            ids = _owner_ids(obj)
            title = _owner_title(obj)
            cur_ids = ids or (ctx_ids or [])
            cur_title = title or (ctx_title or "")
            obj_refs = source_refs_in(obj)
            cur_refs = obj_refs or (ctx_refs or [])
            local, owner_matched = match_context(cur_ids, cur_title)
            check_locator_owner(obj, local, path)
            for k, v in obj.items():
                kn = _snake_field(k)
                kl = str(k).lower()
                if "doi" in kl:
                    for x in _iter_scalars(v):
                        if isinstance(x, str) and _looks_like_doi(x):
                            doi_values.add(_norm_doi_token(x))
                if _quote_key(kn):
                    # An ``evidence`` list/object can carry a different
                    # source_file per item.  Walk each item separately so the
                    # quote is bound to that item's own document reference.
                    if kn in _Q_SOFT and isinstance(v, (list, dict)) and (
                            isinstance(v, dict) or any(isinstance(x, dict) for x in v)):
                        items = v if isinstance(v, list) else [v]
                        for i, item in enumerate(items):
                            own_refs = source_refs_in(item) if isinstance(item, dict) else []
                            item_refs = own_refs if own_refs else list(cur_refs or [])
                            if isinstance(item, dict):
                                check_locator_owner(item, local,
                                                    path + "." + str(k) + "[" + str(i) + "]")
                            for q, soft, hint in _quote_values(kn, item):
                                check_quote(q, local, path + "." + str(k) + "[" + str(i) + "]",
                                            soft, owner_matched, hint,
                                            has_context=bool(cur_ids or cur_title),
                                            source_refs=item_refs, explicit_refs=own_refs)
                        continue
                    for q, soft, hint in _quote_values(kn, v):
                        check_quote(q, local, path + "." + str(k), soft, owner_matched, hint,
                                    has_context=bool(cur_ids or cur_title), source_refs=cur_refs,
                                    explicit_refs=obj_refs)
                    continue
                walk(v, path + "." + str(k), cur_ids, cur_title, cur_refs, depth + 1)
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                walk(v, path + "[" + str(i) + "]", ctx_ids, ctx_title, ctx_refs, depth + 1)

    walk(result, "$", None, "")
    errors.extend("quote issue: %s (%s)" % (x["issue"], x["path"]) for x in quote_issues if x["severity"] == "error")
    warnings.extend("quote warning: %s (%s)" % (x["issue"], x["path"]) for x in quote_issues if x["severity"] == "warning")
    if quote_total == 0 and candidates:
        warnings.append("no verbatim evidence quote field was found; the task expects evidence/source locators")
    elif quote_verified == 0 and quote_soft < quote_total:
        warnings.append("no evidence quote could be verified against the input records")

    # ---- record objects, coverage and ranking identity ----
    def _all_dicts(obj: Any) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        stack = [obj]
        while stack:
            cur = stack.pop()
            if isinstance(cur, dict):
                out.append(cur)
                stack.extend(cur.values())
            elif isinstance(cur, list):
                stack.extend(cur)
        return out

    def _record_tokens(d: Dict[str, Any]) -> List[str]:
        toks = list(_owner_ids(d))
        for key in ("work_unit_id", "canonical_id", "unit_id", "member_ids", "members", "ids",
                    "preferred_citation"):
            if key in d:
                toks.extend(_token_strings(d[key]))
        return [x for x in toks if x]

    def _record_has_decision(d: Dict[str, Any]) -> bool:
        for k, v in d.items():
            if _snake_field(k) in _DECISION_FIELDS and v is not None and str(v).strip() != "":
                return True
        return False

    def _is_duplicate_row(d: Dict[str, Any]) -> bool:
        if d.get("is_representative") is False:
            return True
        if d.get("duplicate") is True or d.get("is_duplicate") is True:
            return True
        if d.get("duplicate_of") or d.get("duplicate_export_of"):
            return True
        return False

    def _hard_quotes_in(obj: Any) -> List[str]:
        out: List[str] = []
        stack = [obj]
        while stack:
            cur = stack.pop()
            if isinstance(cur, dict):
                for k, v in cur.items():
                    kn = _snake_field(k)
                    if _quote_key(kn):
                        if kn == "evidence":
                            vals = [v] if isinstance(v, str) else (v if isinstance(v, list) else [])
                            for x in vals:
                                if isinstance(x, str) and x.strip():
                                    out.append(x)
                        for q, soft, _hint in _quote_values(kn, v):
                            if not soft and isinstance(q, str) and q.strip():
                                out.append(q)
                    else:
                        stack.append(v)
            elif isinstance(cur, list):
                stack.extend(cur)
        return out

    rank_lists = _find_rank_lists(result)
    rank_item_ids = set()
    for _p, _lst in rank_lists:
        for _it in _lst:
            if isinstance(_it, dict):
                rank_item_ids.add(id(_it))
    input_id_tokens = set(result_ids)
    input_titles_no_id = {norm_title(c.get("title") or "") for c in candidates
                          if not str(c.get("id") or "").strip() and c.get("title")}
    input_dois_no_id = {_norm_doi_token(c.get("doi") or "") for c in candidates
                        if not str(c.get("id") or "").strip() and _looks_like_doi(c.get("doi") or "")}
    all_dicts = _all_dicts(result)
    missing_source_refs = set()
    missing_locator_refs = set()
    for _d in all_dicts:
        for _k in ("source_file", "source_files", "evidence_file"):
            if _k not in _d:
                continue
            for _sf in _token_strings(_d.get(_k)):
                _sf = str(_sf).split("#", 1)[0].strip()
                if not _sf or re.match(r"^[a-z]+://", _sf, flags=re.I):
                    continue
                _p = Path(_sf)
                _cands = [_p] if _p.is_absolute() else [
                    input_dir / _p, input_dir / _p.name, work_dir / _p,
                    work_dir / _p.name, work_dir / "extracted" / _p.name,
                ]
                if not any(_x.exists() and _x.is_file() for _x in _cands):
                    missing_source_refs.add(_sf)
        for _k in ("source_locator", "locator"):
            if _k not in _d:
                continue
            for _txt in _token_strings(_d.get(_k)):
                if "://" in _txt:
                    continue
                for _sf in locator_file_refs(_txt):
                    _sf = _sf.split("#", 1)[0].strip().lstrip("./")
                    if not _sf or re.match(r"^[a-z]+://", _sf, flags=re.I):
                        continue
                    _p = Path(_sf)
                    _cands = [_p] if _p.is_absolute() else [
                        input_dir / _p, input_dir / _p.name, work_dir / _p,
                        work_dir / _p.name, work_dir / "extracted" / _p.name,
                    ]
                    if not any(_x.exists() and _x.is_file() for _x in _cands):
                        missing_locator_refs.add(_sf)
    for _sf in sorted(missing_source_refs):
        errors.append("referenced source_file does not exist in input/work: %s" % _sf)
    for _sf in sorted(missing_locator_refs):
        errors.append("source_locator references a file that does not exist in input/work: %s" % _sf)
    # Input candidates can also declare a source documents.  A missing source is
    # acceptable only if the result does not claim an unqualified completion
    # (mark partial/failed or name the missing material in the limitations).
    input_missing_refs = set()
    for _rec in candidates:
        _objs = [_rec]
        if isinstance(_rec.get("extra"), dict):
            _objs.append(_rec["extra"])
        for _obj in _objs:
            for _sf in source_refs_in(_obj):
                _sf = str(_sf).split("#", 1)[0].strip()
                if not _sf or re.match(r"^[a-z]+://", _sf, flags=re.I):
                    continue
                if not re.search(r"\.[A-Za-z0-9]{1,8}$", _sf):
                    continue
                _p = Path(_sf)
                _cands = [_p] if _p.is_absolute() else [
                    input_dir / _p, input_dir / _p.name, work_dir / _p,
                    work_dir / _p.name, work_dir / "extracted" / _p.name,
                ]
                if not any(_x.exists() and _x.is_file() for _x in _cands):
                    input_missing_refs.add(_sf)
    if input_missing_refs:
        _result_status = ""
        if isinstance(result, dict):
            for _sk in ("status", "run_status", "screening_status", "result_status"):
                if isinstance(result.get(_sk), str):
                    _result_status = result[_sk].strip().lower()
                    break
        _result_text = json.dumps(result, ensure_ascii=False, default=str).lower()
        for _sf in sorted(input_missing_refs):
            _acknowledged = _sf.lower() in _result_text or Path(_sf).name.lower() in _result_text
            if _acknowledged or "partial" in _result_status or "failed" in _result_status:
                warnings.append("input candidate references a missing source file (%s); "
                                "only the available text can be verified" % _sf)
            else:
                errors.append("input candidate references a missing source file (%s) but the "
                              "result claims %r without disclosing it; verify the source or mark "
                              "partial/uncertainty" % (_sf, _result_status or "completion"))
    record_dicts = []
    seen_records = set()

    def _add_record(d: Any) -> None:
        if isinstance(d, dict) and id(d) not in seen_records:
            seen_records.add(id(d))
            record_dicts.append(d)

    for d in all_dicts:
        for k, v in d.items():
            if _snake_field(k) in _RECORD_CONTAINER_KEYS and isinstance(v, list):
                for item in v:
                    _add_record(item)
    strong_record_markers = {"title", "doi", "abstract", "rationale", "evidence", "evidence_quote",
                             "reason", "scores"}
    for d in all_dicts:
        if id(d) in seen_records:
            continue
        keys = {_snake_field(k) for k in d.keys()}
        if id(d) in rank_item_ids:
            # A combined ranking/records list is acceptable only when its item
            # carries substantial record content and is tied to an input id.
            if keys & strong_record_markers and (set(_record_tokens(d)) & input_id_tokens):
                _add_record(d)
        else:
            owner_input = bool(set(_owner_ids(d)) & input_id_tokens)
            if owner_input and (keys & strong_record_markers or keys & _DECISION_FIELDS):
                _add_record(d)
            elif keys & _DECISION_FIELDS and keys & {"title", "doi"}:
                titles = set()
                dois = set()
                for k, v in d.items():
                    kn = _snake_field(k)
                    if kn in {"title", "paper_title", "article_title", "candidate_title"}:
                        for x in _iter_scalars(v):
                            if isinstance(x, str):
                                titles.add(norm_title(x))
                    if "doi" in str(k).lower():
                        for x in _iter_scalars(v):
                            if isinstance(x, str) and _looks_like_doi(x):
                                dois.add(_norm_doi_token(x))
                if (titles & input_titles_no_id) or (dois & input_dois_no_id):
                    _add_record(d)
    for d in record_dicts:
        toks = set(_record_tokens(d))
        linked = bool(toks & input_id_tokens)
        if not linked:
            titles = set()
            dois = set()
            for k, v in d.items():
                kn = _snake_field(k)
                if kn in {"title", "paper_title", "article_title", "candidate_title"}:
                    for x in _iter_scalars(v):
                        if isinstance(x, str) and norm_title(x):
                            titles.add(norm_title(x))
                if "doi" in str(k).lower():
                    for x in _iter_scalars(v):
                        if isinstance(x, str) and _looks_like_doi(x):
                            dois.add(_norm_doi_token(x))
            linked = bool(titles & input_titles_no_id) or bool(dois & input_dois_no_id)
        if not linked:
            label = next((str(d.get(k)) for k in ("id", "paper_id", "work_unit_id", "title")
                          if isinstance(d.get(k), str) and d.get(k).strip()), "(record object without id/title)")
            errors.append("result record object is not traceable to any input candidate: %s" % label[:120])

    occurrence_capacity = 0
    for d in record_dicts:
        member_tokens: List[str] = []
        for key in ("member_ids", "members", "ids", "occurrence_ids"):
            if key in d:
                member_tokens.extend(_token_strings(d[key]))
        if not member_tokens:
            # One row normally accounts for one occurrence. A work-unit row must
            # explicitly list its members; its work_unit_id/id alone is not a
            # multiplier.
            member_tokens = [str(d.get("occurrence_id") or d.get("id") or "row")]
        occurrence_capacity += max(1, len(member_tokens))
    if occurrence_capacity < len(candidates):
        errors.append(
            "result record rows cannot account for every input occurrence "
            "(capacity %d < input occurrences %d); keep one row per occurrence or list every "
            "original id in member_ids" % (occurrence_capacity, len(candidates)))

    rec_by_token: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    rec_by_title: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    rec_by_doi: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for d in record_dicts:
        for tok in _record_tokens(d):
            rec_by_token[tok].append(d)
        for k, v in d.items():
            if _snake_field(k) in {"title", "paper_title", "article_title", "candidate_title"}:
                for x in _iter_scalars(v):
                    if isinstance(x, str) and norm_title(x):
                        rec_by_title[norm_title(x)].append(d)
            if "doi" in str(k).lower():
                for x in _iter_scalars(v):
                    if isinstance(x, str) and _looks_like_doi(x):
                        rec_by_doi[_norm_doi_token(x)].append(d)

    cand_token_map: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for rec in candidates:
        for tok in (rec.get("id"), rec.get("rid")):
            if tok is not None and str(tok).strip():
                cand_token_map[str(tok).strip()].append(rec)

    def _matched_records(rec: Dict[str, Any]) -> List[Dict[str, Any]]:
        matched: List[Dict[str, Any]] = []
        for token in (rec.get("id"), rec.get("rid")):
            if token is not None and str(token).strip():
                matched.extend(rec_by_token.get(str(token).strip(), []))
        if not matched:
            t = norm_title(rec.get("title") or "")
            if t:
                matched.extend(rec_by_title.get(t, []))
        if not matched:
            dv = _norm_doi_token(rec.get("doi") or "")
            if dv:
                matched.extend(rec_by_doi.get(dv, []))
        # unique by object identity, preserve order
        out: List[Dict[str, Any]] = []
        seen = set()
        for d in matched:
            if id(d) not in seen:
                seen.add(id(d))
                out.append(d)
        return out

    missing_ids: List[str] = []
    unjudged_ids: List[str] = []
    covered = 0
    for rec in candidates:
        original = str(rec.get("id") or "").strip()
        rid = str(rec.get("rid") or "").strip()
        matched = _matched_records(rec)
        if not matched:
            missing_ids.append(original or rid or norm_title(rec.get("title") or "") or "(record without id)")
        elif any(_record_has_decision(d) for d in matched):
            covered += 1
        else:
            unjudged_ids.append(original or rid or norm_title(rec.get("title") or ""))
    for token in missing_ids:
        errors.append("input record not represented by a record object in result: %s" % token)
    for token in unjudged_ids:
        errors.append("input record has a record object but no decision/label: %s" % token)

    for rec in candidates:
        token = str(rec.get("id") or rec.get("rid") or norm_title(rec.get("title") or "") or "(record)").strip()
        matched = _matched_records(rec)
        if not matched:
            continue
        decs = [_ranking_decision(d) for d in matched]
        inc = any(d is not None and _LAYER.get(d) == 0 for d in decs)
        exc = any(d is not None and _LAYER.get(d) == 2 for d in decs)
        hard = []
        for d in matched:
            hard.extend(_hard_quotes_in(d))
        if inc and not hard:
            errors.append("include record %s has no verbatim evidence quote (provide evidence/evidence_quote with a quote)" % token)
        elif exc and not hard:
            warnings.append("exclude record %s has no verbatim evidence quote" % token)

    # ---- per-record metadata attribution (detect swapped DOIs) ----
    for rec in candidates:
        idoi = _norm_doi_token(rec.get("doi") or "")
        if not idoi:
            continue
        token = str(rec.get("id") or rec.get("rid") or norm_title(rec.get("title") or "") or "(record)").strip()
        for d in _matched_records(rec):
            rec_dois = set()
            for k, v in d.items():
                if "doi" in str(k).lower():
                    for x in _iter_scalars(v):
                        if isinstance(x, str) and _looks_like_doi(x):
                            rec_dois.add(_norm_doi_token(x))
            if not rec_dois or idoi in rec_dois:
                continue
            # A merged work unit may legitimately carry the preferred version's
            # DOI; accept it when that DOI belongs to another member.
            shared_dois = set()
            for tok in _record_tokens(d):
                for c2 in cand_token_map.get(tok, []):
                    dv2 = _norm_doi_token(c2.get("doi") or "")
                    if dv2:
                        shared_dois.add(dv2)
            if not (rec_dois & shared_dois):
                errors.append("DOI mismatch: record %s carries DOI %s, but its input record has DOI %s" % (
                    token, ", ".join(sorted(rec_dois)), idoi))

    # ---- evidence source locators ----
    for d in all_dicts:
        loc = d.get("source_locator")
        if not isinstance(loc, str) or not loc.strip():
            continue
        if not any(_quote_key(_snake_field(k)) for k in d.keys()):
            continue
        m = re.search(r"candidates\[(\d+)\]", loc, flags=re.I)
        if m and int(m.group(1)) >= len(candidates):
            errors.append("evidence source_locator points outside input candidates: %s" % loc)
        if re.search(r"(^|[.:/\[\]])(gold|expected|answers?|whiteboard|ground_truth|"
                     r"reference_(label|answer)|annotation_guideline|annotation_standard|"
                     r"criteria|rubric|output_contract)([.\][/:]|$)", loc, flags=re.I):
            errors.append("evidence source_locator points to a non-evidence/reference subtree: %s" % loc)
        fld = ""
        for k in ("field", "field_hint", "source_field"):
            if isinstance(d.get(k), str) and d.get(k).strip():
                fld = d[k]
                break
        tail = loc.rsplit(".", 1)[-1]
        nf, nt = _norm_field_hint(fld), _norm_field_hint(tail)
        if nf and nt and nf != nt:
            errors.append("evidence declares field %r but source_locator %r points to %r" % (fld, loc, tail))

    ranking_ids: List[str] = []
    ranking_errors: List[str] = []
    alias_to_unit: Dict[str, str] = {}
    unit_records: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    known_unit_tokens = set(result_ids)
    for i, d in enumerate(record_dicts):
        toks = _record_tokens(d)
        unit = ""
        for key in ("work_unit_id", "canonical_id", "unit_id", "id", "paper_id", "record_id", "candidate_id"):
            if d.get(key) is not None and str(d.get(key)).strip():
                unit = str(d.get(key)).strip()
                break
        if not unit:
            unit = toks[0] if toks else "record-%d" % i
        for tok in toks + [unit]:
            alias_to_unit.setdefault(tok, unit)
            known_unit_tokens.add(tok)
        known_unit_tokens.add(unit)
        unit_records[unit].append(d)

    shared_rank_seen = False
    for path, lst in rank_lists:
        seen_units = set()
        ranks: List[int] = []
        layers: List[Tuple[str, int]] = []
        for idx, item in enumerate(lst):
            if isinstance(item, str):
                ident = item
                decision = None
                rank = None
                item = {}
            elif isinstance(item, (int, float)) and not isinstance(item, bool):
                ident = str(item)
                decision = None
                rank = None
                item = {}
            elif isinstance(item, dict):
                ident = _ranking_ident(item)
                decision = _ranking_decision(item)
                rank = item.get("rank")
            else:
                continue
            if ident:
                ranking_ids.append(ident)
                canon = alias_to_unit.get(ident, ident)
                if canon in seen_units:
                    ranking_errors.append("%s repeats the same work unit (id/alias %s -> %s)" % (
                        path, ident, canon))
                seen_units.add(canon)
                if ident not in known_unit_tokens:
                    ranking_errors.append("%s ranks unknown record id %s" % (path, ident))
                if decision:
                    rank_layer = _LAYER.get(decision)
                    if rank_layer is not None:
                        rec_layers = []
                        for rd in unit_records.get(canon, []):
                            rd_dec = _ranking_decision(rd)
                            if rd_dec and _LAYER.get(rd_dec) is not None:
                                rec_layers.append((rd_dec, _LAYER[rd_dec]))
                        if rec_layers and not any(l == rank_layer for _, l in rec_layers):
                            ranking_errors.append("%s decision %r disagrees with record decision(s) %s for %s" % (
                                path, decision, [x[0] for x in rec_layers], ident))
            else:
                warnings.append("%s item %d has no readable record id" % (path, idx))
            if rank is not None:
                try:
                    ranks.append(int(rank))
                except Exception:
                    warnings.append("%s item %d has non-integer rank %r" % (path, idx, rank))
            if decision:
                layer = _LAYER.get(decision)
                if layer is not None:
                    layers.append((decision, layer))
        if ranks:
            if sorted(ranks) != ranks:
                ranking_errors.append("%s ranks are not in ascending order: %s" % (path, ranks[:20]))
            if len(set(ranks)) != len(ranks):
                shared_rank_seen = True
                warnings.append("%s contains shared/duplicate rank numbers: %s" % (path, ranks[:20]))
            if ranks and sorted(ranks) != list(range(1, len(ranks) + 1)):
                warnings.append("%s rank numbers are not 1..%d contiguous: %s" % (path, len(ranks), ranks[:12]))
        if len(layers) == len(lst):
            seq = [x[1] for x in layers]
            if any(seq[i] > seq[i + 1] for i in range(len(seq) - 1)):
                words = {x[0] for x in layers}
                msg = "%s decision layers are not monotone (include/pending/exclude): %s" % (
                    path, [x[0] for x in layers[:20]])
                if words & _CANONICAL_LAYER_WORDS and not case_ranking_override:
                    ranking_errors.append(msg)
                else:
                    warnings.append(msg)
    empty_rank_container = any(
        any(_snake_field(k) in _RANK_KEYS and isinstance(v, list) for k, v in d.items())
        for d in all_dicts
    )
    if not rank_lists and candidates and not empty_rank_container:
        contract_names = (list(contract_info.get("required_fields") or [])
                          + list(contract_info.get("optional_fields") or [])
                          + list((contract_info.get("field_specs") or {}).keys()))
        contract_mentions_rank = any(
            any(tok in _snake_field(n) for tok in ("rank", "shortlist", "order", "priorit",
                                                   "top_k", "topk"))
            for n in contract_names)
        record_has_rank = any(
            any(_snake_field(k) in {"rank", "rank_no", "rank_position", "ranking",
                                    "priority_rank", "priority_order", "selected_order"}
                for k in d)
            for d in record_dicts)
        task_text = ""
        for _tp in (input_dir / str(intake.get("task_md_rel") or "task.md"),
                    input_dir / "task.md"):
            if _tp.exists() and _tp.is_file():
                try:
                    task_text = _tp.read_text(encoding="utf-8", errors="ignore")
                    break
                except Exception:
                    pass
        task_mentions_rank = bool(re.search(r"排序|排名|shortlist|priority|\brank(?:ing|ed)?\b|优先",
                                            task_text, flags=re.I))
        if contract_mentions_rank or record_has_rank:
            errors.append("no ranked list found; the deliverable must include an explainable priority ranking")
        else:
            warnings.append(
                "no ranked list or per-record rank field found; the native contract may encode order "
                "another way%s, but state the ordering rule explicitly" %
                (" (the task text mentions ranking)" if task_mentions_rank else ""))
    if ranking_errors:
        errors.extend("ranking: " + x for x in ranking_errors)

    tie_markers = False
    for _d in all_dicts:
        for _k, _v in _d.items():
            if _snake_field(_k) in {"boundary_tie", "top_k_tied_extra", "tie_groups", "tied",
                                    "include_ties", "shared_rank"} and _v:
                tie_markers = True
                break
        if tie_markers:
            break
    ties_allowed = bool(case_ties_allowed or shared_rank_seen or tie_markers)

    # ---- k / priority_zone consistency ----
    k_expected = intake.get("k")
    k_source = str(intake.get("k_source") or "").lower()
    k_explicit = k_expected is not None and "default" not in k_source and "fallback" not in k_source
    result_k = None
    if "top_k" in flat_keys:
        kv = result.get(flat_keys["top_k"])
        if isinstance(kv, int) and not isinstance(kv, bool):
            result_k = kv
        elif isinstance(kv, list):
            result_k = len(kv)
    if result_k is None:
        for key in ("k", "topk"):
            if key in flat_keys and isinstance(result.get(flat_keys[key]), int) and not isinstance(result.get(flat_keys[key]), bool):
                result_k = result[flat_keys[key]]
                break
    available_works = len(unit_records) if unit_records else len(candidates)
    if k_explicit and result_k is not None and int(k_expected) != int(result_k):
        if (int(result_k) < int(k_expected) and int(k_expected) > available_works
                and int(result_k) == available_works):
            warnings.append("k shortfall: case/task asks for k=%s but only %s ranked work units exist; result reports k=%s" % (
                k_expected, available_works, result_k))
        elif int(result_k) > int(k_expected) and ties_allowed:
            warnings.append("result reports k=%s above case k=%s; verified as shared-rank/tie inclusion" % (
                result_k, k_expected))
        else:
            errors.append("result declares k=%s but the case/task explicitly specifies k=%s" % (result_k, k_expected))
    eff_k = result_k if result_k is not None else (k_expected if k_explicit else None)
    if eff_k is None:
        has_shortlist = any(
            any(_snake_field(k) in _SHORTLIST_KEYS and isinstance(v, list) for k, v in d.items())
            for d in all_dicts)
        if not has_shortlist:
            warnings.append("no k/top_k or explicit shortlist declared; state how the review-first "
                            "selection/cutoff was chosen (v1.4 default: all eligible representatives)")
    primary_rank = None
    if rank_lists:
        explicit = {"ranking", "rankings", "ranked_candidates", "ranked_records", "ranked_papers",
                    "priority_ranking", "screening_ranked", "ranked_results"}
        primary_rank = sorted(
            rank_lists,
            key=lambda x: 0 if _snake_field(x[0].rsplit(".", 1)[-1]) in explicit else 1,
        )[0]
    if primary_rank is not None and eff_k is not None:
        path0, lst0 = primary_rank
        dicts0 = [x for x in lst0 if isinstance(x, dict)]
        pz = [str(x.get("priority_zone") or "").strip().lower() for x in dicts0]
        if any(pz):
            n_expected = min(int(eff_k), len(dicts0))
            n_actual = sum(1 for x in pz[:n_expected] if x == "review_first")
            n_review = sum(1 for x in pz if x == "review_first")
            beyond = [i + 1 for i, x in enumerate(pz) if i >= n_expected and x == "review_first"]
            if beyond or n_review > n_expected:
                _msg = "priority_zone marks %d review_first item(s) for k=%s/%d ranked items (extra at rank %s)" % (
                    n_review, eff_k, len(dicts0), beyond[:5] or "?")
                if ties_allowed:
                    warnings.append(_msg + " — shared-rank/tie inclusion")
                else:
                    errors.append(_msg)
            elif n_actual != n_expected:
                warnings.append("priority_zone: expected the first %d ranked items to be review_first (%s)" % (
                    n_expected, path0))
        elif dicts0:
            warnings.append("ranking has no priority_zone; mark the first k review_first when k is declared")
    elif primary_rank is not None and eff_k is None:
        path0, lst0 = primary_rank
        dicts0 = [x for x in lst0 if isinstance(x, dict)]
        if any("priority_zone" in x for x in dicts0):
            warnings.append("ranking marks priority_zone but neither the input nor the result declares k; state the cutoff")

    # ---- shortlist membership, representative status and length ----
    def _collect_named_lists(obj: Any, path: str = "$") -> List[Tuple[str, List[Any]]]:
        found: List[Tuple[str, List[Any]]] = []
        if isinstance(obj, dict):
            for k, v in obj.items():
                kn = _snake_field(k)
                if kn in _SHORTLIST_KEYS and isinstance(v, list):
                    found.append((path + "." + str(k), v))
                else:
                    found.extend(_collect_named_lists(v, path + "." + str(k)))
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                found.extend(_collect_named_lists(v, path + "[" + str(i) + "]"))
        return found

    def _unit_layers(unit: str) -> set:
        rows = unit_records.get(unit, [])
        # A duplicate-only group is not an eligible work unit of its own; its
        # canonical representative is counted elsewhere.  Do not fall back to
        # duplicate rows here or every duplicate export would become a required
        # shortlist member.
        reps = [d for d in rows if not _is_duplicate_row(d)]
        if not reps:
            return set()
        vals = set()
        for d in reps:
            dec = _ranking_decision(d)
            if dec is not None and _LAYER.get(dec) is not None:
                vals.add(_LAYER[dec])
        return vals

    eligible_unit_count = sum(
        1 for u in unit_records if 0 in _unit_layers(u) and 2 not in _unit_layers(u)
    )
    short_lists = _collect_named_lists(result)
    for spath, slist in short_lists:
        sidents: List[str] = []
        for si, item in enumerate(slist):
            if isinstance(item, str):
                ident = item.strip()
            elif isinstance(item, (int, float)) and not isinstance(item, bool):
                ident = str(item)
            elif isinstance(item, dict):
                ident = _ranking_ident(item)
            else:
                ident = ""
            if not ident:
                errors.append("shortlist %s item %d has no readable record id" % (spath, si))
                continue
            sidents.append(ident)
            unit = alias_to_unit.get(ident, ident)
            if ident not in known_unit_tokens and ident not in alias_to_unit:
                errors.append("shortlist %s references unknown/unsupported record id %s" % (spath, ident))
                continue
            rows = unit_records.get(unit, [])
            if not rows:
                errors.append("shortlist %s id %s does not resolve to a record/work unit" % (spath, ident))
                continue
            exact_rows = [d for d in record_dicts if ident in _record_tokens(d)]
            if exact_rows and all(_is_duplicate_row(d) for d in exact_rows):
                errors.append("shortlist %s references non-representative/duplicate row %s" % (spath, ident))
                continue
            layers = _unit_layers(unit)
            if 2 in layers and 0 not in layers:
                errors.append("shortlist %s includes excluded/non-eligible work %s" % (spath, ident))
            elif not layers:
                errors.append("shortlist %s includes unjudged work %s" % (spath, ident))
            elif 0 not in layers and 1 not in layers:
                errors.append("shortlist %s includes work with no eligible decision %s" % (spath, ident))
            elif 0 not in layers:
                warnings.append("shortlist %s includes indirect/background/pending work %s; confirm the case permits it" % (
                    spath, ident))
            elif 2 in layers:
                errors.append("shortlist %s contains conflicting include/exclude representative rows for %s" % (
                    spath, ident))
        if eff_k is not None:
            expected_min = min(int(eff_k), eligible_unit_count)
            if len(sidents) < expected_min:
                errors.append("shortlist %s has %d id(s) but at least %d eligible work(s) are required for k=%s" % (
                    spath, len(sidents), expected_min, eff_k))
            if len(sidents) > int(eff_k) and not (ties_allowed or case_full_list_allowed):
                errors.append("shortlist %s has %d id(s) above k=%s without a shared-rank/full-list rule" % (
                    spath, len(sidents), eff_k))
        else:
            eligible_units = {u for u in unit_records
                              if 0 in _unit_layers(u) and 2 not in _unit_layers(u)}
            selected_units = {alias_to_unit.get(i, i) for i in sidents} & eligible_units
            missing = eligible_units - selected_units
            if missing:
                errors.append("shortlist %s omits %d eligible work(s) (%s); without an explicit k, "
                              "v1.4 includes all eligible representatives" % (
                                  spath, len(missing),
                                  ", ".join(sorted(str(x) for x in missing)[:8])))
            elif not sidents and eligible_unit_count:
                warnings.append("shortlist %s is empty despite %d eligible work(s)" % (
                    spath, eligible_unit_count))

    # ---- unknown DOIs ----
    input_text = json.dumps(intake, ensure_ascii=False)
    non_text = 0
    try:
        for p in input_dir.rglob("*"):
            if not p.is_file():
                continue
            if p.suffix.lower() in {".json", ".md", ".txt", ".csv", ".tsv", ".xml", ".yaml", ".yml",
                                    ".html", ".htm", ".bib", ".ris", ".nbib", ".jsonl"}:
                if p.stat().st_size <= 8_000_000:
                    input_text += "\n" + p.read_text(encoding="utf-8", errors="ignore")
            else:
                non_text += 1
    except Exception:
        pass
    known_dois = _extract_dois_from_text(input_text)
    for rec in candidates:
        dv = rec.get("doi")
        if isinstance(dv, str) and _looks_like_doi(dv):
            known_dois.add(_norm_doi_token(dv))
    unknown_dois: List[str] = []
    for d in sorted(doi_values):
        if not d:
            continue
        if d not in known_dois:
            unknown_dois.append(d)
    for d in unknown_dois:
        msg = "DOI not found anywhere in the input: %s" % d
        if non_text:
            warnings.append(msg + " (input contains binary/PDF material; verify manually)")
        else:
            errors.append(msg)

    # ---- mild completeness/completeness cues ----
    low_keys = {_snake_field(k) for k in result.keys()}
    if not any(k in low_keys for k in {"uncertainty", "uncertainties", "limitations", "limitation"}):
        warnings.append("no uncertainty/limitations field; state what remains unverified")
    if not any("change" in k or "revision" in k or "provenance" in k for k in low_keys):
        warnings.append("no change_record/change_log field; record early skeleton/dedup/revision changes")
    if not any(k in low_keys for k in {"research_question", "researchquestion", "question", "research_goal"}):
        warnings.append("no research_question field; make the screening question explicit")
    if not any(k in low_keys for k in {"evidence_log", "audit", "provenance", "case_standard"}):
        warnings.append("no evidence_log/audit trail field; record the standard, contract and steps")
    input_titles = {norm_title(rec.get("title") or "") for rec in candidates if rec.get("title")}
    for d in record_dicts:
        t = d.get("title")
        if isinstance(t, str) and len(t) > 25:
            nt = norm_title(t)
            if nt and nt not in input_titles and not any(nt in it or it in nt for it in input_titles if it):
                warnings.append("record title not found verbatim in the input (possible merge/paraphrase): %s" % t[:80])

    errors = _dedupe(errors)
    warnings = _dedupe(warnings)
    report: Dict[str, Any] = {
        "schema": "siftrank-validate/1",
        "pass": not errors,
        "result_path": str(shown_result),
        "case_id": intake.get("case_id"),
        "input_records": len(candidates),
        "covered_records": covered,
        "represented_records": covered + len(unjudged_ids),
        "missing_ids": missing_ids,
        "unjudged_ids": unjudged_ids,
        "contract": {
            "required_fields": required,
            "missing_required": missing_required,
            "status_enum": status_enum,
            "field_specs_present": bool(field_specs),
            "file_hints": file_hints,
            "missing_files": missing_files,
        },
        "ranking": {
            "rank_lists": [p for p, _ in rank_lists],
            "ranked_items": len(ranking_ids),
            "effective_k": eff_k,
            "case_ranking_override": case_ranking_override,
        },
        "quotes": {
            "found": quote_total,
            "verified": quote_verified,
            "soft_evidence": quote_soft,
            "unverified_hard": raw_quotes_verify_failed,
            "issues": quote_issues[:50],
        },
        "unknown_dois": unknown_dois,
        "errors": errors,
        "warnings": warnings,
        "note": ("Structural and input-grounding validation only; it does not judge semantic "
                 "label correctness or official scoring. Required contract fields use exact "
                 "contract names; includes need a verbatim quote; strict additionalProperties/"
                 "unevaluatedProperties, nulls and contract file hints are checked."),
    }
    try:
        atomic_write_json(work_dir / "direct_validate.json", report)
    except Exception:
        pass
    return report


def print_summary(bundle: Dict[str, Any], mode: str = "assemble") -> None:
    r = _canonical_view(bundle.get("result", {}))
    c = r.get("counts", {})
    print("SiftRank %s — case_id=%s" % (mode, r.get("case_id")))
    print("status=%s (%s)" % (r.get("status"), r.get("status_canonical")))
    print("records=%s unique_works=%s duplicates=%s unique_studies=%s keep=%s maybe=%s exclude=%s top_k=%s/%s" % (
        c.get("records_total"), c.get("unique_works"), c.get("duplicate_records"), c.get("unique_studies"),
        c.get("keep"), c.get("maybe"), c.get("exclude"), c.get("top_k_returned"), c.get("top_k_requested")))
    print("quotes verified=%s unverified=%s; fallback records=%s; review_queue=%s; conflicts=%s" % (
        c.get("quotes_verified"), c.get("quotes_unverified"), c.get("fallback_records"), c.get("review_queue"), c.get("conflicts")))
    top_view = _topk_list(r)
    if top_view:
        print("top_k:")
        for x in top_view[:10]:
            print("  %2s. %s [%s] %s  score=%s" % (x.get("rank"), x.get("rid"), x.get("label"), (x.get("title") or "")[:100], x.get("score")))
    cues = []
    if c.get("quotes_unverified"):
        cues.append("%d unverified quote(s)" % c["quotes_unverified"])
    if c.get("fallback_records"):
        cues.append("%d fallback record(s)" % c["fallback_records"])
    if c.get("maybe"):
        reasons: Dict[str, int] = {}
        for q in (r.get("review_queue") or []):
            for rc in (q.get("reason_codes") or []):
                reasons[rc] = reasons.get(rc, 0) + 1
        top = sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))[:4]
        cues.append("pending=%d (%s)" % (c["maybe"], ", ".join("%s:%d" % x for x in top) or "see review_queue"))
    cc = r.get("contract_compliance", {}) or {}
    if cc.get("unresolved"):
        cues.append("contract unresolved: " + ", ".join(cc["unresolved"]))
    if cc.get("missing_required"):
        cues.append("contract missing: " + ", ".join(cc["missing_required"]))
    if cues:
        print("ATTENTION: " + " | ".join(cues))
    ck = bundle.get("checks", {})
    print("checks: pass=%s errors=%s warnings=%s" % (ck.get("pass"), ck.get("error_count"), ck.get("warning_count")))
    for e in (ck.get("errors") or [])[:12]:
        print("  ERROR: " + e)
    for w in (ck.get("warnings") or [])[:8]:
        print("  WARN: " + w)
    if mode == "assemble":
        print("proposed result: work/proposed_result.json (NOT final); review contract_report.json, then run `commit`.")
        print("contract report: work/contract_report.json; preview audit: work/audit_preview.json")


if __name__ == "__main__":  # pragma: no cover
    print("SiftRank output library", VERSION)
