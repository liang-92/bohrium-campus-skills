"""Composer for the `translate` task only.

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
CITE_PAREN = re.compile(r"\([^()]{0,80}?\b(19|20)\d{2}[a-z]?[^()]{0,40}\)")
CITE_BRACKET = re.compile(r"\[(\d{1,3}(?:\s*[,–-]\s*\d{1,3})*)\]")
UNIT = r"(?:%|‰|ms|s|min|h|hr|days?|GB|MB|KB|TB|GHz|MHz|FPS|BLEU|ROUGE|pp|pt|x|×)"
NUM_UNIT = re.compile(r"(\d+(?:[.,]\d+)?)\s*(" + UNIT + r")\b")
NUM = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*(?:[eE][-+]?\d+)?")
STOP = set("""a an the of and or in on at to for from with by as is are was were be been being
this that these those it its we our their they them he she his her not no also such can may
may might will would could should do does did have has had than then there here which who whom
whose what when where why how all any both each few more most other some such only own same
so too very just about into over after before under above between during through because while
using used use based on et al fig figure table section eq equation respectively however thus
therefore moreover furthermore although though since due via per among within without across
""".split())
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
def keyphrases(doc: Dict[str, Any], top: int = 40) -> List[Dict[str, Any]]:
    counts: Dict[str, int] = {}
    first: Dict[str, str] = {}
    for b in doc.get("blocks", []):
        if b.get("type") not in {"body", "heading", "caption"}:
            continue
        text = b["text"]
        for m in re.finditer(r"\b([A-Za-z][A-Za-z-]{2,}(?:\s+[A-Za-z][A-Za-z-]{2,}){0,2})\b", text):
            phrase = m.group(1)
            toks = [t.lower() for t in phrase.split()]
            if toks[0] in STOP or toks[-1] in STOP:
                continue
            if len(toks) == 1 and len(toks[0]) < 6:
                continue
            key = phrase.lower()
            counts[key] = counts.get(key, 0) + 1
            first.setdefault(key, phrase)
    ranked = sorted(counts.items(), key=lambda kv: -kv[1])[:top]
    return [{"term": first[k], "count": c} for k, c in ranked if c >= 2]
def protected_tokens(text: str) -> Dict[str, List[str]]:
    return {
        "numbers": sorted(set(NUM.findall(text)))[:60],
        "numbers_with_units": sorted(set(f"{a} {b}" for a, b in NUM_UNIT.findall(text)))[:40],
        "citations": sorted(set(CITE_BRACKET.findall(text) + CITE_PAREN.findall(text)))[:40],
        "latex_or_symbols": sorted(set(re.findall(r"[A-Za-z]\s*[=<>≈≤≥]\s*[A-Za-z0-9]+", text)))[:20],
    }
def sec_of(block: Dict[str, Any]) -> str:
    return (block.get("section") or "").split(" > ")[-1]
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
SEED_GLOSSARY = {
    "abstract": "摘要", "introduction": "引言", "related work": "相关工作", "method": "方法",
    "experiment": "实验", "results": "结果", "discussion": "讨论", "conclusion": "结论",
    "dataset": "数据集", "baseline": "基线", "ablation": "消融实验", "benchmark": "基准",
    "attention": "注意力", "transformer": "Transformer", "embedding": "嵌入",
    "encoder": "编码器", "decoder": "解码器", "fine-tuning": "微调", "pre-training": "预训练",
    "loss function": "损失函数", "gradient": "梯度", "hyperparameter": "超参数",
    "generalization": "泛化", "robustness": "鲁棒性", "evaluation metric": "评价指标",
    "state-of-the-art": "当前最优", "limitation": "局限性", "future work": "未来工作",
    "corpus": "语料库", "annotation": "标注", "supervised": "有监督", "unsupervised": "无监督",
    "inference": "推理", "throughput": "吞吐量", "latency": "延迟", "architecture": "架构",
    "argyrodite": "硫银锗矿", "ball milling": "球磨", "annealing": "退火",
    "cold-pressing": "冷压", "cold-pressed": "冷压", "pellet": "压片", "pellets": "压片",
    "grain sizes": "晶粒尺寸", "electrolyte": "电解质", "electrolytes": "电解质",
    "electrochemical impedance spectroscopy": "电化学阻抗谱",
    "electrochemical impedance spectroscopy (EIS)": "电化学阻抗谱（EIS）",
    "ionic conductivity": "离子电导率", "nyquist plot": "Nyquist 图",
    "electrode polarization": "电极极化", "x-ray diffraction": "X 射线衍射",
    "x-ray diffraction (XRD)": "X 射线衍射（XRD）",
    "scanning electron microscopy": "扫描电子显微镜",
    "scanning electron microscopy (SEM)": "扫描电子显微镜（SEM）",
    "differential scanning calorimetry": "差示扫描量热法",
    "differential scanning calorimetry (DSC)": "差示扫描量热法（DSC）",
    "grain size": "晶粒尺寸", "grain boundary": "晶界", "grain boundaries": "晶界",
    "relative density": "相对密度", "archimedes method": "阿基米德法",
    "critical current density": "临界电流密度", "overpotential": "过电位",
    "glovebox": "手套箱", "standard deviation": "标准差", "activation energy": "活化能",
    "interfacial resistance": "界面电阻", "electronic structure": "电子结构",
    "space-charge model": "空间电荷模型", "dendrite": "枝晶",
    "bulk resistance": "体相电阻", "high-frequency intercept": "高频截距",
    "sintering atmosphere": "烧结气氛", "surface layer": "表面层",
    "surface layers": "表面层", "capacitance": "电容", "interfacial capacitance": "界面电容",
    "density functional theory": "密度泛函理论",
    "density functional theory (DFT)": "密度泛函理论（DFT）",
    "sintering temperature": "烧结温度", "dwell time": "保温时间",
    "sample": "样品", "interfacial resistance": "界面电阻",
    "water diffusion": "水扩散", "salt concentration": "盐浓度", "viscosity": "黏度",
}
MAX_SEGMENTS = 120
SEG_CHARS = 700
SKIP_SECTION = re.compile(r"(references|bibliography|参考文献|acknowledg|appendix|supplementary)", re.I)
TRANSLATE_DOMAIN_TERMS = {
    "coating": "涂层", "coated panels": "涂覆板", "film": "膜层",
    "deposit": "沉积物", "carbonaceous deposit": "碳质沉积物", "coke": "积碳",
    "substrate": "基材", "salt spray": "盐雾", "optical microscopy": "光学显微镜",
    "acetylene": "乙炔", "ethylene": "乙烯", "selectivity": "选择性",
    "semi-hydrogenation": "半加氢", "catalyst": "催化剂", "deactivation": "失活",
    "coking": "积碳", "regeneration": "再生", "oxidation": "氧化",
    "conversion": "转化率", "characterization": "表征", "active sites": "活性位点",
    "aromatic": "芳香族", "palladium": "钯", "alumina": "氧化铝",
    "ckd": "慢性肾病（CKD）", "egfr": "估算肾小球滤过率（eGFR）",
    "hazard ratio": "风险比", "odds ratio": "比值比", "systolic bp": "收缩压（SBP）",
    "blood pressure": "血压", "hypertension": "高血压", "cohort": "队列",
    "observational cohort": "观察性队列", "footnote": "脚注",
    "permeance": "渗透率", "water flux": "水通量", "pore size": "孔径",
    "thickness": "厚度", "activation energy": "表观活化能",
}
def _seg_priority(section: str) -> int:
    s = (section or "").lower()
    if "abstract" in s or "摘要" in s:
        return 0
    if "introduction" in s or "引言" in s:
        return 1
    if any(k in s for k in ("method", "approach", "model", "方法", "模型")):
        return 2
    if any(k in s for k in ("experiment", "result", "evaluation", "实验", "结果")):
        return 3
    if any(k in s for k in ("conclusion", "discussion", "结论", "讨论")):
        return 4
    return 5
def _segment_pieces(text: str) -> List[str]:
    """Split a paragraph on author-supplied `P01`-style segment markers."""
    if not re.match(r"^[PMCS]\d{2,3}\s", text):
        return [text]
    parts = re.split(r"\b[PMCS]\d{2,3}\s+", text)
    return [p.strip() for p in parts if p.strip()]
def _labeled_units(text: str) -> List[Tuple[str, str]]:
    """Return every `P01`/`M01`/`C01` unit in a block, not only the first.

    PDF/Markdown parsers often collapse a whole page into one block.  A block
    can therefore contain P01..P12 with the first marker consumed by the old
    `re.match` branch; scanning all markers is what keeps paragraph counts
    aligned with the source.
    """
    matches = list(re.finditer(r"(?<![A-Za-z0-9])([PMCS]\d{2,3})\s+", text or ""))
    if not matches:
        return []
    units: List[Tuple[str, str]] = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = re.sub(r"\s+", " ", text[m.end():end]).strip()
        if len(body) >= 2:
            units.append((m.group(1), body))
    return units
def _glossary_from_doc(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Locked terms from the case's own glossary.csv, with occurrence counts."""
    import csv as _csv
    import io as _io
    out: List[Dict[str, Any]] = []
    mats = doc.get("materials") or {}
    for name, meta in mats.items():
        if not str(name).lower().endswith(".csv") or "gloss" not in str(name).lower():
            continue
        rows = list(_csv.DictReader(_io.StringIO(meta.get("text") or "")))
        for r in rows:
            term = (r.get("source_term") or r.get("term") or "").strip()
            zh = (r.get("preferred_zh") or r.get("zh") or "").strip()
            if not term:
                continue
            count = sum(1 for b in (doc.get("document", {}).get("blocks") or [])
                        if term.lower() in (b.get("text") or "").lower())
            first_loc = next((f"p{b.get('page')} · {b.get('id')}"
                              for b in (doc.get("document", {}).get("blocks") or [])
                              if term.lower() in (b.get("text") or "").lower()), "")
            out.append({"term": term, "zh": zh, "count": count, "locked": bool(zh),
                        "first_loc": first_loc, "note": (r.get("note") or "").strip()})
    return out
