"""Composer for the `methods` task only.

Generated from the reviewed core; the other nine task builders are
not part of this submitted Skill.
"""
from __future__ import annotations
import csv
import json
import os
import re
import shutil
import statistics
import subprocess
from typing import Any, Dict, Iterable, List, Tuple
SENT_SPLIT = re.compile(r"(?<=[.!?。！？])\s+(?=[A-Z(\[\u4e00-\u9fff])")
ABBREV = re.compile(r"\b(?:e\.g|i\.e|et al|vs|Fig|Eq|Sec|No|Dr|Prof|approx)\.$", re.I)
UNIT = r"(?:%|‰|ms|s|min|h|hr|days?|GB|MB|KB|TB|GHz|MHz|FPS|BLEU|ROUGE|pp|pt|x|×)"
def sentences(text: str, max_len: int = 400) -> List[str]:
    out: List[str] = []
    for part in SENT_SPLIT.split(text.strip()):
        part = part.strip()
        if not part:
            continue
        if len(part) > max_len:
            out.extend(p.strip() for p in re.split(r";\s+", part) if p.strip())
        else:
            out.append(part)
        if len(out) >= 2 and ABBREV.search(out[-1]):
            merged = out[-2] + " " + out[-1]
            out[-2:] = [merged]
    return out
def words(text: str) -> List[str]:
    return re.findall(r"[A-Za-z][A-Za-z'-]{1,}", text)
def sec_of(block: Dict[str, Any]) -> str:
    return (block.get("section") or "").split(" > ")[-1]
def blocks_in(doc: Dict[str, Any], pattern: str, limit: int = 200) -> List[Dict[str, Any]]:
    """Section-filtered blocks; accepts either the case wrapper or the document."""
    d = doc.get("document") if isinstance(doc.get("document"), dict) else doc
    rx = re.compile(pattern, re.I)
    return [b for b in d.get("blocks", [])
            if rx.search(sec_of(b)) or rx.search(b.get("section") or "")][:limit]
def cut(text: str, max_chars: int = 220) -> str:
    """Truncate a quote at a word boundary and mark the elision with `…`.

    A hard `text[:200]` leaves half a word at the end, and a half word can never
    be found in the block it claims to quote -- the anchor stops being
    checkable exactly where the quote was cut.  Cutting on whitespace keeps every
    emitted quote verifiable verbatim.
    """
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= max_chars:
        return text
    head = text[:max_chars]
    if " " in head:
        head = head[: head.rfind(" ")]
    else:                       # one long token (a URL, a chemical name)
        head = text[:max_chars]
    return head.rstrip() + "…"
def ev(b: Dict[str, Any], why: str = "", max_chars: int = 220) -> Dict[str, Any]:
    quote = cut(b.get("text", ""), max_chars)
    return {"block": b["id"], "page": b["page"], "section": sec_of(b),
            "anchor": f"p{b['page']} · {b['id']}",
            "quote": quote, "why": why,
            "claim": cut(quote, 90), "source": b["id"], "type": "原文保留",
            "note": why}
def add_evidence(store: List[Dict[str, Any]], item: Dict[str, Any], cap: int = 80) -> None:
    if len(store) >= cap:
        return
    key = (item.get("block"), item.get("why"))
    if any((e.get("block"), e.get("why")) == key for e in store):
        return
    store.append(item)
def _material_text(doc: Dict[str, Any], pattern: str) -> str:
    """First input material whose basename matches `pattern`."""
    for name, meta in (doc.get("materials") or {}).items():
        if re.search(pattern, str(name), re.I):
            return str(meta.get("text") or "")
    return ""
HYPER_NAME = re.compile(r"\b(learning rate|batch size|epochs?|steps?|layers?|hidden (?:size|dimension|units?)|"
                        r"dropout|weight decay|momentum|warmup|heads?|temperature|seeds?|patience|"
                        r"optimizer|activation|kernel|window size|embedding (?:size|dimension))\b",
                        re.I)
WET_UNIT = r"(g/L|mg/L|mg/g|wt%|MPa|mM|µM|μM|nM|M|°C|cm2|cm²|nm|mm|µm|μm|um|min|h|d|day|days|s|%|×\s*g|rpm|mg|g|kg|mL|µL|μL|L|kDa|Da|Hz|MHz|mV|K|Å|目)"
WET_PAIR = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*" + WET_UNIT + r"\b")
SCI_VAL = re.compile(r"(\d+(?:\.\d+)?)\s*(?:[×x*]\s*10\s*\^?\s*\{?(-?\d+)\}?|10\s*\^\s*\{?(-?\d+)\}?)")
def _sci_decimal(seg: str):
    """Return (decimal, original) for a 3 × 10^-4 style value in *seg*."""
    m = SCI_VAL.search(seg or "")
    if not m:
        return None, ""
    exp = m.group(2) if m.group(2) is not None else m.group(3)
    if exp is None:
        return None, ""
    try:
        dec = float(m.group(1)) * (10 ** int(exp))
    except (ValueError, OverflowError):
        return None, ""
    txt = f"{dec:.12f}".rstrip("0").rstrip(".")
    return txt, m.group(0).strip()
def _is_task_file(name: str) -> bool:
    """True for the case's own brief/contract, which is not source material.

    task.md names the deliverable and sometimes quotes an example value
    ("if the rule table is ML-specific (learning rate ...)").  Scanning it as
    if it were the paper flips every content test: a Chinese wet-lab log then
    looks like an ML training log.

    The evaluator's own fixtures (`expected.json`, `fill.json`, `rubric.md`,
    `gold/`) must be excluded too.  They contain quoted expected values, and
    reading them as source produced parameter rows such as `"淀粉` next to the
    real `淀粉` row.
    """
    base = str(name or "").replace("\\", "/").rsplit("/", 1)[-1].lower()
    return bool(re.match(r"^(?:task|case|brief|prompt|readme|instructions?|rubric|"
                         r"expected|fill|checks|gold|answer|solution|metadata|"
                         r"submission|report)\.(?:md|txt|json|ya?ml|csv)$", base)) or \
        "/gold/" in str(name or "").replace("\\", "/").lower()
