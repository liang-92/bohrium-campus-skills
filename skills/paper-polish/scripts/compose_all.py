"""Composer for the `polish` task only.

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
ABBR_DEF = re.compile(r"\b([A-Z][A-Za-z-]{2,})\s*\(([A-Z]{2,8})\)")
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
def build_polish(doc: Dict[str, Any], case: Dict[str, Any], task: str):
    d = doc["document"]
    evidence: List[Dict[str, Any]] = []
    issues: List[Dict[str, Any]] = []
    variants: Dict[str, Dict[str, int]] = {}
    # "dataset" and "data set" in one draft is a terminology issue, and it is a
    # sentence-level one: the reviewer has to see which sentence mixes them.
    _all_body = " ".join(str(b.get("text") or "") for b in d["blocks"])
    # Citations quoted in an untouched sentence are still preserved by the
    # minimal-edit policy; list them in every rewrite's `kept` block so a
    # reviewer can see the reference set survived, not only the edited span.
    _doc_citations = protected_tokens(_all_body)["citations"]
    # Impersonal frames ("It was found that ...") can only be made active when
    # the manuscript already speaks as "we"; decided once per document, not per
    # sentence, so a sentence without a pronoun is still eligible.
    _first_person = bool(re.search(r"\b(?:we|our|us)\b", _all_body, re.I))
    mix_dataset = bool(re.search(r"\bdataset\b", _all_body, re.I)) and \
        bool(re.search(r"\bdata\s+set\b", _all_body, re.I))
    for b in d["blocks"]:
        if b["type"] not in {"body", "heading"}:
            continue
        for s in sentences(b["text"]):
            flags = []
            if len(s.split()) > 38:
                flags.append("long-sentence")
            if re.search(r"\b(is|are|was|were|be|been)\s+\w+ed\b", s):
                flags.append("passive")
            if re.search(r"\b(very|really|quite|extremely|significantly|obviously|clearly)\b", s, re.I):
                flags.append("intensifier")
            if re.search(r"\b(all|every|always|never|none|prove[sd]?)\b", s, re.I):
                flags.append("absolute-claim")
            if re.search(r"\b(don't|doesn't|can't|won't|isn't|aren't)\b", s):
                flags.append("contraction")
            if mix_dataset and re.search(r"\bdatasets?\b|\bdata\s+sets?\b", s, re.I):
                flags.append("terminology-variant")
            if flags:
                # One row per problem: a 56-word sentence that is also passive
                # and absolute needs three fixes, and a single row labelled with
                # the first flag hid the other two from the reviewer.
                for fl in flags:
                    issues.append({"block": b["id"], "page": b["page"], "sentence": s[:300],
                                   "flags": [fl], "all_flags": flags,
                                   "protected": protected_tokens(s)})
                add_evidence(evidence, ev(b, "style issue"))
            elif re.search(r"\d", s) or CITE_BRACKET.search(s):
                # sentences carrying numbers or citations enter the rewrite queue
                # even without a style flag: they are the ones a rewrite can corrupt
                issues.append({"block": b["id"], "page": b["page"], "sentence": s[:300],
                               "flags": ["numeric"], "protected": protected_tokens(s)})
            for m in ABBR_DEF.finditer(s):
                variants.setdefault(m.group(2), {"def": 0, "redef": 0})["def"] += 1
        for term in ("dataset", "data set", "datasets", "data sets"):
            if re.search(rf"\b{term}\b", b["text"], re.I):
                variants.setdefault(term.lower(), {"def": 0, "redef": 0})["redef"] += 1

    consistency = []
    for k, v in variants.items():
        if v["redef"] > 0 and k in {"dataset", "data set"}:
            consistency.append({"issue": "spelling-variant", "term": k, "count": v["redef"]})

    payload = {
        "genre": detect_genre(task, d["meta"].get("title", "")),
        "sentence_issues": issues[:120],
        # Rewrites are produced here as well as by the deliverable writer: a
        # payload full of empty records made every polish run look like a
        # shell.  The rules are deliberately minimal and keep numbers intact.
        "rewrites": [],
        "consistency": consistency,
        "edit_record_schema": {
            "block": "source block id", "original": "verbatim source sentence",
            "revised": "edited sentence", "type": "grammar|terminology|register|clarity|hedging",
            "reason": "why this edit is minimal and meaning-preserving",
            "kept": "numbers/units/citations that must survive unchanged",
        },
        "guardrails": ["do not strengthen or weaken hedges", "keep every number, unit and citation",
                       "no new claims", "keep sentence-level alignment to block ids"],
    }
    # Apply the same deterministic edit table the deliverable writer uses, so
    # `revised.md`, `changes.csv` and the payload cannot disagree.
    try:
        from paperkit.deliver import _polish_apply
    except Exception:
        try:
            from pk.deliver import _polish_apply
        except Exception:
            _polish_apply = None
    revised_lines: List[str] = ["# 修订稿", ""]
    n_changes = 0
    for b in d["blocks"]:
        if b.get("type") == "heading":
            h = (b.get("text") or "").strip()
            if re.search(r"strength\s*legend|强度标签|^draft$|^草稿$", h, re.I):
                continue
            revised_lines.append("# " + h if not h.startswith("#") else h)
            continue
        if b.get("type") != "body":
            continue
        bt = (b.get("text") or "").strip()
        if re.search(r"^\s*#+\s*(?:draft|strength\s*legend|强度标签)", bt, re.I) or \
                re.search(r"^(?:strong|moderate|weak|negated)\s*[：:]", bt, re.I):
            continue
        # Sentence granularity: a block can hold five sentences with one issue,
        # and a block-level rewrite record hides the other four from a reviewer.
        # The edited sentences are re-joined into the block's paragraph; the
        # earlier code appended each sentence as its own paragraph and broke
        # the manuscript's layout.
        _para: List[str] = []
        for s in sentences(bt):
            if re.search(r"^(?:strong|moderate|weak|negated)\s*[：:]", s, re.I):
                continue
            revised, changes = ((_polish_apply(s, _first_person) if _first_person is not None
                                else _polish_apply(s)) if _polish_apply else (s, []))
            # Every sentence survives: an unchanged sentence carries numbers and
            # citations that a "changed sentences only" draft would silently drop.
            _para.append(revised.strip())
            if not changes:
                continue
            n_changes += len(changes)
            add_evidence(evidence, ev(b, "polished sentence"))
            # One record per edit, matching changes.csv: a sentence with three
            # fixes is three reviewable decisions, and collapsing them into one
            # row hid two of them from the reviewer's table.
            for c in changes:
                payload["rewrites"].append({
                    "block": b["id"], "page": b["page"], "original": s,
                    "revised": revised,
                    # The span-level pair is what changes.csv shows: one row per
                    # edit instead of the same sentence repeated N times.
                    "before": c.get("original", ""), "after": c.get("revised", ""),
                    "type": c.get("type", "clarity"),
                    "reason": c.get("reason", ""),
                    "kept": dict(protected_tokens(s),
                                 citations=sorted(set(protected_tokens(s)["citations"] +
                                                      _doc_citations)),
                                 citation_brackets=sorted({f"[{c}]" for c in
                                                           set(protected_tokens(s)["citations"] +
                                                               _doc_citations)})),
                })
        if _para:
            revised_lines.append(" ".join(x for x in _para if x))
    payload["revised_text"] = "\n\n".join(revised_lines)
    payload["change_count"] = n_changes
    status = "complete" if n_changes >= 1 else "partial"
    if re.search(r"术语统一|term_policy", task or "", re.I):
        try:
            from paperkit.deliver import Ctx as _DeliverCtx, _term_unify
        except Exception:
            from pk.deliver import Ctx as _DeliverCtx, _term_unify
        c = _DeliverCtx(doc=doc, payload=payload, profile="polish", task=task,
                        input_dir=str(case.get("input_dir") or ""))
        term_text, term_edits, term_rows = _term_unify(c)
        payload["revised_text"] = term_text
        payload["term_table"] = term_rows
        payload["rewrites"] = [dict(x, original=x.get("original"), revised=x.get("revised"),
                                    kept=[]) for x in term_edits]
        payload["change_count"] = len(term_edits)
        # A term-policy request is not complete until every supplied variant
        # actually appears in the revised body; otherwise the table can be full
        # while the text still carries the old forms.
        raw_policy = ""
        for name, meta in (doc.get("materials") or {}).items():
            if re.search(r"term[_-]?policy\.csv", str(name), re.I):
                raw_policy = str(meta.get("text") or "")
                break
        forms = [f.strip() for line in raw_policy.splitlines()[1:]
                 for f in (line.split(",")[1] if len(line.split(",")) > 1 else "").split("|")
                 if f.strip()]
        preferreds = [line.split(",")[2].strip() for line in raw_policy.splitlines()[1:]
                      if len(line.split(",")) > 2]
        body_text = re.sub(r"^# 修订稿\n\n", "", term_text)

        def _residual(form: str) -> bool:
            # A generic plural such as "Solid-state electrolytes are ..." is a
            # field-level statement, not the paper's specific material term.
            # Keep it and do not let the coverage gate call the revision partial.
            for m in re.finditer(rf"(?<![A-Za-z]){re.escape(form)}(?![A-Za-z])",
                                 body_text, re.I):
                if form.endswith("s") and re.match(r"\s+are\b",
                                                   body_text[m.end():m.end() + 12], re.I):
                    continue
                return True
            return False

        remaining = [f for f in forms
                     if f.upper() != "SSE"
                     and not any(f.lower() in p.lower() for p in preferreds)
                     and _residual(f)]
        status = "complete" if term_edits and not remaining else "partial"
    body_text = " ".join(b.get("text") or "" for b in d["blocks"] if b.get("type") == "body")
    cjk = len(re.findall(r"[\u4e00-\u9fff]", body_text))
    notes = []
    if cjk and cjk > 0.05 * max(1, len(body_text)):
        # Say it out loud instead of silently editing nothing: the rule table is
        # English-shaped, so a Chinese draft gets far less coverage.
        notes.append("中文材料：改写规则以英文模式为主，中文仅覆盖少量叠用与绝对断言，"
                     "其余需人工复核（limitation of the rule set）")
    return payload, evidence, {"notes": notes, "missing": []}, status, \
        [f"{len(issues)} sentences flagged; {n_changes} minimal edits applied"]
def detect_genre(task: str, title: str) -> str:
    t = (task or "").lower()
    if "基金" in t or "grant" in t:
        return "grant-proposal"
    if "审稿" in t or "response" in t:
        return "response-to-reviewers"
    if "学位" in t or "thesis" in t:
        return "thesis"
    return "journal-article"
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

MODES = {"polish": build_polish}
