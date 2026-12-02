"""Compare two runs of the same case: base agent vs this Skill.

    python3 scripts/ab.py --base out_base --skill out_skill [--source paper.txt]

The rubric asks for gain that can be verified under identical conditions, so the
comparison has to be mechanical: same case, same source, the same counters,
and every counter recomputed from the artifacts — never from a self-description.
Both sides are read with the same code, so a difference can only come from the
run, not from the measurement.

Writes `ab_report.md` (and prints it).  Exit code 0 means the report was
produced; it says nothing about which side won.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
from typing import Any, Dict, List, Tuple

NUM = re.compile(r"(?<![\w.])(?:[<>~≈]?\s*)?\d+(?:\.\d+)?(?:\s*[×x]\s*10\^?-?\d+)?"
                 r"(?:\s*%|\s*‰)?(?:\s*[a-zA-Zμµ°/][a-zA-Zμµ°²³/·^%]*)?")
CITE = re.compile(r"\[(\d+(?:\s*[,–-]\s*\d+)*)\]")
BLOCK = re.compile(r"p\d{2}-b\d{3}")


def _load(d: str) -> Dict[str, Any]:
    p = os.path.join(d, "result.json")
    if not os.path.isfile(p):
        return {}
    try:
        with open(p, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _read(d: str, name: str, limit: int = 400_000) -> str:
    p = os.path.join(d, name)
    if not os.path.isfile(p):
        return ""
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read(limit)
    except OSError:
        return ""


def _prose(d: str) -> str:
    """The text a reviewer would read, across whichever deliverable exists.

    The old list omitted `intro_cited.md` and `methods.md`; those two profiles
    then reported `chars=0` while `verbatim.ratio` was still 1.0, which looked
    like a perfect score for an empty deliverable.
    """
    for name in ("revised.md", "manuscript_cited.md", "intro_cited.md",
                 "methods.md", "body.md", "notes.md", "draft.md", "content.tex",
                 "main.tex", "bilingual_parallel.md", "graph.json",
                 "nanopubs.json", "summary.md"):
        t = _read(d, name)
        if t.strip():
            return t
    return ""


def _fields(res: Dict[str, Any]) -> Tuple[int, int]:
    """(declared, filled) in the contract, judged by the artifact's own field_status."""
    st = res.get("field_status") or {}
    filled = 0
    for name, meta in st.items():
        if not isinstance(meta, dict):
            filled += 1
            continue
        if meta.get("empty") is True or meta.get("method") == "unsupported":
            continue
        if (meta.get("confidence") or 1) <= 0:
            continue
        filled += 1
    return len(st), filled


def profile(d: str, source: str = "") -> Dict[str, Any]:
    res = _load(d)
    text = _prose(d)
    cov = ((res.get("verbatim") or {}).get("ratio"))
    dec, fil = _fields(res)
    blocks = set(BLOCK.findall(json.dumps(res, ensure_ascii=False)[:400_000]))
    blocks |= set(BLOCK.findall(text))

    src_nums = NUM.findall(source) if source else []
    out_nums = NUM.findall(text)
    kept = 0
    if src_nums:
        pool: Dict[str, int] = {}
        for n in out_nums:
            pool[n.strip()] = pool.get(n.strip(), 0) + 1
        for n in src_nums:
            key = n.strip()
            if pool.get(key):
                pool[key] -= 1
                kept += 1

    src_cites = set(CITE.findall(source)) if source else set()
    out_cites = set(CITE.findall(text))
    claims_supported = _claims_supported(d)
    return {
        "dir": os.path.abspath(d),
        "has_result": bool(res),
        "source_given": bool(source),
        "status": res.get("status") or "-",
        "contract_declared": dec,
        "contract_filled": fil,
        "evidence_items": len(res.get("evidence") or []),
        "block_ids": len(blocks),
        "text_coverage": cov if text.strip() else None,
        "chars": len(text),
        "numbers_in_source": len(src_nums),
        "numbers_kept": kept,
        "citations_in_source": len(src_cites),
        "citations_kept": len(src_cites & out_cites) if src_cites else None,
        "citations_added": len(out_cites - src_cites),
        "claims_supported": claims_supported,
        "uncertainty_notes": len(((res.get("uncertainty") or {}).get("notes")) or []),
    }


def _claims_supported(d: str) -> int:
    """Rows that bind a claim to a concrete citation and a reason.

    `citations_kept` only counts brackets already present in the source, so for
    paper-refs — whose job is adding citations to an uncited draft — it is
    structurally empty.  This counter reads the placement/map CSV instead.
    """
    n = 0
    for name in ("citation_placement.csv", "citation_map.csv"):
        text = _read(d, name)
        if not text.strip():
            continue
        try:
            rows = list(csv.DictReader(io.StringIO(text)))
        except csv.Error:
            continue
        for row in rows:
            ref = (row.get("inserted_ref") or row.get("reference")
                   or row.get("citation") or row.get("citation_index") or "").strip()
            why = (row.get("reason") or row.get("why") or "").strip()
            if ref and ref not in {"-", "—", "none"} and why:
                n += 1
    return n


def _fmt(v: Any) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:.4f}".rstrip("0").rstrip(".")
    return str(v)