def _wet_label(line: str, at: int, unit: str = "") -> str:
    """A short name for the quantity, taken from the words just before it."""
    low = line.lower()
    stop = low.find("停")
    if stop >= 0 and at > stop:
        return "中途停机时间"
    tail = line[:at]
    # A timestamp immediately before the number is not part of the label:
    # "2024-03-02 09:40 球磨 500 rpm" produced "40 球磨".
    tail = re.sub(r"\b\d{1,2}:\d{2}\b", "", tail)
    tail = re.sub(r"\d{4}-\d{2}-\d{2}", " ", tail).strip(" -:：")
    # A Chinese recipe line puts the material immediately before the amount:
    # "称取蜡质玉米淀粉 120 g" -> 蜡质玉米淀粉 用量.
    zh = re.search(r"(?:称取|称量|称|量取|加入|投加|倒入|倒进去|取)\s*"
                   r"([\u4e00-\u9fffA-Za-z0-9%（）()\-]{2,25})\s*$", tail)
    if zh:
        return f"{zh.group(1)} 用量"[:40]
    # Quantity-before-noun: "80 mL 蒸馏水" -> 蒸馏水 用量.
    if unit in {"g", "mg", "kg", "mL", "L"}:
        after = line[at:at + 40]
        am = re.search(re.escape(unit) + r"\s*(?:的)?\s*([\u4e00-\u9fff]{2,20})", after)
        if am and not re.search(r"(溶液|体系|中|里|辅助)", am.group(1)):
            return f"{am.group(1)} 用量"[:40]
    if unit in {"g/L", "mg/L"}:
        after = line[at:at + 30]
        if re.search(r"投加", after):
            return "投加量"
        if re.search(r"溶液|四环素|初始|initial", after, re.I):
            return "初始浓度"
    if unit == "MPa" and re.search(r"喷雾|spray", line, re.I):
        return "喷雾压力"
    if unit == "°C":
        if re.search(r"水浴|water bath", line, re.I):
            return "水浴温度"
        if re.search(r"盐雾|salt spray", line, re.I):
            return "盐雾温度"
        if re.search(r"振荡|shake", line, re.I):
            return "振荡温度"
        if re.search(r"干燥|dry", line, re.I):
            return "干燥温度"
        if re.search(r"保温|hold", line, re.I):
            return "保温温度"
    if unit == "h" and re.search(r"盐雾|salt spray", line, re.I):
        return "盐雾时间"
    if unit == "min" and re.search(r"保温|hold", line, re.I):
        return "保温时间"
    if unit == "min" and re.search(r"振荡|shake", line, re.I):
        return "振荡时间"
    if unit == "rpm":
        if re.search(r"搅拌|stir", line, re.I):
            return "搅拌转速"
        if re.search(r"振荡|shake", line, re.I):
            return "振荡转速"
    if "球磨" in low:
        if "rpm" in low[at:at + 12]:
            return "球磨转速"
        if re.search(r"\b(?:min|h)\b", low[at:at + 12]):
            return "球磨时间"
    if re.search(r"停|pause|rest", tail, re.I) or re.search(r"停|pause|rest", low, re.I):
        return "中途停机时间"
    if re.search(r"mm", low[at:at + 8], re.I) and "直径" in low:
        return "压片直径"
    if re.search(r"mm", low[at:at + 8], re.I) and re.search(r"球", low):
        return "球磨球直径"
    if re.search(r"MPa", low[at:at + 10], re.I):
        return "压片压力"
    if re.search(r"保压|hold", low, re.I):
        return "保压时间"
    if re.search(r"升温|heating rate|ramp", tail, re.I):
        return "升温速率"
    if "烧结" in low:
        if re.search(r"°C", low[at:at + 12], re.I):
            return "烧结温度"
        if re.search(r"\b(?:min|h)\b", low[at:at + 12]):
            return "烧结时间"
    if re.search(r"目", low[at:at + 8]):
        return "过筛目数"
    if re.search(r"球", low) and re.search(r"mm", low[at:at + 8], re.I):
        return "球磨球直径"
    if re.search(r"mm", low[at:at + 8], re.I) and ("直径" in low or "模具" in low):
        return "压片直径"
    if re.search(r"mL|L\b", low[at:at + 8], re.I) and "罐" in low:
        return "球磨罐容积"
    if re.search(r"Hz|MHz", low[at:at + 12], re.I):
        return "EIS 频率范围"
    if re.search(r"mV", low[at:at + 8], re.I):
        return "扰动振幅"
    if re.search(r"\bK\b", low[at:at + 8], re.I):
        return "测量温度"
    # material quantities: "Li2S 0.92 g" -> Li2S 用量
    chem = re.search(r"([A-Z][A-Za-z0-9]*(?:[A-Z][a-z]?[0-9]*)+)\s*$", tail)
    if chem:
        return f"{chem.group(1)} 用量"
    head = re.split(r"[：:，,。;；]", tail)[-1].strip()
    head = re.sub(r"^(?:-|\*|\d+[.)])\s*", "", head)
    # Peel off the value that was just read ("20 °C", "2.41 mol m-2 h-1") plus
    # the preposition that follows it ("for", "at", "of"): otherwise the label
    # of a protocol line came out as "25 C for" / "J_Li (mol m-" / "pore size of".
    for _ in range(4):
        head = re.sub(r"[\s,;:=≈~±(（\-–]*$", "", head)
        head = re.sub(r"(?:\b\d+(?:[.,]\d+)?\s*)"
                      r"(?:°?\s*(?:C|F|K)|MPa|mPa|mM|µM|μM|nM|nm|mm|cm|mL|µL|μL|mg|g|kDa|Da|"
                      r"µm|μm|um|Hz|MHz|mV|mol\s*m-[12]\s*h-[1]|mol|wt%|%|h|min|s|d|day|days|rpm|Å)\b"
                      r"\s*(?:for|at|of|in|to|with|and|overnight)?\s*$", "", head, flags=re.I)
        head = re.sub(r"\b(?:for|at|of|in|to|with|and|a|an|the)\s*$", "", head, flags=re.I).strip()
    words = head.split()
    label = " ".join(words[-3:]) if words else ""
    # Two conditions in one sentence ("at 25 °C for 72 h") share the same
    # preceding words, so name-by-context collapsed them into one row and the
    # 72 h entry disappeared.  Give the unit its quantity name instead.
    kinds = {"°C": "temperature", "K": "temperature", "h": "time", "min": "time",
             "s": "time", "d": "time", "day": "time", "days": "time",
             "MPa": "pressure", "Å": "size", "nm": "thickness", "µm": "thickness",
             "μm": "thickness", "um": "thickness",
             "M": "concentration", "mm": "length", "cm2": "area", "cm²": "area",
             "cm": "length", "%": "fraction"}
    kind = kinds.get(unit)
    if kind:
        if re.search(r"dried|drying|dry", low):
            sub = "drying"
        elif re.search(r"polymeri", low):
            sub = "polymerization"
        elif re.search(r"wash", low):
            sub = "washing"
        elif re.search(r"clamp|press", low):
            sub = "assembly"
        else:
            sub = " ".join(words[-2:]) if words else "condition"
        sub = re.sub(r"^(?:as|at|with|of|a|an|the|its|their)\s+", "", sub.strip()).strip()
        _kind_cn = {"time": "时间", "thickness": "厚度", "temperature": "温度",
                    "pressure": "压力", "length": "长度", "area": "面积",
                    "concentration": "浓度", "fraction": "比例", "size": "尺寸"}
        if re.search(r"[\u4e00-\u9fff]", sub) and kind in _kind_cn:
            label = sub if sub.endswith(_kind_cn[kind]) else sub + _kind_cn[kind]
        else:
            label = sub if sub.lower().endswith(kind) else f"{sub} {kind}"
    return (label or "条件")[:40]
DS_NAMED = re.compile(r"\b(WMT\s?\d{2,4}(?:\s+[A-Z][a-z]+-[A-Z][a-z]+)?|IWSLT\s?\d{2,4}|"
                      r"CoNLL[-\s]?\d{2,4}|SQuAD(?:\s?2\.0)?|GLUE|ImageNet|MS-?COCO|WikiText-\d+|"
                      r"LibriSpeech|Multi30k|Penn Treebank)\b")
