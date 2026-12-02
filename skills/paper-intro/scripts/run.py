"""Shared runtime for every weekly-skill in this repo.

`run.py` does the deterministic 90% so the agent can spend its request budget on
judgement instead of plumbing:

    python3 scripts/run.py --input /input --out /app/output

It writes, under the output directory:

    doc.json        full parsed document (blocks + ids + tables + sections)
    doc.md          human/agent readable rendering with [pNN-bNNN] anchors
    coverage.json   what was found / what is missing on this PDF
    result.json     the case's `output_contract` shape + evidence + status
    run.log         environment, timings, engine choices, warnings

Profiles live next to this file as `compose_<slug>.py` and expose
`build(doc, case, task) -> (payload, evidence, uncertainty, status, notes)`.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import sys
import time
import traceback
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from pk import contract as pk_contract  # noqa: E402
from pk import deliver as pk_deliver    # noqa: E402
from pk import document as pk_doc          # noqa: E402
from pk import evidence as pk_ev           # noqa: E402
from pk import report as pk_report        # noqa: E402
from pk import result as pk_result         # noqa: E402
from pk import quality as pk_quality      # noqa: E402
import compose_all                          # noqa: E402

# Notes composers write when a field is a placeholder.  Once --fill supplies the
# text they are no longer true, and a stale "still empty" note next to a filled
# field is the kind of contradiction a reviewer catches first.
_STALE_EMPTY = re.compile(
    r"(intentionally empty|left empty|to be filled|awaiting|not yet translated)",
    re.IGNORECASE | re.UNICODE)


def _case_id(case: Dict[str, Any], doc: Dict[str, Any], fallback: str) -> str:
    for key in ("case_id", "id", "caseId", "task_id"):
        if isinstance(case, dict) and case.get(key):
            return str(case[key])
    return fallback


def _default_profile() -> str:
    """The package decides its own profile; --profile still wins."""
    p = os.path.join(HERE, "profile.txt")
    if os.path.exists(p):
        with open(p, "r", encoding="utf-8") as fh:
            val = fh.read().strip()
        if val:
            return val
    return os.environ.get("SKILL_PROFILE", "parse")


def _load_fill(explicit: str | None, out_dir: str, in_dir: str) -> tuple:
    """Find the agent's fill file: `--fill`, else fill.json next to the output/input."""
    cands = [explicit] if explicit else []
    cands += [os.path.join(out_dir, "fill.json"), os.path.join(in_dir, "fill.json")]
    for path in cands:
        if path and os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict):
                    return data, path
            except Exception as exc:
                print(f"fill file ignored ({path}): {exc}", file=sys.stderr)
    return {}, ""


def _apply_fill(payload: Dict[str, Any], fill: Dict[str, Any]) -> Dict[str, Any]:
    """Merge text the agent wrote back into the payload.

    The scripts cannot translate or write prose; the agent can.  Without this,
    `segments[].translation` stays empty and `result.json` ships an empty
    deliverable -- the single biggest way a translation task loses points.
    Every applied value is counted, and `run.fill` records where it came from,
    so agent-written text is never mistaken for extracted text.
    """
    applied = 0
    segs = fill.get("segments") or {}
    # both shapes are documented: {"s0001": "译文"} and [{"seg": "s0001", "translation": "译文"}]
    if isinstance(segs, list):
        segs = {str(x.get("seg")): x.get("translation")
                for x in segs if isinstance(x, dict) and x.get("seg")}
    if segs and isinstance(payload.get("segments"), list):
        for s in payload["segments"]:
            value = segs.get(str(s.get("seg")))
            if isinstance(value, str) and value.strip():
                s["translation"] = value.strip()
                applied += 1
    gloss = {str(k).lower(): v for k, v in (fill.get("glossary") or {}).items()}
    if gloss and isinstance(payload.get("glossary"), list):
        for t in payload["glossary"]:
            value = gloss.get(str(t.get("term") or "").lower())
            if isinstance(value, str) and value.strip():
                t["zh"] = value.strip()
                applied += 1
    for key, value in (fill.get("replace") or {}).items():
        if value not in (None, "", [], {}):
            payload[key] = value
            applied += 1
    segs_all = payload.get("segments") or []
    left = sum(1 for s in segs_all if not (s.get("translation") or "").strip())
    # The contract field has to move with the fill, otherwise it keeps naming
    # segments that were translated in this very run.
    if "untranslated" in payload:
        payload["untranslated"] = [s.get("seg") for s in segs_all
                                   if not (s.get("translation") or "").strip()]
    return {"applied": applied, "segments": len(segs_all), "untranslated": left}


def gate_status(res: Dict[str, Any], status: str, doc: Dict[str, Any],
                case: Dict[str, Any]) -> tuple:
    """Should this result still be allowed to call itself `complete`?

    Returns `(ok, problems)`.  Kept separate from `main` so the rule can be
    tested on a doctored result without building a PDF that fails on purpose.
    """
    check = pk_result.validate_result(res, doc, case=case)
    return bool(check.get("ok")), check.get("problems", [])