ROWS = [
    ("status", "运行状态", ""),
    ("contract_filled", "契约字段已填 / 声明", "higher"),
    ("evidence_items", "可回查证据条数", "higher"),
    ("block_ids", "带块号的定位数", "higher"),
    ("text_coverage", "字符覆盖率（对源文件）", "higher"),
    ("chars", "可读正文字符数", "higher"),
    ("numbers_kept", "源文件数字被保留数", "higher"),
    ("citations_kept", "引用编号被保留数", "higher"),
    ("citations_added", "新增引用编号数", "higher"),
    ("claims_supported", "带依据的引用条数", "higher"),
    ("uncertainty_notes", "主动标注的不确定项", "higher"),
]


def report(a: Dict[str, Any], b: Dict[str, Any]) -> str:
    out: List[str] = []
    out.append("# A/B 对照报告（基础 Agent 对照 vs 加载本 Skill）\n")
    out.append("同一份输入、同一套计数器、同一段读代码——差异只能来自运行本身。\n")
    out.append(f"- A（对照）：`{a['dir']}`")
    out.append(f"- B（本 Skill）：`{b['dir']}`\n")
    out.append("| 指标 | A 对照 | B 本 Skill | 判定 |")
    out.append("|---|---:|---:|---|")
    wins = {1: 0, -1: 0, 0: 0}
    for key, label, direction in ROWS:
        va, vb = a.get(key), b.get(key)
        if key == "contract_filled":
            va = f"{a['contract_filled']}/{a['contract_declared']}"
            vb = f"{b['contract_filled']}/{b['contract_declared']}"
            na, nb = a["contract_filled"], b["contract_filled"]
        else:
            na, nb = va, vb
            va, vb = _fmt(va), _fmt(vb)
        if direction != "higher" or not isinstance(na, (int, float)) \
                or not isinstance(nb, (int, float)):
            verdict = "—"
        elif nb > na:
            verdict = "B 更好"
            wins[1] += 1
        elif nb < na:
            verdict = "A 更好"
            wins[-1] += 1
        else:
            verdict = "持平"
            wins[0] += 1
        out.append(f"| {label} | {va} | {vb} | {verdict} |")
    out.append("")
    out.append(f"**计数**：B 更好 {wins[1]} 项，A 更好 {wins[-1]} 项，持平 {wins[0]} 项。\n")
    caveats = []
    if not a["has_result"]:
        caveats.append("A 目录里没有 `result.json`：对照侧可能没跑完，这些数字不代表它的能力上限。")
    if not a.get("source_given") and not b.get("source_given"):
        caveats.append("没给 `--source`：数字与引用守恒两项为空，别把「—」读成「没丢」。")
    elif a.get("source_given") and not a["numbers_in_source"]:
        caveats.append("给了 `--source`，但源文里没有可配对的数字；数字守恒一栏为「—」，"
                       "不是「没丢」。")
    if b["chars"] == 0:
        caveats.append("B 没有可读正文（所有已知产物名都为空）；字符覆盖率一栏即使显示 1.0 "
                       "也不代表正文被保留。")
    if b.get("source_given") and b["citations_in_source"] == 0 and b["citations_added"]:
        caveats.append("源文没有现成引用编号；「引用被保留」为「—」只说明没有可保留的编号，"
                       "新增引用看「新增引用编号数」与「带依据的引用条数」。")
    if b["text_coverage"] is None:
        caveats.append("B 没有 `verbatim.ratio`：该 profile 不做字符账本，覆盖率一栏不适用。")
    if caveats:
        out.append("## 这份报告不能证明什么\n")
        for c in caveats:
            out.append(f"- {c}")
        out.append("")
    out.append("## 口径\n")
    out.append("- 「契约字段已填」按 `field_status` 判：`empty: true`、`method: unsupported`、"
               "`confidence <= 0` 都算未填。")
    out.append("- 「字符覆盖率」取 `result.json` 的 `verbatim.ratio`（块内字符 / 文字层字符），"
               "没有这一项就写「—」。")
    out.append("- 「数字被保留」按多重集配对，同一个数值出现两次要能对上一次才算数。")
    out.append("- 这份报告只比数量与守恒，不比「写得好不好」；文风与语域仍需人读。")
    return "\n".join(out) + "\n"


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="compare a base run with a skill run")
    ap.add_argument("--base", required=True, help="output dir of the control run")
    ap.add_argument("--skill", required=True, help="output dir of the skill run")
    ap.add_argument("--source", help="original text/plain source, for number and citation "
                                     "conservation")
    ap.add_argument("--out", default="", help="where to write ab_report.md (default: cwd)")
    ap.add_argument("--json", action="store_true", help="print the counters as JSON")
    args = ap.parse_args(argv)

    for d in (args.base, args.skill):
        if not os.path.isdir(d):
            print(f"not a directory: {d}", file=sys.stderr)
            return 2
    src = ""
    if args.source:
        if not os.path.isfile(args.source):
            print(f"no such source file: {args.source}", file=sys.stderr)
            return 2
        with open(args.source, "r", encoding="utf-8", errors="replace") as fh:
            src = fh.read(1_000_000)

    a, b = profile(args.base, src), profile(args.skill, src)
    if args.json:
        print(json.dumps({"base": a, "skill": b}, ensure_ascii=False, indent=2))
    md = report(a, b)
    dest_dir = args.out or os.getcwd()
    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, "ab_report.md")
    with open(dest, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(md)
    if not args.json:
        print(md)
    print(f"-> {dest}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