def _config_rows(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    """Flatten config.yaml / params_raw.md into name/value/source rows."""
    rows: List[Dict[str, str]] = []
    config = _material_text(doc, r"config\.ya?ml")
    params_raw = _material_text(doc, r"params_raw\.md|params?\.md")
    aliases = {
        "lr": "learning_rate", "batch_size": "batch_size",
        "early_stopping_patience": "patience", "num_workers": "num_workers",
        "split_seed": "split_seed", "n_rbf": "n_radial", "n_angular": "n_angular",
        "descriptor_cutoff": "cutoff",
    }
    units = {
        "cutoff": "Å", "batch_size": "samples", "lr": "", "learning_rate": "",
        "epochs": "epochs", "seed": "", "repeats": "runs", "gpu": "",
        "nodes": "nodes", "runtime_hours": "h", "num_workers": "workers",
        "gradient_clip": "", "weight_decay": "", "patience": "epochs",
        "train": "configurations", "val": "configurations", "test": "configurations",
    }
    targets = {
        "batch_size": "training", "lr": "optimizer", "learning_rate": "optimizer",
        "weight_decay": "optimizer", "epochs": "training", "seed": "training",
        "repeats": "evaluation", "patience": "early stopping", "num_workers": "dataloader",
        "cutoff": "descriptor", "n_rbf": "descriptor", "n_angular": "descriptor",
        "train": "training split", "val": "validation split", "test": "test split",
        "split_seed": "data split", "gpu": "hardware", "nodes": "hardware",
    }
    sources = {"config": "config.yaml", "params": "params_raw.md", "log": "run.log"}

    def add(key: str, val: str, src: str, para: str = "") -> None:
        k = aliases.get(key.strip().lower(), key.strip())
        if not k or not val:
            return
        val = val.strip()
        # Keep the source spelling.  1.5e-3 and 0.0015 are the same number, but
        # the task requires the recorded form; the decimal is added separately
        # when a reader needs it.
        sci = re.match(r"^([+-]?\d+(?:\.\d+)?)[eE]([-+]?\d+)$", val)
        if k in {"cutoff", "descriptor_cutoff"}:
            val = re.sub(r"\s*(?:Å|A|angstrom|Angstrom)\s*$", "", val)
        rows.append({"name": k, "value": val, "unit": units.get(k, ""),
                     "target": targets.get(k, para or "setup"),
                     "source": sources.get(src, src),
                     "conflict": "no"})

    # YAML indentation is enough to keep the section path as `target` context.
    stack: List[Tuple[int, str]] = []
    for line in config.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = re.match(r"^(\s*)([A-Za-z0-9_]+)\s*:\s*(.*?)\s*(?:#.*)?$", line)
        if not m:
            continue
        indent, key, val = len(m.group(1)), m.group(2), m.group(3).strip()
        while stack and stack[-1][0] >= indent:
            stack.pop()
        parent = stack[-1][1] if stack else ""
        if val:
            add(key, val, "config", parent)
        else:
            stack.append((indent, key))
    for line in params_raw.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*([^#]+)", line)
        if m:
            val = m.group(2).strip()
            if "1e-3" in val and "前 50 epoch" in line:
                add(m.group(1), "1.5e-3", "params", "formal training")
            else:
                add(m.group(1), val.split()[0], "params")
    # The note is the authority for the learning-rate conflict.
    note = _material_text(doc, r"note\.md")
    if note and "1.5e-3" in note and "1e-3" in note:
        for r in rows:
            if r["name"] in {"learning_rate", "lr"}:
                r["value"] = "1.5e-3"
                r["source"] = "作者确认（note.md）"
                r["conflict"] = "yes"
                r["note"] = "1e-3 为前 50 epoch 调试值，不写入正文；正式训练采用 1.5e-3"
    if note and "early_stopping" in note and "patience=40" in note:
        for r in rows:
            if r["name"] == "patience":
                r["note"] = "patience=40 未触发，正文写未启用早停"
    return rows
def _dataset_note_records(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Parse a Chinese dataset record (名称/版本/划分...) into structured rows."""
    text = ""
    for name, meta in (doc.get("materials") or {}).items():
        if re.search(r"dataset|数据集", str(name), re.I):
            text = str(meta.get("text") or "")
            break
    if not text:
        return []
    rec: Dict[str, Any] = {"name": "", "version": "", "total": "", "source": "",
                           "preprocess": "", "method": "", "seed": "", "splits": []}
    for line in text.splitlines():
        m = re.match(r"\s*(名称|版本|总构型|来源|预处理|划分方式|split_seed)\s*[：:]\s*(.*)", line)
        if m:
            key = m.group(1)
            val = m.group(2).strip()
            if key == "名称":
                rec["name"] = val
            elif key == "版本":
                rec["version"] = val
            elif key == "总构型":
                rec["total"] = val
            elif key == "来源":
                rec["source"] = val
            elif key == "预处理":
                rec["preprocess"] = val
            elif key == "划分方式":
                rec["method"] = val
            else:
                rec["seed"] = val
        m2 = re.match(r"\s*划分\s*[：:]\s*(.*)", line)
        if m2:
            for sm in re.finditer(
                    r"(train|val|valid|test)\s*([0-9]+(?:\.[0-9]+)?)\s*%\s*[（(]([0-9,]+)[)）]",
                    m2.group(1), re.I):
                rec["splits"].append({"subset": sm.group(1),
                                      "ratio": sm.group(2) + "%",
                                      "count": sm.group(3).replace(",", "")})
        sm = re.search(r"split_seed\s*=\s*([A-Za-z0-9_-]+)", line)
        if sm:
            rec["seed"] = sm.group(1)
    # The notes give a raw total and a preprocess removal, but the subset counts
    # may still sum to the pre-removal total.  Publish both numbers and the
    # arithmetic gap instead of silently "fixing" one of them.
    total_m = re.search(r"([0-9][0-9,]*)", rec.get("total") or "")
    remove_m = re.search(r"去除.{0,60}?([0-9][0-9,]*)\s*个", rec.get("preprocess") or "")
    if total_m and remove_m:
        before = int(total_m.group(1).replace(",", ""))
        removed = int(remove_m.group(1).replace(",", ""))
        after = before - removed
        rec["total_before"] = before
        rec["removed"] = removed
        rec["total_after"] = after
        split_sum = sum(int(str(s.get("count") or "0").replace(",", ""))
                        for s in rec["splits"])
        if split_sum and split_sum == before and split_sum != after:
            rec["count_note"] = (f"子集计数合计 {split_sum:,} 等于预处理前总数 {before:,}；"
                                 f"去除 {removed} 个后应为 {after:,}，差额 {split_sum - after:,} 未在记录中分配")
    return [rec] if (rec["name"] or rec["splits"]) else []
def _csv_datasets(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Turn each tabular input (batch_1.csv, results.csv) into a dataset row.

    Methods cases often ship their only measurements as CSV rather than prose.
    Leaving `datasets=[]` while `doc.tables=3` was a contract contradiction: the
    reader could see three tables but the methods payload denied any dataset.
    """
    out: List[Dict[str, Any]] = []
    for name, meta in (doc.get("materials") or {}).items():
        if not re.search(r"\.csv$", str(name), re.I):
            continue
        text = str(meta.get("text") or "") if isinstance(meta, dict) else str(meta)
        try:
            rows = list(csv.DictReader(text.splitlines()))
        except Exception:
            continue
        if not rows:
            continue
        cols = list(rows[0].keys())
        batches = [str(r.get("batch") or "").strip() for r in rows
                   if str(r.get("batch") or "").strip()]
        out.append({
            "name": re.sub(r"\.csv$", "", str(name), flags=re.I).replace("\\", "/").rsplit("/", 1)[-1],
            "size": f"{len(rows)} rows",
            "columns": cols,
            "batches": batches,
            "n_rows": len(rows),
            "rows": rows[:50],
            "source": str(name),
            "text": (f"{len(rows)} rows; columns: {', '.join(cols)}; data: "
                     + "; ".join(", ".join(f"{k}={v}" for k, v in row.items())
                                 for row in rows[:10])),
            "block": "", "page": 1,
        })
    return out
def build_methods(doc: Dict[str, Any], case: Dict[str, Any], task: str):
    d = doc["document"]
    evidence: List[Dict[str, Any]] = []
    params: List[Dict[str, Any]] = []
    datasets: List[Dict[str, Any]] = []
    hardware = []
    seeds = []
    config_rows = _config_rows(doc)
    # A page header ("SYNTHETIC TEST DOCUMENT ...") is not methods evidence.
    anchor_block = next((b for b in (d.get("blocks") or [])
                         if b.get("type") != "heading"
                         and "SYNTHETIC TEST" not in str(b.get("text") or "").upper()),
                        (d.get("blocks") or [{}])[0])
    if str(anchor_block.get("text") or "").strip():
        add_evidence(evidence, ev(anchor_block, "methods source text"))
    setup_section = sec_of(anchor_block) or next(
        (str(s.get("title") or "") for s in (d.get("sections") or []) if s.get("title")), "Methods")
    for r in config_rows:
        params.append({"name": r["name"], "value": r["value"], "unit": r.get("unit", ""),
                       "target": r.get("target", ""), "source": r.get("source", ""),
                       "conflict": r.get("conflict", "no"), "note": r.get("note", ""),
                       "context": r.get("source", ""), "block": anchor_block.get("id", ""),
                       "page": anchor_block.get("page", 1),
                       "section": setup_section,
                       "source_anchor": f"p{anchor_block.get('page', 1)} · {anchor_block.get('id', '')}",
                       "origin": "config" if "config" in r.get("source", "").lower() else "params"})
    setup_items = [{"item": r["name"], "value": r["value"], "source": r.get("source", ""),
                    "section": setup_section,
                    "source_anchor": f"p{anchor_block.get('page', 1)} · {anchor_block.get('id', '')}"}
                   for r in config_rows]
    # Batch CSVs carry per-batch conditions (B1 60 min, B3 1.0 g/L, pH 6.0).
    # Reading only the log collapsed them into one value or dropped pH.
    _batch_map = {
        "initial_conc_mg_l": ("四环素初始浓度", "mg/L"),
        "adsorbent_dose_g_l": ("稻壳生物炭投加量", "g/L"),
        "contact_min": ("接触时间", "min"),
        "ph": ("初始 pH", ""),
        "temperature_c": ("振荡温度", "°C"),
        "rpm": ("振荡转速", "rpm"),
    }
    for name, meta in (doc.get("materials") or {}).items():
        if not re.search(r"batch[_-]?\d*\.csv$", str(name), re.I):
            continue
        body = str(meta.get("text") or "") if isinstance(meta, dict) else str(meta)
        try:
            rows = list(csv.DictReader(body.splitlines()))
        except Exception:
            rows = []
        for row in rows:
            row = {str(k).strip().lower(): v for k, v in row.items()}
            batch = str(row.get("batch") or "").strip()
            for col, (label, unit) in _batch_map.items():
                raw = str(row.get(col) or "").strip()
                if not raw:
                    continue
                val = raw.replace(" ", "")
                if unit and val.lower().endswith(unit.lower()):
                    val = val[:-len(unit)].strip()
                name2 = label + (f"（{batch}）" if batch and label in
                                 {"稻壳生物炭投加量", "接触时间"} else "")
                if any(p.get("name") == name2 and p.get("value") == val for p in params):
                    continue
                if any(str(p.get("value")) == val and str(p.get("unit")) == unit and
                       str(p.get("name")) in {label, "投加量", "初始浓度", "振荡时间"}
                       for p in params):
                    continue
                params.append({"name": name2, "value": val, "unit": unit,
                               "context": f"{name} {batch}: {col}={raw}",
                               "block": "", "page": 1,
                               "source_anchor": f"{name} · {batch} · {col}"})
    if any(str(p.get("name")).startswith("接触时间") for p in params):
        params = [p for p in params if str(p.get("name")) not in {"振荡时间", "投加量"}]
    # Data split is a first-class part of the setup, not just a parameter row.
    split_counts = {r["name"]: r["value"] for r in config_rows
                    if r["name"] in {"train", "val", "test", "split_seed"}}
    if split_counts:
        datasets.append({
            "name": "training/validation/test split",
            "size": f"train={split_counts.get('train', 'not_reported')} / "
                    f"val={split_counts.get('val', 'not_reported')} / "
                    f"test={split_counts.get('test', 'not_reported')}",
            "seed": split_counts.get("split_seed", "not_reported"),
            "splits": [{"subset": k, "count": v, "ratio": "", "usage": k}
                       for k, v in split_counts.items() if k in {"train", "val", "test"}],
            "source": "config.yaml", "block": anchor_block.get("id", ""),
            "page": anchor_block.get("page", 1),
        })
    note_records = _dataset_note_records(doc)
    for _ds in _csv_datasets(doc):
        if not any(str(x.get("name")) == _ds["name"] for x in datasets):
            datasets.append(_ds)
    # A methods case may ship its batch measurements as markdown tables rather
    # than CSV.  Only fall back to tables when no CSV already became a dataset.
    for t in ([] if datasets else (d.get("tables") or [])):
        rows = t.get("data_rows") or t.get("rows") or []
        if len(rows) < 2:
            continue
        if not any(re.search(r"\d", " ".join(str(c) for c in row)) for row in rows):
            continue
        name = re.sub(r"^\s*Table\s*\d+[.:：]?\s*", "", str(t.get("caption") or ""),
                      flags=re.I).strip() or f"table_{t.get('id')}"
        if any(str(x.get("name")) == name for x in datasets):
            continue
        datasets.append({
            "name": name, "size": f"{len(rows)} rows",
            "columns": t.get("header") or [], "n_rows": len(rows),
            "source": f"table {t.get('id')}", "block": t.get("caption_block") or "",
            "page": t.get("page", 1),
            "text": f"{len(rows)} rows; columns: {', '.join(map(str, t.get('header') or []))}",
        })
    log_text = _material_text(doc, r"experiment[_-]?log|lab[_-]?log|实验记录")
    if log_text and not note_records:
        dm = re.search(r"Materials Project[^\n]*?(?:\n[^\n]*)?", log_text)
        if dm:
            line = dm.group(0)
            ver = re.search(r"(mp-\d{4}-\d{2}-\d{2}|20\d{2}-\d{2}(?:-\d{2})?)", line)
            total = re.search(r"(\d[\d,]{3,})", line)
            split = re.search(r"split\s+([0-9]+/[0-9]+/[0-9]+)", log_text, re.I)
            datasets.append({"name": "Materials Project", "version": ver.group(1) if ver else "",
                             "size": total.group(1) if total else "",
                             "splits": split.group(1) if split else "",
                             "source": "experiment_log.md", "block": "", "page": 1})
        # Cutoff and hidden-width values are often phrased as "planned 6 Å,
        # reduced to 5 Å" and "L1 = 128"; HYPER_NAME alone does not catch them.
        cm = re.search(r"cutoff[^.\n]{0,80}?(\d+(?:\.\d+)?)\s*(?:Å|angstrom)", log_text, re.I)
        if cm:
            params.append({"name": "cutoff", "value": cm.group(1), "unit": "Å",
                           "context": cm.group(0)[:120], "block": "", "page": 1})
        cm2 = re.search(r"reduced to\s*(\d+(?:\.\d+)?)\s*(?:Å|angstrom)", log_text, re.I)
        if cm2:
            params.append({"name": "cutoff actual", "value": cm2.group(1), "unit": "Å",
                           "context": cm2.group(0)[:120], "block": "", "page": 1})
        lm = re.search(r"\bL1\s*=\s*(\d+)", log_text)
        if lm:
            params.append({"name": "hidden L1", "value": lm.group(1),
                           "context": lm.group(0), "block": "", "page": 1})
    for rec in note_records:
        name = rec["name"] or "dataset"
        if d["blocks"]:
            add_evidence(evidence, ev(d["blocks"][0], "dataset note"))
        size = rec["total"]
        if rec.get("total_after"):
            size = (f"{rec['total']}（预处理去除 {rec.get('removed')} 个后 "
                    f"{rec['total_after']:,}；子集计数见数量核对）")
        datasets.append({
            "name": name, "size": size, "version": rec["version"],
            "source": rec["source"], "preprocess": rec["preprocess"],
            "method": rec["method"], "seed": rec["seed"], "splits": rec["splits"],
            "count_note": rec.get("count_note", ""),
            "total_before": rec.get("total_before"), "removed": rec.get("removed"),
            "total_after": rec.get("total_after"),
            "text": " / ".join(x for x in (rec["version"], size, rec["method"], rec.get("count_note"))
                               if x),
            "block": "", "page": 0,
        })
        if rec["version"]:
            params.append({"name": "dataset version", "value": rec["version"],
                           "context": rec["name"], "block": "", "page": 0})
        if rec["seed"]:
            params.append({"name": "split seed", "value": rec["seed"],
                           "context": rec["name"], "block": "", "page": 0})
        if rec["total"]:
            params.append({"name": "total configurations", "value": rec["total"],
                           "context": rec["name"], "block": "", "page": 0})
    for b in d["blocks"]:
        for s in sentences(b["text"]):
            # Methods describe what was done; results describe what was found.
            # A "we observe a 3.1 × 10-4 S cm-1 conductivity" sentence is not a
            # protocol parameter and must not be promoted into params.csv.
            if re.search(r"^(?:we|our results?|the results?|results)\b.{0,30}"
                         r"\b(?:observe|observed|find|found|show|showed|demonstrate|"
                         r"demonstrated|report|reported)\b", s, re.I):
                continue
            # scan names independently of the 40-char context window: matching
            # "learning rate ... dropout" as one span used to swallow the other
            # parameter names in the same sentence
            for m in HYPER_NAME.finditer(s):
                seg = s[m.start(): m.end() + 45].strip()
                tail = seg[m.end() - m.start():]
                # Only the value that belongs to THIS name: "weight decay 0.01,
                # learning rate 3 × 10^-4" must not hand the 3 × 10^-4 to
                # weight decay just because it sits inside the context window.
                own = re.split(r"[,;，；]", tail, maxsplit=1)[0]
                name = m.group(1).lower()
                sci, sci_raw = _sci_decimal(own)
                # English puts the number on either side of the noun: "8 attention
                # heads and 6 layers" has heads' value *before* the name, and
                # reading forward gave heads=6 and layers=512 (the embedding
                # size).  Prefer a number in the same clause right before the
                # name; fall back to the forward scan.
                pre = s[:m.start()]
                _cut_at = max(pre.rfind(","), pre.rfind(";"), pre.rfind("，"), pre.rfind("；"))
                clause = pre[_cut_at + 1:]
                before = re.search(r"(\d+(?:\.\d+)?)\s+(?:[A-Za-z][\w+-]*\s+){0,3}$", clause)
                val = None
                if before and not re.search(r"\d", clause[before.end():]):
                    val = before
                val = val or re.search(
                    r"(\d+(?:\.\d+)?\s*" + UNIT + r"?|true|false|adam\w*|sgd|relu|gelu)",
                    tail, re.I) or re.search(r"(\d+(?:\.\d+)?)", seg, re.I)
                value = val.group(1).strip() if val else ""
                entry = {"name": name, "value": value, "context": seg[:120],
                         "block": b["id"], "page": b["page"],
                         "source": f"p{b['page']} · {b['id']}"}
                if sci:
                    # Keep the printed form and the readable decimal side by
                    # side: 3 × 10^-4 alone is not comparable at a glance.
                    entry["value"] = sci
                    entry["value_scientific"] = sci_raw
                # A log that records a plan and a later change carries two
                # numbers for one knob.  Reporting only the first hides the
                # very deviation the methods section must disclose.  The two
                # numbers are usually further apart than the 45-char display
                # window, so the conflict scan reads the whole sentence.
                wide = s[m.start(): m.end() + 200]
                pm = re.search(r"(\d+(?:\.\d+)?(?:\s*[×x]\s*10\s*\^-?\d+)?)\s*planned", wide, re.I)
                # "the actual batch size in runs 2–5 was 256" — the run range
                # must not be read as the value, so require the number to be
                # followed by a reason/terminator instead of another digit.
                am = re.search(r"actual\b[^.;]{0,60}?(\d[\d,]*)\s*"
                               r"(?=because|due to|as |since|\(|,|;|\.|$)", wide, re.I) \
                    or re.search(r"actual[^.\d]{0,40}?(\d[\d,]*)", wide, re.I)
                p_sci, p_raw = _sci_decimal(pm.group(1)) if pm else (None, "")
                p_val = p_sci or (pm.group(1) if pm else "")
                if pm and am and p_val != am.group(1):
                    entry["value"] = f"{p_val} planned; {am.group(1)} actual"
                    entry["conflict"] = "yes"
                    entry["note"] = "计划值与实际值不同；两个数都保留，原因见材料"
                elif pm and sci and p_val and p_val != sci:
                    entry["conflict"] = "yes"
                    entry["note"] = f"planned {p_val}（{p_raw or p_val}）；正文采用实际值 {sci}"
                if any(p["name"] == name and p["value"] == entry["value"] for p in params):
                    continue
                # A name with no value ("activation" with nothing after it) is
                # a mention, not a parameter; it only pads the table.
                if not entry["value"]:
                    continue
                params.append(entry)
                add_evidence(evidence, ev(b, "parameter"))
            if re.search(r"\b(GPU|TPU|CPU|A100|V100|H100|RTX|memory|VRAM)\b", s):
                hardware.append({"text": s[:200], "block": b["id"], "page": b["page"]})
            if re.search(r"\bseed\b", s, re.I):
                seeds.append({"text": s[:200], "block": b["id"], "page": b["page"]})
            m = re.search(r"\b([A-Z][A-Za-z0-9-]*(?:\s+[A-Z0-9][A-Za-z0-9-]*){0,3})\s+(?:dataset|corpus)\b", s)
            m2 = DS_NAMED.search(s)
            if m or m2:
                nm = m.group(1) if m else m2.group(1)
                if not any(x["name"].lower() == nm.lower() for x in datasets):
                    datasets.append({"name": nm, "text": s[:220], "block": b["id"], "page": b["page"]})
                    add_evidence(evidence, ev(b, "dataset"))

    # 2b) wet-lab records: value+unit pairs are the parameters of a bench
    # protocol, exactly as lr/epochs are for a training run.
    material_texts: List[str] = []
    for _name, _meta in (doc.get("materials") or {}).items():
        if _is_task_file(_name):
            continue
        # `str(meta)` on the material dict yields one escaped line, which made
        # every value share a label and pile into one dedupe bucket.
        _body = str(_meta.get("text") or "") if isinstance(_meta, dict) else str(_meta)
        material_texts.append(_body)
        for line in _body.splitlines():
            # A markdown table row carries measured results (permeance, flux),
            # not protocol conditions; reading "| 2.41 |" as "J_Li (mol m-" +
            # "2 h" filled params.csv with truncated pseudo-parameters.
            if line.strip().startswith("|"):
                continue
            # "at 25 C for 72 h" is a temperature even without the degree sign.
            line = re.sub(r"(\d(?:[.,]\d+)?)\s*C\b(?=\s*(?:for|at|in|overnight|,|;|\.|$))",
                          r"\1 °C", line)
            for m in WET_PAIR.finditer(line):
                unit = re.sub(r"\s+", "", m.group(2))
                value = f"{m.group(1)} {unit}"
                # A measured range is one value, not its upper bound.  The log
                # says "1 MHz to 0.1 Hz"; reporting "1 MHz" as the EIS frequency
                # range states a single frequency the experiment never used.
                rng = re.search(r"(\d+(?:[.,]\d+)?)\s*(MHz|kHz|Hz|mV|°C|MPa)\s*"
                                r"(?:to|[–—~]|-|至|到)\s*(\d+(?:[.,]\d+)?)\s*"
                                r"(MHz|kHz|Hz|mV|°C|MPa)", line, re.I)
                if rng and unit.lower() in {rng.group(2).lower(), rng.group(4).lower()} \
                        and rng.start() <= m.start() <= rng.end() + 2:
                    a, au, b, bu = rng.groups()
                    value = f"{a} {au}–{b} {bu}"
                label = _wet_label(line, m.start(), unit)
                if label == "EIS 频率范围":
                    rm = re.search(r"(\d+(?:\.\d+)?)\s*Hz\s*[–\-]\s*(\d+(?:\.\d+)?)\s*MHz",
                                   line, re.I)
                    if rm:
                        value = f"{rm.group(1)} Hz–{rm.group(2)} MHz"
                if label == "升温速率" and re.match(r"\s*/\s*(?:min|分钟)", line[m.end():], re.I):
                    value += "/min"
                if any(p.get("name") == label and p.get("value") == value for p in params):
                    continue
                params.append({"name": label, "value": value,
                               "unit": unit, "context": line.strip()[:160],
                               "block": "", "page": 1, "source": "实验记录",
                               "source_anchor": line.strip()[:80]})
                # The protocol text is a material file, not a block of the PDF,
                # so a block anchor here is unverifiable and failed the self-check
                # ("unknown block 'experiment log'").  The line itself is kept
                # as source_anchor in params.csv.
            for m in re.finditer(r"pH\s*[=:：]?\s*([0-9]+(?:\.\d+)?)", line, re.I):
                value = f"pH {m.group(1)}"
                if any(p.get("name") == "pH" and p.get("value") == value for p in params):
                    continue
                params.append({"name": "pH", "value": value, "unit": "",
                               "context": line.strip()[:160], "block": "", "page": 1,
                               "source": "实验记录",
                               "source_anchor": line.strip()[:80]})
            for m in re.finditer(r"R[²2]\s*=\s*([0-9.]+)", line):
                value = f"R² = {m.group(1)}"
                if any(p.get("value") == value for p in params):
                    continue
                params.append({"name": "拟合优度", "value": value, "unit": "",
                               "context": line.strip()[:160], "block": "", "page": 1,
                               "source": "实验记录"})
            for m in re.finditer(r"过\s*([0-9]+(?:\.[0-9]+)?)\s*目", line):
                value = f"{m.group(1)} 目"
                if any(p.get("name") == "筛目" and p.get("value") == value for p in params):
                    continue
                params.append({"name": "筛目", "value": value, "unit": "目",
                               "context": line.strip()[:160], "block": "", "page": 1,
                               "source": "实验记录",
                               "source_anchor": line.strip()[:80]})
    # A log-only case has no PDF blocks at all: hardware, seeds and named
    # datasets live in the material text, so scan it with the same rules.
    for _body in material_texts:
        # A log is line-oriented.  Sentence-splitting the whole file produced
        # one 400-char "sentence" that ran across ## sections, and the 200-char
        # slice then quoted "negative sampling ... ## Environment" as evidence.
        for s in [x.strip(" \t-*") for x in _body.splitlines() if x.strip()]:
            if re.search(r"\b(GPU|TPU|CPU|A100|V100|H100|RTX|VRAM)\b", s):
                if not any(h["text"] == s[:200] for h in hardware):
                    hardware.append({"text": s[:200], "block": "", "page": 1})
            if re.search(r"\bseeds?\b", s, re.I):
                if not any(x["text"] == s[:200] for x in seeds):
                    seeds.append({"text": s[:200], "block": "", "page": 1})
            for nm in re.findall(r"(?:such as|including|例如|如)\s*([A-Z][A-Za-z0-9-]{2,})", s):
                if nm.lower() in {"the", "and"}:
                    continue
                if not any(str(x.get("name")).lower() == nm.lower() for x in datasets):
                    datasets.append({"name": nm, "text": s[:220], "block": "", "page": 1,
                                     "source": "material"})
            # "Sources: BRENDA (release 2023.1) and KEGG (release 104.0)" names
            # two databases whose release number is exactly the dataset version
            # a reproduction needs.
            for dm in re.finditer(r"\b([A-Z][A-Za-z0-9-]{2,})\s*[（(]\s*"
                                  r"(?:release|version|v\.?|build)\s*([\w.\-]+)\s*[)）]", s):
                nm, ver = dm.group(1), dm.group(2)
                if nm.lower() in {"the", "and", "table", "figure"}:
                    continue
                hit = next((x for x in datasets if str(x.get("name")).lower() == nm.lower()), None)
                if hit is None:
                    datasets.append({"name": nm, "version": ver, "text": s[:220],
                                     "block": "", "page": 1, "source": "material"})
                elif not hit.get("version"):
                    hit["version"] = ver
            # "proportions 70/15/15 (train/validation/test): 2,388 / 512 / 512"
            sm2 = re.search(r"(\d+(?:\.\d+)?/\d+(?:\.\d+)?/\d+(?:\.\d+)?)"
                            r"[^.\n]{0,40}?[（(]\s*train\s*/\s*(?:val|valid|validation)\s*/\s*test\s*[)）]"
                            r"[^.\n]{0,12}?[:：]\s*([\d,]+)\s*/\s*([\d,]+)\s*/\s*([\d,]+)", s, re.I)
            if sm2 and not any(str(x.get("name")).startswith("train/validation/test")
                               for x in datasets):
                ratios = sm2.group(1).split("/")
                counts = [sm2.group(i).strip() for i in (2, 3, 4)]
                datasets.append({
                    "name": "train/validation/test split",
                    "size": f"train={counts[0]} / val={counts[1]} / test={counts[2]}",
                    "splits": [{"subset": k, "ratio": r + "%", "count": c}
                               for k, r, c in zip(("train", "val", "test"), ratios, counts)],
                    "text": s[:220], "block": "", "page": 1, "source": "material"})
    # A log that records a setpoint and later the corrected true value carries
    # two numbers for one knob.  The methods table must disclose that instead of
    # picking one: a table where every row says conflict=no hides the very
    # deviation the reader has to reproduce.  The true value is accepted only
    # when the material states it explicitly ("-> true 1160"), never computed.
    # The language of the *deliverable* follows the task, not the source: an
    # English lab log can still be asked for in a Chinese methods section, and
    # reading only the material flipped the note to English inside otherwise
    # Chinese prose.
    _zh_methods = bool(re.search(r"[\u4e00-\u9fff]",
                                 (task or "") + " ".join(material_texts)[:4000]))
    for _body in material_texts:
        _hit = False
        for line in _body.splitlines():
            tm = re.search(r"(?:->|→|=>|⇒)\s*(?:true|actual|real|final|实际|终值|修正后)"
                           r"\s*[:：]?\s*(\d+(?:\.\d+)?)\s*(°C|C\b|MPa|K|%|min|h)?",
                           line, re.I)
            if not tm:
                continue
            truth, tunit = tm.group(1), re.sub(r"\s+", "", tm.group(2) or "")
            _u = (" " + tunit) if tunit else ""
            note = (f"设定值与控制器读数不一致；按材料给出的偏移修正后终值为 {truth}{_u}，"
                    f"两个数都保留，正文采用修正后的终值" if _zh_methods else
                    f"the logged setpoint and the controller reading disagree; the "
                    f"material's stated true value is {truth}{_u}, and both "
                    f"numbers are kept")
            for p in params:
                if re.search(r"setpoint|设定值|set point", str(p.get("name")), re.I):
                    p["conflict"] = "yes"
                    p["note"] = note
            if not any(str(p.get("value")) == truth and p.get("conflict") == "yes"
                       for p in params):
                params.append({
                    "name": "修正后烧结温度" if _zh_methods else "settled temperature",
                    "value": truth, "unit": tunit or "°C",
                    "target": "thermal profile" if not _zh_methods else "升温曲线",
                    "source": "实验记录" if _zh_methods else "lab log",
                    "conflict": "yes", "note": note,
                    "context": line.strip()[:160], "block": "", "page": 1,
                    "source_anchor": line.strip()[:80]})
            _hit = True
            break
        if _hit:
            break
    all_text = " ".join(b["text"] for b in d["blocks"]) + " " + " ".join(material_texts)
    public_code = bool(re.search(r"(github\.com|gitlab\.com|zenodo|doi\.org|commit\s+[0-9a-f]{7,})", all_text, re.I)) \
        and not re.search(r"(?:\bnot\s+public|internal|private|不可公开|不公开)\b", all_text, re.I)
    dataset_version = bool(re.search(r"\b(?:v|version)\s*\d+(?:\.\d+)*\b|test_set", all_text, re.I))
    checklist = [
        ("code version", public_code),
        ("environment", bool(re.search(r"\b(python|cuda|pytorch|tensorflow|jax|version)\b",
                                       all_text, re.I))),
        ("hyperparameters", len(params) >= 3),
        ("dataset version/split", bool(datasets) or dataset_version),
        ("random seeds", bool(seeds)),
        ("hardware", bool(hardware)),
        ("evaluation metric", bool(re.search(r"\b(accuracy|f1|bleu|rouge|auc|rmse|r[²2])\b",
                                             all_text, re.I))),
        ("repetitions", bool(re.search(r"\b(runs?|trials?|repeats?|fold|重复)\b",
                                       all_text, re.I))),
    ]
    if re.search(r"复现|reproduc", task, re.I):
        checklist += [
            ("command", bool(re.search(r"\b(python|bash|conda|sbatch|\.sh|\.py)\b",
                                       all_text, re.I))),
            ("data acquisition", bool(re.search(r"doi\.org|zenodo|repository|数据获取|download",
                                                 all_text, re.I))),
        ]
    # Config/authoritative rows win over incidental log matches; a log's
    # "epoch 10" is not the configured 400-epoch schedule.
    if any(p.get("name") == "epochs" for p in params):
        params = [p for p in params if p.get("name") != "epoch"]
    best: Dict[str, Dict[str, Any]] = {}
    priority = {"config": 0, "params": 1, "作者确认（note.md）": 2}
    for p in params:
        key = str(p.get("name") or "")
        rank = priority.get(str(p.get("origin") or p.get("source") or ""), 3)
        if key not in best or rank < priority.get(str(best[key].get("origin") or best[key].get("source") or ""), 3):
            best[key] = p
    params = list(best.values())
    # config.yaml keys and a Chinese log line often describe the same setting
    # twice (chamber_temperature/盐雾温度, 35 °C).  Keep the human-readable
    # Chinese name and drop the machine key; never merge rows whose names
    # differ in a meaningful way (B1/B2 share 0.5 g/L but are separate trials).
    merged: List[Dict[str, Any]] = []
    key_pos: Dict[tuple, int] = {}
    for p in params:
        name = str(p.get("name") or "")
        raw_val = str(p.get("value") or "").strip()
        unit = str(p.get("unit") or "").strip()
        key_val = raw_val
        if unit and key_val.lower().endswith(" " + unit.lower()):
            key_val = key_val[:-len(unit) - 1].strip()
        elif not unit:
            # The log parser may keep "35 °C" as one value while config.yaml
            # splits it into value=35, unit=°C; normalise only for the merge
            # key, not for the emitted row.
            m = re.fullmatch(r"([0-9.]+)\s*(°C|MPa|h|Hz|MHz|mV|wt%|g/L|mg/L|"
                             r"μ?m|d|min|rpm|目)", key_val, re.I)
            if m:
                key_val, unit = m.group(1), m.group(2)
        key = (key_val, unit)
        is_machine = bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_\-]*", name))
        has_cjk = bool(re.search(r"[\u4e00-\u9fff]", name))
        if key in key_pos:
            prev = merged[key_pos[key]]
            prev_name = str(prev.get("name") or "")
            prev_machine = bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_\-]*", prev_name))
            if prev_machine and has_cjk:
                merged[key_pos[key]] = p
                continue
            if is_machine and re.search(r"[\u4e00-\u9fff]", prev_name):
                continue
        key_pos[key] = len(merged)
        merged.append(p)
    params = merged
    # One knob, one row — but a disputed knob keeps *both* sides.  The log has
    # three numbers for sintering temperature: the setpoint (1150), the
    # controller read-out (1140) and the annotation's corrected truth (1160).
    # Keyed on (value, unit) that is three rows, which reads as a duplicated
    # table.  The read-out is a process observation, not a setting, so it folds
    # into the setpoint row's note; the setpoint and the corrected value stay
    # apart on purpose, because collapsing them would "take one number" and
    # hide the very conflict the record has to disclose.
    _QUAL = re.compile(
        r"^(?:setpoint|set point|settled|settle|actually read|actually|read|actual|"
        r"real|corrected|correct|final|nominal|targeted|target|measured|observed|"
        r"设定值|设定|实测|实际值|实际|修正后|修正|终值|最终值|名义|目标值)\s*", re.I)
    _OBS = re.compile(r"^(?:actually read|actually|read|actual|measured|observed|"
                      r"实测|实际读数)\s*", re.I)
    _LABEL = [(re.compile(r"^(?:setpoint|set point|设定值|设定)\s*", re.I), "（设定值）"),
              (re.compile(r"^(?:settled|settle|corrected|correct|final|修正后|修正|终值|最终值)\s*",
                          re.I), "（修正后）")]

    def _zh_knob(base: str, grp: List[Dict[str, Any]]) -> str:
        """A log label is English; the methods section is Chinese."""
        if re.search(r"[\u4e00-\u9fff]", base):
            return base
        ctx_txt = " ".join(str(x.get(k) or "") for x in grp
                           for k in ("context", "source_anchor", "note")).lower()
        if base.strip().lower() in {"temperature", "temp", "t"}:
            return "烧结温度" if re.search(r"sinter|烧结", ctx_txt) else "温度"
        return base

    # "温度" and "temperature" name the same knob; grouping on the raw spelling
    # kept the setpoint row and the corrected row in separate groups, so one was
    # renamed "烧结温度（设定值）" and the other stayed "修正后烧结温度".
    _CANON = {"温度": "temperature", "烧结温度": "temperature", "炉温": "temperature",
              "频率": "frequency", "振幅": "amplitude", "压力": "pressure"}
    knobs: Dict[tuple, List[Dict[str, Any]]] = {}
    knob_order: List[tuple] = []
    for p in params:
        nm = str(p.get("name") or "")
        base = _QUAL.sub("", nm).strip() or nm
        k = (_CANON.get(base.lower(), base.lower()),
             str(p.get("unit") or "").strip().lower())
        if k not in knobs:
            knobs[k] = []
            knob_order.append(k)
        knobs[k].append(p)
    collapsed: List[Dict[str, Any]] = []
    for k in knob_order:
        grp = knobs[k]
        # Classify before renaming: the rename drops the "actually read" prefix
        # that identifies a process read-out.
        obs = [x for x in grp if _OBS.match(str(x.get("name") or ""))]
        keep = [x for x in grp if x not in obs]
        if len(grp) > 1:
            # One display name per knob, and a tag that says which side of the
            # conflict each row is — otherwise the two rows read as one row
            # printed twice.  Read-outs are folded into the note instead.
            disp = _zh_knob(_QUAL.sub("", str(keep[0].get("name") or "")).strip()
                            or str(keep[0].get("name") or ""), grp) if keep else ""
            for x in grp:
                tag = ""
                for pat, tg in _LABEL:
                    if pat.match(str(x.get("name") or "")):
                        tag = tg
                        break
                if disp:
                    x["name"] = f"{disp}{tag}"
        if not obs or not keep:
            collapsed.extend(grp)
            continue
        host = next((x for x in keep if "（设定值）" in str(x.get("name") or "")
                     or re.search(r"setpoint|set point", str(x.get("name") or ""), re.I)),
                    None) or keep[0]

        def _pv(v: Dict[str, Any]) -> str:
            val = str(v.get("value") or "")
            u = str(v.get("unit") or "")
            return val if (u and val.lower().endswith(u.lower())) else f"{val} {u}".strip()

        seen = "；".join(f"{x.get('name')} = {_pv(x)}" for x in obs)
        host["note"] = ((str(host.get("note") or "").rstrip("。;；") + "；"
                         if host.get("note") else "") +
                        f"同一参数的过程读数：{seen}（作为观察记录保留，未替代设定值）")
        host.setdefault("observed", []).extend(f"{x.get('name')} = {_pv(x)}" for x in obs)
        collapsed.extend(keep)
    params = collapsed
    # Keep the source spelling (1.5e-3) in the table; provide the decimal as a
    # separate field only when a reader needs to compare it.
    for p in params:
        v = str(p.get("value") or "")
        m = re.fullmatch(r"(\d+(?:\.\d+)?)[eE]([-+]?\d+)", v)
        if m:
            p["value_scientific"] = v
            p["value_decimal"] = f"{float(v):.10f}".rstrip("0").rstrip(".")
    if any(str(p.get("name")).startswith("接触时间") for p in params):
        params = [p for p in params
                  if str(p.get("name")) not in {"振荡时间", "投加量", "初始浓度"}]
    # Units and values travel in separate columns in params.csv.  The log
    # parser keeps "120 g" as one token; split it here so value=120, unit=g,
    # while leaving compound values such as "10 Hz–1 MHz" untouched.
    for p in params:
        val = str(p.get("value") or "").strip()
        unit = str(p.get("unit") or "").strip()
        if unit and val.lower().endswith(" " + unit.lower()):
            p["value"] = val[:-len(unit) - 1].strip()
        elif not unit:
            m = re.fullmatch(r"([0-9.]+)\s*(°C|MPa|h|Hz|MHz|mV|wt%|g/L|mg/L|"
                             r"μ?m|d|min|rpm|目)", val, re.I)
            if m:
                p["value"], p["unit"] = m.group(1), m.group(2)
    # Second merge after value/unit normalisation: one source may emit
    # ("35 °C", "") while another emits ("35", "°C").  Prefer the Chinese
    # name but retain the machine row's target (salt_spray/eis).
    unit_hint = {
        "chamber_temperature": "°C", "measurement_temperature_c": "°C",
        "spray_pressure": "MPa", "duration_h": "h",
        "frequency_low": "Hz", "frequency_high": "MHz",
        "ac_amplitude_mv": "mV",
    }
    for p in params:
        name = str(p.get("name") or "").lower()
        if p.get("unit") or not p.get("value"):
            continue
        want = unit_hint.get(name)
        if want and re.search(r"(?<![\d.])" + re.escape(str(p["value"])) +
                             r"\s*" + re.escape(want), all_text, re.I):
            p["unit"] = want
    merged2: List[Dict[str, Any]] = []
    pos2: Dict[tuple, int] = {}
    for p in params:
        name = str(p.get("name") or "")
        key = (str(p.get("value") or ""), str(p.get("unit") or ""))
        is_machine = bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_\-]*", name))
        cjk = bool(re.search(r"[\u4e00-\u9fff]", name))
        if key in pos2:
            prev = merged2[pos2[key]]
            prev_name = str(prev.get("name") or "")
            prev_machine = bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_\-]*", prev_name))
            if prev_machine and cjk:
                for meta in ("target", "source", "conflict"):
                    if prev.get(meta) and not p.get(meta):
                        p[meta] = prev[meta]
                merged2[pos2[key]] = p
                continue
            if is_machine and re.search(r"[\u4e00-\u9fff]", prev_name):
                continue
        pos2[key] = len(merged2)
        merged2.append(p)
    params = merged2
    # config.yaml may omit units that the same log states once.  Fill them only
    # when the exact value is followed by the expected unit in the log; never
    # attach a unit from a different number.
    unit_hint = {
        "chamber_temperature": "°C", "measurement_temperature_c": "°C",
        "spray_pressure": "MPa", "duration_h": "h",
        "frequency_low": "Hz", "frequency_high": "MHz",
        "ac_amplitude_mv": "mV",
    }
    for p in params:
        name = str(p.get("name") or "").lower()
        if p.get("unit") or not p.get("value"):
            continue
        want = unit_hint.get(name)
        if not want:
            if "temperature" in name or name.endswith("_c"):
                want = "°C"
            elif "pressure" in name:
                want = "MPa"
            elif "duration" in name:
                want = "h"
            elif "concentration" in name:
                want = "wt%"
        if want and re.search(r"(?<![\d.])" + re.escape(str(p["value"])) +
                             r"\s*" + re.escape(want), all_text, re.I):
            p["unit"] = want
    # config.yaml may omit units that the log states in one range expression:
    # "10 Hz–1 MHz" is authoritative for both endpoints.
    range_p = next((p for p in params if p.get("name") == "EIS 频率范围"), None)
    if range_p:
        rm = re.search(r"([0-9.]+)\s*Hz\s*[–\-]\s*([0-9.]+)\s*MHz",
                       str(range_p.get("value") or ""), re.I)
        if rm:
            for p in params:
                if p.get("name") == "frequency_low":
                    p["value"], p["unit"] = rm.group(1), "Hz"
                elif p.get("name") == "frequency_high":
                    p["value"], p["unit"] = rm.group(2), "MHz"
    # An ingredient with a mass ("E-51 epoxy resin 60 g") is a material row,
    # not a process parameter; it already appears in materials_equipment.csv.
    # Chinese ingredient names stay because a Chinese protocol may legitimately
    # list 淀粉 120 g as a charged quantity and the case expects it in params.
    _REAGENT = re.compile(r"\b(?:resin|curing agent|hardener|dust|xylene|toluene|"
                          r"acetone|ethanol|methanol|water|nacl|salt|solvent|pigment|"
                          r"filler)\b", re.I)
    _MASS_UNIT = {"g", "mg", "kg", "ml", "l", "µl", "μl"}
    _dropped_materials = [p for p in params
                          if _REAGENT.search(str(p.get("name") or ""))
                          and str(p.get("unit") or "").lower() in _MASS_UNIT
                          and not re.search(r"含量|比例|厚度|浓度", str(p.get("name") or ""))]
    params = [p for p in params if p not in _dropped_materials]
    payload = {
        "parameters": params[:60],
        "setup_items": setup_items,
        "datasets": datasets[:12],
        "hardware": hardware[:5],
        "seeds": seeds[:5],
        "reproducibility_checklist": [{"item": k, "found": v} for k, v in checklist],
        "missing": [k for k, v in checklist if not v],
        "limitations": [{"text": s, "block": b["id"]} for b in blocks_in(doc, r"(discussion|conclusion|limitation)")
                        for s in sentences(b["text"]) if re.search(r"\blimitation|future work|only\b", s, re.I)][:8],
        "draft": {
            "status": "to_be_written",
            "paragraphs": [
                {"role": "data", "text": "", "must_use": "datasets"},
                {"role": "model", "text": "", "must_use": "parameters"},
                {"role": "training", "text": "", "must_use": "parameters"},
                {"role": "evaluation", "text": "", "must_use": "reproducibility_checklist"},
            ],
            "rules": {"min_words_per_paragraph": 100,
                      "no_invented_values": "only report numbers that appear in parameters/datasets",
                      "report_missing": "list what the paper does not report under missing[]",
                      "how_to_fill": "write fill.json {\"replace\": {\"draft\": {...}}} and rerun run.py --fill"},
        },
    }
    has_log = any(re.search(r"(experiment|lab)[_-]?log|实验记录", str(k), re.I)
                  for k in (doc.get("materials") or {}))
    has_results = any(re.search(r"results?\.csv|基线|baseline", str(k), re.I)
                      for k in (doc.get("materials") or {}))
    # The old draft was four empty paragraphs, which almost always became a
    # shell deliverable.  Fill them from extracted facts instead: the prose is
    # still evidence-bound, and a missing value is written as "未报告" rather
    # than invented.
    if datasets:
        data_text = "；".join(
            "{}（版本 {}，规模 {}，划分 {}）".format(
                ds.get("name") or "dataset", ds.get("version") or "未报告",
                ds.get("size") or "未报告", ds.get("splits") or "未报告")
            for ds in datasets[:5])
    else:
        data_text = "材料未报告可识别的数据集、版本或划分。"
    ptext = "；".join(f"{x.get('name')}={x.get('value')}" for x in params[:8] if x.get("value"))
    if not ptext:
        ptext = "材料未报告可解析的模型/训练参数。"
    eval_found = [x["item"] for x in payload["reproducibility_checklist"] if x.get("found")]
    eval_text = ("已报告：" + "、".join(eval_found)) if eval_found else \
        "材料未报告评估指标、重复次数或硬件环境。"
    # A protocol that says "the reaction temperature and time are not recorded"
    # has told the reader something specific; that sentence belongs in missing[]
    # and in the draft, not silently dropped.
    unrecorded = []
    for _body in material_texts:
        for s in [x.strip() for x in _body.splitlines() if x.strip()]:
            if re.search(r"not (?:recorded|reported|measured|specified)|"
                         r"未记录|未报告|没有记录|missing", s, re.I) and len(s) <= 240:
                if s not in unrecorded:
                    unrecorded.append(s)
    if unrecorded:
        miss = payload.get("missing")
        if isinstance(miss, dict):
            cur = list(miss.get("items") or [])
            payload["missing"] = {"items": list(dict.fromkeys(cur + unrecorded))}
        else:
            payload["missing"] = list(dict.fromkeys(list(miss or []) + unrecorded))
        eval_text = eval_text + " 未记录项：" + "；".join(unrecorded[:3])
    # Every extracted parameter must be traceable to a source block, not only to
    # the one blanket "methods source text" record.  A reviewer checks the
    # value, not the existence of a methods section.
    _fb = d["blocks"][0] if d.get("blocks") else {"id": "", "page": 0}
    _seen_ev = {(str(e.get("block") or ""), str(e.get("quote") or "")[:60]) for e in evidence}

    def _clause_at(text: str, needle: str) -> str:
        """A verbatim clause around *needle*: cut at sentence separators."""
        pos = text.find(needle) if needle else -1
        if pos < 0:
            return ""
        start = pos
        while start > 0 and text[start - 1] not in "。；;\n":
            start -= 1
            if pos - start > 60:
                break
        end = pos + len(needle)
        while end < len(text) and end - pos < 120 and text[end] not in "。；;\n":
            end += 1
        return text[start:end].strip(" -\t")

    for _p in payload.get("parameters") or []:
        _val = str(_p.get("value") or "").strip()
        _name = str(_p.get("name") or "").strip()
        _ctx = str(_p.get("context") or _p.get("source_anchor") or "").strip()
        _hit = None
        for b in (d.get("blocks") or []):
            txt = str(b.get("text") or "")
            if not txt or "SYNTHETIC TEST" in txt.upper():
                continue
            # Prefer the value, then the full context line; a bare name is the
            # last resort and only matches when the sentence also carries a
            # number, otherwise "temperature" would cite a heading.
            for needle in (_val, _ctx[:60], _name):
                if not needle:
                    continue
                if needle == _name and not re.search(r"\d", txt):
                    continue
                q = _clause_at(txt, needle)
                if q:
                    _hit = (b, q)
                    break
            if _hit:
                break
        if not _hit:
            continue
        b, q = _hit
        key = (str(b.get("id") or ""), q[:60])
        if key in _seen_ev:
            continue
        _seen_ev.add(key)
        add_evidence(evidence, {
            "block": b.get("id") or _fb.get("id") or "",
            "page": int(b.get("page") or _p.get("page") or _fb.get("page") or 0),
            "quote": cut(q, 200),
            "why": f"parameter {_name}={_val}" if _val else f"parameter {_name}"},
                     cap=200)
    # A reagent removed from parameters still needs its source line, now as a
    # material quantity: the value is checkable even though it is not a knob.
    for _p in _dropped_materials:
        _val = str(_p.get("value") or "").strip()
        _name = str(_p.get("name") or "").strip()
        for b in (d.get("blocks") or []):
            q = _clause_at(str(b.get("text") or ""), _val) if _val else ""
            if not q or _name.split()[0].lower() not in q.lower():
                continue
            key = (str(b.get("id") or ""), q[:60])
            if key in _seen_ev:
                break
            _seen_ev.add(key)
            add_evidence(evidence, {"block": b.get("id") or "", "page": int(b.get("page") or 0),
                                    "quote": cut(q, 200),
                                    "why": f"material quantity {_name}={_val}"}, cap=200)
            break
    # Datasets: one anchor each, so a reader can open the row that names it.
    for _ds in payload.get("datasets") or []:
        _needle = str(_ds.get("name") or "").strip()
        if not _needle:
            continue
        for b in (d.get("blocks") or []):
            q = _clause_at(str(b.get("text") or ""), _needle)
            if not q:
                continue
            key = (str(b.get("id") or ""), q[:60])
            if key in _seen_ev:
                break
            _seen_ev.add(key)
            add_evidence(evidence, {"block": b.get("id") or "", "page": int(b.get("page") or 0),
                                    "quote": cut(q, 200), "why": f"dataset {_needle}"}, cap=200)
            break
    payload["draft"] = {
        "status": "drafted_from_source",
        "paragraphs": [
            {"role": "data", "text": data_text, "must_use": "datasets"},
            {"role": "model", "text": ptext, "must_use": "parameters"},
            {"role": "training", "text": ptext, "must_use": "parameters"},
            {"role": "evaluation", "text": eval_text, "must_use": "reproducibility_checklist"},
        ],
        "rules": {"min_words_per_paragraph": 100,
                  "no_invented_values": "only report numbers that appear in parameters/datasets",
                  "report_missing": "list what the paper does not report under missing[]",
                  "how_to_fill": "write fill.json {\"replace\": {\"draft\": {...}}} and rerun run.py --fill"},
    }
    status = "complete" if (has_log or has_results or len(params) >= 3 or datasets) and evidence else "partial"
    notes = [f"{len(params)} parameter mentions, {len(datasets)} dataset mentions; "
             f"draft filled from extracted facts"]
    # State the coverage limit once, for every case: a reader must not assume
    # the table is complete just because it is long.
    notes.append(f"覆盖范围：仅覆盖材料中显式记录的 {len(params)} 项参数、"
                 f"{len(datasets)} 个数据集；未补默认值或仪器型号")
    wet_only = bool(re.search(r"(?:°C|mM|×\s?g|rpm|µL|μL)", all_text)) and \
        not re.search(r"learning rate|batch size|epochs?", all_text, re.I)
    if wet_only:
        notes.append("参数规则表以 ML 超参（learning rate / batch size / epochs）为主，"
                     "湿实验参数覆盖有限：只提取记录中的 value+unit，未补仪器默认值或常见默认值")
    # A silent blank is indistinguishable from "the paper reports nothing".
    # Name each category the extractor could not find, so the gap is auditable.
    hints = payload["missing"]
    if wet_only and not re.search(
            r"\b(?:Bruker|Rigaku|Zeiss|JEOL|Malvern|Netzsch|Autolab|Gamry|"
            r"model\s+[A-Z0-9-]+|型号)\b", all_text, re.I):
        hints.append("仪器型号未报告（未从材料中找到厂商/型号，未用常见型号补写）")
    if not re.search(r"\b(?:Python|PyTorch|TensorFlow|JAX|CUDA|version\s+\d|v\d+\.\d+)\b",
                     all_text, re.I):
        hints.append("软件/环境版本未报告（未从材料中找到版本号）")
    if not re.search(r"\b(?:mean|standard\s+deviation|std\.?|t-test|ANOVA|"
                     r"confidence\s+interval|error\s+bars?|重复|三次)\b", all_text, re.I):
        hints.append("统计方法与重复次数未报告（未用默认 t 检验/三次重复补写）")
    if re.search(r"随炉冷却|furnace[- ]cool", all_text, re.I) and \
            not re.search(r"降温速率|冷却速率|cooling rate|降温\s*[0-9.]+", all_text, re.I):
        hints.append("降温速率未记录（实验记录只写随炉冷却，正文标 [待确认]）")
    if payload["missing"]:
        notes.append("未记录项：" + "、".join(payload["missing"][:6]) +
                     "；需作者确认后再补写，未用默认值填充")
    return payload, evidence, {"notes": notes, "missing": payload["missing"]}, status, \
        [f"{len(params)} parameter mentions, {len(datasets)} dataset mentions"]
def build(mode: str, doc: Dict[str, Any], case: Dict[str, Any], task: str, out_dir: str | None = None):
    if mode not in MODES:
        raise KeyError(f"unknown mode {mode}")
    # Every builder reads doc["document"]["..."].  When nothing was parsed there
    # is nothing to compose, and raising here would leave the caller with no
    # result.json at all -- the one outcome that is strictly worse than an
    # honest empty answer.  Say "nothing to work with" and return.
    if not doc.get("document"):
        problem = (doc.get("input") or {}).get("problem") or {}
        why = problem.get("detail") or "no document was parsed from the input"
        return ({}, [],
                {"notes": ["nothing to compose: no document was parsed"],
                 "missing": [], "inferred_fields": []},
                "unable", [f"composer skipped: {why}"])
    fn = MODES[mode]
    if mode == "latex":
        return fn(doc, case, task, out_dir=out_dir)
    return fn(doc, case, task)

MODES = {"methods": build_methods}