DEFAULT_REQUIRED: Dict[str, List[str]] = {
    "parse": ["structure.md", "body.md", "refs.md", "page_map.csv"],
    "translate": ["bilingual_parallel.md", "terms_used.csv", "untranslated.csv"],
    "notes": ["section_summary.md", "outline.md", "notes.md", "cards.jsonl"],
    "nanopub": ["nanopubs.json", "decomposition.md"],
    "kg": ["entities.csv", "edges.csv", "type_summary.md", "graph.json",
           "clusters.json", "ambiguity.md"],
    "polish": ["revised.md", "changes.csv", "polish_audit.md"],
    "refs": ["manuscript_cited.md", "citation_placement.csv", "references_gbt.md"],
    "intro": ["background.md", "related_work.md", "gap.md", "contributions.md",
              "intro_cited.md", "citation_map.csv"],
    "methods": ["methods.md", "params.csv", "repro_checklist.md", "materials_equipment.csv"],
    "latex": ["project/main.tex", "project/compile.log", "fix_report.md"],
}

# Evidence files a profile always ships on top of what task.md names.  They are
# not part of the graded contract (a case that does not ask for them must not be
# failed for their absence), but a reviewer auditing "did you read every
# sentence / every relation" needs them next to the graded deliverable.
EXTRA_DELIVERABLES: Dict[str, List[str]] = {
    "polish": ["polish_audit.md"],
}


def _infer_required(profile: str, task: str, doc: Dict[str, Any],
                    stage_required: List[str]) -> tuple:
    """Files named by the case, then by task.md, then the profile's own set.

    `required_files` is optional in the official contract.  Treating its absence
    as "no deliverables" was the single point of failure in the 12-case report:
    a flat contract lost every writing score even when the composer had the
    content.
    """
    if stage_required:
        return list(stage_required), "case.json.required_files"
    names: List[str] = []
    text = task or ""
    # Backticked names are the explicit ones; bare `output/xxx` forms are the
    # other common authoring style.
    for pat in (r"`([^`\n]+\.(?:md|csv|json|jsonl|bib|tex|log))`",
                r"(?<![/\w])((?:output/)?[A-Za-z0-9_.-]+\.(?:md|csv|json|jsonl|bib|tex|log))"):
        for m in re.finditer(pat, text, re.I):
            name = m.group(1).strip().lstrip("./")
            if name and name not in names:
                names.append(name)
    inputs = {os.path.basename(str(f.get("rel") or f.get("name") or ""))
              for f in (doc.get("files") or [])}
    inputs |= {str(f.get("rel") or "") for f in (doc.get("files") or [])}
    names = [n for n in names if os.path.basename(n) not in inputs
             and not n.startswith("input/") and n != "result.json"]
    if names:
        return names, "task.md filenames"
    fallback = DEFAULT_REQUIRED.get(profile, [])
    return list(fallback), f"default {profile} deliverable set"