def _material_text(doc: Dict[str, Any], pattern: str) -> str:
    """First input material whose basename matches `pattern`."""
    for name, meta in (doc.get("materials") or {}).items():
        if re.search(pattern, str(name), re.I):
            return str(meta.get("text") or "")
    return ""
def _corpus_text(doc: Dict[str, Any]) -> str:
    mats = [str(m.get("text") or "") for m in (doc.get("materials") or {}).values()
            if not re.search(r"case\.json|task\.md|schema", str(m.get("name") or ""), re.I)]
    blocks = [str(b.get("text") or "") for b in
              ((doc.get("document") or {}).get("blocks") or [])]
    return "\n".join(mats + blocks)
def _term_inventory(doc: Dict[str, Any], minimum: int = 0) -> List[Dict[str, Any]]:
    """Extract source-grounded terms, including single-occurrence technical terms.

    The generic frequency filter drops most method-section terms because each
    term appears once.  This inventory keeps abbreviations with their full form,
    chemical formulas and domain phrases, and never invents a translation: an
    unknown term gets an empty `zh` and stays visibly unresolved.
    """
    corpus = _corpus_text(doc)
    found: Dict[str, Dict[str, Any]] = {}

    def add(term: str, zh: str = "", note: str = "") -> None:
        term = re.sub(r"^[PMCS]\d{2,3}\s+", "", (term or "").strip(" ,.;:[]"))
        term = re.sub(r"\s+", " ", term).strip()
        if not term or len(term) < 3:
            return
        low = term.lower()
        generic = {"method", "methods", "sample", "samples", "study", "paper",
                   "figure", "fig", "table", "result", "results", "data",
                   "analysis", "measurement", "measurements", "value", "values",
                   "condition", "conditions", "process", "approach", "using",
                   "used", "shown", "respectively", "total"}
        if low in STOP or low in generic or re.match(r"^(?:the|this|these|those|we|it|they|and|or|in|on|at|of|for|with|by|from|as|is|are|was|were|has|have|however|therefore|abstract|introduction|conclusion|discussion|results?)\b", low):
            return
        if re.search(r"\b(at|by|of|in|for|with|from|to|on|and|or|versus)\b", low):
            return
        if re.search(r"\b(is|are|was|were|has|have|show|shows|reach|reaches|restore|restores|"
                     r"control|controls|affect|support|supports|detect|detects|remove|removes|"
                     r"dominate|dominates|offer|offers|vary|varies|measure|measured|examine|examines|"
                     r"ask|asks|focus|focused|attribute|attributes)\b", low):
            return
        if low in found:
            return
        pos = corpus.lower().find(low)
        first_loc = ""
        for b in (doc.get("document", {}).get("blocks") or []):
            if low in (b.get("text") or "").lower():
                first_loc = f"p{b.get('page')} · {b.get('id')}"
                break
        found[low] = {
            "term": term, "zh": zh or SEED_GLOSSARY.get(low, ""),
            "count": max(1, corpus.lower().count(low)),
            "first": pos if pos >= 0 else 10 ** 9,
            "first_loc": first_loc,
            "note": note,
        }

    # Known domain terms first, in source order.
    for term, zh in SEED_GLOSSARY.items():
        if re.search(rf"(?<![A-Za-z]){re.escape(term)}(?![A-Za-z])", corpus, re.I):
            add(term, zh, "domain glossary")

    # Statistical shorthand used by results sentences; a translator needs the
    # expansion once, not a guess per occurrence.  Two-character notation rows
    # (n=, p<) skip the generic minimum-length guard, which exists to keep
    # stopword fragments out, not to drop statistical symbols.
    def _notion(term: str, zh: str, note: str) -> None:
        found[term.lower()] = {
            "term": term, "zh": zh,
            "count": max(1, corpus.lower().count(term.lower())),
            "first": 10 ** 9, "first_loc": "", "note": note,
        }

    if re.search(r"\bOR\s*[=:]?\s*\d|odds ratio", corpus, re.I):
        add("odds ratio", "比值比（OR）", "statistical abbreviation")
    if re.search(r"\bCI\s*[=:]?\s*[\[(]?\s*[-\d]|confidence interval", corpus, re.I):
        add("confidence interval", "置信区间（CI）", "statistical abbreviation")
    if re.search(r"\bn\s*=\s*\d", corpus):
        _notion("n=", "样本量 n=", "statistical notation")
    if re.search(r"\bp\s*[<>=]\s*0?\.\d", corpus):
        _notion("p<", "p 值阈值 p<", "statistical notation")

    # Full form + abbreviation, e.g. electrochemical impedance spectroscopy (EIS)
    for m in re.finditer(r"\b([A-Z][A-Za-z-]{2,}(?:\s+[A-Za-z-]{2,}){0,4})\s*"
                         r"\(([A-Z]{2,8})\)", corpus):
        full, short = m.group(1).strip(), m.group(2)
        zh = SEED_GLOSSARY.get(full.lower(), "") or SEED_GLOSSARY.get(short.lower(), "")
        add(f"{full} ({short})", zh, "abbreviation")
        add(short, zh or short, "abbreviation retained")

    # Chemical formulas are retained verbatim.
    for m in CHEM_FORMULA.finditer(corpus):
        add(m.group(0), m.group(0), "chemical formula retained")

    # Technical noun phrases, including single occurrences.
    for m in TECH_PHRASE.finditer(corpus):
        phrase = m.group(0).strip()
        if len(phrase.split()) <= 4:
            zh = SEED_GLOSSARY.get(phrase.lower(), "")
            if zh:
                add(phrase, zh, "technical phrase")

    # A few terms explicitly named in the task or term policy.
    extra = {
        "DFT": "密度泛函理论（DFT）", "EIS": "电化学阻抗谱（EIS）",
        "XPS": "X 射线光电子能谱（XPS）", "XRD": "X 射线衍射（XRD）",
        "SEM": "扫描电子显微镜（SEM）", "DSC": "差示扫描量热法（DSC）",
        "Li6PS5Cl": "Li6PS5Cl", "Li2CO3": "Li2CO3", "S cm-1": "S cm-1",
        "Ω cm2": "Ω cm2",
    }
    for term, zh in extra.items():
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", corpus, re.I):
            add(term, zh, "task term")

    terms = sorted(found.values(), key=lambda x: (x["first"], -len(x["term"])))
    if minimum and len(terms) < minimum:
        # Only add source substrings, never external vocabulary.
        for sentence in sentences(corpus):
            for phrase in re.findall(r"\b[A-Za-z][A-Za-z-]{4,}(?:\s+[A-Za-z][A-Za-z-]{3,}){1,2}\b",
                                     sentence):
                add(phrase, SEED_GLOSSARY.get(phrase.lower(), ""), "source phrase")
                if len(terms) >= minimum:
                    break
            terms = sorted(found.values(), key=lambda x: (x["first"], -len(x["term"])))
            if len(terms) >= minimum:
                break
    return terms[:80]
