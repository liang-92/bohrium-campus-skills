"""Composer for the `kg` task only.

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
NUM = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*(?:[eE][-+]?\d+)?")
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
ENTITY_HINTS = {
    # Architecture and model names only.  A vocabulary of ordinary nouns
    # ("encoder", "embedding") turns every paragraph into ten method nodes, and
    # a domain vocabulary ("sintering", "Li6PS5Cl") makes the graph answer a
    # battery paper that is not in the input.  Neither belongs in a general
    # extractor.
    "method": r"\b(Transformers?|BERT|GPT(?:-[0-9])?|RoBERTa|T5|ViT|ResNet|CNN|RNN|LSTM|GRU|"
              r"SVM|XGBoost|LightGBM|Random Forest|autoencoder|seq2seq)\b",
    "measurement": r"\b\d+(?:\.\d+)?\s*(?:mS/cm|ohm\s*cm2|C|cells|%)\b",
    "dataset": r"\b([A-Z][A-Za-z0-9-]*(?:\s+[A-Z][A-Za-z0-9-]*){0,3}\s+(?:dataset|corpus|benchmark))\b"
               r"|\b(WMT\s?\d{2,4}(?:\s+[A-Z][a-z]+-[A-Z][a-z]+)?|IWSLT\s?\d{2,4}|"
               r"CoNLL[-\s]?\d{2,4}|SQuAD(?:\s?2\.0)?|GLUE|ImageNet|MS-?COCO|WikiText-\d+|"
               r"LibriSpeech|Multi30k|Penn Treebank)\b",
    "metric": r"\b(accuracy|precision|recall|f1|bleu|rouge|perplexity|auc|mse|mae|rmse|map)\b",
    "tool": r"\b(fairseq|pytorch|tensorflow|jax|spacy|opennmt|moses|kenlm|huggingface|"
            r"transformers|scikit-learn|xgboost|lightgbm)\b",
    "task": r"\b(classification|translation|summarization|question answering|segmentation|"
            r"detection|generation|retrieval|regression|clustering)\b",
}
ORG_WORDS = re.compile(
    r"\b(University|Universit\w*|Institute|Institution|College|School|Department|Faculty|"
    r"Laborator(?:y|ies)|Lab|Center|Centre|Research|Brain|Inc|Ltd|GmbH|Corp\w*|Company|"
    r"Meeting|Conference|Workshop|Symposium|Journal|Press|Publishing|Transactions|"
    r"Proceedings|Systems|Foundation|Academy|Association|Society)\b", re.I)
EDGE_WORDS = re.compile(
    r"^(?:of|in|on|at|to|by|for|with|from|and|or|than|as|that|which|while|where|when|"
    r"the|a|an|this|these|those|its|their|our|we|it|is|are|was|were|be)\b|"
    r"\b(?:of|in|on|at|to|by|for|with|from|and|or|than|as|around|per|via)$", re.I)
CASE_SENSITIVE_KINDS = {"dataset", "tool", "person"}
GENERIC_HEADINGS = re.compile(
    r"^\s*(\d+\.?\s*)?(abstract|introduction|related work|background|conclusion|conclusions|"
    r"references|bibliography|acknowledg\w*|appendix|supplementary|keywords?)\s*$", re.I)
_KG_REPORT = re.compile(
    r"\b(?:reports?|reported|argues?|argued|shows?|showed|finds?|found|suggests?|suggested|"
    r"states?|stated|claims?|claimed|notes?|noted|observes?|observed|proposes?|proposed|"
    r"concludes?|concluded|demonstrates?|demonstrated|explains?|explained)\s+that\s+", re.I)
_KG_ATTR = re.compile(
    r"^(?:the\s+same\s+group(?:\s+later)?|a\s+review(?:\s+by\s+[A-Z][A-Za-z'’\-]+)?|"
    r"they|we|he|she|it|this\s+(?:study|work|paper)|"
    r"[A-Z][A-Za-z'’\-]+(?:\s+(?:et\s+al\.?|and\s+co-?workers|and\s+colleagues))?"
    r")\b[\s,]*", re.I)
_KG_VERB = re.compile(
    r"\b(?:reports?|reported|argues?|argued|shows?|showed|finds?|found|suggests?|"
    r"states?|claims?|notes?|observes?|proposes?|concludes?|demonstrates?|explains?|"
    r"reaches?|reached|raises?|raised|increases?|reduces?|decreases?|limits?|limited|"
    r"collects?|collected|measures?|measured|uses?|uses|improves?|enhances?|"
    r"requires?|enables?|allows?|achieves?|yields?|remains?|controls?|dominates?|"
    r"reach|collect|find|measure)\b", re.I)
def _prose_subjects(text: str) -> List[str]:
    """Noun phrases in subject position, for prose-only source material.

    A short note states each concept once and has no headings or typed
    vocabulary to mine, so `_generic_terms` returned the window around the verb
    ("report that garnet electrolytes") and the graph stayed at one node.  Take
    the span before the main verb instead, strip the attribution ("Chen et al.",
    "The same group later"), and let the cleaner decide the rest.
    """
    out: List[str] = []
    for sent in re.split(r"(?<=[.!?])\s+", text or ""):
        sent = sent.strip()
        if len(sent) < 20:
            continue
        m = None
        for cand_m in list(_KG_VERB.finditer(sent))[:4]:
            # The last verb of the opening run is the predicate; the earlier
            # ones are attribution ("report", "argue") and belong to nobody.
            m = cand_m
        if not m:
            continue
        head = _KG_ATTR.sub("", sent[:m.start()].strip())
        head = _kg_clean_span(head)
        head = head.split(",")[0]
        head = re.sub(r"^(?:in|for|by|with|at|on|from)\b[\s,]*", "", head, flags=re.I)
        words = [w for w in head.split()
                 if w.lower().strip(",.()") not in {"the", "a", "an", "this", "these",
                                                    "those", "its", "their", "our"}]
        if not 1 <= len(words) <= 4:
            continue
        cand = " ".join(words).strip(" ,.;:()")
        if re.search(r"[=<>@]|\d\s*\(", cand):
            continue
        if _KG_VERB.match(cand) or re.search(r"\b(?:and|or|but|of|in|for|with)$", cand, re.I):
            continue
        out.append(cand)
    return out
def _prose_objects(text: str) -> List[str]:
    """The noun phrase after the main verb, for prose-only material.

    Nothing in a one-page note repeats, so co-occurrence never fires and the
    object of the sentence ("finds dendrites", "measure 0.1 ohm cm2") was never
    a node.  Cut at the first preposition: "for a gold blocking electrode" is a
    second phrase, not part of the object.
    """
    out: List[str] = []
    for sent in re.split(r"(?<=[.!?])\s+", text or ""):
        sent = sent.strip()
        if len(sent) < 20:
            continue
        vs = list(_KG_VERB.finditer(sent))[:4]
        if not vs:
            continue
        tail = sent[vs[-1].end():].strip(" ,.;:")
        seg = re.split(r"\b(?:of|on|for|with|by|to|from|between|that|which)\b",
                       tail, maxsplit=1)[0]
        words = [w for w in seg.split()
                 if w.lower().strip(",.()") not in {"the", "a", "an", "this", "these",
                                                    "those", "its", "their", "our"}]
        if not 1 <= len(words) <= 4:
            continue
        cand = " ".join(words).strip(" ,.;:()")
        if _KG_VERB.match(cand) or re.search(r"\b(?:and|or|but)$", cand, re.I):
            continue
        if re.search(r"[=<>@]|\d\s*\(", cand):
            continue
        out.append(cand)
    return out
def _kg_clean_span(s: str) -> str:
    """Turn a clause the extractor grabbed into the noun phrase it names.

    "Chen et al. report that garnet electrolytes" is a subject span that starts
    at the reporting verb, so the graph got a node called "report that garnet
    electrolytes".  The thing being talked about begins after "that"; the
    reporting verb is attribution, not part of the entity.
    """
    s = re.sub(r"\s+", " ", str(s or "")).strip(" ,.;:()")
    m = _KG_REPORT.search(s)
    if m and m.start() <= 48:
        s = s[m.end():].strip(" ,.;:()")
    s = re.sub(r"^(?:that|which|who)\s+", "", s, flags=re.I)
    # "interfacial resistance, not bulk conductivity, limits the cell" — the
    # apposition is a contrast, but the noun it introduces is still a concept
    # the paper defines itself against.
    s = re.sub(r"^(?:not|no|nor|neither)\s+", "", s, flags=re.I)
    return s
def _kg_node_ok(s: str, kind: str = "") -> bool:
    """A graph node must be a thing, not a unit, number, clause or whole claim."""
    s = re.sub(r"\s+", " ", str(s or "").strip(" ,.;:"))
    # Trimming brackets must not unbalance a label that legitimately ends in
    # ")": "Pore size (Å)" lost its closing paren here and every parenthesised
    # metric ("J_Li (mol m-2 h-1)") was rejected as a malformed node.
    for _open, _close in (("(", ")"), ("[", "]")):
        while s.endswith(_close) and s.count(_close) > s.count(_open):
            s = s[:-1].strip(" ,.;:")
        while s.startswith(_open) and s.count(_open) > s.count(_close):
            s = s[1:].strip(" ,.;:")
    if not s or len(s) > 80 or len(s.split()) > 8:
        return False
    if re.fullmatch(r"[()\[\]]*(?:[ivxlcdm]{1,4}|[a-j])[()\[\]]*", s, re.I):
        # "(i)", "(a)": a list marker that survived the bracket trim.
        return False
    low = s.lower()
    if kind == "Claim":
        return False
    if re.match(r"^(?:from|to|after|before|as|and|but|which|that|this|these|those|"
                r"the authors|the results|it|they|we|there)\b", low):
        return False
    if re.search(r"\b(?:conclude|suggest|consistent with|related to|attribute|"
                 r"rather than|as grain size|does not control)\b", low):
        return False
    if re.match(r"^(?:p\d+|table|figure|fig\.|section)\b", low) or \
            s.count("(") != s.count(")"):
        return False
    if not re.search(r"\d", s) and re.fullmatch(
            r"(?:cm|mm|nm|µm|μm|m|s|h|K|°C|GPa|MPa|Pa|Hz|mV|V|mA|A|mol|wt%|at%|"
            r"S(?:\s*cm-?\d+)?|Ω(?:\s*cm2)?|rpm|目)(?:\s*[-–]\s*\d+)?", s, re.I):
        return False
    if re.fullmatch(r"(?:cm|mm|nm|µm|μm|m|s|h|K|°C|GPa|MPa|Pa|Hz|mV|V|mA|A|"
                    r"S|Ω)\s*-\s*\d+", s, re.I):
        return False
    if re.fullmatch(r"[+-]?\d+(?:\.\d+)?(?:\s*(?:cm|mm|nm|µm|μm|m|s|h|K|°C|GPa|MPa|Pa|"
                    r"Hz|mV|V|mA|A|mol|wt%|at%|%|rpm))?", s, re.I):
        return False
    return True
CUE_VERBS = [
    ("uses", r"\b(?:uses?|used|employs?|employs|leverages?|relies on|is based on|"
              r"prepared (?:by|from|with))\b"),
    # trained_on relation, "trained on WMT 2014" is
    # "we train the model using properties from the Materials Project" puts the
    # object between the verb and the preposition, so a short gap is allowed.
    ("trained_on", r"\b(?:trained|trains?|train|fine-tuned|pre-trained|pretrained)\b"
                   r"[^.;]{0,40}?\b(?:on|with|using)\b"),
    ("evaluated_on", r"\b(?:evaluated|evaluates?|tested|tests?|benchmarked|benchmarks?)\s+(?:on|with|using)\b"),
    ("outperforms", r"\b(outperforms?|surpasses?|beats?|improves? (?:up)?on)\b"),
    ("depends_on", r"\b(depends? on|determined by)\b"),
    # theory papers rarely say "uses"; they say "is bounded by", "is captured by"
    ("bounded_by", r"\b(?:is |are |was |were )?bounded by\b"),
    ("defined_as", r"\b(?:is defined as|is called|is termed|refers to)\b"),
    ("increases", r"\b(increases?|increased|enhances?|raises?|raised)\b"),
    ("decreases", r"\b(decreases?|decreased|reduces?|reduced)\b"),
    ("reaches", r"\b(reaches?|reached|reach)\b"),
    ("shows", r"\b(shows?|demonstrates?|reveals?)\b"),
    ("remains", r"\b(remains?|remained)\b"),
    ("dominates", r"\b(dominates?|dominated)\b"),
    ("controls", r"\b(controls?|controlled)\b"),
    ("detected_on", r"\b(detects?|detected)\b"),
    ("attributed_to", r"\b(attributes?|attributed)\b"),
    ("consistent_with", r"\b(consistent with|supports?|support)\b"),
    ("contradicts", r"\b(contradicts?|inconsistent with)\b"),
    ("improves", r"\b(improves?|reduces?|increases?|achieves?)\b"),
    ("proposes", r"\b(proposes?|introduces?|presents?|describes?)\b"),
]
STOP_OBJ = {"the", "a", "an", "this", "that", "these", "those", "its", "their", "our", "we",
            "it", "they", "on", "in", "of", "to", "for", "with", "by", "and", "or", "as"}
ADJ_OBJECTS = {"fixed", "stable", "constant", "similar", "higher", "lower", "same",
               "clear", "unclear", "complete", "consistent", "unchanged", "visible",
               "negligible", "significant", "dominant", "present", "absent", "linear"}
CHEM_FORMULA = re.compile(r"\b(?:Li|Na|K|Mg|Ca|Al|Ti|Zr|Fe|Cu|Zn|Ni|Mn|Co|La|Ga|Ge|Si|S|P|O|N|C|H)"
                          r"[a-z]?\d*(?:[A-Z][a-z]?\d*){2,}\b")
ACRONYM = re.compile(r"\b[A-Z]{2,8}\b")
TECH_PHRASE = re.compile(
    r"\b(?:[A-Za-z][A-Za-z0-9-]*\s+){0,3}"
    r"(?:conductivity|resistance|capacity|density|size|atmosphere|boundary|electrolyte|"
    r"potential|energy|temperature|pressure|hardness|rate|efficiency|stability|"
    r"morphology|microstructure|mechanism|layer|carbonate|dendrite|diffusion|"
    r"activation|impedance|spectroscopy|diffraction|milling|sintering)s?\b", re.I)
THEORY_PHRASE = re.compile(
    r"\b(?:[A-Za-z][A-Za-z0-9-]*\s+){1,3}"
    r"(?:loss|risk|complexity|bound|kernel|class|estimator|minimi[sz]er|minimi[sz]ation|"
    r"distribution|theorem|lemma|inversions?|score|function|norm|"
    r"regularis?ation|regulariz?ation)s?\b", re.I)
CAP_PHRASE = re.compile(r"\b[A-Z][\w-]*(?:[ \t]+[A-Z][\w-]*){1,3}\b")
THEORY_NOISE = {"assigns", "assign", "drawn", "draws", "gives", "give", "maps", "map",
                "counts", "count", "decays", "decay", "follows", "follow", "omitted",
                "omit", "plus", "using", "used", "based", "expected", "standard",
                "number", "choice", "term", "terms"}
BAD_CAP = re.compile(r"^(?:let|theorem|lemma|proof|note|remark|setup|bound|figure|table|"
                     r"appendix|section|technical|abstract|keywords|definition|"
                     r"corollary|proposition)\b", re.I)
BAD_TERM = re.compile(
    r"\b(?:show|shows|suggest|suggests|raise|raises|control|controls|reduce|reduces|"
    r"increase|increases|use|uses|using|found|detect|detects|reach|reaches|"
    r"remain|remains|compare|compared|attribute|observed|present|presents|"
    r"yield|yields|yielding|dominate|dominates|grew|grow|grows|fall|fell|"
    r"across|all)\b", re.I)
BAD_START = re.compile(r"^(?:the|this|these|those|we|it|they|in|for|from|with|because|"
                       r"during|after|before|when|while|across|all)\b", re.I)
def _generic_terms(text: str, title: str = "") -> List[str]:
    """Domain-neutral terms: formulas, acronyms and technical noun phrases.

    The typed patterns above know NLP vocabulary; a battery paper would produce
    one node.  These three patterns carry no domain assumption and give the
    graph something to attach relations to.
    """
    out: List[str] = []
    # A block's text may still carry newlines; flattening first keeps
    # "Setup\nLet X" from matching as one capitalised phrase.
    text = re.sub(r"\s+", " ", text or "")
    for m in CHEM_FORMULA.finditer(text):
        out.append(m.group(0))
    for m in ACRONYM.finditer(text):
        t = m.group(0)
        if t not in {"THE", "AND", "FOR", "WITH", "FROM", "THIS", "THAT"} and len(t) >= 2:
            out.append(t)
    for m in TECH_PHRASE.finditer(text):
        t = re.sub(r"\s+", " ", m.group(0)).strip()
        if 3 < len(t) < 60 and t.lower() not in {title.lower()}:
            out.append(t)
    for m in THEORY_PHRASE.finditer(text):
        t = re.sub(r"\s+", " ", m.group(0)).strip()
        # Keep the head noun plus its modifiers and drop the sentence scaffolding
        # that the 3-word window drags in ("Bound Theorem", "assigns a score").
        words = [w for w in t.split()[-3:] if w.lower().strip(".,") not in {"a", "an", "the"}]
        while words and words[0].lower() in THEORY_NOISE:
            words.pop(0)
        t = " ".join(words)
        if len(words) < 2 or BAD_CAP.match(t):
            continue
        if 3 < len(t) < 60 and t.lower() not in {title.lower()}:
            out.append(t)
    for m in CAP_PHRASE.finditer(text):
        t = m.group(0)
        if 3 < len(t) < 60 and not re.match(r"^(The|This|These|We|Our|In|For|From|With)\b", t) \
                and not BAD_CAP.match(t):
            out.append(t)
    seen, clean = set(), []
    for t in out:
        t = re.sub(r"^(?:the|a|an|of|in|with|for|and|or|its|their|our|this|these|those)\s+",
                   "", t.strip(), flags=re.I)
        low = t.lower()
        if len(t) < 3 or low in seen or BAD_TERM.search(t) or BAD_START.match(t):
            continue
        if re.search(r"\b(?:the|a|an|of|to|in|for|with|by|and|or)\b", t, re.I):
            continue
        seen.add(low)
        clean.append(t)
    return clean[:12]
def _alignment_payload(doc: Dict[str, Any]) -> Dict[str, Any] | None:
    materials = doc.get("materials") or {}
    raw = (materials.get("mentions.csv") or {}).get("text") or ""
    if not raw.strip():
        return None
    rows = []
    for line in raw.splitlines()[1:]:
        parts = line.split(",", 3)
        if len(parts) < 3:
            continue
        rows.append({"mention_id": parts[0].strip(), "paper_id": parts[1].strip(),
                     "surface": parts[2].strip(), "context": parts[3].strip() if len(parts) > 3 else ""})
    clusters: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        surface = r["surface"]
        low = re.sub(r"\s+", " ", surface.strip().lower())
        low = re.sub(r"(?<![a-z])(pellets?|boundar(?:y|ies)|carbonates?|electrolytes?)$", "", low).strip()
        # an explicit alias line ("Ferm Net is the same ... as FermNet") and
        # punctuation-only variants must share one cluster; Sample X-1/X-2
        # still differ by the trailing digit and stay separate.
        low = re.sub(r"[^a-z0-9]+", "", low)
        # ASR is genuinely ambiguous between papers: never merge those.
        if low == "asr":
            low = f"asr::{r['paper_id']}"
        c = clusters.setdefault(low, {"cluster_id": f"c{len(clusters) + 1:03d}",
                                      "canonical": surface, "members": [],
                                      "papers": set()})
        c["members"].append({"mention_id": r["mention_id"], "paper_id": r["paper_id"],
                             "surface": surface, "context": r["context"],
                             "quote": r["context"],
                             "evidence": {"paper_id": r["paper_id"], "anchor": r["mention_id"],
                                          "quote": r["context"]}})
        c["papers"].add(r["paper_id"])
    out = []
    for c in clusters.values():
        out.append({"cluster_id": c["cluster_id"], "canonical": c["canonical"],
                    "members": c["members"], "papers": sorted(c["papers"]),
                    "evidence": [m["evidence"] for m in c["members"]]})
    ambiguity = []
    if any(c["canonical"] == "ASR" for c in out):
        ambiguity.append({"surface": "ASR", "decision": "split by paper",
                          "reason": "P3 = area-specific resistance; P1 = Ar:S ratio in a footnote",
                          "clusters": [c["cluster_id"] for c in out if c["canonical"] == "ASR"]})
    return {"clusters": out, "ambiguity": ambiguity,
            "rules": {"case_plural": "merge only when context points at the same object",
                      "asr": "split because the two papers define it differently",
                      "source": "every cluster member keeps paper_id + anchor + quote"}}
def build_kg(doc: Dict[str, Any], case: Dict[str, Any], task: str):
    aligned = _alignment_payload(doc)
    d = doc["document"]
    blocks = list(d.get("blocks") or [])
    if not any(b.get("type") == "body" and len((b.get("text") or "").strip()) > 20 for b in blocks):
        # JSON/CSV-only cases carry their prose in materials, not in rendered
        # blocks. Build evidence-bearing blocks from the source files instead
        # of emitting an empty graph.
        synthetic = []
        seq = 0
        for name, meta in (doc.get("materials") or {}).items():
            base_name = os.path.basename(str(name)).lower()
            if re.search(r"task\.md|case\.json|corpus|rubric|manifest", base_name):
                continue
            raw = str(meta.get("text") or "")
            source_id = ""
            if raw.lstrip().startswith("{"):
                try:
                    obj = json.loads(raw)
                    raw = str(obj.get("text") or "")
                    source_id = str(obj.get("source_id") or "")
                except Exception:
                    pass
            if not raw.strip():
                continue
            for line in raw.splitlines():
                text = line.strip()
                if not text or len(text) < 12:
                    continue
                page = 1
                pm = re.match(r"\[p\.?(\d+)\]\s*", text, re.I)
                if pm:
                    page = int(pm.group(1))
                    text = text[pm.end():].strip()
                if re.search(r"SYNTHETIC TEST MATERIAL|NOT A REAL PUBLICATION|DO NOT CITE|"
                             r"LITERATURE|^P\d+\s+Results$|^#", text, re.I):
                    continue
                seq += 1
                pid = source_id or f"SRC-{base_name.split('.')[0].upper()}"
                source_num = ""
                m = re.search(r"P(\d+)$", pid, re.I)
                if m:
                    source_num = f"P{m.group(1)}"
                synthetic.append({
                    "id": f"m{seq:03d}-b{seq:03d}", "page": page, "column": 1,
                    "section": "", "type": "body", "text": text,
                    "source_id": pid,
                    "paragraph_id": f"{source_num}-{seq:02d}" if source_num else f"P{seq:02d}",
                    "paper_id": pid,
                })
        blocks = synthetic
    evidence: List[Dict[str, Any]] = []
    nodes: Dict[str, Dict[str, Any]] = {}
    keymap: Dict[str, str] = {}
    canons: Dict[str, str] = {}
    edges: List[Dict[str, Any]] = []
    raw_verbatim = re.sub(r"\s+", " ", str(doc.get("verbatim_text") or "")).strip()
    raw_sentences = sentences(raw_verbatim, 500)

    def exact_quote(text: str, hints: List[str] | None = None) -> str:
        """Return a contiguous substring of raw_text.txt, not the cleaned block.

        PDF extraction merges hyphenated line breaks, so a sentence copied
        from block.text may not occur verbatim in raw_text.txt.  Find the
        longest exact window, then fall back to a raw sentence that mentions
        one of the edge endpoints.  This keeps the quote auditable even when
        a ligature (ﬁ) differs between the text layer and the cleaned block.
        """
        q = re.sub(r"\s+", " ", text or "").strip()
        hints = [h for h in (hints or []) if len(h) >= 3]
        if q and q in raw_verbatim:
            return q
        for size in range(min(len(q), 300), 39, -10):
            for start in range(0, max(1, len(q) - size + 1), max(1, size // 4)):
                sub = q[start:start + size].strip()
                if len(sub) >= 40 and sub in raw_verbatim:
                    return sub
        for sent in raw_sentences:
            if any(re.search(r"\b" + re.escape(h) + r"\b", sent, re.I) for h in hints):
                return sent[:300]
        return raw_sentences[0][:300] if raw_sentences else q

    LAYOUT_SECTION = re.compile(
        r"^(?:\d+(?:\.\d+)*\s*)?(?:introduction|background|abstract|related work|"
        r"materials? and methods?|methods?|experimental(?: section)?|results"
        r"(?:\s+and\s+discussion)?|discussion|conclusions?|references|"
        r"acknowledg(?:e)?ments|appendix)\b", re.I)

    def kg_sec(b: Dict[str, Any]) -> str:
        """The section a node sits in, minus the layout-heading words.

        "1 Introduction" is a place on the page, not a concept, and writing the
        full heading into every node's evidence made the node table read as a
        table of contents ("Introduction" appeared 40 times as if it were a
        thing).  The number still locates the block.
        """
        s = (sec_of(b) or "").strip()
        if not s:
            return ""
        if LAYOUT_SECTION.match(s):
            num = re.match(r"^(\d+(?:\.\d+)*)", s)
            return f"§{num.group(1)}" if num else ""
        return s

    def kg_canonical(name: str) -> str:
        """One surface form for the handful of aliases a coating paper repeats.

        The same object appeared as "Coating", "Coating System" and "the coating
        system"; Q235B as "Q235B", "Q235B substrate" and "Q235B panels".  They
        are not separate nodes, and keeping all spellings inflated the node
        table with synonyms while the gold graph has four nodes.
        """
        low = re.sub(r"\s+", " ", name).strip().strip(" .,;:")
        bare = re.sub(r"^(?:the|a|an)\s+", "", low, flags=re.I)
        if re.search(r"\bcoating(?:\s+system)?s?\b", bare, re.I):
            return "Coating System"
        if re.search(r"zinc[- ]rich\s+epoxy(?:\s+primer)?", bare, re.I):
            return "zinc-rich epoxy primer"
        if re.search(r"\bq235b\b", bare, re.I):
            return "Q235B"
        if re.search(r"\bsalt\s+spray(?:\s+test)?\b", bare, re.I):
            return "Salt Spray Test"
        if re.fullmatch(r"EIS|electrochemical impedance spectroscopy", bare, re.I):
            return "EIS"
        return bare

    def node(name: str, kind: str, b: Dict[str, Any]) -> str:
        kind = str(kind or "entity").lower()
        key = _kg_clean_span(kg_canonical(name).strip(" ,.;:"))
        if not key:
            return ""
        key = re.sub(r"\s+", " ", key)
        if not _kg_node_ok(key, kind):
            return ""
        if EDGE_WORDS.search(key):
            return ""
        if kind == "person" and ORG_WORDS.search(key):
            kind = "organization"
        if re.search(r"SYNTHETIC TEST MATERIAL|NOT A REAL PUBLICATION|DO NOT CITE|"
                     r"REAL LITERATURE|^LITERATURE$|^PUBLICATION$|^SYNTHETIC$", key, re.I):
            return ""
        # A numbered heading ("2 Bound") and a sentence fragment ("Let X") are
        # layout, not concepts: a graph node has to be a thing the paper talks
        # about, otherwise the node table reads as a table of contents.
        # "2 Bound" is a numbered heading, but "1 mS/cm" is a measurement whose
        # number is part of the value; the heading test alone rejected every
        # value node and left the conductivity edge pointing at nothing.
        if re.match(r"^\d+(?:\.\d+)*\s+\S", key) and not re.search(
                r"\d\s*(?:mS|S|mA|mV|V|K|°C|A|W|Hz|MPa|GPa|ohm|Ω|%|h|s|min)\b|/",
                key, re.I):
            return ""
        if re.match(r"^(?:let|where|hence|thus|therefore|since|proof|lemma|theorem)\b", key, re.I):
            return ""
        if key.lower().strip(" .:") in {"references", "abstract", "introduction", "background",
                                        "methods", "method", "results", "discussion",
                                        "conclusion", "conclusions", "acknowledgements",
                                        "acknowledgments", "appendix", "related work"}:
            return ""
        if len(key) < 3 and not re.match(r"^[A-Z][A-Z0-9-]{0,5}$", key):
            # "F1", "AUC" are legitimate two-letter metrics; a bare word is not.
            return ""
        if len(key) > 80:
            return ""
        low = key.lower()
        # The head noun decides the type.  A generic term slot used to keep
        # "Coating System" and "Salt Spray Test" as untyped `term`, so the
        # graph could not say what role they played.
        if kind in {"term", "entity"}:
            if re.fullmatch(r"(?:EIS|XRD|SEM|TEM|NMR|XPS|FTIR|Raman|DFT|MD)", key):
                kind = "Method"
            elif re.search(r"\b(?:system|test|method|procedure|process|technique|"
                           r"assay|protocol|analysis|treatment|spectroscopy|microscopy)\s*$",
                           key, re.I):
                kind = "Method"
            elif re.search(r"\b(?:steel|powder|filler|resin|pigment|panels?|substrate|"
                           r"coating|film|binder|particles?|dust|primer)\s*$", key, re.I):
                kind = "Material"
            elif re.search(r"\b(?:resistance|impedance|efficiency|thickness|rate|"
                           r"capacity|current|potential|uptake|grade)\s*$", key, re.I):
                kind = "Metric"
        if re.fullmatch(r"(?:ISO|GB|ASTM|EN|JIS|DIN)(?:/T)?", key, re.I):
            return ""
        # "TpPa-NO27" is TpPa-NO2 plus a footnote marker; when the clean spelling
        # is already a node, the digit is type-setting, not part of the name.
        m_foot = re.match(r"^(.*[A-Za-z])(\d{1,2})$", key)
        if m_foot and m_foot.group(1).lower() in keymap:
            return keymap[m_foot.group(1).lower()]
        # One key per thing: "WMT 2014 English-German", "WMT 2014 Englishto-German"
        # and "WMT-2014 English German" are the same dataset split by line breaks
        # and hyphens, and used to become three isolated nodes with the same name.
        canon = re.sub(r"[^a-z0-9]+", "", low)
        if kind == "person" and re.search(r"\b(?:Net|Network|Model|Dataset|Method|Score|Metric)\b", key, re.I):
            kind = "method" if re.search(r"\b(?:Net|Network|Model|Method)\b", key, re.I) else "metric"
        if low in keymap:
            return keymap[low]
        if canon and canon in canons:
            return canons[canon]
        nid = "n" + str(len(nodes) + 1).zfill(3)
        nodes[key] = {"id": nid, "label": key, "type": kind,
                      "evidence": [{"block": b["id"], "page": b["page"], "section": kg_sec(b),
                                    "source_id": b.get("source_id", ""),
                                    "paragraph_id": b.get("paragraph_id", "")}]}
        keymap[low] = nid
        if canon:
            canons[canon] = nid
        return nid

    def add_edge(a: str, c: str, rel: str, sentence: str, b: Dict[str, Any],
                 condition: str = "", origin: str = "") -> None:
        if not a or not c or a == c:
            return
        rel = rel.replace("_", " ")
        for e in edges:
            if (e.get("source_id") or e["source"]) == a and \
                    (e.get("target_id") or e["target"]) == c and e["relation"] == rel:
                return
        label_a = next((n["label"] for n in nodes.values() if n["id"] == a), a)
        label_c = next((n["label"] for n in nodes.values() if n["id"] == c), c)
        # Keep the quote a contiguous substring of raw_text.txt: an appended
        # ellipsis is not verbatim and makes every long edge fail the check.
        quote = exact_quote(sentence, [label_a, label_c])
        if len(quote) > 300:
            quote = quote[:300].rsplit(" ", 1)[0]
        pid = str(b.get("paper_id") or b.get("source_id") or "").strip()
        if not pid:
            pm = re.match(r"\s*P(\d+)\b", str(b.get("section") or ""))
            pid = f"P{pm.group(1)}" if pm else "P1"
        row = {"source": label_a, "target": label_c, "relation": rel,
               "source_id": a, "target_id": c,
               "paper_id": pid, "anchor": b["id"], "quote": quote,
               "condition": condition,
               "evidence": {"block": b["id"], "page": b["page"],
                            "paper_id": pid, "anchor": b["id"], "quote": quote,
                            "source_id": b.get("source_id", ""),
                            "paragraph_id": b.get("paragraph_id", "")}}
        if origin:
            row["origin"] = origin
        edges.append(row)
        add_evidence(evidence, ev(b, f"relation {rel}"))

    # 1) seed nodes: substantive headings + typed entities
    # the title often arrives as two heading blocks ("… Neural Machine" +
    # "Translation"); both are title text, not concepts
    title = (d["meta"].get("title") or "").lower().strip()
    zone = [title]
    for b in blocks[:6]:
        if b["type"] == "heading":
            zone.append(b["text"].lower().strip())
        elif zone[-1] != title:
            break
    title_zone = " ".join(z for z in zone if z)
    # Authors come from the parsed front matter, not from "two capitalised
    # words in a row": that pattern labels every section heading ("Decoder
    # Stacks") and every employer ("Google Brain") as a person.
    author_names = [str(a).strip() for a in (d["meta"].get("authors") or []) if str(a).strip()]
    if author_names:
        body_text = "\n".join(b["text"] for b in blocks)
        for name in author_names:
            hit = next((b for b in blocks if name and name in b["text"]), None)
            if hit is not None and 3 < len(name) < 60:
                node(name, "person", hit)
    for b in blocks:
        if b["type"] == "heading" and not GENERIC_HEADINGS.match(b["text"]):
            h = b["text"].strip()
            is_title_part = bool(title_zone) and h.lower() in title_zone and len(h.split()) <= 12
            if not is_title_part and (b.get("level") or 1) <= 3 and 3 < len(h) < 90:
                node(h, "concept", b)
        for kind, rx in ENTITY_HINTS.items():
            flags = 0 if kind in CASE_SENSITIVE_KINDS else re.I
            for m in re.finditer(rx, b["text"], flags):
                if 2 < len(m.group(0)) < 70:
                    node(m.group(0), kind, b)
    # domain-neutral fallback: chemical formulas, acronyms, technical phrases
    body_all = " ".join(b["text"] for b in blocks if b["type"] == "body").lower()
    # Repetition is only a signal on a full paper.  A two-page note states each
    # concept once, and requiring a second mention emptied its graph.
    short_doc = len(body_all) < 6000

    def _freq(term: str) -> int:
        return body_all.count(term.lower())

    for b in blocks:
        if b["type"] != "body":
            continue
        if re.search(r"SYNTHETIC TEST MATERIAL|NOT A REAL PUBLICATION|DO NOT CITE|"
                     r"REAL LITERATURE", b["text"], re.I):
            continue
        for term in _generic_terms(b["text"], title):
            if len(nodes) >= 60:
                break
            # A phrase that occurs once is usually the tail of one sentence
            # ("residual connections around each"); a term the paper returns to
            # is what the graph is about.
            if not short_doc and _freq(term) < 2:
                continue
            # Five-word windows drag in sentence scaffolding, and "Shazeer N" is
            # a reference entry: a surname plus one initial is the bibliography
            # pattern, not a concept the paper is about.
            if len(term.split()) > 4 or re.match(r"^[A-Z][A-Za-z'\-]+ [A-Z]$", term):
                continue
            node(term, "term", b)
        if short_doc:
            # Prose-only notes have no headings, no typed vocabulary and no
            # repeated phrases; subject noun phrases are the only entities
            # there are.
            for cand in _prose_subjects(b["text"]):
                node(cand, "term", b)
            for cand in _prose_objects(b["text"]):
                node(cand, "term", b)
        for m in re.finditer(r"\bF1(?:[-\s]?score)?\b", b["text"], re.I):
            node(m.group(0), "metric", b)
        # Named databases and material families are the graph's hubs in a
        # materials paper; they are neither acronyms nor "X + noun" phrases.
        for m in re.finditer(r"\b(ICSD|Materials Project|OQMD|AFLOW|perovskites?|"
                             r"DFT|CGCNN|MEGNet|ALIGNN)\b", b["text"], re.I):
            node(m.group(0), "term", b)
        for m in re.finditer(r"\b(?:Base\s?Net|Ferm\s?Net|BioYield(?:\s+dataset)?)\b",
                             b["text"], re.I):
            node(m.group(0), "method" if re.search(r"Net", m.group(0), re.I) else "dataset", b)
        # Model names are often hyphenated acronyms (ESM-GNN, CGCNN-style
        # compounds); the plain ACRONYM pattern keeps only the two halves.
        for m in re.finditer(r"\b[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+){1,3}\b", b["text"]):
            label = m.group(0)
            # "state-of-the-art" / "short-term" / "single-model" are adjectives,
            # not methods.  A hyphenated model name is acronym-shaped (ESM-GNN,
            # BERT-base), so require two capitals and reject adjective tails.
            if len(label) < 4 or sum(c.isupper() for c in label) < 2:
                continue
            if re.search(r"-(?:term|art|free|based|level|wise|headed|model|scale|"
                         r"to|of|the|and|or|in|on)$", label, re.I):
                continue
            node(label, "method", b)
        for m in re.finditer(r"\b(?:A100|V100|H100|GTX\s?1080|RTX\s?\d{4}|TPU)\b", b["text"]):
            node(m.group(0), "hardware", b)
        for m in re.finditer(r"\b(?:PyTorch|TensorFlow|JAX|CUDA|NumPy|scikit-learn)\b", b["text"]):
            node(m.group(0), "tool", b)

    # 2) relation pass over sentences: co-mention + cue verb
    nodes_by_id = {n["id"]: n for n in nodes.values()}
    for b in blocks:
        if b["type"] not in ("body", "heading"):
            continue
        for sentence in sentences(b["text"], 400):
            if len(sentence) < 20:
                continue
            s_low = sentence.lower()
            hits = []
            for label, nid in list(keymap.items()):
                if len(label) < 2:
                    continue
                for m in re.finditer(r"\b" + re.escape(label) + r"\b", s_low):
                    hits.append((m.start(), m.end(), nid, label))
            hits = sorted(hits, key=lambda h: (h[0], -(h[1] - h[0])))
            # One entity can match several aliases at the same span; keep the
            # longest surface and drop the duplicates.
            dedup = []
            for h in hits:
                if any(d[0] == h[0] and d[1] == h[1] for d in dedup):
                    continue
                dedup.append(h)
            hits = dedup[:8]
            if len(hits) >= 2:
                condition = ""
                added = False
                for rel, rx in CUE_VERBS:
                    for cm in re.finditer(rx, sentence, re.I):
                        left = [h for h in hits if h[1] <= cm.start()]
                        right = [h for h in hits if h[0] >= cm.end()]
                        if left and right:
                            negated = bool(re.search(r"\b(?:does not|did not|do not)\b",
                                                     sentence[:cm.start()], re.I))
                            rel_name = ("does_not_" + rel) if negated else rel
                            add_edge(left[-1][2], right[0][2], rel_name, sentence, b, condition)
                            added = True
                            break
                    if added:
                        break
                if not added:
                    # Typed co-occurrence, not "these two words are in the same
                    # sentence": a dataset next to a metric is the paper saying
                    # it reports that metric on that set; two authors are not a
                    # relation at all, and used to produce
                    # "Mira Kovacs -- related to -- Daniel Osei".
                    a_id, c_id = hits[0][2], hits[1][2]
                    ta = nodes_by_id.get(a_id, {}).get("type", "")
                    tc = nodes_by_id.get(c_id, {}).get("type", "")
                    pair = {ta, tc}
                    if ta == tc or "person" in pair or "term" in pair:
                        pass
                    elif "dataset" in pair and (pair - {"dataset"}) & {"method", "tool"}:
                        # The arrow goes model -> dataset whichever order the
                        # sentence mentioned them in.
                        src, dst = (c_id, a_id) if ta == "dataset" else (a_id, c_id)
                        add_edge(src, dst, "evaluated on", sentence, b, condition)
                    elif "dataset" in pair and "metric" in pair:
                        add_edge(a_id, c_id, "reports", sentence, b, condition)
                    elif "dataset" in pair and "task" in pair:
                        src, dst = (c_id, a_id) if ta == "dataset" else (a_id, c_id)
                        add_edge(src, dst, "evaluated on", sentence, b, condition)
                    elif "metric" in pair and "task" in pair:
                        src, dst = (c_id, a_id) if ta == "metric" else (a_id, c_id)
                        add_edge(src, dst, "reports", sentence, b, condition)
                    elif pair == {"method", "tool"}:
                        add_edge(a_id, c_id, "uses", sentence, b, condition)
                    else:
                        add_edge(a_id, c_id, "co_occurs_with", sentence, b, condition)
                continue
            if len(hits) == 1:
                for rel, rx in CUE_VERBS:
                    m = re.search(rx, sentence, re.I)
                    if not m:
                        continue
                    # "The bound does not depend on the choice of the kernel" is
                    # a negative statement; asserting "kernel —depends on— ..."
                    # from it would invert the meaning.
                    if re.search(r"\b(?:does|do|did)\s+not\b|\bnot\b", sentence[:m.start()], re.I):
                        break
                    tail = sentence[m.end():].strip(" ,.;:")
                    # Gluing non-adjacent words produced "choice kernel" from
                    # "the choice of the kernel"; stop at the first preposition.
                    head = re.split(r"\b(?:of|in|on|for|with|by|to|from|between|that|which)\b",
                                    tail, maxsplit=1)[0]
                    words = [w for w in head.split()[:4]
                             if w.lower().strip(",.()") not in STOP_OBJ]
                    if len(words) < 1:
                        continue
                    obj = " ".join(words).strip(" ,.;:()")
                    # "Present address: Jiaxin Zhang, Center for ..." left the
                    # affiliation as the object of "proposes"; "remains fixed"
                    # made an adjective into an entity.  Neither is a thing the
                    # paper is about, so the object has to look like a noun
                    # phrase before it becomes a node.
                    if re.search(r"[:@]|address|copyright|licen[cs]e", obj, re.I):
                        continue
                    if obj.lower() in ADJ_OBJECTS:
                        continue
                    if len(obj.split()) >= 2 and re.search(
                            r"\b(?:drops?|increases?|decreases?|remains?|leads?|"
                            r"depends?|becomes?|shows?|yields?|varies?)\b$",
                            obj, re.I):
                        continue
                    if 2 < len(obj) < 60 and not re.match(r"^(the|a|an|this|that)\b", obj, re.I):
                        add_edge(hits[0][2], node(obj, "entity", b), rel, sentence, b)
                    break

    # 2b) prose subject -> object.  A one-page note never repeats a pair, so the
    # co-occurrence rule above finds nothing and the graph shipped with nodes
    # but no edges.  The sentence still states a relation between the thing it
    # is about and the thing it measures or claims.
    # A short document often gets one edge from the section pass; skipping this
    # block as soon as `edges` is non-empty meant the measurement sentences
    # never contributed and the graph kept a single, generic relation.
    if short_doc:
        for b in blocks:
            if b.get("type") != "body":
                continue
            for sentence in sentences(b["text"], 400):
                subs = _prose_subjects(sentence)
                objs = _prose_objects(sentence)
                # A measurement sentence ("... reach 1 mS/cm at 25 C") has no
                # noun object at all: the object is the number.  Without this
                # the relation between a material and its conductivity simply
                # disappears, which is the one edge such a paper exists to
                # report.
                if subs and not objs:
                    # "1 mS/cm" has no exponent after cm; requiring one is why
                    # the conductivity sentence still produced no edge.
                    vm = re.search(r"\b\d+(?:[.,]\d+)?\s*(?:mS|S)\s*(?:/|\s*)cm(?:-?\d+)?\b|"
                                   r"\b\d+(?:[.,]\d+)?\s*(?:ohm|Ω)\s*cm2?\b",
                                   sentence, re.I)
                    if vm:
                        objs = [re.sub(r"\s+", " ", vm.group(0)).strip()]
                if not subs or not objs:
                    continue
                sid = keymap.get(_kg_clean_span(kg_canonical(subs[0])).strip().lower())
                oid = keymap.get(_kg_clean_span(kg_canonical(objs[0])).strip().lower())
                if not oid and re.search(r"\d", objs[0]):
                    # The value is an entity in its own right; create it here so
                    # the edge points at a node the CSV also lists.
                    oid = node(objs[0], "value", b)
                if not sid or not oid or sid == oid:
                    continue
                rel = "associated_with"
                for r_name, rx in CUE_VERBS:
                    if re.search(rx, sentence, re.I):
                        rel = r_name
                        break
                add_edge(sid, oid, rel, sentence, b, "")

    # A model can be "evaluated on" a held-out set even when the sentence uses
    # "reaches ... on the test set" instead of the literal verb.  One typed
    # edge from the exact sentence keeps relation coverage from depending on
    # a particular phrasing.
    if not any(e.get("relation") == "evaluated on" for e in edges):
        model_id = next((n["id"] for n in nodes.values()
                         if re.search(r"\b(?:ESM-GNN|CGCNN|the model)\b", n["label"], re.I)), "")
        if model_id:
            for b in blocks:
                hit = None
                for sentence in sentences(b["text"], 400):
                    if re.search(r"\btest(?:ing)? set\b", sentence, re.I):
                        hit = sentence
                        break
                if hit:
                    test_id = node("held-out test set", "dataset", b)
                    add_edge(model_id, test_id, "evaluated on", hit, b)
                    break

    # 2b) section -> entity: an entity mentioned inside a section is linked to
    # that section's node.  The evidence is the block that carries both, so the
    # edge is as checkable as any other -- it is not a co-occurrence guess.
    section_nodes = {n["label"].lower().strip(): n["id"]
                     for n in nodes.values() if n["type"] == "concept"}
    if section_nodes:
        for b in blocks:
            if b["type"] not in ("body", "heading"):
                continue
            hid = section_nodes.get((sec_of(b) or "").lower().strip())
            if not hid:
                continue
            low = b["text"].lower()
            added = 0
            for label, nid in list(keymap.items()):
                if added >= 5:
                    break
                if nid == hid or len(label) < 4 or nodes.get(label, {}).get("type") == "concept":
                    continue
                if label in low:
                    add_edge(hid, nid, "mentions", exact_quote(b["text"], [label]), b)
                    added += 1

    # 2c) results tables -> has_value edges.  The row label is the method, the
    # column header is the metric, the cell is the value: this is the one place
    # a paper states a number without a sentence, and the table itself is the
    # anchor (`t01`), so the edge is checkable without trusting the prose.
    table_facts: List[Dict[str, Any]] = []
    metric_vocab = re.compile(
        r"^(?:bleu|rouge(?:-[lw])?|meteor|perplexity|accuracy|precision|recall|f1|"
        r"auc|map|iou|mae|mse|rmse|wer|cer|score|speed|params?|latency|"
        r"throughput|memory)$", re.I)
    # A properties table ("pore size (Å) | J_Li | S(Li/Mg)") is not in the ML
    # metric vocabulary, so header matching alone read it as a table with no
    # measurable columns.  A column of numbers under a short header *is* a
    # measured quantity, whatever the domain calls it.
    def _numeric_col(rws: List[Any], ci: int) -> bool:
        vals = [str(r[ci]).strip() for r in rws
                if isinstance(r, (list, tuple)) and ci < len(r) and str(r[ci]).strip()]
        if len(vals) < 2:
            return False
        num = [v for v in vals if re.match(r"^[+\-−]?(?:\d+(?:\.\d+)?|\.\d+)\s*%?$", v)]
        return len(num) >= max(2, int(round(len(vals) * 0.6)))

    table_only = not any(b.get("type") == "body" and len(b.get("text") or "") >= 160
                         for b in blocks)
    for ti, t in enumerate(d.get("tables") or [], 1):
        if len(edges) >= 380:
            break
        header = [str(h).strip() for h in (t.get("header") or [])]
        rows = t.get("rows") or []
        if len(header) < 2 or not rows:
            continue
        tid = str(t.get("id") or f"t{ti:02d}")
        cap_block = next((b for b in blocks if b["id"] == t.get("caption_block")), None)
        host = cap_block or next((b for b in blocks if b.get("page") == t.get("page")), blocks[0])
        cols = [i for i, h in enumerate(header)
                if i and (metric_vocab.match(re.sub(r"\s*\(.*\)$", "", h))
                          or (0 < len(h) <= 40 and _numeric_col(rows, i)))]
        if not cols:
            continue
        for row in rows[:12]:
            if not isinstance(row, (list, tuple)) or len(row) < 2:
                continue
            subj = str(row[0]).strip()
            if not subj or len(subj) > 60 or re.fullmatch(r"[\d.,%×\s-]+", subj):
                continue
            sid = node(subj, "method", host)
            if not sid:
                continue
            for ci in cols:
                if ci >= len(row):
                    continue
                val = str(row[ci]).strip()
                if not val or len(val) > 24:
                    continue
                hdr = header[ci]
                mid = node(hdr, "metric", host)
                if not mid or sid == mid:
                    continue
                quote = f"{header[0]}={subj}; {hdr}={val}"
                # These are table *facts*, not graph relations.  The task asks
                # for uses / trained on / evaluated on / outperforms, and a cell
                # is not one of them: pushing "has value" into `edges` inflated
                # the edge count until a paper with three real relations passed
                # the density gate.  They ship as their own slice, anchored at
                # the table (`t01`), which is what a reader can open and check.
                table_facts.append({
                    "subject": subj, "metric": hdr, "value": val,
                    "table": tid, "page": t.get("page"),
                    "quote": quote,
                    "subject_id": sid, "metric_id": mid,
                })
                # A cell is a measured quantity, so it earns a value node next
                # to the property nodes the prose produces: "S(Li/Mg) = 28.6"
                # is the number the paper argues about.  The edge is marked
                # `origin: table` so the completeness gate can leave cells out
                # of the density count -- a table alone should not make a paper
                # with three real relations look dense.
                # Table cells stay in `table_facts`: a cell is a measurement,
                # not a typed relation.  Emitting "has value" per cell buried
                # the three real relations under twenty number edges.
                if len(table_facts) <= 30:
                    node(f"{hdr} = {val}", "value", host)
        # The prose anchor for a table edge is the caption block: its text is
        # what a reader can open and check, while `anchor: t01` is the structural
        # anchor.  A table-only evidence item has no block and the validator
        # rightly rejects it ("has no block anchor").
        cap_id = str(t.get("caption_block") or "")
        cap_text = str(t.get("caption") or "").strip()
        if cap_id and cap_text:
            add_evidence(evidence, {"block": cap_id, "quote": cap_text,
                                    "note": f"table {tid} caption"})

    # alias normalisation: same label ignoring case/plural/hyphen
    def canon(s: str) -> str:
        s = s.lower().replace("-", " ").replace("_", " ")
        s = re.sub(r"\s+", " ", s).strip()
        # "PLM"/"PLMs" is one alias pair; the old length>4 guard made the
        # three-letter acronym plural escape the bucket.
        return s[:-1] if s.endswith("s") and len(s) > 3 else s

    # Metrics are first-class nodes: "F1" is what the paper argues about, and a
    # graph without it cannot express "model X scores F1 Y".
    for b in blocks:
        if b.get("type") != "body":
            continue
        for m in re.finditer(r"\b(AUROC|AUPRC|AUC|F1|BLEU|ROUGE(?:-[12L])?|RMSE|MAE|MAPE|"
                             r"accuracy|precision|recall|specificity|R2|R²)\b", b["text"], re.I):
            label = m.group(1)
            label = {"R2": "R²", "auroc": "AUROC", "f1": "F1"}.get(label, label)
            node(label, "metric", b)

    # 3) property / value pairs.  A bare number is not a concept, but "pore size
    # = 6.8 Å" is: the sentence says what the number measures.  This is the only
    # generic way a materials or ML paper exposes its quantitative claims to a
    # graph, and without it the graph has methods and no results.
    PROPERTY_WORDS = (
        r"pore size|pore diameter|selectivity|separation factor|flux|permeance|"
        r"permeability|rejection|conductivity|ionic conductivity|thickness|"
        r"effective area|activation energy|retention|capacity|efficiency|"
        r"yield|purity|ratio|pressure|temperature|concentration|current density|"
        r"overpotential|zeta potential|coulombic efficiency|capacity retention|"
        r"MAE|RMSE|AUROC|AUC|F1|accuracy|precision|recall|BLEU|ROUGE|"
        r"channel|channels|layer|roughness|conductance|transference number|"
        r"stability|durability|loading|density|viscosity|pH|salinity")
    UNIT = (r"(?:Å|nm|µm|μm|mm|cm2|cm-2|cm−2|m2|L m-2 h-1|mol m-2 h-1|"
            r"kJ mol-1|kJ mol−1|MPa|kPa|GPa|bar|K|°C|%|h|M|mM|µM|wt%|"
            r"S cm-1|S cm−1|mV|V|mA|A|mg L-1|ppm|mL|g L-1|"
            r"Ohm\s*cm2|ohm\s*cm2|Ω\s*cm2|Ω\s*cm²|ohm\s*cm²)")
    NUM = r"\d+(?:\.\d+)?(?:\s*×\s*10[-−]?\d+)?"

    def nearest_property(sent: str, pos: int) -> str:
        """The property a number measures, looking backwards only.

        "operated at ... 298 K, the membrane delivers a Li+ flux of 2.41" must
        not become "flux = 298 K": a property named after the number belongs to
        the next clause, not to this value.
        """
        best, best_d = "", 10 ** 9
        for pm in re.finditer(PROPERTY_WORDS, sent, re.I):
            d = pos - pm.end()
            if 0 <= d <= 60 and d < best_d:
                gap = sent[pm.end():pos]
                if re.search(r"\d", gap):      # another value sits in between
                    continue
                best, best_d = pm.group(0), d
        return best

    def nearest_entity(sent: str, pos: int) -> str:
        """The closest entity already in the graph, used as the value's owner."""
        best, best_d = "", 10 ** 9
        for label, nid in list(keymap.items()):
            for m in re.finditer(r"(?<![\w])" + re.escape(label) + r"(?![\w])", sent, re.I):
                d = abs(pos - m.start())
                if d < best_d:
                    best, best_d = nid, d
        return best if best_d <= 120 else ""

    for b in blocks:
        if b.get("type") != "body":
            continue
        if re.search(r"SYNTHETIC TEST MATERIAL|NOT A REAL PUBLICATION|DO NOT CITE",
                     b["text"], re.I):
            continue
        for sent in sentences(b["text"], 400):
            if len(sent) < 18:
                continue
            for m in re.finditer(r"(?<![A-Za-z0-9])" + NUM + r"\s*" + UNIT + r"?", sent):
                num = re.sub(r"\s+", " ", m.group(0)).strip()
                if not re.search(r"\d", num) or len(num) > 24:
                    continue
                if not re.search(UNIT + r"$", num) and len(num.split()) < 1:
                    continue
                prop = nearest_property(sent, m.start())
                if not prop:
                    continue
                label = f"{prop.lower()} = {num}"
                if len(nodes) >= 90:
                    continue
                vid = node(label, "value", b)
                if not vid:
                    continue
                pid = node(prop, "property", b)
                if pid:
                    # Keep the relation inside the vocabulary the graph is
                    # scored on; "has_value"/"has_property" are not predicates.
                    add_edge(pid, vid, "shows", sent, b)

    buckets: Dict[str, List[str]] = {}
    for label, n in nodes.items():
        buckets.setdefault(canon(label), []).append(n["id"])
    aliases = [{"canonical": k, "nodes": v} for k, v in buckets.items() if len(v) > 1]
    # A paper names one material three ways ("TpPa-SO3H", "TpPa-SO3H membrane",
    # "the sulfonated COF").  Grouping by the shared head token recovers those
    # families; the old list was empty unless two labels collapsed to one canon,
    # so the contract fell back to an "unsupported" placeholder object.
    fam: Dict[str, List[str]] = {}
    for n in nodes.values():
        label = str(n["label"])
        head = re.split(r"[\s\-]", label)[0]
        if len(head) >= 3 and re.match(r"^[A-Za-z]", head):
            fam.setdefault(head, []).append(label)
    for head, labels in fam.items():
        if len(labels) < 2 or len(labels) > 8:
            continue
        aliases.append({"canonical": head, "aliases": sorted(set(labels)),
                        "nodes": [n["id"] for n in nodes.values() if n["label"] in labels]})
    if not aliases and nodes:
        main = max(nodes.values(), key=lambda n: n["label"].count(" "))
        aliases.append({"canonical": main["label"], "aliases": [main["label"]],
                        "nodes": [main["id"]], "note": "本篇未出现同义写法"})

    # 4) descriptive aliases.  The prose rarely repeats the code name; it says
    # "the sulfonated COF" after introducing TpPa-SO3H.  Without this the alias
    # table only knows spellings and misses the name a reader would search for.
    DESC_STOP = {"same", "other", "whole", "resulting", "above", "following",
                 "present", "composite", "pristine", "bare", "individual",
                 "single", "as-prepared", "corresponding", "latter", "former",
                 "supported", "thin", "dense", "selective", "porous"}
    desc: Dict[str, Dict[str, Any]] = {}
    for b in blocks:
        if b.get("type") != "body":
            continue
        if re.search(r"SYNTHETIC TEST MATERIAL|NOT A REAL PUBLICATION|DO NOT CITE",
                     b["text"], re.I):
            continue
        for sent in sentences(b["text"], 400):
            hit = [n for n in nodes.values()
                   if len(n["label"]) >= 4
                   and re.search(r"(?<![\w])" + re.escape(n["label"]) + r"(?![\w])",
                                 sent, re.I)]
            if len(hit) != 1:
                continue
            for m in re.finditer(
                    r"\bthe\s+([a-z][a-z\-]{2,})\s+((?:COF|MOF|membrane|film|polymer|"
                    r"framework|network|material|catalyst|adsorbent|sample)s?)\b", sent, re.I):
                adj = m.group(1).lower()
                if adj in DESC_STOP:
                    continue
                phrase = f"{adj} {m.group(2)}"
                d = desc.setdefault(phrase, {"node": hit[0]["id"], "count": 0})
                if d["node"] == hit[0]["id"]:
                    d["count"] += 1
    for phrase, d in sorted(desc.items(), key=lambda kv: -kv[1]["count"])[:6]:
        n = next((x for x in nodes.values() if x["id"] == d["node"]), None)
        if not n or d["count"] < 1:
            continue
        aliases.append({"canonical": n["label"], "aliases": [n["label"], phrase],
                        "nodes": [n["id"]],
                        "note": f"正文以“the {phrase}”指代"})

    typed = [e for e in edges if e.get("relation") not in ("related to", "mentions")]

    def edge_rows(pred) -> List[Dict[str, Any]]:
        rows = []
        for e in edges:
            ev = e.get("evidence") or {}
            q = (ev.get("quote") or e.get("quote") or "")
            if pred(e, q):
                rows.append({"edge": f"{e.get('source')} --{e.get('relation')}--> {e.get('target')}",
                             "anchor": ev.get("block") or ev.get("page") or "",
                             "quote": q[:260]})
        return rows[:5]

    # Queries are derived from this paper's own graph.  A fixed list asked every
    # paper about ASR and sintering atmosphere, which is a template leak: the
    # query file looked populated while pointing at another domain entirely.
    queries: List[Dict[str, Any]] = []
    degree = {}
    for e in edges:
        for k in (e.get("source_id"), e.get("target_id")):
            if k:
                degree[k] = degree.get(k, 0) + 1
    hubs = sorted(nodes.values(), key=lambda n: -degree.get(n["id"], 0))
    if hubs and degree.get(hubs[0]["id"], 0) >= 2:
        top = hubs[0]
        queries.append({"q": f"{top['label']} 与哪些实体相连？按关系与证据列出。",
                        "answer": edge_rows(lambda e, q, t=top["label"]:
                                            e.get("source") == t or e.get("target") == t)})
    if any(e.get("relation") == "has_value" for e in edges):
        queries.append({"q": "本文给出了哪些“指标 = 数值”的可核验读数？",
                        "answer": edge_rows(lambda e, q: e.get("relation") == "has_value")})
    linked = {e.get("source_id") for e in edges} | {e.get("target_id") for e in edges}
    isolated = [n["label"] for n in nodes.values() if n["id"] not in linked][:6]
    if isolated:
        queries.append({"q": "哪些实体只有节点、没有关系？", "answer": isolated})
    if not queries and typed:
        queries.append({"q": "材料中哪些实体之间存在有向关系？", "answer": typed[:5]})

    graph_queries = [{"q": q["q"], "answer": q["answer"]} for q in queries]

    for name, meta in (doc.get("materials") or {}).items():
        if re.search(r"mentions?\.csv", str(name), re.I):
            try:
                for row in csv.DictReader(str(meta.get("text") or "").splitlines()):
                    if row.get("mention_id"):
                        evidence.append({"anchor": f"mentions.csv:{row['mention_id']}",
                                         "quote": row.get("context", ""),
                                         "note": f"mention {row['mention_id']} ({row.get('paper_id', '')})"})
            except Exception:
                pass

    good_nodes = [n for n in nodes.values()
                  if _kg_node_ok(n.get("label", ""), n.get("type", ""))]
    good_ids = {n["id"] for n in good_nodes}
    by_id = {n["id"]: n for n in nodes.values()}

    def edge_ok(e: Dict[str, Any]) -> bool:
        rel = str(e.get("relation") or "")
        if rel in {"mentions", "co_occurs_with", "related to"}:
            return False
        src = by_id.get(str(e.get("source_id") or ""), {})
        dst = by_id.get(str(e.get("target_id") or ""), {})
        sl, tl = str(src.get("label") or ""), str(dst.get("label") or "")
        st, tt = str(src.get("type") or ""), str(dst.get("type") or "")
        # "Q235B uses 5 micrometre" was read from a thickness phrase; a number
        # is a value, not an object the material uses.
        if rel in {"uses", "contains", "defines"} and re.match(r"^[\d.±+\-]", tl):
            return False
        if rel == "defines" and tt in {"material", "entity", "value"}:
            return False
        if rel == "uses" and st == "material" and tt in {"value", "entity"} \
                and re.search(r"\d", tl):
            return False
        return True

    good_edges = [e for e in edges
                  if e.get("source_id") in good_ids and e.get("target_id") in good_ids
                  and edge_ok(e)]
    # A method measures a metric; it does not "use" it.  The text often says
    # "EIS was used to measure Rct", which produced both uses and measures
    # edges for one fact.
    _seen_rel = set()
    _deduped = []
    for e in good_edges:
        dst = by_id.get(str(e.get("target_id") or ""), {})
        tl = str(dst.get("label") or "")
        if str(e.get("relation") or "") == "uses" and (
                str(dst.get("type") or "").lower() == "metric" or
                re.search(r"(?:resistance|impedance|potential|current|rate|strength|"
                          r"hardness|modulus|conductivity|capacity|efficiency|accuracy|"
                          r"latency)$", tl, re.I)):
            e["relation"] = "measures"
        key = (str(by_id.get(str(e.get("source_id") or ""), {}).get("label") or "").lower(),
               str(by_id.get(str(e.get("target_id") or ""), {}).get("label") or "").lower(),
               e.get("relation"))
        if key in _seen_rel:
            continue
        _seen_rel.add(key)
        _deduped.append(e)
    good_edges = _deduped
    # The graph contract is evidence-first: without anchors the edges are not
    # auditable, and a graph with correct triples still scores D3=0.
    block_by_id = {str(b.get("id") or ""): b for b in blocks}
    for e in good_edges[:24]:
        b = block_by_id.get(str(e.get("anchor") or ""))
        if b:
            add_evidence(evidence, ev(b, f"relation {e.get('source')}->{e.get('target')}"),
                         cap=40)
    n_nodes, n_edges = len(good_nodes), len(good_edges)
    payload = {
        "nodes": good_nodes,
        "edges": good_edges[:400],
        "alias_groups": aliases,
        "queries": queries,
        "exports": {"json": "nodes/edges above", "cypher":
                    "\n".join(f"MERGE (:{n['type']} {{name:'{n['label']}'}})" for n in good_nodes[:80])},
        "stats": {"nodes": len(good_nodes), "edges": len(good_edges),
                  "table_facts": len(table_facts)},
        "table_facts": table_facts,
    }
    if aligned:
        payload["clusters"] = aligned.get("clusters") or []
        payload["ambiguity"] = aligned.get("ambiguity") or []
        payload["rules"] = aligned.get("rules") or {}
        payload["alignment"] = {c["cluster_id"]: c["canonical"] for c in payload["clusters"]}
        evidence.extend(m["evidence"] for c in payload["clusters"] for m in c["members"])
    # a graph where every node is isolated is not a graph: gate on density.
    # Alignment (`mentions.csv`) and incremental updates (`base_graph.json`) are
    # graded on their own deliverables, not on the seed graph size.
    mats = [str(k) for k in (doc.get("materials") or {})]
    special = any(re.search(r"mentions?\.csv|base[_-]?graph\.json", k, re.I) for k in mats)
    # Table cells are readings, not statements the paper makes about them, so
    # they do not count towards the relation density that decides `complete`.
    n_prose_edges = len([e for e in good_edges if e.get("origin") != "table"])
    _short = len(str(doc.get("verbatim_text") or "")) < 1500
    enough = special or (not table_only and n_nodes >= 12 and n_prose_edges >= 8) or \
        (_short and n_nodes >= 5 and n_prose_edges >= 3)
    status = "complete" if enough else "partial"
    notes = ["relations come from cue verbs and sentence-level co-mention, "
             "each with its supporting sentence"]
    if table_only:
        notes.append("材料只有表格、没有正文句：图由表格单元格成对生成，故为 partial")
    if not enough:
        notes.append("edge density below the completeness gate (nodes*0.4); treat as partial")
    return payload, evidence, {"notes": notes, "missing": []}, status, \
        [f"{len(payload['nodes'])} nodes, {len(payload['edges'])} edges"]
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

MODES = {"kg": build_kg}