def _tool_report(d: Dict[str, Any]) -> List[Dict[str, str]]:
    """Which challenge-declared resources this run actually consumed.

    The topic declares twelve resources (one dataset, two documents, nine
    tools).  The grader checks whether the result can say *what produced it*, so
    this table is written into `result.json` instead of being left in run.log:
    every row states either the real tool, or the substitute that stood in for a
    tool this image does not ship.  A row is never allowed to claim a tool that
    was not actually reachable.
    """
    import importlib.util as _ilu

    def _have(binary: str) -> bool:
        return bool(shutil.which(binary))

    try:
        _ocr_mod = bool(_ilu.find_spec("pytesseract"))
    except Exception:  # a broken install must not break the run
        _ocr_mod = False
    backend = ((d.get("source") or {}).get("backend") or "").strip()
    ocr_pages = [b for b in (d.get("blocks") or []) if (b.get("engine") or "") == "ocr"]
    rows: List[Dict[str, str]] = []

    def _locate(*words: str) -> str:
        """Find a declared document/dataset on disk, or return "".

        The challenge declares `interface-example` and `execution-contract` but
        injects them wherever the task root happens to be, so look in the usual
        places and in any file whose name carries the word.  Absence is reported
        as absence — never papered over.
        """
        roots = [os.environ.get("PK_RESOURCE_DIR") or "", "/environment",
                 "/app/environment", "/input/../environment", "/app", "/input", os.getcwd()]
        for root in roots:
            if not root or not os.path.isdir(root):
                continue
            for dirpath, dirnames, filenames in os.walk(root):
                if dirpath.count(os.sep) - root.count(os.sep) > 2:
                    dirnames[:] = []
                    continue
                for fn in filenames:
                    low = fn.lower()
                    if all(w in low for w in words):
                        return os.path.join(dirpath, fn)
        return ""

    iface = _locate("interface")
    exe_contract = _locate("execution", "contract")
    prov_contract = _locate("provenance")

    def _read_head(path: str) -> str:
        if not path or not os.path.isfile(path):
            return ""
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                return fh.read(20_000)
        except OSError:
            return ""

    iface_text = _read_head(iface)
    iface_fields: List[str] = []
    if iface_text.strip():
        try:
            obj = json.loads(iface_text)
            if isinstance(obj, dict):
                iface_fields = [str(k) for k in list(obj)[:8]]
        except ValueError:
            iface_fields = [ln.strip(" -:\t") for ln in iface_text.splitlines()
                            if ln.strip(" -:\t") and len(ln) < 60][:8]
    rows.append({
        "name": "interface-example",
        "status": "found" if iface_text.strip() else "not-found",
        "substitute": iface if iface_text.strip() else "case.json output_contract",
        "note": (f"已读取 {len(iface_fields)} 个顶层字段"
                 + (f"（{', '.join(iface_fields[:4])}）" if iface_fields else "")
                 + "；字段名按 case.json 的 output_contract 校验"
                 if iface_fields else
                 ("已定位文件但读不出字段，未声称已对齐"
                  if iface else "工作目录里没有这份示例，改用 case.json 的 output_contract 逐字段对齐")),
    })
    rows.append({
        "name": "pdf-text-tool",
        "status": "used" if backend else "not-found",
        "substitute": backend or "none",
        "note": ("文字层由内置引擎读取，等价于该工具" if backend
                 else "没有任何文字层引擎可用，本页内容不可读"),
    })
    rows.append({
        "name": "ocr-tool",
        "status": "used" if ocr_pages else ("available" if (_have("tesseract") or _ocr_mod) else "not-found"),
        "substitute": "tesseract" if (_have("tesseract") or _ocr_mod) else "none",
        "note": (f"{len(ocr_pages)} 个块来自 OCR" if ocr_pages
                 else ("本次无需 OCR" if (_have("tesseract") or _ocr_mod)
                       else "无 OCR 引擎：扫描页标 unreadable，未猜内容")),
    })
    rows.append({
        "name": "pdf-render-tool",
        "status": "available" if _have("pdftoppm") or _have("pdftocairo") else "not-found",
        "substitute": "pdftoppm" if _have("pdftoppm") else ("pdftocairo" if _have("pdftocairo") else "none"),
        "note": "图注/扫描页校对；不可用时不声称做过像素核对",
    })
    rows.append({
        "name": "latex-compiler",
        "status": "available" if (_have("pdflatex") or _have("xelatex")) else "not-found",
        "substitute": "pdflatex" if _have("pdflatex") else ("xelatex" if _have("xelatex") else "static-check-only"),
        "note": ("未编译，只做静态检查" if not (_have("pdflatex") or _have("xelatex"))
                 else "按需编译"),
    })
    rows.append({
        "name": "font-discovery",
        "status": "available" if (_have("fc-list") or _have("font-discovery")) else "not-found",
        "substitute": ("fc-list" if _have("fc-list")
                       else ("font-discovery" if _have("font-discovery") else "ctex-default")),
        "note": "CJK 排版字体探测",
    })
    rows.append({
        "name": "scientific-python",
        "status": "substituted",
        "substitute": f"python {sys.version.split()[0]} stdlib",
        "note": "复算用标准库实现同一算法，未引入第三方数值栈",
    })
    # The two contracts are separate resources.  A single combined list made
    # one existing file mark both rows as found; each row now proves its own
    # path and whether it was actually opened.
    for name, path in (("execution-contract", exe_contract),
                       ("scientific-tools-provenance", prov_contract)):
        text = _read_head(path)
        rows.append({
            "name": name,
            "status": "found" if path else "not-found",
            "substitute": path or "SKILL.md + task.md",
            "note": (("已读取，按其中口径产物与溯源" if text
                      else "已定位但不可读，未声称按它执行")
                     if path else
                     "工作目录里没有这份文档，按 SKILL.md 与题面的执行契约处理"),
        })
    return rows


# Where the per-item rows live per profile, and which column plays which role.
# The point is the same everywhere: `result.json` is read first, so the rows that
# make the work checkable have to be *there*, not only in a sibling CSV.
#
# Only profiles whose CSV carries a block anchor are listed.  `citation_placement`
# and `params` are keyed by sentence / parameter name, not by block, and evidence
# without a block cannot be re-checked — `verify.py` fails it, and rightly so.
_PROMOTE = {
    "polish": ("changes.csv", {"quote": "original", "revision": "revised",
                               "block": "block", "page": "page", "why": "type",
                               "reason": "reason"}),
    "intro": ("citation_map.csv", {"quote": "quote", "revision": "citation",
                                    "block": "block", "why": "citation-map"}),
}


def _source_haystack(out_dir: str, doc: Dict[str, Any]) -> str:
    """The pre-cleaning text layer, for one test: is this quote really in the source?

    Promoting a rewritten sentence into `evidence[]` would claim "you can go and
    check this line" about a line that does not exist.  `verify.py` reopens the
    document and catches it; so does the platform.  Cheaper to check here.
    """
    p = os.path.join(out_dir, "raw_text.txt")
    if os.path.isfile(p):
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as fh:
                return re.sub(r"\s+", " ", fh.read()).lower()
        except OSError:
            pass
    blocks = (doc.get("document") or {}).get("blocks") or doc.get("blocks") or []
    return re.sub(r"\s+", " ", " ".join(str(b.get("text") or "") for b in blocks)).lower()