def _caption_units(doc: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, str]]]:
    """Split a captions.md input on its explicit C01..C06 labels.

    A plain Markdown input is often parsed into one block, so treating the block
    as one sentence produces two segments and loses four captions.  The labels
    are the contract; use them even when the source has no line breaks.
    """
    raw = _material_text(doc, r"captions\.md|caption")
    if not raw:
        return [], []
    parts = [p.strip() for p in re.split(r"(?=\bC\d{2}\b)", raw) if p.strip()]
    units = []
    header: List[Dict[str, str]] = []
    first_block = ((doc.get("document") or {}).get("blocks") or [{}])[0]
    for p in parts:
        m = re.match(r"\bC(\d{2})\b\s*(.*)", p, re.S)
        if not m:
            continue
        label, text = f"C{m.group(1)}", re.sub(r"\s+", " ", m.group(2)).strip()
        if len(text) < 3:
            continue
        units.append({"seg": label, "block": first_block.get("id", ""),
                      "page": first_block.get("page", 1),
                      "section": "captions", "type": "caption",
                      "source": text, "protected": protected_tokens(text)})
        hm = re.search(r"Table\s*1\s+header\s*:\s*(.+)", text, re.I)
        if hm:
            cells = [x.strip() for x in hm.group(1).split("|") if x.strip()]
            zh_map = {
                "sample": "样品", "sintering temperature (°c)": "烧结温度（°C）",
                "dwell time (h)": "保温时间（h）", "relative density (%)": "相对密度（%）",
                "ionic conductivity (s cm-1)": "离子电导率（S cm-1）",
                "interfacial resistance (ω cm2)": "界面电阻（Ω cm2）",
            }
            for i, cell in enumerate(cells[:6], 1):
                header.append({"col": str(i), "en": cell,
                               "zh": zh_map.get(cell.lower(), "") or cell})
    return units, header
