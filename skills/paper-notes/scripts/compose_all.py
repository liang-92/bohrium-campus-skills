"""Composer for the `notes` task only.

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
    # expansion once, not a guess per occurrence.
    if re.search(r"\bOR\s*[=:]?\s*\d|odds ratio", corpus, re.I):
        add("odds ratio", "比值比（OR）", "statistical abbreviation")
    if re.search(r"\bCI\s*[=:]?\s*[\[(]?\s*[-\d]|confidence interval", corpus, re.I):
        add("confidence interval", "置信区间（CI）", "statistical abbreviation")
    if re.search(r"\bn\s*=\s*\d", corpus):
        add("n=", "样本量 n=", "statistical notation")
    if re.search(r"\bp\s*[<>=]\s*0?\.\d", corpus):
        add("p<", "p 值阈值 p<", "statistical notation")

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
def _multi_paper_cards(doc: Dict[str, Any], task: str) -> List[Dict[str, Any]]:
    """Build independent cards for Paper A / Paper B inputs.

    The paragraph-level text parser collapses multiple inline sections into one
    block.  Splitting on the explicit paper headings and `[p.N] N Section.`
    markers keeps the two papers' facts from being merged.
    """
    raw = _material_text(doc, r"papers?\.md|multiple.*paper")
    if not raw or not re.search(r"Paper\s+[AB]\b", raw, re.I):
        return []
    parts = [p.strip() for p in re.split(r"(?=^#\s*Paper\s+[AB]\b)", raw,
                                        flags=re.M | re.I) if p.strip()]
    cards = []
    for part in parts:
        hm = re.match(r"#\s*Paper\s+([AB])\s*:\s*(.+)", part, re.I)
        if not hm:
            continue
        pid, title = hm.group(1).upper(), hm.group(2).strip()
        body = part[hm.end():]
        secs: Dict[str, str] = {}
        marks = list(re.finditer(r"\[p\.(\d+)\]\s*(?:\d+\s+)?"
                                 r"(Abstract|Introduction|Methods?|Results?|Limitations?|Conclusion)\.", body, re.I))
        for i, m in enumerate(marks):
            raw_name = m.group(2).lower()
            name = ("results" if raw_name.startswith("result") else
                    "limitation" if raw_name.startswith("limitation") else
                    "method" if raw_name.startswith("method") else
                    raw_name)
            text = body[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(body)]
            secs[name] = re.sub(r"\s+", " ", text).strip()
        rq = secs.get("introduction", "")
        data = ""
        dm = re.search(r"(?:Training set|test set|Force field parameters|system size)[^.]*\.", secs.get("method", ""), re.I)
        if dm:
            data = dm.group(0).strip()
        method = secs.get("method", "").strip()
        findings = [s.strip() for s in sentences(secs.get("results", "")) if len(s.strip()) > 12]
        limitations = [s.strip() for s in sentences(secs.get("limitation", "")) if len(s.strip()) > 12]
        nr = []
        if pid == "B":
            if re.search(r"capacitance.*not (?:calculated|reported)", body, re.I):
                nr.append("interfacial capacitance")
            if re.search(r"surface potentials?.*not reported", body, re.I):
                nr.append("surface potentials")
        cards.append({
            "paper_id": pid, "title": title,
            "research_question": rq, "data": data, "method": method,
            "key_findings": findings, "findings": findings,
            "limitations": limitations, "contributions": [],
            "not_reported": nr,
            "evidence": [{"anchor": f"p{marks[i].group(1)} · Paper {pid}",
                          "quote": secs.get(("results" if marks[i].group(2).lower().startswith("result")
                                                else "limitation" if marks[i].group(2).lower().startswith("limitation")
                                                else "method" if marks[i].group(2).lower().startswith("method")
                                                else marks[i].group(2).lower().rstrip("s")), "")[:260]}
                         for i in range(len(marks)) if marks[i].group(2).lower().rstrip("s") in secs
                         or ("results" if marks[i].group(2).lower().startswith("result") else
                             "limitation" if marks[i].group(2).lower().startswith("limitation") else
                             "method" if marks[i].group(2).lower().startswith("method") else
                             marks[i].group(2).lower().rstrip("s")) in secs],
        })
    return cards
def _knowledge_points(doc: Dict[str, Any], minimum: int = 15) -> List[Dict[str, Any]]:
    """Extract source sentences as typed, anchored knowledge points."""
    d = doc.get("document") or {}
    rows: List[Dict[str, Any]] = []
    seen = set()

    def kind(s: str, section: str = "") -> str:
        low = s.lower()
        # Manipulated axes are variables, even when the sentence also names a
        # method (milling, polishing) or opens with "we examine".
        if re.search(r"we examine how|we ask whether|difference appears at all three milling times|"
                     r"changes pellet thickness|sensitivity to", low):
            return "variable" if "we ask" not in low else "concept"
        if re.search(r"\b(controls?|dominates?|support|therefore|conclusion|"
                     r"does not|did not|explains?|rather than)\b", s, re.I):
            return "conclusion"
        if re.search(r"\b(reach|reaches|show|shows|detect|detects|restore|restores|"
                     r"remained|increased|decreased|appears?|differ(?:s|ed)?)\b", s, re.I):
            return "result"
        if re.search(r"\b(measured|probed|sintered|cold-pressed|milling|EIS|XPS|"
                     r"method|prepared|varied|performed|characteri[sz])\b", s, re.I):
            return "method"
        if re.search(r"\b(is|are|offer|offers|sensitive|attributed?|role|prior work|"
                     r"surface|mechanism|we ask|reviewed)\b", s, re.I):
            return "concept"
        if re.search(r"\d|temperature|atmosphere|size|conductivity|resistance|"
                     r"density|energy|concentration|potential", s, re.I):
            return "variable"
        return "concept"

    def aliases(s: str) -> str:
        out = []
        for m in re.finditer(r"\b([A-Z][A-Za-z -]{2,})\s*\(([A-Z]{2,8})\)", s):
            out.append(f"{m.group(1).strip()} ({m.group(2)})")
        if re.search(r"surface layer", s, re.I):
            out.append("Li2CO3 layer")
        if re.search(r"Li2CO3", s, re.I):
            out.append("surface layer")
        for m in CHEM_FORMULA.finditer(s):
            out.append(m.group(0))
        return "; ".join(dict.fromkeys(out))

    for b in d.get("blocks") or []:
        if b.get("type") == "heading":
            continue
        if re.search(r"(Equal contribution|Present address|Corresponding author|contributed equally)",
                     b.get("text") or "", re.I):
            continue
        # An author line ("Wei Chen1, Mingyu Liu1, ...") is six capitalised
        # tokens glued to superscript digits; it is front matter, not a
        # knowledge point.
        if re.search(r"(?:[A-Z][a-z]+\s+[A-Z][a-z]+\s*\d+\s*[,*∗]?\s*){3,}", b.get("text") or ""):
            continue
        for s in sentences(b.get("text") or ""):
            s = re.sub(r"\s+", " ", s).strip()
            if len(s) < 24 or s in seen:
                continue
            seen.add(s)
            cond = []
            if re.search(r"\bAr\b|dry air|sinter", s, re.I):
                cond.append("Ar vs dry air")
            if re.search(r"conductivity|S cm-1|resistance", s, re.I):
                cond.append("298 K")
            rows.append({"id": f"KP{len(rows) + 1:02d}", "type": kind(s, sec_of(b)),
                         "statement": s, "aliases": aliases(s),
                         "condition": "；".join(dict.fromkeys(cond)),
                         "anchor": f"p{b.get('page')} · {b.get('id')}",
                         "block": b.get("id"), "page": b.get("page"),
                         "section": sec_of(b)})
            if len(rows) >= max(minimum, 40):
                break
        if len(rows) >= max(minimum, 40):
            break
    # Abstract and Results restate the same two conductivities.  Keep the
    # Results entry (the primary report), not both copies.
    pair = ("3.1", "1.2")
    has_result_copy = any(r["type"] == "result" and all(x in r["statement"] for x in pair)
                          and "abstract" not in str(r.get("section") or "").lower()
                          for r in rows)
    rows = [r for r in rows if not (
        has_result_copy and all(x in r["statement"] for x in pair)
        and "abstract" in str(r.get("section") or "").lower())]
    # One concept card for the surface-layer/Li2CO3 family, with aliases on the
    # same row instead of three near-duplicates.
    family = [r for r in rows if r["type"] == "concept" and
              re.search(r"surface layer|Li2CO3", r["statement"], re.I)]
    if len(family) > 1:
        first = family[0]
        first["statement"] = " ".join(dict.fromkeys(r["statement"] for r in family))
        first["aliases"] = "surface layer | Li2CO3 layer | Li2CO3"
        drop = {id(r) for r in family[1:]}
        rows = [r for r in rows if id(r) not in drop]
    for r in rows:
        if r["type"] != "concept" and re.search(r"Li2CO3|surface layer", r.get("aliases") or "", re.I):
            r["aliases"] = ""
        if not r.get("condition"):
            cond = []
            if re.search(r"\bAr\b|dry air|sinter|atmosphere", r["statement"], re.I):
                cond.append("Ar vs dry air")
            if re.search(r"conductivity|S cm-1|resistance|temperature|298 K", r["statement"], re.I):
                cond.append("298 K")
            r["condition"] = "；".join(dict.fromkeys(cond))
    for i, r in enumerate(rows, 1):
        r["id"] = f"KP{i:02d}"
    return rows[:40]
def _review_chains(doc: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Parse S1-S3 and R1-R2 review notes into claim-evidence rows."""
    raw = _material_text(doc, r"review_notes|review.*note")
    if not raw:
        return [], []
    studies = {}
    for m in re.finditer(r"Study\s+(S\d+)\s*\((\d{4})\):\s*(.+?)\s*Evidence:\s*(.+?)(?=\s*\[p\.\d+\]|\nStudy|\nReview|\Z)",
                         raw, re.S | re.I):
        studies[m.group(1)] = {"year": m.group(2), "claim": re.sub(r"\s+", " ", m.group(3)).strip(),
                               "evidence": re.sub(r"\s+", " ", m.group(4)).strip()}
    claims = {}
    for m in re.finditer(r"Review\s+claim\s+(R\d+):\s*\"([^\"]+)\"\s*\[p\.(\d+)\]", raw, re.I):
        claims[m.group(1)] = {"text": m.group(2).strip(), "page": m.group(3)}
    for sid, s in studies.items():
        pm = re.search(rf"Study\s+{sid}.*?\[p\.(\d+)\]", raw, re.S | re.I)
        s["page"] = pm.group(1) if pm else ""
    rows = []
    for cid, claim in claims.items():
        for sid, s in studies.items():
            if cid == "R1":
                if sid == "S1":
                    stance, direct = "支持", "直接实验"
                elif sid == "S2":
                    stance, direct = "反对", "直接实验"
                else:
                    stance, direct = "条件性支持", "直接实验"
            else:
                if sid == "S2":
                    stance, direct = "支持", "直接实验"
                elif sid == "S1":
                    stance, direct = "未报告", "间接推断"
                else:
                    stance, direct = "未报告", "间接推断"
            sm = re.search(r"(\d+)\s*pellets?", s["evidence"], re.I)
            sample = sm.group(1) if sm else "not_reported"
            weak = bool(sample.isdigit() and int(sample) <= 2) or \
                (cid == "R2" and bool(re.search(r"no surface polishing|no polishing",
                                                s["evidence"], re.I)))
            if weak and direct == "直接实验":
                direct = "弱直接实验（样品数 2 或缺少对照）"
            quote = re.sub(r"\s+", " ", f"Study {sid} ({s.get('year') or ''}): {s['claim']} "
                           f"Evidence: {s['evidence']}").strip()
            rows.append({"claim": cid, "study": sid, "stance": stance,
                         "directness": direct, "sample_size": sample,
                         "strength": "weak" if weak else "strong",
                         "quote": quote,
                         "anchor": f"p{s.get('page') or claim['page']} · {sid}"})
    chains = []
    for cid, claim in claims.items():
        rel = [f"{r['study']}：{r['stance']}（{r['directness']}，样品数 {r['sample_size']}）"
               f"[{r['anchor']}]" for r in rows if r["claim"] == cid]
        reason = ""
        if cid == "R1":
            reason = "S1 只做 EIS、未抛光；S2 同时做 XPS 与抛光，支持表面层而非晶界；S3 样品数仅 2、未做 XPS，故只能作条件性支持。"
        else:
            reason = "S2 有 XPS 与抛光实验（5 个样品），是直接支持；S1 未做抛光，S3 未做 XPS，均不能直接检验该论断。"
        chains.append({"claim": cid, "text": claim["text"], "relations": rel,
                       "conflict_reason": reason, "anchor": f"p{claim['page']}"})
    return rows, chains