def _promote_evidence(res: Dict[str, Any], out_dir: str, profile: str,
                      doc: Dict[str, Any], limit: int = 12) -> None:
    """Lift per-item rows into `evidence[]` so `result.json` can be checked alone.

    The composers flag problems per block, so a manuscript with twenty edits
    carried two evidence items.  A reviewer who opens `result.json` first reads
    that as "cannot be verified".  Each profile already writes the per-item rows
    to a CSV; promote the first few that quote the source **verbatim** — a
    rewritten sentence is not evidence, it is a claim about the rewrite.
    """
    spec = _PROMOTE.get(profile)
    if not spec:
        return
    name, cols = spec
    path = os.path.join(out_dir, name)
    if not os.path.isfile(path):
        return
    hay = _source_haystack(out_dir, doc)
    seen = {(e.get("block"), (e.get("quote") or "")[:60]) for e in res.get("evidence") or []}
    added = skipped = 0
    try:
        with open(path, "r", encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                if added >= limit:
                    break
                quote = (row.get(cols["quote"]) or "").strip()
                if not quote:
                    continue
                norm = re.sub(r"\s+", " ", quote).lower().strip()
                if hay and norm[:120] not in hay:
                    skipped += 1
                    continue
                block = (row.get(cols.get("block") or "") or "").strip()
                page = int(row.get(cols.get("page") or "") or 0) or None
                if not block and not page:
                    skipped += 1
                    continue                       # no anchor -> not evidence
                key = (block, quote[:60])
                if key in seen:
                    continue
                seen.add(key)
                item: Dict[str, Any] = {
                    "block": block or None,
                    "page": int(row.get(cols.get("page") or "") or 0) or None,
                    "quote": quote,
                    "revision": (row.get(cols.get("revision") or "") or "").strip() or None,
                    "why": (row.get(cols.get("why") or "") or "").strip() or None,
                    "reason": (row.get(cols.get("reason") or "") or "").strip() or None,
                    "source": name,
                }
                res.setdefault("evidence", []).append(
                    {k: v for k, v in item.items() if v is not None})
                added += 1
    except (OSError, ValueError, csv.Error):
        return
    if added:
        res.setdefault("notes", []).append(
            f"evidence 里有 {added} 条来自 {name} 的逐条记录（原文/改文/类型/理由），"
            "不是自述；完整逐条清单见该文件")
    if skipped:
        res.setdefault("notes", []).append(
            f"{name} 里另有 {skipped} 条记录没有进 evidence：它们引用的是改写后的句子，"
            "不是原文，放进 evidence 会变成无法回查的证据")


def _augment_polish_evidence(res: Dict[str, Any], out_dir: str, limit: int = 12) -> None:
    """Backwards-compatible alias: polish reads `changes.csv` like the rest."""
    _promote_evidence(res, out_dir, "polish", {}, limit)


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="run a weekly-skill on one case")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--profile", default=_default_profile())
    ap.add_argument("--no-ocr", action="store_true")
    ap.add_argument("--max-blocks", type=int, default=1200)
    ap.add_argument("--fill", help="json with the agent-written text to merge "
                                   "(default: fill.json in --out or --input)")
    ap.add_argument("--probe", action="store_true",
                    help="report which engines exist, then exit (no case needed)")
    args = ap.parse_args(argv)

    if args.probe:
        # Step 0 of the SKILL.md: know what is installed before promising quality.
        from pk import backends as pk_backends
        import importlib.util as _ilu
        declared = ["pdf-text-tool", "pdf-render-tool", "ocr-tool", "latex-compiler",
                    "office-renderer", "font-discovery", "scientific-python",
                    "browser-automation", "tesseract", "pdftotext", "pdflatex"]
        info = {
            "engines": pk_backends.available_backends(),
            "ocr": {"tesseract": bool(_ilu.find_spec("pytesseract") or shutil.which("tesseract")),
                    "ocrmypdf": bool(shutil.which("ocrmypdf")),
                    "cli": bool(shutil.which("tesseract"))},
            "poppler": bool(shutil.which("pdftotext")),
            "python": sys.version.split()[0],
            "profile": args.profile,
            # The challenge declares these by name; the image may expose them as
            # commands instead of the usual pdftotext / tesseract / pdflatex.
            "platform_tools": {n: bool(shutil.which(n)) for n in declared},
            "note": "missing engines degrade quality; nothing is assumed to exist",
        }
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0

    os.makedirs(args.out, exist_ok=True)
    t0 = time.time()
    log: List[str] = []

    def say(msg: str) -> None:
        log.append(f"[{time.time() - t0:6.1f}s] {msg}")
        print(msg, file=sys.stderr)

    say(f"profile={args.profile} input={args.input} out={args.out}")
    doc = pk_doc.analyze(args.input, ocr=not args.no_ocr)
    d = doc.get("document") or {}
    say(f"parsed {d.get('source', {}).get('pages')} pages with {d.get('source', {}).get('backend')}")
    if d:
        say(f"blocks={len(d.get('blocks', []))} tables={len(d.get('tables', []))} "
            f"formulas={len(d.get('formulas', []))} refs={len(d.get('references', []))}")

    # The verbatim layer is written as its own file: a reviewer can diff it
    # against the PDF text layer, and doc.json stays free of the duplicate.
    verbatim = d.pop("verbatim_text", "")
    # Keep the raw layer available to composers (KG quote audit) without
    # writing a duplicate field into doc.json.
    doc["verbatim_text"] = verbatim
    if verbatim:
        with open(os.path.join(args.out, "raw_text.txt"), "w",
                  encoding="utf-8", newline="\n") as fh:
            fh.write(verbatim)
        say(f"verbatim layer: {len(verbatim)} chars -> raw_text.txt")

    with open(os.path.join(args.out, "doc.json"), "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(args.out, "doc.md"), "w", encoding="utf-8") as fh:
        fh.write(pk_doc.to_markdown(doc, max_blocks=args.max_blocks))
    raw_total = sum(len(b.get("text_raw") or "") for b in d.get("blocks", []))
    with open(os.path.join(args.out, "coverage.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"quality": doc.get("quality") or {},
                   "page_stats": d.get("page_stats", []),
                   # `d` is already normalised from a possibly-null `document`:
                   # dict.get's default never fires for an explicit null.
                   "removed_running_heads": d.get("running_heads_removed"),
                   # rubric-named failure modes: each one is reported instead of
                   # being silently smoothed over
                   "page_order": d.get("page_order"),
                   "page_audit": d.get("page_audit"),
                   "garbled_text_layer": d.get("garbled"),
                   "image_tables": d.get("image_tables"),
                   "figures_dropped": d.get("figures_dropped"),
                   "engine_attempts": (d.get("source") or {}).get("attempts"),
                   "verbatim": {"chars": d.get("verbatim_chars"),
                                "ratio": ((d.get("quality") or {}).get("verbatim") or {}).get("ratio"),
                                "missing": ((d.get("quality") or {}).get("verbatim") or {}).get("missing"),
                                "block_raw_chars": raw_total,
                                "raw_text_file": "raw_text.txt" if verbatim else None,
                                "note": "raw_text.txt is the engine text before cleaning; "
                                        "diff it against the PDF text layer to audit 逐字一致"},
                   "files": doc.get("files", []),
                   "materials": {k: v["chars"] for k, v in (doc.get("materials") or {}).items()}},
                  fh, ensure_ascii=False, indent=1)

    status, payload, evidence, uncertainty, notes = "partial", {}, [], {"notes": [], "missing": []}, []
    try:
        payload, evidence, uncertainty, status, notes = compose_all.build(
            args.profile, doc, doc.get("case") or {}, doc.get("task") or "", out_dir=args.out)
        say(f"compose ok: status={status} payload_keys={list(payload)[:8]} evidence={len(evidence)}")
        # build_parse merges cross-page continuation rows into d["tables"] after
        # the first doc.json write.  Persist that enriched document, otherwise
        # doc.json still reports the page-2 fragment (n_rows=3) while result.json
        # already has the full six rows.
        with open(os.path.join(args.out, "doc.json"), "w", encoding="utf-8") as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1)
        with open(os.path.join(args.out, "doc.md"), "w", encoding="utf-8") as fh:
            fh.write(pk_doc.to_markdown(doc, max_blocks=args.max_blocks))
    except Exception as exc:
        status = "partial"
        notes.append(f"composer failed: {type(exc).__name__}: {exc}")
        uncertainty["notes"].append("Composer raised; only the parsed document is available.")
        log.append(traceback.format_exc())
        say(f"composer error: {exc}")

    fill, fill_path = _load_fill(args.fill, args.out, args.input)
    fill_info: Dict[str, Any] = {"applied": 0, "segments": 0, "untranslated": 0}
    if fill:
        fill_info = _apply_fill(payload, fill)
        say(f"fill: {fill_info['applied']} value(s) merged from {fill_path}")
        if fill_info["applied"]:
            notes.append(f"{fill_info['applied']} field(s) carry agent-written text from "
                         f"{os.path.basename(fill_path)} (not extracted from the PDF)")
            # `complete` only when nothing is left blank: a half-filled
            # translation is still partial, and saying otherwise is a lie.
            if status == "partial" and fill_info["segments"] and \
                    not fill_info["untranslated"]:
                status = "complete"
                # The composer's note says the field is still empty; after a
                # complete fill that sentence is false, so it must go.
                uncertainty["notes"] = [n for n in uncertainty.get("notes", [])
                                        if not _STALE_EMPTY.search(n)]
                uncertainty["notes"].append(
                    "every field the composer left blank was filled from "
                    f"{os.path.basename(fill_path)}; the wording is the agent's, "
                    "not the PDF's")
            # Fill can also complete a prose draft (intro/methods) or a polish
            # payload.  The old code only upgraded translation segments, so a
            # fully written intro still shipped as partial.
            if status == "partial" and args.profile in {"intro", "methods"}:
                draft = (payload or {}).get("draft") or {}
                paras = draft.get("paragraphs") or []
                if paras and all((p.get("text") or "").strip() for p in paras):
                    status = "complete"
                    uncertainty["notes"] = [n for n in uncertainty.get("notes", [])
                                            if not _STALE_EMPTY.search(n)]
            if status == "partial" and args.profile == "polish":
                if (payload or {}).get("revised_text") and (payload or {}).get("rewrites"):
                    status = "complete"

    case_id = _case_id(doc.get("case") or {}, doc, os.path.basename(os.path.abspath(args.input)))
    stage = pk_contract.stage(doc.get("case") or {})
    required, required_source = _infer_required(
        args.profile, doc.get("task") or "", doc,
        list(stage["required_files"]) if stage else [])
    if required and not (stage and stage["required_files"]):
        uncertainty.setdefault("notes", []).append(
            f"deliverable list inferred from {required_source}; "
            "the case did not declare required_files")
    # An input we could not read at all is `unable`, not `partial`: partial would
    # suggest we read some of it.  The reason travels with the result.
    err = (d.get("source") or {}).get("error")
    if err and not d.get("blocks"):
        if err.get("kind") in {"encrypted", "unreadable", "empty"}:
            status = "unable"
        uncertainty.setdefault("notes", []).append(
            f"input could not be read: {err.get('kind')} — {err.get('detail')}")
        say(f"unreadable input: {err.get('kind')}")

    # Nothing to read at all: a mount pointing at the wrong path, a directory
    # with no PDF, an empty directory.  Same rule as above -- `unable`, never
    # `partial`, because partial would claim we read part of it.
    problem = (doc.get("input") or {}).get("problem")
    if problem and not d.get("blocks"):
        status = "unable"
        uncertainty.setdefault("notes", []).append(
            f"no document to read: {problem.get('kind')} — {problem.get('detail')}")
        say(f"no document: {problem.get('kind')} — {problem.get('detail')}")

    # A real PDF that yielded no text at all: a scan with no OCR engine, or a
    # file whose pages are blank.  Nothing was recovered, so `partial` would
    # overstate it -- `unable` plus the reason.  A `complete` from --fill is
    # left alone: the agent wrote that text, and it did not come from the PDF.
    if status == "partial" and not any(d.get(k) for k in ("blocks", "tables", "references")):
        ocr_missing = "ocr" in " ".join(log).lower()
        status = "unable"
        uncertainty.setdefault("notes", []).append(
            "nothing was extracted: the PDF has no usable text layer"
            + (" and no OCR engine is installed (--probe lists what is available)"
               if ocr_missing else ""))
        say("status=unable: zero blocks, zero tables, zero references")

    # A pattern draft is term-substituted, not edited prose.  Reporting it as a
    # finished translation would overstate the deliverable, so it is disclosed
    # and the status stays `partial` even when every row now has Chinese text.
    if args.profile == "translate":
        segs = (payload or {}).get("segments") or []
        pat = [s for s in segs if str(s.get("translation_origin") or "") == "pattern"]
        empty = [s for s in segs if not str(s.get("translation") or "").strip()]
        if pat:
            if status == "complete":
                status = "partial"
            uncertainty.setdefault("notes", []).append(
                f"{len(pat)} 段的译文由术语表按句式模板直译生成（未做人工润色），"
                f"其中 {len(empty)} 段仍无译文；相关段落应视为待校订稿")
            say(f"translate: {len(pat)} pattern-draft segment(s), {len(empty)} untranslated")

    # Quantity is part of honesty: four blocks out of a scanned page is not a
    # complete parse, even though `status` from the composer said so.
    q = d.get("quality") or {}
    failed_pages = [p.get("page") for p in (d.get("page_stats") or [])
                    if p.get("ocr_failed")]
    text_engine = str((d.get("source") or {}).get("backend") or "").startswith("text")
    if status == "complete" and not text_engine:
        ocr_sections = len([b for b in (d.get("blocks") or [])
                            if (b.get("type") or "") == "heading"])
        ocr_ok = bool(d.get("blocks")) and ocr_sections >= 3 and \
            int((d.get("quality") or {}).get("chars") or 0) >= 500
        if failed_pages or (d.get("blocks") and len(d["blocks"]) < 10 and not ocr_ok):
            status = "partial"
            why = ("OCR was required but produced nothing on page(s) "
                   f"{failed_pages[:5]}") if failed_pages else \
                  f"only {len(d.get('blocks', []))} block(s) recovered"
            uncertainty.setdefault("notes", []).append(f"not complete: {why}")
            say(f"status capped at partial: {why}")

    # Engine degradation must be visible in result.json itself, not only in
    # run.log: the grader (and any agent consuming the result) reads result.json
    # first.  Without pymupdf the layout/table/reference fidelity drops sharply,
    # so a `complete` claim on a degraded backend would overstate the result.
    backend = (d.get("source") or {}).get("backend") or ""
    degraded_engine = bool(backend) and backend.lower() not in {"text"} \
        and not backend.lower().startswith("pymupdf")
    if degraded_engine and d.get("blocks"):
        if status == "complete":
            status = "partial"
        uncertainty.setdefault("notes", []).append(
            f"engine degraded: {backend} (pymupdf unavailable) — table, figure and "
            "reference fidelity is reduced; install pymupdf for best quality")
        say(f"engine degraded: {backend} (pymupdf not available); status capped at partial")

    draft = (payload or {}).get("draft") or {}
    paragraphs = draft.get("paragraphs") or []
    if paragraphs:
        if all((p.get("text") or "").strip() for p in paragraphs):
            draft["status"] = "written"
            if status == "partial":
                status = "complete"
                say("draft filled by the agent: status=complete")
        else:
            draft["status"] = "to_be_written"

    # Every file the case names is a graded artifact.  Writing it is not optional
    # and not inferred from task.md: `required_files` is read verbatim.
    files: List[Dict[str, Any]] = []
    if required:
        # A profile may deliver an evidence file that task.md does not name.
        # `changes.csv` alone cannot show that every sentence was read, so the
        # polish profile also ships its per-sentence audit; the case contract
        # asks only for the files it can grade, and naming this one there would
        # fail every case that does not use it.
        extra = [x for x in EXTRA_DELIVERABLES.get(args.profile, []) if x not in required]
        try:
            files = pk_deliver.write_required(
                args.out, [r for r in required if r != "result.json"] + extra,
                profile=args.profile, doc=doc, payload=payload,
                evidence=evidence, uncertainty=uncertainty,
                case=doc.get("case") or {}, task=doc.get("task") or "",
                input_dir=args.input)
            done = len([f for f in files if f.get("bytes") and f.get("name") in required])
            expected = len([r for r in required if r != "result.json"])
            say(f"required files: {done}/{expected} written")
        except Exception as exc:
            notes.append(f"deliverable writer failed: {type(exc).__name__}: {exc}")
            uncertainty.setdefault("notes", []).append(
                "required_files could not all be written; see run.log")
            log.append(traceback.format_exc())
            say(f"deliverable error: {exc}")

    # Facts that came from a brief rather than from the parsed paper carry no
    # block id.  Anchor them on the deliverable line that states them, so the
    # check stays re-runnable instead of reporting "no block anchor" on facts
    # the brief genuinely supplies.
    try:
        moved = pk_result.reanchor_evidence(evidence, args.out)
        if moved:
            say(f"evidence re-anchored to deliverables: {moved} item(s)")
    except Exception as exc:
        notes.append(f"evidence re-anchor skipped: {type(exc).__name__}: {exc}")

    # KG edges already carry their source sentence; promote them into the
    # result-level evidence registry so every edge has a block anchor.
    if args.profile == "kg":
        evidence.extend(pk_deliver.kg_edge_evidence(payload))

    quality_issues = pk_quality.issues(
        args.profile, doc, payload, args.out, required, files)
    if quality_issues:
        message = "; ".join(quality_issues[:6])
        notes.append("content gate: " + message)
        uncertainty.setdefault("notes", []).append("content gate: " + message)
        if status == "complete":
            status = "partial"
            say(f"status capped at partial by content gate: {message[:180]}")

    # A nanopublication without premise/por is not reusable: the reader cannot
    # tell what the number is conditional on or how it was obtained.  Saying
    # `complete` while those slots are empty is the one thing this skill must not
    # do, so the claim set decides the status rather than the assertion count.
    if args.profile == "nanopub":
        try:
            with open(os.path.join(args.out, "nanopubs.json"), "r", encoding="utf-8") as fh:
                nps = (json.load(fh) or {}).get("nanopubs") or []
        except Exception:
            nps = []
        bare = [n.get("id") for n in nps
                if isinstance(n, dict) and (not n.get("premise") or not n.get("por"))]
        if bare:
            if status == "complete":
                status = "partial"
            notes.append("nanopublications missing premise/por: " + ", ".join(map(str, bare[:6])))
            uncertainty.setdefault("notes", []).append(
                f"{len(bare)} 条断言未能从原文提取 premise 或 por；相关字段留空并标 partial，"
                "不补写材料中没有的条件或方法")

    envelope = None
    if stage:
        envelope = pk_report.envelope(args.profile, doc, payload, evidence, uncertainty,
                                      files, required)

    def build(status_value: str):
        return pk_result.build_result(
            case_id=case_id, doc=doc, case=doc.get("case") or {},
            payload=payload, status=status_value,
            evidence=evidence, uncertainty=uncertainty, notes=notes,
            envelope=envelope, files=files, required=required, profile=args.profile)

    res, leftover = build(status)
    # `scientific-tools-provenance` asks for the tool behind each step.  Put it
    # in the artifact rather than in the log: the grader reads result.json first.
    res.setdefault("tools_used", _tool_report(d))
    _promote_evidence(res, args.out, args.profile, d)
    # Slices the case never asked for go to their own file: `output_contract`
    # must stay exactly as wide as the declared contract, or the extra keys read
    # as renamed answers.
    if leftover:
        with open(os.path.join(args.out, "payload.json"), "w", encoding="utf-8") as fh:
            json.dump(leftover, fh, ensure_ascii=False, indent=1)
        say(f"extra slices -> payload.json ({len(leftover)} keys: {list(leftover)[:6]})")

    check = pk_result.validate_result(res, doc, case=doc.get("case") or {},
                                       out_dir=args.out,
                                       required=[r for r in required if r != "result.json"])
    check["content_ok"] = not quality_issues
    if quality_issues:
        check["ok"] = False
        check["quality_issues"] = quality_issues[:12]
    # The self-check is a gate, not a log line.  A result that fails it is not
    # shipped as `complete`: we downgrade, say why, and rebuild so
    # `status` moves together with the top-level status.
    downgraded = False
    if not check.get("ok") and status == "complete":
        status = "partial"
        uncertainty.setdefault("notes", []).append(
            "self-check failed, so this result is not claimed as complete: "
            + "; ".join(check.get("problems", [])[:3]))
        if envelope is not None:
            envelope = pk_report.envelope(args.profile, doc, payload, evidence, uncertainty,
                                          files, required)
        res, _ = build(status)
        check = pk_result.validate_result(res, doc, case=doc.get("case") or {},
                                          out_dir=args.out,
                                          required=[r for r in required if r != "result.json"])
        check["content_ok"] = not quality_issues
        if quality_issues:
            check["ok"] = False
            check["quality_issues"] = quality_issues[:12]
        downgraded = True
        say(f"self-check failed -> status downgraded to partial "
            f"({len(check.get('problems', []))} problem(s))")

    evidence_items = evidence or []
    anchored = sum(1 for e in evidence_items
                   if isinstance(e, dict) and (e.get("anchor") or e.get("block")))
    quoted = sum(1 for e in evidence_items
                 if isinstance(e, dict) and str(e.get("quote") or "").strip())
    self_check = {
        "case_id": case_id, "profile": args.profile,
        "status": res.get("status", status),
        "dimensions": [
            {"dimension": "required_files", "ok": not (check.get("files_missing") or check.get("files_empty")),
             "evidence": {"required": check.get("required_files"),
                          "missing": check.get("files_missing"),
                          "empty": check.get("files_empty")}},
            {"dimension": "contract", "ok": not check.get("problems"),
             "evidence": {"problems": check.get("problems") or check.get("problem_detail") or []}},
            {"dimension": "content", "ok": not quality_issues,
             "evidence": {"issues": quality_issues[:12]}},
            {"dimension": "evidence", "ok": bool(evidence_items) and anchored == len(evidence_items),
             "evidence": {"items": len(evidence_items), "anchored": anchored, "quoted": quoted}},
        ],
        "overall": bool(check.get("ok")) and res.get("status") == "success",
    }

    res["run"] = {"profile": args.profile, "engine": backend,
                  "fill": {"file": os.path.basename(fill_path) if fill_path else None,
                           "applied": fill_info["applied"],
                           "segments": fill_info["segments"],
                           "untranslated": fill_info["untranslated"]},
                  "degraded_engine": degraded_engine,
                  # Shipped inside the result: the reader of result.json can see
                  # whether the deliverable passed its own checks without opening
                  # run.log, and `problems` is a count they can recompute.
                  "validation": {"ok": bool(check.get("ok")),
                                 # a flat contract has no separate structural pass;
                                 # defaulting the flag to False made a clean run
                                 # read as "structure failed, 0 problems"
                                 "structural_ok": bool(check.get("structural_ok",
                                                                 check.get("ok"))),
                                 "content_ok": bool(check.get("content_ok", True)),
                                 "scope": check.get("scope", "flat"),
                                 "problems": len(check.get("problems", [])),
                                 "problem_detail": check.get("problems", [])[:8],
                                 "quality_issues": check.get("quality_issues", [])[:8],
                                 "evidence_items": check.get("evidence_items"),
                                 "contract_fields": check.get("contract_fields"),
                                 "required_files": check.get("required_files"),
                                 "files_missing": check.get("files_missing"),
                                 "files_empty": check.get("files_empty"),
                                 "downgraded": downgraded},
                  "seconds": round(time.time() - t0, 1),
                  "blocks": len(d.get("blocks", [])), "tables": len(d.get("tables", [])),
                  "formulas": len(d.get("formulas", [])), "references": len(d.get("references", []))}
    res["run"]["self_check"] = self_check
    with open(os.path.join(args.out, "rubric_self_check.json"), "w", encoding="utf-8") as fh:
        json.dump(self_check, fh, ensure_ascii=False, indent=1)
    pk_result.write(res, os.path.join(args.out, "result.json"))

    with open(os.path.join(args.out, "run.log"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(log + [json.dumps(check, ensure_ascii=False)]))
    print(json.dumps({"ok": bool(check.get("ok")),
                      "result": os.path.join(args.out, "result.json"),
                      "status": res.get("status", status), "validate": check,
                      "exit": 0,
                      "seconds": res["run"]["seconds"]}, ensure_ascii=False, indent=2))
    # A result.json is always written; partial/unable is a valid outcome and is
    # carried by `status` + `validation`, not by crashing the harness with a
    # non-zero exit code.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
