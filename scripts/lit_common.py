#!/usr/bin/env python3
"""SiftRank shared utilities.

Python 3.9+ standard library only. No network access, no code execution from input,
no wall-clock timestamps in generated artifacts (so two runs are byte-reproducible).
"""
from __future__ import annotations

import csv
import difflib
import hashlib
import io
import json
import os
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

VERSION = "1.2.0"
SCHEMA = "siftrank/1"

TEXT_SUFFIXES = {".json", ".jsonl", ".ndjson", ".csv", ".tsv", ".txt", ".md", ".ris", ".bib", ".bibtex"}
DATA_SUFFIXES = TEXT_SUFFIXES | {".pdf"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".pytest_cache", ".mypy_cache"}

# --------------------------------------------------------------------------- #
# text / id normalisation
# --------------------------------------------------------------------------- #

_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_WORD_RE = re.compile(r"[a-z0-9]+(?:[-'][a-z0-9]+)*")
_YEAR_RE = re.compile(r"(?<!\d)(19|20)\d{2}(?!\d)")

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "being", "between", "by", "can",
    "could", "did", "do", "does", "for", "from", "had", "has", "have", "how", "in", "into",
    "is", "it", "its", "may", "might", "more", "most", "of", "on", "or", "our", "shall",
    "should", "so", "such", "than", "that", "the", "their", "them", "then", "there", "these",
    "they", "this", "those", "to", "under", "was", "we", "were", "what", "when", "where",
    "which", "while", "who", "will", "with", "would", "within", "without", "based", "using",
    "study", "studies", "paper", "papers", "article", "articles", "research", "results",
    "evidence", "review", "reviews", "approach", "approaches", "method", "methods", "analysis",
    "whether", "including", "include", "included", "exclude", "excluded", "criteria", "criterion",
    "must", "not", "no", "any", "all", "other", "among", "also", "only", "both", "each",
    "relevant", "relevance", "question", "questions", "reported", "reports", "report", "data",
}


def norm_space(value: Any) -> str:
    """Collapse all whitespace to a single space; None -> ''."""
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def strip_accents(text: str) -> str:
    try:
        return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    except Exception:
        return text


def norm_text(value: Any) -> str:
    return strip_accents(norm_space(value)).lower()