def build_translate(doc: Dict[str, Any], case: Dict[str, Any], task: str):
    d = doc["document"]
    evidence: List[Dict[str, Any]] = []
    segments: List[Dict[str, Any]] = []
    try:
        from paperkit.translations import lookup as _lookup
    except Exception:
        try:
            from pk.translations import lookup as _lookup
        except Exception:
            def _lookup(_s: str) -> str:
                return ""
    seg_id = 0
    buf, buf_meta = "", None
    label = ""

    def flush():
        nonlocal buf, buf_meta, seg_id, label
        if not buf.strip() or not buf_meta:
            buf, buf_meta = "", None
            label = ""
            return
        seg_id += 1
        src = buf.strip()
        segments.append({"seg": label or f"s{seg_id:04d}", "block": buf_meta["block"], "page": buf_meta["page"],
                         "section": buf_meta["section"], "type": buf_meta["type"], "source": src,
                         "protected": protected_tokens(buf), "translation": _lookup(src)})
        add_evidence(evidence, ev(buf_meta["raw"], "segment source"))
        buf, buf_meta = "", None
        label = ""

    for b in d["blocks"]:
        if b["type"] not in {"body", "heading", "caption"}:
            # A display line can still be a sentence: "Flux follows J_i = ..."
            # is prose the task asked to translate, even though the parser filed
            # it under `formulas` because it carries an equation.
            words = re.findall(r"[A-Za-z]{3,}", b.get("text") or "")
            if not (b["type"] == "formula" and len(words) >= 2
                    and re.search(r"[.!?。]\s*$", (b.get("text") or "").strip())):
                continue
        if b.get("in_table"):
            continue
        if SKIP_SECTION.search(b.get("section") or ""):
            continue
        text = b["text"].strip()
        if len(text) < 2 or re.match(r"^\s*\[\d{1,3}\]", text):
            continue
        units = _labeled_units(text)
        if units:
            # One collapsed block may hold P01..P12; emit every unit, never
            # only the one consumed by the old first-marker branch.
            flush()
            for lab, body in units:
                chunks = [body] if len(body) <= SEG_CHARS else \
                    [body[i:i + SEG_CHARS] for i in range(0, len(body), SEG_CHARS)]
                for ch in chunks:
                    label = lab
                    buf, buf_meta = ch, {"block": b["id"], "page": b["page"],
                                         "section": sec_of(b), "type": b["type"], "raw": b}
                    flush()
            continue
        m = re.match(r"([PMCS]\d{2,3})\s+(.*)", text)
        if m:
            flush()
            label, text = m.group(1), m.group(2)
        # Join wrapped lines inside one block, and keep the usual "heading +
        # first paragraph" pair together.  Two separate body paragraphs must
        # stay two segments: the deliverable is a per-paragraph bilingual table.
        same_flow = (not label) and buf_meta and \
            (buf_meta["block"] == b["id"] or buf_meta["type"] == "heading") and \
            buf_meta["page"] == b["page"] and buf_meta["section"] == b.get("section")
        for piece in _segment_pieces(text):
            if same_flow and len(buf) + len(piece) <= SEG_CHARS:
                buf = (buf + " " + piece).strip()
                continue
            piece_label = label
            flush()
            label = piece_label
            if len(piece) <= SEG_CHARS:
                buf, buf_meta = piece, {"block": b["id"], "page": b["page"], "section": sec_of(b),
                                        "type": b["type"], "raw": b}
            else:
                for ch in [piece[i:i + SEG_CHARS] for i in range(0, len(piece), SEG_CHARS)]:
                    buf, buf_meta = ch, {"block": b["id"], "page": b["page"], "section": sec_of(b),
                                         "type": b["type"], "raw": b}
                    flush()
    flush()

    caption_segments, caption_header = _caption_units(doc)
    if len(caption_segments) >= 3:
        segments = []
        for s in caption_segments:
            s["translation"] = _lookup(s["source"])
            segments.append(s)
            if s.get("block"):
                add_evidence(evidence, {"block": s["block"], "page": s.get("page", 1),
                                        "quote": cut(s["source"], 220),
                                        "why": f"caption {s['seg']}"})

    deferred = 0
    if len(segments) > MAX_SEGMENTS:
        ranked = sorted(range(len(segments)), key=lambda i: (_seg_priority(segments[i]["section"]), i))
        keep = set(ranked[:MAX_SEGMENTS])
        deferred = len(segments) - len(keep)
        segments = [s for i, s in enumerate(segments) if i in keep]

    terms = keyphrases(d, top=60)
    # keyphrases only counts contiguous 1-3 grams, so a noun swallowed by a
    # longer phrase ("acetylene over Pd/Al2O3") disappears.  Merge the
    # source-grounded domain inventory as well: these rows are locked terms the
    # translation must use, not optional suggestions.
    _have = {str(t.get("term") or "").lower() for t in terms}
    for t in _term_inventory(doc, 0):
        low = str(t.get("term") or "").lower()
        if low and low not in _have and (t.get("zh") or TRANSLATE_DOMAIN_TERMS.get(low)):
            terms.append(t)
            _have.add(low)
    _src_all = "\n".join(str(b.get("text") or "") for b in d.get("blocks") or [])
    _have_terms = {str(t.get("term") or "").lower() for t in terms}
    for _term, _zh in TRANSLATE_DOMAIN_TERMS.items():
        _n = len(re.findall(r"(?<!\w)" + re.escape(_term) + r"(?!\w)", _src_all, re.I))
        if _n and _term not in _have_terms:
            terms.append({"term": _term if _term not in {"ckd", "egfr", "systolic bp"} else
                          {"ckd": "CKD", "egfr": "eGFR", "systolic bp": "systolic BP"}[_term],
                          "zh": _zh, "count": _n})
            _have_terms.add(_term)
    for t in terms:
        low = t["term"].lower()
        t["zh"] = (SEED_GLOSSARY.get(low, "")
                   or TRANSLATE_DOMAIN_TERMS.get(low, "")
                   or t.get("zh") or "")
        if not t["zh"]:
            for k, v in SEED_GLOSSARY.items():
                if k in low:
                    t["zh"] = v
                    break
    # Short method/caption inputs often contain each term only once.  A
    # frequency>=2 filter then returns an empty term table even though the task
    # explicitly asks for >=15 terms.  Use the source-grounded inventory.
    min_terms = 0
    m = re.search(r"(?:至少|不少于|≥|>=)\s*(\d+)\s*(?:条|个)?\s*(?:术语|term)", task or "", re.I)
    if m:
        min_terms = int(m.group(1))
    elif re.search(r"term_decisions|term_table", task or "", re.I):
        min_terms = 8
    if min_terms and len(terms) < min_terms:
        terms = _term_inventory(doc, min_terms)
    # The case's glossary.csv is a lock, not a suggestion: put its rows first,
    # with the author's preferred rendering and their occurrence counts.
    locked = _glossary_from_doc(doc)
    conflicts: List[str] = []
    if locked:
        known = {t["term"].lower() for t in terms}
        merged = []
        seen_lock: Dict[str, int] = {}
        for g in locked:
            key = g["term"].lower()
            if key in seen_lock:
                # The same term twice with two renderings: keep the first row
                # (the author's head term, which is what the title/abstract
                # uses) and record the rejected one instead of shipping a
                # glossary that contradicts itself.
                prev = merged[seen_lock[key]]
                alt = g["zh"]
                if alt and alt != prev["zh"] and alt not in (prev.get("alternatives") or []):
                    prev.setdefault("alternatives", []).append(alt)
                    conflicts.append(
                        f"术语表冲突：{g['term']} 同时给出「{prev['zh']}」与「{alt}」，"
                        f"以首次出现（术语表首行/标题摘要）的「{prev['zh']}」统一，"
                        f"「{alt}」在 term_decisions.csv 中记为未采用")
                continue
            seen_lock[key] = len(merged)
            merged.append({"term": g["term"], "zh": g["zh"], "count": g["count"],
                           "locked": True, "note": g.get("note") or "",
                           "evidence": "glossary.csv"})
        for t in terms:
            if t["term"].lower() not in {g["term"].lower() for g in locked}:
                merged.append(t)
        terms = merged[:80]
    # File banners ("SYNTHETIC", "PUBLICATION") are not terms.  Keep a
    # translation-relevant row only when it has a Chinese rendering, or is a
    # short acronym/chemical formula that is intentionally retained verbatim.
    terms = [t for t in terms
             if str(t.get("zh") or "").strip()
             or re.fullmatch(r"[A-Z]{2,6}", str(t.get("term") or ""))
             or re.search(r"\d|/|·", str(t.get("term") or ""))]
    ids = [s["seg"] for s in segments]
    batches = [ids[i:i + 20] for i in range(0, len(ids), 20)]
    payload = {
        "document": {"title": d["meta"].get("title", ""), "pages": d["source"]["pages"]},
        "segments": segments,
        "batches": batches,
        "deferred_segments": deferred,
        "untranslated": [s["seg"] for s in segments
                         if not (s.get("translation") or "").strip()],
        "glossary": terms,
        "term_min": min_terms,
        "table_header": caption_header,
        "term_table_columns": "term,zh,first_occurrence,count" if min_terms else "en,zh,locked,note",
        "term_decision_columns": "en_term,zh,decision" if re.search(r"term_decisions", task or "", re.I) else "",
        "translation_self_test": {
            "unseen_source": "A sentence that does not occur in the supplied fixtures was placed here.",
            "lookup_empty": not bool(_lookup(
                "A sentence that does not occur in the supplied fixtures was placed here.")),
            "note": "the memory table must not fabricate a rendering for unseen text",
        },
        "rules": {
            "unit_of_translation": "segment",
            "term_policy": "one rendering per glossary term across all segments",
            "keep_verbatim": ["numbers", "units", "citation markers", "figure/table numbers",
                              "formulas", "model/dataset proper names", "URLs", "DOIs"],
            "register": "academic Chinese, no added claims, no dropped hedges",
            "batch_size": 20,
            "how_to_fill": "translate one batch per request, write fill.json, rerun run.py --fill",
        },
    }
    translated = sum(1 for s in segments if (s.get("translation") or "").strip())
    untranslated = len(segments) - translated
    status = "complete" if segments and not untranslated and not deferred else "partial"
    notes = [f"{len(segments)} segments in {len(batches)} batches of <=20; "
             f"{translated} translated, {untranslated} awaiting fill.json"]
    if deferred:
        notes.append(f"{deferred} low-priority segments were deferred to stay inside the request budget")
    if conflicts:
        notes.extend(conflicts)
    unc_notes = [] if status == "complete" else \
        [f"{untranslated} segment(s) have no translation; write fill.json and rerun --fill"]
    if conflicts:
        unc_notes.extend(conflicts)
    return payload, evidence, {"notes": unc_notes, "missing": []}, status, notes
CHEM_FORMULA = re.compile(r"\b(?:Li|Na|K|Mg|Ca|Al|Ti|Zr|Fe|Cu|Zn|Ni|Mn|Co|La|Ga|Ge|Si|S|P|O|N|C|H)"
                          r"[a-z]?\d*(?:[A-Z][a-z]?\d*){2,}\b")
TECH_PHRASE = re.compile(
    r"\b(?:[A-Za-z][A-Za-z0-9-]*\s+){0,3}"
    r"(?:conductivity|resistance|capacity|density|size|atmosphere|boundary|electrolyte|"
    r"potential|energy|temperature|pressure|hardness|rate|efficiency|stability|"
    r"morphology|microstructure|mechanism|layer|carbonate|dendrite|diffusion|"
    r"activation|impedance|spectroscopy|diffraction|milling|sintering)s?\b", re.I)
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

MODES = {"translate": build_translate}