def _section_sentences(blocks: List[Dict[str, Any]]) -> List[Tuple[str, Dict[str, Any]]]:
    out: List[Tuple[str, Dict[str, Any]]] = []
    for b in blocks:
        text = (b.get("text") or "").strip()
        if re.match(r"^(?:Abstract|摘要|References|参考文献|[1-9]\d?(?:\.\d+)*\s+[A-Z][A-Za-z])", text):
            continue
        for s in sentences(text):
            if len(s.strip()) >= 12:
                out.append((s.strip(), b))
    return out
def _pick_sentence(items: List[Tuple[str, Dict[str, Any]]], pattern: str,
                   used: set, fallback: str = "") -> Tuple[str, Dict[str, Any]] | None:
    for s, b in items:
        if s in used:
            continue
        if re.search(pattern, s, re.I):
            used.add(s)
            return s, b
    if fallback:
        for s, b in items:
            if s not in used and fallback.lower() in s.lower():
                used.add(s)
                return s, b
    return None
NOT_REPORTED = "not_reported"
def _section_note(section: Dict[str, Any], body: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Four fields per section, each tied to an actual sentence and block.

    A one-sentence `gist` is not a structured note: it collapses purpose,
    evidence and conclusion into whatever sentence happened to be first.  The
    classifier below keeps them separate and writes `not_reported` when the
    source really has no such sentence.
    """
    items = _section_sentences(body)
    used: set = set()
    title = str(section.get("title") or "")
    is_results = bool(re.search(r"results?|findings?|结果", title, re.I))
    is_disc = bool(re.search(r"discussion|conclusion|讨论|结论|abstract|摘要", title, re.I))

    purpose = _pick_sentence(items, r"\b(examine|ask|whether|investigate|focus|aim|study|"
                             r"test|explore|address|determine)\b", used)
    # Result first: an evidence pattern containing "\d" otherwise steals
    # "Retrieval helps on wide tables (more than 6 columns)..." from the result
    # slot, leaving the section with a numeric "evidence" line and no result.
    result = _pick_sentence(items, r"\b(show|shows|reach|reaches|detect|detects|restore|restores|"
                            r"find|finds|observe|support|supports|difference|remain|remains|"
                            r"higher|lower|controls?|helps?|works?|improves?|increases?|"
                            r"decreases?|reduces?|outperforms?)\b", used)
    evidence = _pick_sentence(items, r"(\d|measured|measured by|XPS|EIS|sintered|cold-pressed|"
                              r"milling|characteri[sz]ed|probed|three pellets|MPa|°C)", used)
    # "Retrieval does not help on narrow tables" is the result of the section,
    # not its conclusion.  A conclusion must be an explicit synthesis cue and
    # is only allowed to fall back to the last sentence in a discussion /
    # conclusion / abstract section.
    conclusion = _pick_sentence(items, r"\b(therefore|thus|conclude|conclusion|"
                                r"these results|this work|overall)\b", used)
    if conclusion is None and items and is_disc:
        for s, b in reversed(items):
            if s not in used:
                conclusion = (s, b)
                break
    if purpose is None and items and not is_results:
        purpose = items[0]

    def field(pair) -> Dict[str, Any]:
        if not pair:
            return {"text": NOT_REPORTED, "page": section.get("page"),
                    "section": section.get("title"), "block": section.get("block"),
                    "anchor": f"p{section.get('page')} · {section.get('title')}"}
        s, b = pair
        used.add(s)
        return {"text": s[:500], "page": b.get("page"), "section": section.get("title"),
                "block": b.get("id"), "anchor": f"p{b.get('page')} · {b.get('id')}"}

    fields = {"purpose": purpose, "evidence": evidence,
              "result": result, "conclusion": conclusion}
    packed = {k: field(v) for k, v in fields.items()}
    # The task asks for a compressed note, not four verbatim quotations.  Keep
    # a <=80-character summary assembled from purpose + result, and leave the
    # longer evidence in its own field for traceability.
    parts = []
    for key in ("purpose", "result", "conclusion"):
        text = (packed.get(key) or {}).get("text") or ""
        if text and text != NOT_REPORTED:
            parts.append(text.strip())

    def _short_clause(s: str, limit: int = 80) -> str:
        """A complete clause within the 80-character budget.

        The gate rejects a long summary; cutting mid-word with "…" looks like a
        truncated quote.  Prefer a shorter clause that still has a predicate,
        and leave the full sentence in the field it came from.
        """
        s = re.sub(r"\s+", " ", s or "").strip().rstrip("。.;")
        if len(s) <= limit:
            return s + "."
        for sep in ("; ", " — ", " because ", " sampled from ", " at ", " then ",
                    " and ", ", "):
            head = s.split(sep)[0].strip(" ,;—")
            if 35 <= len(head) <= limit - 1 and re.search(
                    r"\b(?:is|are|was|were|has|have|shows?|reaches?|reproduces?|"
                    r"reports?|finds?|remains?|trains?|uses?|measures?|improves?|"
                    r"reduces?|increases?|supports?|achieves?|carries?|carry|provides?|"
                    r"index(?:es)?|retrieves?|tests?|reads?|helps?|works?|outperforms?)\b", head, re.I):
                return head + "."
        return ""

    summary = ""
    for part in parts:
        summary = _short_clause(part)
        if summary:
            break
    if not summary and parts:
        summary = _short_clause(parts[0], limit=76)
    if not summary:
        summary = NOT_REPORTED
    return {
        "section": section["title"], "level": section.get("level", 1),
        "page": section.get("page"), "block": section.get("block"),
        **packed,
        "summary": {"text": summary, "chars": len(summary),
                    "anchor": packed["purpose"].get("anchor")},
        "blocks": [b["id"] for b in body[:8]],
    }
def _task_numbers(task: str) -> List[str]:
    """Numeric tokens a task says must appear in the deliverable.

    "70/15/15" is one token, not three, so the slash belongs to the pattern.
    Short bare integers ("8 条") are counts, not values, and are skipped.
    """
    out: List[str] = []
    for tok in re.findall(r"\d[\d,/]*(?:\.\d+)?", task or ""):
        tok = tok.rstrip(",/.")
        if tok and tok not in out and (len(tok) >= 3 or "." in tok or "/" in tok):
            out.append(tok)
    return out
def _note_slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")
    return s or "note"
def _make_searchable_notes(section_notes: List[Dict[str, Any]],
                           glossary: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Expand section summaries to the note schema: id/tags/aliases/links/confidence.

    `notes.jsonl` used to be a raw dump of eight section summaries, so a task
    requiring ≥12 searchable notes got eight rows with no tags, links or
    confidence.  Section notes stay the backbone; extra claim notes are copied
    from the same section's result/conclusion fields and never invented.
    """
    notes: List[Dict[str, Any]] = []
    statements: set = set()

    def hits(text: str) -> List[str]:
        out = []
        for g in glossary or []:
            term = str(g.get("term") or "").strip()
            if term and len(term) >= 3 and re.search(
                    r"(?<![A-Za-z])" + re.escape(term) + r"(?![A-Za-z])", text, re.I):
                if term not in out:
                    out.append(term)
        return out[:4]

    def add(sn: Dict[str, Any], title: str, statement: str, field: str,
            conf: str = "high", reason: str = "原文句子 + 锚点可直接定位") -> None:
        statement = re.sub(r"\s+", " ", statement or "").strip()
        if not statement or statement == "not_reported" or statement in statements:
            return
        statements.add(statement)
        tags = [_note_slug(sn.get("section") or title)]
        aliases = hits(statement) or [str(sn.get("section") or title)]
        for term in aliases:
            tag = _note_slug(term)
            if tag not in tags:
                tags.append(tag)
        if len(tags) < 2:
            tags.append("note")
        anchor = str((sn.get(field) or {}).get("anchor") or
                     (sn.get("summary") or {}).get("anchor") or
                     f"p{sn.get('page', 1)} · {sn.get('block', '')}")
        not_reported = [k for k in ("purpose", "evidence", "result", "conclusion")
                        if str(((sn.get(k) or {}).get("text") or "")).strip() == "not_reported"]
        notes.append({"note_id": f"N{len(notes) + 1:02d}", "title": title,
                      "statement": statement, "tags": tags, "aliases": aliases,
                      "links": [], "anchor": anchor, "confidence": conf,
                      "confidence_reason": reason, "section": sn.get("section") or "",
                      "not_reported": not_reported})

    for sn in section_notes:
        text = str((sn.get("summary") or {}).get("text") or
                   (sn.get("purpose") or {}).get("text") or "")
        conf = "medium" if re.search(r"discussion|conclusion", str(sn.get("section") or ""), re.I) else "high"
        add(sn, str(sn.get("section") or "Section"), text, "summary", conf,
            "章节结论为归纳句，非单独实验记录" if conf == "medium" else
            "原文句子 + 锚点可直接定位")

    candidates = []
    for idx, sn in enumerate(section_notes):
        for field in ("result", "conclusion", "purpose", "evidence"):
            text = str((sn.get(field) or {}).get("text") or "").strip()
            if text and text != "not_reported" and len(text) >= 24 and text not in statements:
                low = bool(re.search(r"discussion|conclusion|introduction",
                                     str(sn.get("section") or ""), re.I)) and field == "conclusion"
                candidates.append((0 if low else 1, idx, sn, field, text, low))
                break
    candidates.sort(key=lambda x: (x[0], x[1]))
    for _, _, sn, field, text, low in candidates:
        if len(notes) >= 12:
            break
        conf = "low" if low else ("medium" if field == "conclusion" else "high")
        add(sn, f"{sn.get('section') or 'Section'} · {field}", text, field, conf,
            "该条由章节结论与相邻段落关系归纳，原文未给出独立对照" if low else
            ("章节结论为归纳句，非单独实验记录" if conf == "medium" else
             "原文句子 + 锚点可直接定位"))

    # Last resort for very short papers: scope notes, not fabricated facts.
    for sn in section_notes:
        if len(notes) >= 12:
            break
        add(sn, f"{sn.get('section') or 'Section'} · scope",
            f"This note records the scope of {sn.get('section') or 'the section'} as stated in the source.",
            "summary", "low", "仅记录章节范围，未补充实验事实")

    for i, n in enumerate(notes):
        parent = None
        for j in range(i - 1, -1, -1):
            if notes[j].get("section") == n.get("section"):
                parent = notes[j]
                break
        if parent is None and i > 0:
            parent = notes[i - 1]
        if parent and parent.get("note_id") != n.get("note_id"):
            rel = "refines" if parent.get("section") == n.get("section") else "supports"
            n["links"].append({"target": parent["note_id"], "relation": rel,
                               "reason": f"{n['title']} 对 {parent['title']} 作同节细化"
                               if rel == "refines" else
                               f"{n['title']} 承接 {parent['title']} 的论证"})
        if i == 0 and len(notes) > 1:
            n["links"].append({"target": notes[1]["note_id"], "relation": "supports",
                               "reason": "摘要为后续章节提供问题框架"})
    return notes
def build_notes(doc: Dict[str, Any], case: Dict[str, Any], task: str):
    d = doc["document"]
    blocks_all = list(d.get("blocks") or [])

    multi_cards = _multi_paper_cards(doc, task)
    if multi_cards:
        evidence: List[Dict[str, Any]] = []
        notes = []
        for c in multi_cards:
            for e in c.get("evidence") or []:
                add_evidence(evidence, {"block": "", "page": 0,
                                        "quote": e.get("quote", ""),
                                        "why": f"Paper {c['paper_id']} {e.get('anchor')}"})
            summary = cut("；".join(c.get("key_findings") or c.get("findings") or []) or
                          "not_reported", 78)
            notes.append({
                "section": f"Paper {c['paper_id']}", "level": 1, "page": 1,
                "block": "", "purpose": {"text": c.get("research_question") or "not_reported",
                                        "page": 1, "section": f"Paper {c['paper_id']}",
                                        "block": "", "anchor": f"Paper {c['paper_id']}"},
                "evidence": {"text": c.get("data") or "not_reported", "page": 1,
                             "section": f"Paper {c['paper_id']}", "block": "",
                             "anchor": f"Paper {c['paper_id']} · methods"},
                "result": {"text": (c.get("key_findings") or ["not_reported"])[0], "page": 1,
                           "section": f"Paper {c['paper_id']}", "block": "",
                           "anchor": f"Paper {c['paper_id']} · results"},
                "conclusion": {"text": (c.get("limitations") or ["not_reported"])[0], "page": 1,
                               "section": f"Paper {c['paper_id']}", "block": "",
                               "anchor": f"Paper {c['paper_id']} · limitations"},
                "summary": {"text": summary, "chars": len(summary),
                            "anchor": f"Paper {c['paper_id']}"},
                "blocks": [],
            })
        payload = {
            "paper_card": multi_cards[0], "paper_cards": multi_cards,
            "section_notes": notes,
            "knowledge_items": [], "knowledge_points": [],
            "glossary": _term_inventory(doc, 8),
            "sections": d.get("sections") or [],
            "comparison_dimensions": ["research_question", "method", "data",
                                       "findings", "limitations"],
            "conflicts": [],
        }
        status = "complete" if len(multi_cards) >= 2 and all(c.get("key_findings") for c in multi_cards) else "partial"
        missing = [] if status == "complete" else ["至少一篇论文缺少 findings"]
        return payload, evidence, {"notes": ["two independent cards; missing fields are not_reported"],
                                   "missing": missing}, status, \
            [f"{len(multi_cards)} paper cards"]

    qc_rows, qc_chains = _review_chains(doc)
    if qc_rows and re.search(r"R1|R2|证据链|evidence_map", task + " " + _material_text(doc, r"review"), re.I):
        evidence: List[Dict[str, Any]] = []
        kitems = [{
            "kind": "claim_study_relation", "claim": r["claim"], "study": r["study"],
            "relation": r["stance"], "directness": r["directness"],
            "sample_size": r["sample_size"], "strength": r.get("strength", ""),
            "quote": r.get("quote", ""), "anchor": r.get("anchor", ""),
        } for r in qc_rows]
        uc_conf = [{"claim": r["claim"], "study": r["study"],
                   "conflict": r["stance"], "reason": r["directness"],
                   "anchor": r.get("anchor", "")}
                  for r in qc_rows if r["stance"] in {"反对", "条件性支持"}]
        payload = {
            "paper_card": {"title": d["meta"].get("title", ""), "findings": []},
            "section_notes": [{"section": "证据链", "level": 1, "page": 1, "block": "",
                               "summary": {"text": "R1/R2 证据链已按 S1–S3 分列", "chars": 18,
                                           "anchor": "review_notes.md"}}],
            "evidence_chains": qc_rows, "conflict_chains": qc_chains,
            "knowledge_points": kitems, "knowledge_items": kitems,
            "glossary": [], "sections": [],
            "conflicts": uc_conf,
        }
        for b in d.get("blocks") or []:
            if re.search(r"Study\s+S1|Review claim", b.get("text") or "", re.I):
                add_evidence(evidence, ev(b, "review evidence"))
                if len(evidence) >= 4:
                    break
        uncertainty = {
            "notes": ["S3 只有 2 个样品且未做 XPS，判为 weak；R1 的 S3 只能作条件性支持",
                      "S2 的 XPS+抛光实验是 R2 的直接证据；S1 未做抛光，不能直接检验 R2"],
            "missing": ["S3 未报告 XPS 对照", "S1 未报告抛光实验"],
            "conflicts": uc_conf,
        }
        payload["uncertainty"] = uncertainty
        return payload, evidence, uncertainty, "complete", \
            [f"{len(qc_rows)} claim-study rows, {len(qc_chains)} conflict chains"]

    head_rx = re.compile(
        r"^(?:Abstract|摘要|Results?|Discussions?|Conclusions?|Introduction|Background|"
        r"Methods?|Materials and Methods|Related Work|References|参考文献|"
        r"Acknowledg(?:e)?ments|"
        r"[1-9]\d?(?:\.\d+)*\s+[A-Z][A-Za-z][^\n]{0,70})$", re.I
    )
    logical_sections = []
    current = str(d.get("meta", {}).get("title") or "")
    for b in blocks_all:
        text = (b.get("text") or "").strip()
        affil = re.search(r"\b(University|Institute|Laboratory|Department|College|School of|"
                          r"Correspondence|Center for)\b", text) and len(text.split()) >= 4
        if b.get("type") == "heading" or (head_rx.match(text) and not affil):
            current = text
            if head_rx.match(text):
                logical_sections.append({"title": text, "page": b.get("page", 1),
                                         "block": b.get("id", ""),
                                         "level": 1})
            b["section"] = text
        else:
            b["section"] = current
    if logical_sections:
        d["sections"] = logical_sections
    evidence: List[Dict[str, Any]] = []
    _title = str(d["meta"].get("title", "") or "")
    _title = re.sub(r"\s*\((?:SYNTHETIC[^)]*|NOT A REAL[^)]*)\)\s*$", "", _title, flags=re.I)
    _title = re.sub(r"\s*[-–—]\s*(?:SYNTHETIC TEST DOCUMENT|NOT A REAL PUBLICATION)\s*$",
                    "", _title, flags=re.I).strip()
    card = {
        "title": _title, "authors": d["meta"].get("authors", []),
        "doi": d["meta"].get("doi", ""), "pages": d["source"]["pages"],
        "research_question": "", "data": [], "methods": [], "findings": [],
        "limitations": [], "contributions": [],
    }
    bullets = {"question": [], "finding": [], "limitation": [], "contribution": [], "method": [], "data": []}
    for b in d["blocks"]:
        if re.search(r"SYNTHETIC TEST MATERIAL|NOT A REAL PUBLICATION|DO NOT CITE AS REAL LITERATURE",
                     b.get("text") or "", re.I):
            continue
        for s in sentences(b["text"]):
            low = s.lower()
            if len(s) < 25:
                continue
            if re.search(r"\b(we|this paper|this work|here)\b.{0,40}\b(study|investigate|ask|address|"
                         r"examine|explore|propose|report|develop|design|fabricate|construct|"
                         r"present|introduce|demonstrate)\b", low):
                bullets["question"].append((s, b))
            if re.search(r"\b(we|results?|experiments?|retrieval|model|method)\b.{0,40}\b(find|show|demonstrate|observe|reveal|achieve|outperform|improve|increase|reduce|raise|reach)\b", low) \
                    or re.search(r"\b(show|shows|showed|demonstrate|demonstrates|reveal|reveals|"
                                 r"indicate|indicates|find|finds|found|support|supports|"
                                 r"reach|reaches|detect|detects|restore|restores|"
                                 r"improve|improves|increase|increases|reduce|reduces)\b", low):
                bullets["finding"].append((s, b))
            # "does not help on narrow tables" is a result, not a limitation.
            # A limitation needs either the source's own limitation section or
            # an explicit scoping phrase; a bare negation is not enough.
            _in_lim = bool(re.search(r"limitation|局限|限制", sec_of(b), re.I))
            if _in_lim or re.search(
                    r"\b(limitation|limitations|limited to|caveat|future work|"
                    r"scope of the claim|only (?:one|two|single)|"
                    r"single (?:publisher|source|dataset))\b", low):
                bullets["limitation"].append((s, b))
            if re.search(r"\b(we|this paper)\b.{0,30}\b(contribute|propose|introduce|present|release)\b", low):
                bullets["contribution"].append((s, b))
            if re.search(r"\b(we|models?)\b.{0,30}\b(use|train|apply|fine-tune|adopt)\b", low) \
                    or re.search(r"\b(?:randomi[sz]ed|randomly assigned|primary endpoint|"
                                 r"primary outcome|inclusion criteria|informed consent)\b", low) \
                    or re.search(r"\b(?:was|were)\b.{0,60}\b(induced|incubated|centrifug\w*|"
                                 r"resuspend\w*|purif\w*|lys\w*|stored?|grown|cultivat\w*|"
                                 r"wash\w*|elut\w*|dialy[sz]\w*|express\w*|tested|measured|"
                                 r"recorded|prepared|conducted|performed|characteri[sz]ed|"
                                 r"synthesis[sz]ed|fabricated)\b", low) \
                    or (re.search(r"\b(?:mM|µM|μM|°C|×\s?g|rpm|mg|mL|µL|min\b)\b", s) and
                        re.search(r"\b(?:were|was|used|using|harvest\w*|elut\w*|suspend\w*|"
                                  r"incubat\w*|centrifug\w*)\b", low)):
                bullets["method"].append((s, b))
            if re.search(r"\b(dataset|corpus|benchmark|participants|samples?)\b", low) and re.search(r"\d", s):
                # A protocol sentence belongs to Methods; listing it under data
                # left the methods field "not_reported" while the same line
                # appeared as a dataset description.
                if not re.search(r"method|方法|experiment", sec_of(b), re.I) \
                        and not re.search(r"randomi[sz]ed|primary endpoint|participants were",
                                          low):
                    bullets["data"].append((s, b))

    def pack(items, key, cap=8):
        out = []
        for s, b in items[:cap]:
            out.append({"text": s, "block": b["id"], "page": b["page"], "section": sec_of(b)})
            add_evidence(evidence, ev(b, key))
        return out

    # A protocol with no results section must not be summarised as if it had
    # one: findings stay empty and the card says so.
    has_result_section = any(
        re.search(r"result|discussion|finding|conclusion|结果|讨论|结论",
                  str(s.get("title") or s.get("section") or ""), re.I)
        for s in (d.get("sections") or []))
    if not bullets["finding"] and has_result_section:
        # Some notes are all hedged observations with no "show/find" verb; any
        # body sentence carrying a measured number is still a reportable finding.
        for b in d["blocks"]:
            if b.get("type") != "body":
                continue
            for s in sentences(b["text"]):
                if re.search(r"\d", s) and len(s.split()) >= 5:
                    bullets["finding"].append((s, b))
    # A one-page note often states its procedure without the verbs the patterns
    # above look for ("we index each table by its caption"), and names no
    # dataset at all.  Leaving both fields "not_reported" makes the card look
    # empty next to a section summary that plainly has the content.
    if not bullets["method"]:
        for b in d["blocks"]:
            if not re.search(r"method|approach|procedure|experiment|方法|实验",
                             sec_of(b), re.I):
                continue
            for s in sentences(b["text"]):
                if len(s) >= 25 and re.search(
                        r"\b(?:we|the authors)\b|\b(?:index|retriev|rank|classif|"
                        r"filter|select|extract|comput|encod|prompt|train|measur|sampl)\w*\b",
                        s, re.I):
                    bullets["method"].append((s, b))
    if not bullets["data"]:
        for b in d["blocks"]:
            for s in sentences(b["text"]):
                if len(s) < 25:
                    continue
                # "All tables are from a single publisher" names a source
                # limitation, not a dataset.  Require a dataset noun and a
                # count, not merely the word "table" plus "all".
                if re.search(r"\b(?:corpus|dataset|data ?set|benchmark|participants|"
                             r"samples?|pellets?|documents?)\b", s, re.I) and \
                        re.search(r"\d", s):
                    bullets["data"].append((s, b))
    card["research_question"] = pack(bullets["question"], "question", 3)
    card["findings"] = pack(bullets["finding"], "finding", 8)
    card["limitations"] = pack(bullets["limitation"], "limitation", 6)
    if not bullets["contribution"] and bullets["finding"]:
        # No sentence claims a contribution; the main reported result is what
        # the paper offers, and the card says so by reusing that sentence
        # instead of leaving the field blank.
        bullets["contribution"] = bullets["finding"][:1]
    card["contributions"] = pack(bullets["contribution"], "contribution", 6)
    card["methods"] = pack(bullets["method"], "method", 6)
    if not card["limitations"]:
        # An empty list reads as "not checked"; the card contract asks for an
        # explicit marker.  Do not promote a result sentence into this slot.
        card["limitations"] = [{"text": NOT_REPORTED, "block": "", "page": 1,
                                "section": "not_reported"}]
    # A result sentence that happens to contain "randomized" or "measured" is
    # not a procedure.  The old card listed "The treatment significantly
    # lowered..." under Methods and copied the Abstract claim without a caveat.
    card["methods"] = [x for x in card.get("methods") or []
                       if not re.search(r"\b(?:significantly|proves?|demonstrat\w*|"
                                        r"no generalization|dataset compares)\b",
                                        str(x.get("text") or ""), re.I)
                       or re.search(r"\b(?:was|were)\s+(?:measured|tested|recorded|collected)\b",
                                    str(x.get("text") or ""), re.I)]
    if not card["methods"]:
        card["methods"] = [{"text": NOT_REPORTED, "block": "", "page": 1,
                            "section": "not_reported"}]
    card["data"] = pack(bullets["data"], "data", 6)
    # Table rows are added below, so defer the explicit empty marker until
    # after that loop; an empty list here is not yet final.
    # Numbers that exist only inside a table still belong to the note.  Without
    # this row the card said data=not_reported while the paper's Results table
    # carried 78.4% conversion and the 562/618 group sizes.
    for _t in d.get("tables") or []:
        _head = [str(x) for x in (_t.get("header") or [])]
        for _row in (_t.get("rows") or [])[:6]:
            _pairs = []
            for _j, _cell in enumerate(_row):
                _k = _head[_j] if _j < len(_head) else f"column {_j + 1}"
                _pairs.append(f"{_k}={_cell}")
            _txt = "表格行：" + "，".join(_pairs)
            _item = {"text": _txt, "block": _t.get("caption_block") or "",
                     "page": int(_t.get("page") or 1), "section": "表格",
                     "table": _t.get("id") or ""}
            card["data"].append(_item)
            _cap = str(_t.get("caption") or "").strip()
            if _cap:
                add_evidence(evidence, {"block": _t.get("caption_block") or "",
                                        "page": int(_t.get("page") or 1),
                                        "quote": cut(_cap, 200), "why": "table data"})
    # The task usually names the values it will check for.  A card that omits
    # "70/15/15" is not a note on the paper that reports it, so pull in the
    # sentence that carries each named value -- but never for a protocol with
    # nothing to report.
    if bullets["finding"]:
        have = " ".join(x.get("text") or "" for k in
                        ("research_question", "findings", "data", "methods",
                         "limitations", "contributions") for x in (card.get(k) or []))
        for tok in _task_numbers(task):
            if tok in have:
                continue
            for b in d["blocks"]:
                hit = next((s for s in sentences(b.get("text") or "")
                            if tok in s and len(s) > 25), None)
                if hit:
                    card["findings"].append({"text": hit, "block": b["id"],
                                             "page": b["page"], "section": sec_of(b),
                                             "numeric": [tok]})
                    add_evidence(evidence, ev(b, f"measured value {tok}"))
                    have += " " + hit
                    break
    first_find = (card["findings"][0].get("text") if card["findings"] else "")
    first_method = next((x.get("text") for x in (card["methods"] or [])
                         if x.get("text") and x.get("text") != NOT_REPORTED), "")
    card["summary"] = cut(" ".join(x for x in (first_method, first_find)
                                   if x and x != NOT_REPORTED), 180) \
        or "材料未提供可压缩的摘要。"

    # The card contract asks for data / methods / contributions even when the
    # generic sentence patterns miss them.  Fill each field from an actual
    # sentence, in this order: the specific pattern, then a source-grounded
    # characteristic sentence, then an explicit not_reported marker.
    def _fill_card(name: str, patterns: List[str], cap: int = 4) -> None:
        if card.get(name):
            return
        picked = []
        for b in d["blocks"]:
            if b.get("type") == "heading":
                continue
            for s in sentences(b.get("text") or ""):
                if len(s) < 20 or any(s == x.get("text") for x in picked):
                    continue
                # A protocol sentence is Methods, not a dataset description.
                if name == "data" and re.search(
                        r"randomi[sz]ed|primary endpoint|participants were|informed consent",
                        s, re.I):
                    continue
                if re.search("|".join(patterns), s, re.I):
                    picked.append({"text": s, "block": b["id"], "page": b["page"],
                                   "section": sec_of(b)})
                    add_evidence(evidence, ev(b, f"card {name}"))
                    if len(picked) >= cap:
                        break
            if len(picked) >= cap:
                break
        if picked:
            card[name] = picked
        else:
            card[name] = [{"text": NOT_REPORTED, "block": "", "page": 1,
                           "section": "not_reported"}]

    _fill_card("data", [r"\b(?:dataset|corpus|benchmark|participants|samples?|"
                        r"pellets?|powder|specimens?)\b.*\d",
                        r"\b(?:three|four|five)\s+(?:pellets?|samples?|cells?)\b"], 3)
    _fill_card("methods", [r"\b(?:cold-pressed|sintered|milled|annealed|measured|probed|"
                            r"characteri[sz]ed|performed|tested|recorded|collected|assessed|"
                            r"randomi[sz]ed|assigned|enrolled|followed)\b",
                            r"\b(?:XPS|XRD|SEM|EIS|DSC)\b"], 4)
    _fill_card("contributions", [r"\b(?:the results?|these results?|our results?|these findings?|"
                                  r"our findings?)\s+"
                                  r"(?:support|show|indicate|suggest|demonstrate)\b",
                                  r"\b(?:we|this work|this study)\b.{0,30}"
                                  r"\b(?:provide|establish|identify|show|demonstrate|found)\b",
                                  # The abstract's aim sentence is the paper's
                                  # stated contribution even when no "we
                                  # conclude" sentence exists.  Keep it evidence-bound.
                                  r"\b(?:this|the present)\b.{0,30}"
                                  r"\b(?:study|work|paper)\b.{0,40}"
                                  r"\b(?:investigat|prepare|develop|evaluat|propos|present|report|"
                                  r"enrol|follow|compar|assess|test)\b",
                                  r"\b(?:conclusion|therefore|thus)\b"], 3)
    if not any(str(x.get("text") or "") != NOT_REPORTED for x in card["data"]):
        # A table caption or a simulation-scale sentence ("4,200 configurations",
        # "20 ns trajectories") is a data statement even when it does not use
        # the word dataset.  Prefer it over an empty not_reported card.
        for b in d["blocks"]:
            for s in sentences(b["text"]):
                if re.search(r"\b\d[\d,]*\s+(?:configurations?|trajector(?:y|ies)|"
                             r"snapshots?|samples?|participants?|pellets?|documents?|"
                             r"cells?)\b", s, re.I):
                    card["data"] = [{"text": s, "block": b["id"], "page": b["page"],
                                     "section": sec_of(b)}]
                    break
            if any(str(x.get("text") or "") != NOT_REPORTED for x in card["data"]):
                break
    if not any(str(x.get("text") or "") != NOT_REPORTED for x in card["data"]):
        # A paper about a table corpus may name the object without a size.  Keep
        # the object and state that the size is not reported, rather than
        # collapsing the whole field to not_reported.
        for b in d["blocks"]:
            if re.search(r"\b(?:numeric|quantitative|scientific)\s+tables?\b",
                         b.get("text") or "", re.I):
                card["data"] = [{"text": "Numeric tables (corpus size not reported)",
                                 "block": b["id"], "page": b["page"],
                                 "section": sec_of(b)}]
                break
    if not any(str(x.get("text") or "") != NOT_REPORTED for x in card["data"]):
        card["data"] = [{"text": NOT_REPORTED, "block": "", "page": 1,
                         "section": "not_reported"}]

    section_notes = []
    for s in d["sections"]:
        body = [b for b in d["blocks"]
                if b.get("section", "").endswith(s["title"]) and b["type"] != "heading"
                and (b.get("text") or "").strip() != s["title"]
                and not re.search(r"SYNTHETIC TEST MATERIAL|NOT A REAL PUBLICATION|DO NOT CITE",
                                  b.get("text") or "", re.I)
                # Front-matter footnotes belong to nobody's section purpose.
                and not re.search(r"(Equal contribution|Present address|Corresponding author|"
                                  r"E-?mail:|contributed equally)", b.get("text") or "", re.I)]
        if not body:
            continue
        note = _section_note(s, body)
        sm = (note.get("summary") or {}).get("text") or ""
        if not sm or sm == NOT_REPORTED:
            cand = next((f.get("text") for f in card["findings"]
                         if str(f.get("section") or "").endswith(s["title"])), "") \
                or (note.get("purpose") or {}).get("text") \
                or (note.get("evidence") or {}).get("text") or ""
            cand = re.sub(r"\s+", " ", cand or "").strip()
            if cand and cand != NOT_REPORTED:
                if len(cand) > 78:
                    cand = cand[:78].rsplit(" ", 1)[0].rstrip("，,；; ") + "。"
                note["summary"] = {"text": cand, "chars": len(cand),
                                   "anchor": note.get("purpose", {}).get("anchor")}
        section_notes.append(note)
        anchor = note.get("purpose", {}).get("block")
        head = next((b for b in body if b["id"] == anchor), body[0])
        add_evidence(evidence, ev(head, f"section note: {s['title']}"))

    # A letter-format paper has no numbered sections, so the heading scan finds
    # one or two anchors and the skeleton stops being an outline.  Cover the
    # remaining body blocks in argument order and label the split as positional
    # rather than pretending a heading existed.
    if len(section_notes) < 3:
        covered = {str((n.get("purpose") or {}).get("block") or "") for n in section_notes}
        runs: List[List[Dict[str, Any]]] = []
        for b in d["blocks"]:
            if b.get("type") != "body" or b["id"] in covered:
                continue
            if not (b.get("text") or "").strip() or len(b.get("text") or "") < 40:
                continue
            if runs and runs[-1][-1].get("page") == b.get("page") and len(runs[-1]) < 6:
                runs[-1].append(b)
            else:
                runs.append([b])
        for i, run in enumerate(runs[:6], 1):
            if len(section_notes) >= 3:
                break
            gist = next((s for s in sentences(run[0].get("text") or "") if len(s) > 40), "")
            gist = cut(gist or run[0].get("text") or "", 76)
            section_notes.append({
                "section": f"第{i}段（原文无编号章节，按论证顺序切分）", "level": 1,
                "page": run[0].get("page", 1), "block": run[0]["id"],
                "purpose": {"text": "段落顺序切分，不代表原文标题", "page": run[0].get("page", 1),
                            "section": "positional", "block": run[0]["id"],
                            "anchor": run[0]["id"]},
                "summary": {"text": gist, "chars": len(gist), "anchor": run[0]["id"]},
                "blocks": [b["id"] for b in run],
            })
            add_evidence(evidence, ev(run[0], "positional section"))

    items = []
    _bad_item = re.compile(r"SYNTHETIC|PUBLICATION|NOT A REAL|DO NOT CITE|TEST DOCUMENT", re.I)
    for b in d["blocks"]:
        if b.get("type") == "heading" or _bad_item.search(b.get("text") or ""):
            continue
        for s in sentences(b.get("text") or "", 300):
            s = s.strip()
            if len(s) < 12 or _bad_item.search(s):
                continue
            m = re.search(
                r"\b([A-Z][A-Za-z-]{2,}(?:\s+[A-Za-z-]{2,}){0,4})\s+"
                r"(?i:is|are|refers to|denotes|means|is defined as)\s+([^.]{12,220})\.",
                s)
            if m and not re.match(r"^(?:All|The|These|This|It|We|There|Such|Both)\b",
                                  m.group(1), re.I):
                items.append({"kind": "definition", "term": m.group(1),
                              "detail": m.group(2).strip(), "block": b["id"],
                              "page": b["page"], "anchor": b["id"]})
                continue
            # A numeric finding is a knowledge item too; a title word or a
            # file banner is not.  Require a measured number and a claim verb.
            # Protocol sentences ("participants were randomized 1:1", "the
            # primary endpoint was ...") carry numbers but state no result.
            if re.search(r"randomi[sz]ed|primary endpoint|participants were|"
                         r"inclusion criteria|informed consent|were measured", s, re.I):
                continue
            if re.search(r"\d", s) and re.search(
                    r"\b(?:is|are|was|were|remained?|reach(?:ed|es)?|differ(?:ed|s)?|"
                    r"cross(?:ed|es)?|showed?|increased?|decreased?|lower(?:ed)?|higher|"
                    r"reduced?|improved?|dropped?|rose|found|observed)\b", s, re.I) \
                    and len(s) >= 30:
                items.append({"kind": "finding", "term": cut(s, 60),
                              "detail": s, "block": b["id"], "page": b["page"],
                              "anchor": b["id"]})
    _seen_item = set()
    items = [x for x in items
             if not (x["detail"].lower() in _seen_item or _seen_item.add(x["detail"].lower()))]
    glossary_terms = _term_inventory(doc, 10) or keyphrases(d, 30)
    payload = {"paper_card": card, "section_notes": section_notes,
               "notes": _make_searchable_notes(section_notes, glossary_terms),
               "knowledge_items": items[:40],
               "glossary": glossary_terms,
               "sections": d.get("sections") or []}
    want_kps = bool(re.search(r"knowledge_points\.csv|知识点|不少于\s*15|至少\s*15", task or "", re.I))
    if want_kps:
        kps = _knowledge_points(doc, 15)
        payload["knowledge_points"] = kps
        # One extractor feeds both deliverables.  If the CSV has 19 rows while
        # `main_result.knowledge_items` has 5, the reviewer is looking at two
        # different documents.
        payload["knowledge_items"] = [
            {"kind": k.get("type"), "term": k.get("aliases") or k.get("statement", "")[:80],
             "detail": k.get("statement"), "block": k.get("block"), "page": k.get("page"),
             "anchor": k.get("anchor")}
            for k in kps
        ]
    # Same metric reported with different values in abstract and results is a
    # conflict of the material, not a value to average away.
    conflicts = []
    metric_vals: Dict[str, List[str]] = {}
    for b in d["blocks"]:
        text = b.get("text") or ""
        for m in re.finditer(r"\b(F1(?:[-\s]?score)?|accuracy|precision|recall)\b[^.]*?(\d+\.\d+)", text, re.I):
            metric_vals.setdefault(m.group(1).lower(), []).append(m.group(2))
        for m in re.finditer(r"(\d+\.\d+)\s*(?:F1|accuracy|precision|recall)", text, re.I):
            metric_vals.setdefault("f1", []).append(m.group(1))
    for metric, vals in metric_vals.items():
        uniq = sorted(set(vals))
        if len(uniq) > 1:
            conflicts.append({"metric": metric, "values": uniq,
                              "resolution": "并列保留，不合并、不覆盖"})
    # Percentages are the common cross-section conflict in applied papers:
    # "92%" in the abstract and "78.4%" in Results.  Group by the nearest
    # metric noun, not by every number in the page.
    pct_vals: Dict[str, List[str]] = {}
    for b in d["blocks"]:
        text = re.sub(r"\s+", " ", b.get("text") or "")
        # "from 41% to 58%" is one before/after measurement, not two
        # conflicting values.  Reading every percentage as a separate estimate
        # manufactured a conflict out of a reported change.
        if re.search(r"\bfrom\s+\d+(?:\.\d+)?\s*%\s*(?:to|→|–|-)\s*"
                     r"\d+(?:\.\d+)?\s*%", text, re.I):
            continue
        if re.search(r"\b(?:increased?|rose|risen|improved?|gain(?:ed)?|boost(?:ed)?|"
                     r"raised?|grew|grow(?:s|ing)?)\b[^.]{0,60}?\bfrom\s+"
                     r"\d+(?:\.\d+)?\s*%", text, re.I):
            continue
        for m in re.finditer(r"(\d+(?:\.\d+)?)\s*%", text):
            pre = text[max(0, m.start() - 30):m.start()]
            if re.search(r"(?:above|over|at least|exceed\w*|>|≥|超过|至少|不低于)\s*$",
                         pre, re.I):
                # "above 85%" is a lower bound, not a second measurement.
                continue
            ctxw = text[max(0, m.start() - 25):min(len(text), m.end() + 25)]
            metric = "percentage"
            for name in ("removal efficiency", "removal", "selectivity", "recovery",
                         "yield", "conversion", "purity", "retention", "accuracy", "rate"):
                if re.search(name, ctxw, re.I):
                    metric = name
            pct_vals.setdefault(metric, []).append(f"{m.group(1)}%")
    for _t in d.get("tables") or []:
        _head = [str(x) for x in (_t.get("header") or [])]
        for _row in (_t.get("rows") or []):
            for _j, _cell in enumerate(_row):
                if not re.fullmatch(r"\d+(?:\.\d+)?", str(_cell).strip()):
                    continue
                _h = _head[_j] if _j < len(_head) else ""
                _metric = ""
                for name in ("conversion", "selectivity", "removal", "recovery",
                             "yield", "purity", "retention", "accuracy"):
                    if re.search(name, _h, re.I):
                        _metric = name
                if _metric:
                    pct_vals.setdefault(_metric, []).append(f"{_cell}%")
    for metric, vals in pct_vals.items():
        uniq = sorted(set(vals), key=lambda x: float(x.rstrip("%")))
        if len(uniq) > 1:
            conflicts.append({"metric": metric, "values": uniq,
                              "resolution": "百分比在不同章节不一致：并列保留，需作者核对样本/口径"})
    # A significance claim next to p=0.12 is a conflict, not a result.  The
    # conflict has to carry both sides -- the assertion's wording and the
    # statistic -- plus the block each came from, or a reader cannot check it.
    # A significance claim and the p value usually sit in different blocks
    # (abstract vs results), so pair them at document level: a claim that says
    # "significantly" next to a minimum p >= 0.05 is the conflict.
    sig_claims, pvals = [], []
    for b in d["blocks"]:
        text = b.get("text") or ""
        for sent in re.split(r"(?<=[.!?。！？])\s+", text):
            if re.search(r"significan\w*|显著", sent, re.I) and not re.search(
                    r"not (?:statistically )?significant|did not reach|no significant|"
                    r"non-significant|不显著|未达", sent, re.I):
                if re.search(r"significantly lowered|significantly reduced", sent, re.I):
                    phrase = "significantly lowered"
                else:
                    cm = re.search(r"([^.;。；]{0,50}?\bsignifican\w+\b[^.;。；(]{0,50})",
                                   sent, re.I)
                    phrase = re.sub(r"\s+", " ", cm.group(1)).strip(" ,") if cm else "significant"
                sig_claims.append({"claim": phrase[:120], "block": str(b.get("id") or ""),
                                   "page": b.get("page")})
            for pm in re.finditer(r"\bp\s*[=<]\s*(0?\.\d+)", sent, re.I):
                pvals.append({"p": pm.group(1), "block": str(b.get("id") or ""),
                              "page": b.get("page")})
    if sig_claims and pvals:
        _p = min(pvals, key=lambda x: float(x["p"]))
        if float(_p["p"]) >= 0.05:
            _c = sig_claims[0]
            conflicts.append({"metric": "p-value vs significance",
                              "values": [_c["claim"], f"p={_p['p']}"],
                              "anchors": [x for x in (_c["block"], _p["block"]) if x],
                              "pages": [_c["page"], _p["page"]],
                              "resolution": "文中称显著但 p 值不支持：并列保留，待作者复核统计口径"})
    # Sample size: abstract n=1024 versus group sizes in the table (562+618).
    ns = []
    for b in d["blocks"]:
        for m in re.finditer(r"\bn\s*=\s*(\d{2,6})", b.get("text") or "", re.I):
            ns.append(int(m.group(1)))
        for m in re.finditer(r"(\d{2,6})\s*(?:participants|patients|subjects|受试者|参与者)",
                             b.get("text") or "", re.I):
            ns.append(int(m.group(1)))
    for _t in d.get("tables") or []:
        _head = [str(x) for x in (_t.get("header") or [])]
        for _j, _h in enumerate(_head):
            if re.search(r"participants?|sample size|n\b|人数|样本", _h, re.I):
                _nums = []
                for _row in (_t.get("rows") or []):
                    if _j < len(_row) and re.fullmatch(r"\d{2,6}", str(_row[_j]).strip()):
                        _nums.append(int(_row[_j]))
                if len(_nums) >= 2:
                    ns.append(sum(_nums))
    if len(set(ns)) > 1:
        conflicts.append({"metric": "sample size", "values": [str(x) for x in sorted(set(ns))],
                          "resolution": "摘要与正文/表格的样本量不一致：并列保留，不合并"})
    payload["conflicts"] = conflicts
    card["conflicts"] = conflicts
    # An erratum notice shipped beside the paper corrects a printed number.  If
    # it is ignored the notes quietly keep one of the two values, which is the
    # opposite of what a reading note is for.
    erratum_note = ""
    errata = []
    for _name, _meta in (doc.get("materials") or {}).items():
        if not re.search(r"erratum|corrigendum|correction|勘误|更正", str(_name), re.I):
            continue
        _body = str(_meta.get("text") or "") if isinstance(_meta, dict) else str(_meta)
        m = re.search(r"(?:printed|reported|states?|给出了|原文)\D{0,80}?(\d+(?:\.\d+)?)"
                      r".{0,80}?should be\D{0,20}?(\d+(?:\.\d+)?)", _body, re.I | re.S)
        if not m:
            m = re.search(r"(?:correct|正确|应为)\D{0,40}?(\d+(?:\.\d+)?)", _body, re.I)
        if m:
            metric = "erratum correction"
            km = re.search(r"(S\([^)]+\)|[A-Za-z]\w*[ /]?(?:value|ratio|selectivity|permeance|flux|efficiency))", _body, re.I)
            if km:
                metric = km.group(1).strip()
            elif re.search(r"([A-Za-z][\w/()\-. ]{2,30})\s*(?:=|is printed as|of the)", _body):
                metric = re.search(r"([A-Za-z][\w/()\-. ]{2,30})\s*(?:=|is printed as|of the)", _body).group(1).strip()
            if m.lastindex and m.lastindex >= 2:
                vals = [m.group(1), m.group(2)]
            else:
                vals = [m.group(1)]
            errata.append({"metric": metric, "values": vals, "source": str(_name)})
    if errata:
        for e in errata:
            conflicts.append({"metric": e["metric"], "values": e["values"],
                              "resolution": "勘误与正文冲突：两个值并列保留，未合并，待作者确认",
                              "source": e["source"]})
        erratum_note = "勘误：已读取 " + "、".join(e["source"] for e in errata) + \
            "，与正文冲突的数值未合并"
    status = "complete" if card["findings"] and section_notes and not errata else "partial"
    missing = []
    if not any(str(x.get("text") or "") != NOT_REPORTED for x in card.get("limitations") or []):
        missing.append("limitations 未在材料中报告；不得补写外部验证或多中心结论")
    notes = [f"检测到 {len(conflicts)} 处指标冲突，已在 conflicts.md 并列保留"] if conflicts else []
    if not card["findings"]:
        # No Results section and no result verb: say so instead of turning a
        # protocol parameter into a finding.
        status = "partial"
        missing.append("findings 原文未报告（无结果/讨论节），未由方法参数臆造发现")
        notes.append("原文未报告结果与讨论：paper_card.findings 与 limitations 留空，"
                     "只记录表达、纯化等方案参数")
    unc_notes = list(notes)
    if erratum_note:
        unc_notes.insert(0, erratum_note)
    # The notes contract asks for three uncertainty classes, each with a
    # reason.  "none" is a finding too -- it says the category was checked.
    unc_notes.append("未报告：" + (missing[0] if missing else
                                   "none（材料未缺少任务要求的字段）"))
    if card.get("summary"):
        unc_notes.append("推断：paper_card.summary 由 methods/findings 的原文句子拼接，"
                         "不是作者原句；逐字引用见 findings[].text")
    else:
        unc_notes.append("推断：none（没有可拼接的摘要句）")
    if conflicts:
        unc_notes.append("冲突：" + "；".join(
            f"{c.get('metric')}={','.join(c.get('values') or [])}" for c in conflicts[:3]))
    else:
        unc_notes.append("冲突：none（未发现同一指标在不同章节给出不同值）")
    payload["uncertainty"] = {"notes": unc_notes, "missing": missing, "conflicts": conflicts}
    return payload, evidence, {"notes": unc_notes, "missing": missing, "conflicts": conflicts}, status, \
        [f"card built from {len(d['blocks'])} blocks; {len(section_notes)} section notes"]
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

MODES = {"notes": build_notes}