def norm_title(value: Any) -> str:
    """Aggressive title normalisation for matching (not for display)."""
    t = norm_text(value)
    t = t.replace("&", " and ")
    t = re.sub(r"[\u2010-\u2015\u2212]", "-", t)
    t = re.sub(r"[^a-z0-9\u3400-\u9fff]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def text_tokens(value: Any) -> List[str]:
    """Tokens for lexical similarity. CJK text becomes character bigrams."""
    t = norm_text(value)
    out: List[str] = []
    latin = re.sub(r"[\u3400-\u9fff]+", " ", t)
    out.extend(w for w in _WORD_RE.findall(latin) if len(w) > 1 and w not in STOPWORDS)
    cjk = "".join(_CJK_RE.findall(t))
    if cjk:
        out.extend(cjk[i:i + 2] for i in range(max(0, len(cjk) - 1)))
        if len(cjk) == 1:
            out.append(cjk)
    return out


def jaccard(a: Iterable[str], b: Iterable[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / float(len(sa | sb))


def title_similarity(a: Any, b: Any) -> float:
    na, nb = norm_title(a), norm_title(b)
    if not na or not nb:
        return 0.0
    ratio = difflib.SequenceMatcher(None, na, nb).ratio()
    jac = jaccard(text_tokens(a), text_tokens(b))
    return max(ratio, jac)


def year_from(value: Any) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        n = int(value)
        if 1800 <= n <= 2100:
            return n
    m = _YEAR_RE.search(str(value))
    return int(m.group(0)) if m else None


def clean_doi(value: Any) -> str:
    s = norm_space(value).lower()
    s = re.sub(r"^https?://(dx\.)?doi\.org/", "", s)
    s = re.sub(r"^doi:\s*", "", s)
    s = s.strip(" .;,\"'<>()[]{}")
    m = re.search(r"10\.\d{4,9}/\S+", s)
    return m.group(0).rstrip(" .;,\"'<>()[]{}") if m else ""


def clean_arxiv(value: Any) -> str:
    s = norm_space(value).lower()
    s = re.sub(r"^https?://(www\.)?arxiv\.org/(abs|pdf)/", "", s)
    s = re.sub(r"^arxiv:\s*", "", s)
    s = re.sub(r"\.pdf$", "", s)
    s = re.sub(r"v\d+$", "", s)
    return s.strip()


def clean_digits(value: Any) -> str:
    return re.sub(r"\D+", "", norm_space(value))


def clean_identifier(value: Any) -> str:
    return re.sub(r"[\s_\-]+", "", norm_space(value)).lower()


def boolish(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    s = norm_text(value)
    if s in {"true", "yes", "y", "1", "required", "mandatory", "must", "hard"}:
        return True
    if s in {"false", "no", "n", "0", "optional", "soft", "no0"}:
        return False
    return default


def first_author_last(authors: Any) -> str:
    """Heuristic last-name key for the first author (used only for duplicate candidates)."""
    if isinstance(authors, list):
        first = str(authors[0]) if authors else ""
    else:
        s = norm_space(authors)
        if not s:
            return ""
        # "Smith J; Doe A" or "Smith, J., Doe, A." / "John Smith, Jane Doe"
        first = re.split(r";|\band\b", s)[0].strip()
        if "," in first:
            first = first.split(",")[0].strip()
    f = strip_accents(first).lower()
    toks = [w for w in re.findall(r"[a-z]+", f) if w not in STOPWORDS and len(w) > 1]
    if not toks:
        return ""
    # "John Smith" -> smith; "Smith J" -> smith. Use last token for both.
    return toks[-1]


def authors_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, list):
        out = []
        for v in value:
            if isinstance(v, dict):
                name = v.get("name") or v.get("full_name") or v.get("display_name") or ""
                if name:
                    out.append(norm_space(name))
            elif v is not None:
                out.append(norm_space(v))
        return [x for x in out if x]
    s = norm_space(value)
    if not s:
        return []
    if ";" in s:
        parts = [p.strip() for p in s.split(";")]
    elif " and " in s.lower():
        parts = re.split(r"\s+and\s+", s, flags=re.I)
    elif s.count(",") >= 2 and not re.search(r"\b[A-Z]{1,3}\b", s):
        # "Smith J, Doe A, Roe B"
        parts = [p.strip() for p in s.split(",")]
    else:
        parts = [s]
    return [p for p in parts if p]


# --------------------------------------------------------------------------- #
# files
# --------------------------------------------------------------------------- #


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8", errors="replace"))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return ""


def within(root: Path, path: Path) -> bool:
    try:
        root_r = root.resolve()
        p_r = path.resolve()
        return os.path.commonpath([str(root_r), str(p_r)]) == str(root_r)
    except Exception:
        return False


def list_input_files(input_dir: Path, max_depth: int = 4) -> List[Path]:
    """Deterministic inventory of regular files under input_dir (no symlink following)."""
    if not input_dir.exists() or not input_dir.is_dir():
        return []
    files: List[Path] = []
    root = input_dir.resolve()
    for dirpath, dirnames, filenames in os.walk(root):
        rel_depth = len(Path(dirpath).relative_to(root).parts)
        if rel_depth >= max_depth:
            dirnames[:] = []
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(filenames):
            if name.startswith("."):
                continue
            p = Path(dirpath) / name
            try:
                if p.is_symlink() or not p.is_file():
                    continue
                if not within(root, p):
                    continue
                if p.suffix.lower() not in DATA_SUFFIXES and p.suffix.lower() not in {".yaml", ".yml"}:
                    continue
                files.append(p)
            except Exception:
                continue
    return sorted(files, key=lambda p: str(p.relative_to(root)).lower())


def read_text_file(path: Path) -> Tuple[str, Optional[str]]:
    try:
        raw = path.read_bytes()
    except Exception as exc:  # pragma: no cover - defensive
        return "", "read failed: %s" % exc
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc), None
        except Exception:
            continue
    return raw.decode("utf-8", errors="replace"), "decoded with replacement characters"


# --------------------------------------------------------------------------- #
# JSON / tabular / bibliography readers
# --------------------------------------------------------------------------- #


def load_json_file(path: Path) -> Tuple[Any, Optional[str]]:
    text, err = read_text_file(path)
    if err and not text:
        return None, err
    try:
        return json.loads(text), None
    except Exception as exc:
        return None, "JSON parse error: %s" % exc


def read_jsonl_records(path: Path) -> Tuple[List[Dict[str, Any]], List[str]]:
    text, err = read_text_file(path)
    out: List[Dict[str, Any]] = []
    notes: List[str] = []
    if err:
        notes.append(str(err))
    for i, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            if len(notes) < 8:
                notes.append("line %d: invalid JSON" % i)
            continue
        if isinstance(obj, dict):
            out.append(obj)
        elif isinstance(obj, list):
            out.extend(x for x in obj if isinstance(x, dict))
    return out, notes


def _decode_csv_bytes(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", errors="replace")


def _sniff_delimiter(text: str, suffix: str) -> str:
    if suffix == ".tsv":
        return "\t"
    head = "\n".join(text.splitlines()[:8])
    if head.count("\t") > head.count(","):
        return "\t"
    try:
        return csv.Sniffer().sniff(head, delimiters=",\t;|").delimiter
    except Exception:
        return ","


def read_tabular_records(path: Path) -> Tuple[List[Dict[str, Any]], List[str]]:
    notes: List[str] = []
    try:
        raw = path.read_bytes()
    except Exception as exc:
        return [], ["read failed: %s" % exc]
    text = _decode_csv_bytes(raw)
    delim = _sniff_delimiter(text, path.suffix.lower())
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    out: List[Dict[str, Any]] = []
    if not reader.fieldnames:
        return [], ["no header row"]
    for row in reader:
        d = {(k or "").strip(): (v or "").strip() for k, v in row.items() if k is not None}
        if any(v for v in d.values()):
            out.append(d)
    return out, notes


def _parse_bibtex_body(body: str) -> Dict[str, str]:
    fields: Dict[str, str] = {}
    i, n = 0, len(body)
    while i < n:
        # skip whitespace and commas
        while i < n and body[i] in " \t\r\n,":
            i += 1
        m = re.match(r"([A-Za-z][A-Za-z0-9_\-]*)\s*=", body[i:])
        if not m:
            # skip to next top-level comma
            depth = 0
            while i < n:
                ch = body[i]
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth = max(0, depth - 1)
                elif ch == "," and depth == 0:
                    i += 1
                    break
                i += 1
            continue
        key = m.group(1).lower()
        i += m.end()
        while i < n and body[i] in " \t\r\n":
            i += 1
        if i >= n:
            break
        if body[i] == "{":
            depth = 1
            j = i + 1
            while j < n and depth > 0:
                if body[j] == "{":
                    depth += 1
                elif body[j] == "}":
                    depth -= 1
                j += 1
            val = body[i + 1:j - 1]
            i = j
        elif body[i] == '"':
            j = i + 1
            while j < n:
                if body[j] == '"' and body[j - 1] != "\\":
                    break
                j += 1
            val = body[i + 1:j]
            i = j + 1
        else:
            m2 = re.match(r"[^,\r\n]+", body[i:])
            val = m2.group(0) if m2 else ""
            i += len(val)
        # collapse BibTeX brace-protection and whitespace
        val = re.sub(r"[{}]", "", val)
        val = norm_space(val)
        fields[key] = val
    return fields


def read_bibtex_records(path: Path) -> Tuple[List[Dict[str, Any]], List[str]]:
    text, err = read_text_file(path)
    notes: List[str] = []
    if err:
        notes.append(str(err))
    out: List[Dict[str, Any]] = []
    i = 0
    while True:
        at = text.find("@", i)
        if at < 0:
            break
        m = re.match(r"@([A-Za-z]+)\s*[\{\(]\s*([^,]*),", text[at:])
        if not m:
            i = at + 1
            continue
        entry_type = m.group(1).lower()
        key = m.group(2).strip()
        start = at + m.end()
        open_pos = text.find("{", at)
        # scan to matching close brace
        depth = 1
        j = start
        while j < len(text) and depth > 0:
            if text[j] == "{":
                depth += 1
            elif text[j] == "}":
                depth -= 1
            j += 1
        body = text[start:j - 1]
        fields = _parse_bibtex_body(body)
        rec = {
            "id": fields.get("id") or key,
            "title": fields.get("title", ""),
            "abstract": fields.get("abstract", ""),
            "authors": [a.strip() for a in re.split(r"\s+and\s+", fields.get("author", "")) if a.strip()],
            "year": fields.get("year", ""),
            "venue": fields.get("journal") or fields.get("booktitle") or fields.get("publisher", ""),
            "doi": fields.get("doi", ""),
            "url": fields.get("url", ""),
            "type": entry_type,
            "keywords": fields.get("keywords", ""),
        }
        out.append(rec)
        i = j
    return out, notes


_RIS_TAG_RE = re.compile(r"^([A-Z][A-Z0-9])\s{1,4}-\s?(.*)$")


def read_ris_records(path: Path) -> Tuple[List[Dict[str, Any]], List[str]]:
    text, err = read_text_file(path)
    notes: List[str] = []
    if err:
        notes.append(str(err))
    records: List[Dict[str, Any]] = []
    cur: Dict[str, Any] = {"_tags": []}
    last_tag: Optional[str] = None
    for line in text.splitlines():
        m = _RIS_TAG_RE.match(line.strip("\ufeff"))
        if not m:
            if last_tag and line.strip() and cur.get("_tags") is not None:
                # continuation line
                tags = cur.get("_tags", [])
                if tags:
                    cur[tags[-1]] = (cur.get(tags[-1], "") + " " + line.strip()).strip()
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "ER":
            records.append(_ris_to_record(cur))
            cur = {"_tags": []}
            last_tag = None
            continue
        if tag == "TY":
            cur["_type"] = val
        cur.setdefault(tag, "")
        if tag in {"AU", "A1", "A2", "KW"}:
            cur.setdefault(tag + "_list", []).append(val)
        else:
            cur[tag] = (cur.get(tag, "") + " " + val).strip() if cur.get(tag) else val
        cur["_tags"].append(tag)
        last_tag = tag
    if cur.get("_tags"):
        records.append(_ris_to_record(cur))
    return records, notes


def _ris_to_record(cur: Dict[str, Any]) -> Dict[str, Any]:
    authors = cur.get("AU_list") or cur.get("A1_list") or []
    if not authors:
        a = cur.get("AU") or cur.get("A1") or ""
        if a:
            authors = [a]
    typemap = {
        "JOUR": "article", "JF": "article", "MG": "article", "CONF": "conference", "CPRO": "conference",
        "PREPRINT": "preprint", "UNPB": "preprint", "BOOK": "book", "CHAP": "chapter", "THES": "thesis",
        "PAT": "patent", "RPRT": "report", "GEN": "other",
    }
    return {
        "id": cur.get("ID") or cur.get("AN") or cur.get("C1") or "",
        "title": cur.get("TI") or cur.get("T1") or "",
        "abstract": cur.get("AB") or cur.get("N2") or "",
        "authors": authors,
        "year": cur.get("PY") or cur.get("Y1") or cur.get("DA") or "",
        "venue": cur.get("JO") or cur.get("JF") or cur.get("T2") or cur.get("JA") or "",
        "doi": cur.get("DO") or cur.get("DI") or "",
        "url": cur.get("UR") or cur.get("L2") or "",
        "type": typemap.get(str(cur.get("_type", "")).upper(), norm_text(cur.get("_type", ""))),
        "keywords": cur.get("KW_list") or [],
    }


def _md_cells(line: str) -> List[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    # do not split on escaped pipes
    parts = re.split(r"(?<!\\)\|", s)
    return [p.strip().replace("\\|", "|") for p in parts]


def read_markdown_table_records(path: Path) -> Tuple[List[Dict[str, Any]], List[str]]:
    text, _ = read_text_file(path)
    lines = text.splitlines()
    out: List[Dict[str, Any]] = []
    notes: List[str] = []
    i = 0
    while i < len(lines) - 1:
        if lines[i].strip().startswith("|") and re.match(r"^\s*\|?\s*:?-{2,}", lines[i + 1].strip()):
            headers = [norm_text(h) for h in _md_cells(lines[i])]
            j = i + 2
            while j < len(lines) and lines[j].strip().startswith("|"):
                cells = _md_cells(lines[j])
                if len(cells) >= 2:
                    rec = {}
                    for k, v in zip(headers, cells):
                        rec[k or ("col%d" % len(rec))] = v
                    out.append(rec)
                j += 1
            i = j
        else:
            i += 1
    if out:
        notes.append("markdown table rows: %d" % len(out))
    return out, notes


# --------------------------------------------------------------------------- #
# JSON helpers
# --------------------------------------------------------------------------- #


def json_loads_safe(text: Any) -> Any:
    if not isinstance(text, str):
        return None
    try:
        return json.loads(text)
    except Exception:
        return None


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)


def atomic_write_json(path: Path, obj: Any, indent: int = 2) -> None:
    atomic_write_text(path, json.dumps(obj, ensure_ascii=False, indent=indent) + "\n")


def read_json_arg(path: Optional[str]) -> Any:
    if not path:
        return None
    p = Path(path)
    if not p.exists():
        return None
    obj, err = load_json_file(p)
    if err is not None:
        return None
    return obj


def dict_get_ci(d: Any, keys: Sequence[str]) -> Any:
    """Case-insensitive top-level lookup, returning the first present value."""
    if not isinstance(d, dict):
        return None
    lowered = {str(k).lower(): k for k in d.keys()}
    for key in keys:
        k = lowered.get(str(key).lower())
        if k is not None and d.get(k) is not None:
            return d[k]
    return None


def as_list(value: Any) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return [value]


def stringify_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return norm_space(value)
    if isinstance(value, (int, float, bool)):
        return str(value)
    if isinstance(value, list):
        return "; ".join(stringify_value(v) for v in value if v is not None)
    if isinstance(value, dict):
        for k in ("text", "criterion", "description", "label", "name", "value", "rule", "title"):
            if k in value and value[k]:
                return stringify_value(value[k])
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return norm_space(value)


def human_list(values: Iterable[Any], limit: int = 6) -> str:
    items = [norm_space(v) for v in values if norm_space(v)]
    if len(items) <= limit:
        return "; ".join(items)
    return "; ".join(items[:limit]) + " ... (+%d)" % (len(items) - limit)


if __name__ == "__main__":  # tiny self-check, not used at runtime
    print("SiftRank common utilities", VERSION)
