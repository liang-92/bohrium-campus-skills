"""Composer for the `refs` task only.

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
CITE_BRACKET = re.compile(r"\[(\d{1,3}(?:\s*[,–-]\s*\d{1,3})*)\]")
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
_ETAL = re.compile(r"\s*(?:,\s*)?\b(et\s*al\.?|等)\s*$", re.I)
def split_authors(raw: str) -> Tuple[List[str], str]:
    """Split an author string into names plus a trailing "et al." marker.

    "Chen et al." is one name plus a marker, not three names.  Splitting on
    commas alone left `al.` as the family name, so the BibTeX key came out
    `al2021garnet` and the entry shipped `author = {Chen et al}` — a field no
    .bst file can parse.  APA lost the period the same way ("Chen et al (2021)").
    """
    s = re.sub(r"^\s*\[\d{1,3}\]\s*", "", str(raw or "")).strip(" .;")
    marker = ""
    m = _ETAL.search(s)
    if m:
        marker = "等" if m.group(1) == "等" else "et al."
        s = s[:m.start()].strip(" ,.&")
    parts = [p.strip(" .") for p in re.split(r"[,;&]|\band\b", s) if p.strip(" .")]
    return parts, marker
def _family_name(part: str) -> str:
    """The surname of one name, given either "Chen" or "Vaswani A" order."""
    toks = str(part or "").split()
    if not toks:
        return ""
    if len(toks) > 1 and re.fullmatch(r"[A-Z]\.?|[A-Z][a-z]?\.?", toks[-1]) and len(toks[-1]) <= 3:
        # "Vaswani A" / "Ashish Vaswani" both end with an initial or a given name
        # here; the surname is the token that is not a bare initial.
        return toks[0]
    return toks[-1]
def parse_ref_entry(text: str) -> Dict[str, Any]:
    """Split one reference line into the fields a citation style needs.

    Two shapes dominate: "Author A, Author B. Title[C]//Venue. 2017: 1-10." and
    "Author A, Author B. Title. Venue, 2017, 12(3): 1-10."  The authors end at
    the first sentence break, the title ends at the type marker (``[C]``), at
    ``//`` or at the next sentence break, and nothing is invented when a field
    is absent.
    """
    year = re.search(r"\b(19|20)\d{2}[a-z]?\b", text)
    doi = re.search(r"10\.\d{4,9}/[^\s,;]+", text)
    body = re.sub(r"^\s*\[\d{1,3}\]\s*", "", text).strip()

    kind = ""
    tm = re.search(r"\[(EB/OL|C|J|M|D|R|S|N)\]", body)
    if tm:
        kind = tm.group(1)

    head = body.split(".")[0].strip(" .,")
    # "Chen et al. (2021). Garnet electrolytes: conductivity revisited.
    #  J. Power Sources 480: 229-240." — the author run has no comma at all, so
    # the comma walk below finds nothing and the year in parentheses is taken
    # as the title ("(2021)"), with the venue and volume lost.  The "(year)."
    # pivot is unambiguous: everything before it is the author run, the next
    # sentence is the title, the rest is venue + volume + pages.
    ay = re.match(r"^(?P<auth>[^()]{2,160}?)\s*\(\s*(?P<yr>(?:19|20)\d{2}[a-z]?)\s*\)"
                  r"\s*[.,]?\s*(?P<rest>.+)$", body, re.S)
    if ay and not re.search(r"\b(19|20)\d{2}\b", ay.group("auth")):
        auth = re.sub(r"\s+", " ", ay.group("auth")).strip(" .,")
        rest_ay = re.sub(r"\s+", " ", ay.group("rest")).strip()
        tm_ay = re.match(r"^(?P<title>.+?)\.\s+(?P<tail>.+)$", rest_ay)
        if tm_ay and len(auth) >= 2 and len(tm_ay.group("title")) >= 6:
            title_ay = tm_ay.group("title").strip(" .,;")
            tail_ay = tm_ay.group("tail").strip()
            # A trailing DOI is a field of its own, not part of the venue.  With
            # it left in place every anchored venue/volume regex fails and the
            # whole tail is swallowed as the journal name.
            tail_ay = re.sub(r"[\s,;]*\bdoi:\s*\S+\.?\s*$", "", tail_ay, flags=re.I).strip()
            tail_ay = tail_ay.rstrip(".")
            venue_ay = vol_ay = issue_ay = pages_ay = ""
            vm_ay = re.match(r"^(?P<venue>.+?)\s+(?P<vol>\d{1,4})"
                             r"(?:\((?P<issue>\d{1,3})\))?\s*:\s*"
                             r"(?P<pages>\d{1,6}(?:\s*[–—-]\s*\d{1,6})?)\.?\s*$", tail_ay)
            if not vm_ay:
                vm_ay = re.match(r"^(?P<venue>[^.]+?)\.?\s+(?P<vol>\d{1,4})\s*,\s*"
                                 r"(?P<pages>\d{1,6}(?:\s*[–—-]\s*\d{1,6})?)\.?\s*$", tail_ay)
            if vm_ay:
                venue_ay = re.sub(r"\s+", " ", vm_ay.group("venue")).strip(" .,;")
                vol_ay = vm_ay.group("vol")
                issue_ay = (vm_ay.groupdict().get("issue") or "")
                pages_ay = re.sub(r"\s*[–—]\s*", "-", vm_ay.group("pages"))
            else:
                venue_ay = re.sub(r"\s+", " ", re.sub(r"\s+\d{1,4}\s*$", "", tail_ay)).strip(" .,;")
            if not kind:
                hint_ay = f"{venue_ay} {title_ay}"
                if re.search(r"proceedings|conference|workshop|symposium|proc\.|neurips|acl\b|"
                             r"emnlp|iclr|icml|cvpr|iccv|aaai", hint_ay, re.I):
                    kind = "C"
                elif re.search(r"standard|specification|compilation", hint_ay, re.I):
                    kind = "S"
                elif re.search(r"arxiv|preprint|\bcorr\b", hint_ay, re.I):
                    kind = "EB/OL"
                elif re.search(r"\bed\.|press\b|publisher|springer|wiley|elsevier", hint_ay, re.I):
                    kind = "M"
                else:
                    kind = "J"
            return {"authors": auth[:200], "title": title_ay[:180], "venue": venue_ay[:160],
                    "type": kind, "year": ay.group("yr"),
                    "volume": vol_ay, "issue": issue_ay, "pages": pages_ay,
                    "doi": doi.group(0).rstrip(".") if doi else "", "raw": text[:600]}
    if 5 <= len(head) <= 180 and not re.search(r"\b(19|20)\d{2}\b", head):
        authors, rest = head, body[len(head):].lstrip(". ")
    else:
        authors, rest = body.split("(")[0].strip(" .,"), body
    # Nature-style records put initials in front ("T. Xie, J. C. Grossman,
    # <title>, <venue> <vol>, <pages> (year)"), so splitting on the first period
    # yields "T" as the author and "Xie" as the title.  Walk the comma list and
    # take the leading run of person names instead.
    parts = [p.strip() for p in body.split(",")]
    name_rx = re.compile(r"^(?:[A-Z]\.\s*){1,4}(?:[a-z]+\s+)?[A-Z][A-Za-z'’\-]+$|"
                         r"^[A-Z][A-Za-z'’\-]+(?:\s+[A-Z]\.){1,3}$")
    k = 0
    while k < len(parts) and k < 12 and name_rx.match(parts[k]):
        k += 1
    if k == 0 and parts and parts[0] and len(parts[0].split()) <= 4 and len(parts) > 1 and \
            re.match(r"^[A-Z][A-Za-z'’\-]+(?:\s+(?:Consortium|Group|Team|Committee))?$", parts[0]) and \
            len(parts[1].split()) >= 3:
        # "UniProt Consortium, <title>, ..." -- an organisational author.
        k = 1
    if k and k < len(parts) and len(parts[k]) > 8:
        authors = ", ".join(parts[:k])
        title = parts[k].strip(" .;")
        tail = ", ".join(parts[k + 1:])
        # The author run may end with a period rather than a comma
        # ("…, L. Stryer. Biochemistry. W. H. Freeman, 2002"): peel that last
        # name off instead of swallowing it into the title.
        nm = re.match(r"^((?:[A-Z]\.\s*){1,4}[A-Z][A-Za-z'’\-]+)\.\s+(.+)$", title)
        if nm:
            authors = (authors + ", " if authors else "") + nm.group(1)
            rest2 = nm.group(2).strip()
            tm2 = re.match(r"^([^.]+)\.\s*(.*)$", rest2)
            if tm2:
                title = tm2.group(1).strip()
                if tm2.group(2).strip():
                    tail = tm2.group(2).strip(" ,") + (", " + tail if tail else "")
            else:
                title = rest2.strip(" .;")
        venue = ""
        for pat in (r"(?:^|[.,]\s+)([A-Z][^,.;]{2,90}?),\s*(?:19|20)\d{2}",
                    r"^([A-Z][^,.;]{2,70}?)\s+\d", r"^([A-Z][^,.;]{2,70})$"):
            vm2 = re.search(pat, tail)
            if vm2:
                venue = vm2.group(1).strip(" ,.")
                break
        year2 = re.search(r"\b(19|20)\d{2}\b", tail)
        tail2 = re.sub(r"\((?:19|20)\d{2}[a-z]?\)", " ", tail)
        pages2 = re.search(r",\s*([0-9]{1,6}(?:\s*[–-]\s*[0-9]{1,6})?)", tail2)
        # "Journal, 2024, 18(3): 45-62": the first number is the year, not the
        # volume.  Walk the comma groups and take the first non-year number.
        vol2 = None
        for _vm in re.finditer(r"(?:^|(?<=,))\s*(\d{1,4})(?:\((\d{1,3})\))?\s*[:,]", tail2):
            if year2 and _vm.group(1) == year2.group(0):
                continue
            vol2 = _vm
            break
        if not kind:
            hint = f"{venue} {tail}"
            if re.search(r"proceedings|conference|workshop|symposium|proc\.|neurips|acl|emnlp|"
                         r"iclr|icml|cvpr|iccv|aaai", hint, re.I):
                kind = "C"
            elif re.search(r"standard|standards|specification|compilation", f"{title} {venue}", re.I):
                kind = "S"
            elif re.search(r"arxiv|preprint|in preparation|submitted|corr\b", hint, re.I):
                kind = "EB/OL"
            elif re.search(r"\bed\.|press\b|publisher", tail, re.I):
                kind = "M"
            else:
                kind = "J"
        return {"authors": authors[:200], "title": title[:180], "venue": venue[:160], "type": kind,
                "year": year2.group(0) if year2 else (year.group(0) if year else ""),
                "volume": vol2.group(1) if vol2 else "",
                "issue": (vol2.group(2) or "") if vol2 else "",
                "pages": pages2.group(1).replace("–", "-") if pages2 else "",
                "doi": doi.group(0).rstrip(".") if doi else "",
                "raw": text[:600]}

    cut = len(rest)
    for pat in (r"\[(?:EB/OL|[A-Z/]{1,4})\]", r"\s//", r"\.\s"):
        m = re.search(pat, rest)
        if m and m.start() < cut:
            cut = m.start()
    title = re.sub(r"\s+", " ", rest[:cut]).strip(" .,")
    tail = rest[cut:]

    venue = ""
    vm = re.search(r"//\s*([^.;]{2,90})", tail)
    if vm:
        venue = vm.group(1).strip(" ,.")
    else:
        # Take the whole journal name before the year, not just the last
        # keyword: "Synthetic Surface Engineering Transactions" was truncated
        # to "Transactions" by the keyword-only pattern.
        vm = re.search(r"(?:^|[.,]\s+)([A-Z][^,.;]{2,90}?),\s*(?:19|20)\d{2}", tail)
        if vm:
            venue = re.sub(r"\s+", " ", vm.group(1)).strip(" ,.;")
        else:
            vm = re.search(r"((?:Proceedings|Proc\.|Conference|Workshop|Journal|Transactions|Letters|"
                           r"Review|Magazine|arXiv[^\s,]*|Symposium|NeurIPS|ACL|NAACL|EMNLP|ICLR|ICML|"
                           r"AAAI|CVPR|ICCV)[^,.;]{0,80})", tail, re.I)
            if vm:
                venue = re.sub(r"\s+", " ", vm.group(1)).strip(" ,.;")

    volume = issue = pages = ""
    pm = re.search(r"(\d{1,4})\s*[–-]\s*(\d{1,4})", tail)
    if pm:
        pages = f"{pm.group(1)}-{pm.group(2)}"
    for _vm in re.finditer(r"(?:^|(?<=,))\s*(\d{1,4})(?:\((\d{1,3})\))?\s*[:,]", tail):
        if year and _vm.group(1) == year.group(0):
            continue
        volume, issue = _vm.group(1), (_vm.group(2) or "")
        break

    if not kind:
        hint = f"{venue} {tail}"
        if re.search(r"proceedings|conference|workshop|symposium|proc\.|neurips|acl|emnlp|iclr|icml",
                     hint, re.I):
            kind = "C"
        elif re.search(r"standard|standards|specification|compilation", f"{title} {venue}", re.I):
            kind = "S"
        elif re.search(r"arxiv|preprint|corr\b", hint, re.I):
            kind = "EB/OL"
        elif re.search(r"\bed\.|edited|press\b", tail, re.I):
            kind = "M"
        else:
            kind = "J"
    return {
        "authors": authors[:200], "year": year.group(0) if year else "",
        "title": title[:180], "venue": venue[:160], "volume": volume, "issue": issue,
        "pages": pages, "type": kind, "doi": doi.group(0).rstrip(".") if doi else "",
        "raw": text[:600],
    }
def _cite_placeholders(manuscript: str, entries: List[Dict[str, Any]]
                       ) -> Tuple[str, List[List[str]]]:
    """Resolve `[??]` one sentence at a time by title/sentence overlap.

    Some text extractors pad the marker to `[? ? ]`; both spellings are the
    same placeholder.  An unmatched one is written as `[pending]`, never
    dropped.
    """
    PH = re.compile(r"\[\s*\?\s*\?\s*\]")
    stop = {"this", "that", "with", "from", "their", "these", "those", "have",
            "were", "was", "which", "study", "paper", "using", "used", "into",
            "than", "then", "also", "such", "more", "most", "between", "synthetic",
            "test", "document", "not", "real", "publication"}

    def terms(s: str) -> set:
        return {w.lower() for w in re.findall(r"[A-Za-z]{3,}", s or "")
                if w.lower() not in stop}

    def split_sentences(para: str) -> List[str]:
        return [x.strip() for x in re.split(r"(?<=[。！？.!?])\s*", para) if x.strip()]

    by_title: Dict[str, Dict[str, Any]] = {}
    for e in entries:
        key = re.sub(r"\W+", "", str(e.get("title") or "").lower())[:60]
        by_title.setdefault(key, e)
    unique = list(by_title.values())
    heads = manuscript.split("## References")[0].rstrip()
    rows: List[List[str]] = [["sentence_id", "sentence", "inserted_ref", "reason", "rejected_refs"]]
    out_lines: List[str] = []
    sid = 0
    for line in heads.splitlines():
        if not line.strip() or line.lstrip().startswith("#") or not PH.search(line):
            out_lines.append(line)
            continue
        rewritten: List[str] = []
        SENT = "\u0001"
        for sent in split_sentences(PH.sub(SENT, line)):
            if SENT not in sent:
                rewritten.append(sent)
                continue
            st = terms(sent)
            scored = []
            for e in unique:
                et = terms(str(e.get("title") or "") + " " + str(e.get("venue") or "") +
                           " " + str(e.get("text") or ""))
                score = len(st & et)
                if score:
                    scored.append((score, e))
            scored.sort(key=lambda x: -x[0])
            sid += 1
            if scored and scored[0][0] >= 2:
                best = scored[0][1]
                n = str(best.get("n") or "")
                shared = sorted(st & terms(str(best.get("title") or "")))
                repl = f"[{n}]"
                reason = (f"与「{' '.join(str(best.get('title')).split()[:8])}」"
                          f"标题词重合：{', '.join(shared[:5])}")
                rejected = "; ".join(
                    f"[{e.get('n')}] {' '.join(str(e.get('title')).split()[:6])}（相关度较低）"
                    for _, e in scored[1:3]) or "无（同句没有其他候选条目）"
            else:
                repl = "[pending]"
                reason = "句意无法与已解析条目对应，保留占位并标 pending"
                rejected = "无"
            rows.append([f"S{sid:02d}",
                         re.sub(r"\s+([。！？.!?])", r"\1",
                                PH.sub(" ", sent).replace(SENT, " ").strip()),
                         repl, reason, rejected])
            rewritten.append(sent.replace(SENT, repl))
        out_lines.append(" ".join(rewritten))
    cited_head = "\n".join(out_lines).rstrip()
    ref_lines = []
    for e in unique:
        # The tail of the manuscript is the reader's lookup key: keep the
        # document type, volume, issue and pages, not just the year.
        kind = str(e.get("type") or "J")
        year = str(e.get("year") or "")
        vol = str(e.get("volume") or "")
        issue = str(e.get("issue") or "")
        pages = str(e.get("pages") or "")
        tail = ""
        if vol:
            tail = f", {vol}" + (f"({issue})" if issue else "")
        if pages:
            tail += f": {pages}"
        if kind == "C":
            ref_lines.append(f"[{e.get('n')}] {e.get('authors')}. {e.get('title')}[C]//"
                             f"{e.get('venue')}. {year}{tail}.")
        else:
            ref_lines.append(f"[{e.get('n')}] {e.get('authors')}. {e.get('title')}[{kind}]. "
                             f"{e.get('venue')}, {year}{tail}.")
    cited = cited_head + "\n\n## References\n\n" + "\n\n".join(ref_lines)
    return cited, rows
def build_refs(doc: Dict[str, Any], case: Dict[str, Any], task: str):
    d = doc["document"]
    evidence: List[Dict[str, Any]] = []
    entries = []
    for r in d["references"]:
        rec = parse_ref_entry(r["text"])
        rec.update({"n": r["n"], "page": r["page"], "block": r["block"],
                    "text": r["text"]})
        # The BibTeX record knows the full author list and the entry type;
        # re-parsing its formatted text truncated seven authors to four and
        # turned @misc into [J].
        if r.get("authors"):
            rec["_from_bib"] = True
            _bib_a = str(r["authors"]).replace(" and ", ", ").strip("{} ")[:200]
            _raw_a = str(rec.get("authors") or "")
            # BibTeX's "F. W. Lei Yang" is initials-before-family, while the
            # rendered GB/T record is family-first.  When the raw record keeps
            # a comma-separated family list, prefer it over the inverted form.
            if re.match(r"^(?:[A-Z]\.\s*){1,4}[A-Z][A-Za-z'’\-]+", _bib_a) and \
                    "," in _raw_a and len(_raw_a.split(",")) >= 2:
                rec["authors"] = _raw_a
            else:
                rec["authors"] = _bib_a
        for _k in ("title", "venue", "year", "volume", "issue", "pages", "doi"):
            if r.get(_k):
                rec[_k] = str(r[_k])[:300]
        if r.get("number") and not rec.get("issue"):
            rec["issue"] = str(r["number"])[:20]
        _bt = str(r.get("bib_type") or "").lower()
        _tmap = {"article": "J", "inproceedings": "C", "conference": "C",
                 "book": "M", "incollection": "C", "phdthesis": "D",
                 "mastersthesis": "D", "techreport": "R", "misc": "EB/OL"}
        if _bt in _tmap:
            rec["type"] = _tmap[_bt]
        if re.search(r"\[EB/OL\]", str(rec.get("title") or ""), re.I):
            rec["type"] = "EB/OL"
        entries.append(rec)
        _title = str(rec.get("title") or "").strip()
        _year = str(rec.get("year") or "").strip()
        add_evidence(evidence, {"block": r["block"], "page": r["page"], "quote": cut(r["text"], 200),
                                "why": (f"参考条目 [{r['n']}]《{_title[:80]}》"
                                        + (f"（{_year}）" if _year else "")
                                        + "；用于参考文献表与正文引用核对")})
    if not entries:
        # Plain markdown bibliographies have no [n] prefixes; treat each
        # non-heading line as one supplied record rather than returning an
        # empty bibliography.
        for name, meta in (doc.get("materials") or {}).items():
            base = os.path.basename(str(name)).lower()
            if not re.search(r"reference|refs|bibliograph", base):
                continue
            raw = str(meta.get("text") or "")
            seq = 0
            for line in raw.splitlines():
                text = line.strip().lstrip("-* ").strip()
                if not text or text.startswith("#") or len(text) < 18:
                    continue
                seq += 1
                rec = parse_ref_entry(text)
                rec.update({"n": str(seq), "page": 1, "block": f"ref-{seq}", "text": text})
                entries.append(rec)
        if entries:
            evidence.append({"block": entries[0]["block"], "page": 1,
                             "quote": entries[0]["text"][:200], "why": "plain reference list"})
    # The PDF reference line may omit the issue while the .bib source carries
    # `number = {3}`.  Match by title and backfill volume/issue/pages so the
    # rendered GB/T record reads 18(3): 45-62 instead of a false missing field.
    for name, meta in (doc.get("materials") or {}).items():
        if not str(name).lower().endswith(".bib"):
            continue
        raw = str(meta.get("text") or "") if isinstance(meta, dict) else str(meta)
        for bm in re.finditer(r"@(\w+)\{([^,]+),(.*?)\n\}", raw, re.S):
            body = bm.group(3)
            fields = {k.lower(): v.strip() for k, v in
                      re.findall(r"(\w+)\s*=\s*\{([^{}]*)\}", body)}
            title = fields.get("title", "")
            if not title:
                continue
            norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
            for e in entries:
                et = norm(str(e.get("title") or ""))
                if not et or not (norm(title).startswith(et[:40]) or et.startswith(norm(title)[:40])):
                    continue
                if fields.get("number") and not e.get("issue"):
                    e["issue"] = fields["number"]
                for k in ("volume", "pages"):
                    if fields.get(k) and not e.get(k):
                        e[k] = fields[k]
                break

    cited: Dict[str, List[str]] = {}
    for b in d["blocks"]:
        if b["type"] == "heading" and re.match(r"^\s*(references|bibliography)", b["text"], re.I):
            break
        for m in CITE_BRACKET.finditer(b["text"]):
            for part in re.split(r",", m.group(1)):
                rng = re.match(r"\s*(\d+)\s*[–-]\s*(\d+)\s*", part)
                if rng:
                    for k in range(int(rng.group(1)), int(rng.group(2)) + 1):
                        cited.setdefault(str(k), []).append(b["id"])
                elif part.strip().isdigit():
                    cited.setdefault(part.strip(), []).append(b["id"])

    # Number the way the manuscript numbers.  A supplied `references.md` has
    # [n] labels and a `.bib` import does not, so bib records were pushing the
    # list to 17 entries and the audit then said "13 duplicates 7" for the pair
    # the manuscript calls [8].  Re-key to the [n] labels, and fold a bib
    # record into the labelled entry it copies instead of appending a twin.
    md_lines: List[tuple] = []
    for name, meta in (doc.get("materials") or {}).items():
        base = os.path.basename(str(name)).lower()
        if not base.endswith((".md", ".txt")) or not re.search(r"reference|refs|bibliograph", base):
            continue
        for line in str(meta.get("text") or "").splitlines():
            lm = re.match(r"\s*\[(\d{1,3})\]\s+(\S.*)$", line)
            if lm:
                md_lines.append((int(lm.group(1)), lm.group(2).strip()))
    source_merge: List[Dict[str, Any]] = []
    if md_lines:
        def _nk(t: str) -> str:
            return re.sub(r"\W+", "", (t or "").lower())

        labels = [(_nk(t), n) for n, t in md_lines]
        numbered, extra = [], []
        # One label, one entry, best match first.  When the same work arrives
        # twice (a .bib record and its labelled line), a first-come assignment
        # hands the number to the imported copy and pushes the real [n] entry
        # into the tail; similarity ranking keeps the labelled one in place.
        import difflib
        pairs = []
        for idx, e in enumerate(entries):
            key = _nk(e.get("text") or e.get("title") or "")
            if not key:
                continue
            for k, n in labels:
                if not k:
                    continue
                r = difflib.SequenceMatcher(None, key[:220], k[:220]).ratio()
                if r >= 0.55:
                    pairs.append((r, idx, n))
        pairs.sort(key=lambda x: -x[0])
        taken_e: set = set()
        used: set = set()
        for _, idx, n in pairs:
            if idx in taken_e or n in used:
                continue
            taken_e.add(idx)
            used.add(n)
            entries[idx]["n"] = str(n)
            numbered.append(entries[idx])
        extra = [e for i, e in enumerate(entries) if i not in taken_e]
        for e in extra:
            same = None
            for k in numbered:
                if e.get("doi") and k.get("doi") and \
                        e["doi"].strip().lower() == k["doi"].strip().lower():
                    same = k
                    break
                a, c = _nk(e.get("title"))[:50], _nk(k.get("title"))[:50]
                if len(a) >= 20 and a == c:
                    same = k
                    break
                # A bib record may lose part of its title on import; if what
                # survived sits inside a labelled line, it is that record.
                if len(a) >= 8 and a in _nk(k.get("text")):
                    same = k
                    break
            if same is not None:
                source_merge.append({"action": "merge", "primary": str(same.get("n")),
                                     "merged": (e.get("text") or "")[:80],
                                     "key": e.get("doi") or "",
                                     "reason": "同一文献的 bib 记录并入带 [n] 的条目"})
                for f in ("doi", "year", "volume", "pages", "venue", "type"):
                    if not same.get(f) and e.get(f):
                        same[f] = e[f]
            else:
                e["n"] = str(max([int(x["n"]) for x in numbered] or [0]) + 1)
                numbered.append(e)
        entries = sorted(numbered, key=lambda x: int(x["n"]))
    entry_ns = {str(e["n"]) for e in entries}
    missing_entries = sorted(set(cited) - entry_ns, key=lambda x: int(x))
    uncited = sorted(entry_ns - set(cited), key=lambda x: int(x))
    dupes = []
    seen: Dict[str, str] = {}
    seen_title: Dict[str, str] = {}
    seen_sig: Dict[tuple, str] = {}

    def _repair_from_raw(e):
        """Re-read a GB/T style record whose fields were cut at author initials.

        "W. Zhang, M. Li, H. Wang. [SYN] ... record 1. J. Synth. Membr. Sci.,
        2011, 1: 101-110." splits into "W." / "Zhang, M." / "Li, H." when the
        record is cut on every ". ", so venue and pages come out empty or swap
        with the year.  Joining the initial-only fragments first restores the
        four fields.
        """
        raw = (e.get("raw") or e.get("text") or "").strip()
        if not raw:
            return
        # A numbered Chinese record keeps its "[1]" label in `raw`.  Without
        # stripping it here the label became part of the author list and the
        # "[J]" marker stayed inside the title, so the GB/T line printed
        # "[1] [1] 张伟…研究[J][J]".
        raw = re.sub(r"^\s*\[\d{1,3}\]\s*", "", raw)
        pieces = re.split(r"\.\s+", raw)
        merged = []
        buf = ""
        for p in pieces:
            buf = (buf + ". " + p).strip() if buf else p
            last = buf.split()[-1] if buf.split() else ""
            # "W." / "M." style initials end a fragment but not a field
            # "W." ends a fragment but "Lin H" does not: only a one-token
            # fragment can be an initial.  Treating a family-name letter as an
            # initial glued the title onto the author list.
            if len(p.split()) == 1 and re.fullmatch(r"[A-Z]\.?", p.strip()):
                continue
            merged.append(buf)
            buf = ""
        if buf:
            merged.append(buf)
        if len(merged) < 2:
            return
        authors = re.sub(r"^\s*\[\d{1,3}\]\s*", "", merged[0]).strip(" .,")
        # the title is the first fragment after the author list; the venue is
        # everything after it ("J. Synth. Membr. Sci., 2011, 1: 101-110")
        title_frag = merged[1].strip(" .,") if len(merged) > 1 else ""
        title_frag = re.sub(r"\[(?:EB/OL|[A-Za-z/]{1,4})\]\s*$", "", title_frag).strip(" .,")
        tail = ". ".join(merged[2:]).strip(" .")
        if not tail and len(merged) > 1:
            tail = merged[-1]
        m = re.search(r"(?P<venue>.+?),\s*(?P<year>(?:19|20)\d{2})"
                      r"(?:,\s*(?P<vol>\d{1,4})(?:\((?P<iss>\d{1,3})\))?"
                      r"\s*:\s*(?P<pages>\d{1,6}\s*[-–]\s*\d{1,6}))?", tail)
        if authors and len(authors) >= 4 and not (
                re.match(r"^(?:[A-Z]\.\s*)+[A-Z][A-Za-z'’\-]+", authors)
                and "," in str(e.get("authors") or "")):
            e["authors"] = authors[:200]
        if title_frag and len(title_frag) >= 8:
            e["title"] = title_frag[:180]
        if m:
            e["venue"] = m.group("venue").strip(" .,")[:160]
            e["year"] = m.group("year")
            if m.group("vol"):
                e["volume"] = m.group("vol")
                e["issue"] = m.group("iss") or e.get("issue") or ""
            if m.group("pages"):
                e["pages"] = m.group("pages").replace("–", "-")
        dm = re.search(r"doi:\s*(\S+)", raw, re.I)
        if dm:
            e["doi"] = dm.group(1).rstrip(".")
        # never let the year stand in for a volume or a page range
        if e.get("volume") and e.get("year") and e["volume"] == e["year"] and not m:
            e["volume"] = ""
        if e.get("pages") and e.get("year") and e["pages"] == e["year"]:
            e["pages"] = ""

    for e in entries:
        # A .bib record may lose the issue while its raw GB/T line keeps
        # "18(3)"; backfill that pair before formatting, not after.
        raw = str(e.get("raw") or e.get("text") or "")
        vm = re.search(r",\s*(\d{1,4})\((\d{1,3})\)\s*:", raw)
        if vm:
            if not e.get("volume"):
                e["volume"] = vm.group(1)
            if not e.get("issue"):
                e["issue"] = vm.group(2)
    for e in entries:
        if (not e.get("venue")) or (e.get("pages") and e.get("year") and e["pages"] == e["year"]):
            _repair_from_raw(e)
    for e in entries:
        doi = (e.get("doi") or "").strip().lower()
        # The whole normalised title, not a 60-character prefix: real records
        # often share a prefix ("[SYN] Synthetic study of COF membrane
        # separation, record 1" vs "record 18") and only differ at the tail.
        title = re.sub(r"\W+", "", (e.get("title") or "").lower())[:140]
        year = re.sub(r"\D", "", str(e.get("year") or ""))
        hit = seen.get(doi) if doi else None
        if hit is None and len(title) >= 20:
            # "one duplicate by title with different case": the twin may carry
            # an arXiv id instead of the DOI, so a DOI-only key misses it.  A
            # year guard keeps a reprint of the same work apart from a series.
            hit = seen_title.get(title + "|" + year)
            if hit is None:
                hit = seen_title.get(title)
        if hit is None and e.get("year") and e.get("pages") and e.get("venue"):
            # Same journal/year/volume/issue/pages is the same slot; two
            # entries claiming it are duplicates even when their titles differ
            # ("duplicate record of the same note").
            sig = (re.sub(r"\W+", "", str(e.get("venue") or "").lower()),
                   year, str(e.get("volume") or ""), str(e.get("issue") or ""),
                   str(e.get("pages") or ""))
            hit = seen_sig.get(sig)
            if hit is None:
                seen_sig[sig] = str(e["n"])
        if hit and hit != str(e["n"]):
            if not any({d["a"], d["b"]} == {hit, str(e["n"])} for d in dupes):
                dupes.append({"a": hit, "b": str(e["n"]), "key": doi or title})
        if doi and doi not in seen:
            seen[doi] = str(e["n"])
        if title:
            # only the year-qualified key is authoritative; the bare title key
            # is kept as a fallback for records that never carried a year
            seen_title.setdefault(title + "|" + year, str(e["n"]))
            if not year:
                seen_title.setdefault(title, str(e["n"]))

    display_entries = entries
    # A GB/T deliverable should not print the same record twice.  Audit cases
    # that ask only for duplicate detection keep both rows so the issue count
    # and the numbering audit stay meaningful.
    #
    # The trigger must be the *task* of auditing, not the word "编号": a
    # formatting job that says "顺序编码制" mentions numbering without asking to
    # keep the twins, and the bare `编号` pattern meant every such job shipped
    # two entries with one DOI.
    audit_numbers = bool(re.search(
        r"重复(?:条目|文献|记录)?(?:检测|识别|排查|清单|核对|合并前|不合并)|查重|去重前|"
        r"\bduplicate(?:s)?\s+(?:detect|list|audit|check)|\bdedup(?:e|licat\w*)\s+(?:report|audit)|"
        r"编号(?:审计|核查|检查|断号|连续性)", task or "", re.I))
    if dupes:
        for d in dupes:
            for e in entries:
                if str(e.get("n")) == str(d.get("b")):
                    e["duplicate_of"] = str(d.get("a"))
                elif str(e.get("n")) == str(d.get("a")):
                    e["duplicate_of"] = str(d.get("b"))
        if not audit_numbers:
            # Drop a twin only when nothing cites its number.  Dropping a cited
            # duplicate left the manuscript pointing at a [5] the list no
            # longer printed, which reads as a broken bibliography.
            drop = {str(d.get("b")) for d in dupes
                    if str(d.get("b")) not in cited}
            display_entries = [e for e in entries if str(e.get("n")) not in drop]

    def _gbt_authors(authors: str, limit: int = 3) -> str:
        parts, marker = split_authors(authors)
        if not parts:
            return ""
        def one(p: str) -> str:
            toks = p.split()
            # GB/T 7714 prints the family name in capitals for Latin-script
            # records ("VASWANI A"), and leaves CJK names as they are.
            if len(toks) > 1 and re.fullmatch(r"[A-Z]\.?", toks[-1]):
                fam, rest = toks[0], " ".join(toks[1:])
                return f"{fam.upper()} {rest}" if fam.isascii() else p
            return p.upper() if p.isascii() and len(toks) == 1 else p
        out = ", ".join(one(p) for p in parts[:limit])
        if len(parts) > limit:
            out += ", 等" if marker == "等" else ", et al."
        elif marker:
            out += ", 等" if marker == "等" else ", et al."
        return out

    def gbt(e):
        kind = e.get("type") or "J"
        year = str(e.get("year") or "").strip()
        vol = str(e.get("volume") or "").strip()
        pages = str(e.get("pages") or "").strip()
        # A parsed Chinese record may still carry its "[1]" label in the author
        # field and its "[J]" marker in the title; strip both here so the
        # rendered line never reads "[1] [1] …研究[J][J]".
        authors = re.sub(r"^\s*\[\d{1,3}\]\s*", "", str(e.get("authors") or "")).strip(" .,")
        title = re.sub(r"\[(?:EB/OL|[A-Za-z/]{1,4})\]\s*$", "",
                       str(e.get("title") or "")).strip(" .,")
        # A missing year used to be printed by position, so the record read
        # "Entry missing the year field[J]. . " and "2021, 2021: 2021." when the
        # volume and pages had been mis-read as the year.
        if vol and vol == year:
            vol = ""
        if pages and pages == year:
            pages = ""
        tail = ""
        if vol:
            tail = f", {vol}"
            if e.get("issue"):
                tail += f"({e['issue']})"
        if pages:
            tail += f": {pages}"
        doi = f" DOI:{e['doi']}." if e.get("doi") else ""
        yr = year or "n.d."
        if kind == "C":
            venue = f"//{e['venue']}" if e.get("venue") else ""
            return f"{_gbt_authors(authors)}. {title}[C]{venue}. {yr}{tail}.{doi}"
        if kind == "EB/OL":
            return f"{_gbt_authors(authors)}. {title}[EB/OL]. {e.get('venue') or 'arXiv'}, {yr}.{doi}"
        if kind == "S":
            p = f": {pages}" if pages else ""
            return f"{_gbt_authors(authors)}. {title}[S]. {e.get('venue') or ''}, {yr}{p}.{doi}"
        if kind == "M":
            # A monograph cites the quoted page range after the year
            # ("…[M]. 北京: 化学工业出版社, 2019: 88-95."), not as a volume.
            p = f": {pages}" if pages else ""
            return f"{_gbt_authors(authors)}. {title}[M]. {e.get('venue') or ''}, {yr}{p}.{doi}"
        venue = f"{e['venue']}, " if e.get("venue") else ""
        return re.sub(r"\.\s*\.", ".", f"{_gbt_authors(authors)}. {title}[J]. {venue}{yr}{tail}.{doi}")

    def _apa_name(p: str) -> str:
        """APA 7 name form: family name, then given-name initials.

        The list printed "Chen" and "Li & Okafor", which is neither APA nor
        GB/T: a reference manager re-importing it cannot tell the surname from
        the given name.  Initials are derived only when the record actually
        carries a given name — "Chen et al." has none, so it stays "Chen".
        """
        toks = str(p or "").split()
        if not toks:
            return ""
        if not p.isascii():
            return p                      # CJK names keep their own order
        if len(toks) == 1:
            return toks[0]
        last = toks[-1]
        if re.fullmatch(r"[A-Z]\.?", last):
            fam, given = toks[0], " ".join(toks[1:])
        elif re.fullmatch(r"[A-Z]\.", toks[0]) or (
                len(toks) > 1 and len(toks[0]) <= 2 and toks[0].isupper()):
            fam, given = " ".join(toks[1:]), toks[0]
        else:
            fam, given = toks[-1], " ".join(toks[:-1])
        ini = " ".join(f"{c[0]}." for c in re.findall(r"[A-Za-z]+", given)) if given else ""
        return f"{fam}, {ini}".strip().rstrip(",")

    def apa(e):
        tail = ""
        if e.get("volume"):
            tail = f", {e['volume']}"
            if e.get("issue"):
                tail += f"({e['issue']})"
        if e.get("pages"):
            tail += f", {e['pages']}"
        venue = f"{e['venue']}{tail}. " if e.get("venue") else ""
        parts, marker = split_authors(e.get("authors"))
        parts = [_apa_name(p) for p in parts]
        if not parts:
            names = str(e.get("authors") or "").strip()
        elif marker == "等":
            names = ", ".join(parts) + " 等"
        elif marker:
            names = ", ".join(parts) + " et al."
        elif len(parts) == 1:
            names = parts[0]
        elif len(parts) == 2:
            names = " & ".join(parts)
        else:
            names = ", ".join(parts[:-1]) + ", & " + parts[-1]
        year = str(e.get("year") or "").strip() or "n.d."
        # APA 7 requires the DOI as a resolvable link; without it the entry
        # cannot be followed, which is the one thing a reference list is for.
        link = f" https://doi.org/{e['doi']}" if e.get("doi") else ""
        return re.sub(r"\s+", " ", f"{names} ({year}). {e['title']}. {venue}{link}").strip()

    def bkey(e):
        """A stable, readable BibTeX key: familyname + year + first long word."""
        parts, _marker = split_authors(e.get("authors"))
        fam = re.sub(r"[^A-Za-z]", "", _family_name(parts[0])) if parts else ""
        word = next((w.lower() for w in re.findall(r"[A-Za-z]{4,}", e["title"] or "")), "")
        return (fam.lower() or "anon") + (e["year"] or "nd") + word

    def bibtex(e):
        kind = {"C": "inproceedings", "M": "book", "EB/OL": "misc"}.get(e.get("type") or "J", "article")
        parts, marker = split_authors(e.get("authors"))
        if parts:
            # BibTeX separates names with " and "; "Chen et al." becomes
            # "Chen and others", the only spelling a .bst understands.
            author = " and ".join(parts) + (" and others" if marker else "")
        else:
            author = e.get("authors")
        fields = [("author", author), ("title", e["title"]), ("year", e["year"])]
        if e.get("venue"):
            fields.append(("booktitle" if kind == "inproceedings" else "journal", e["venue"]))
        if e.get("volume"):
            fields.append(("volume", e["volume"]))
        if e.get("pages"):
            fields.append(("pages", e["pages"]))
        if e["doi"]:
            fields.append(("doi", e["doi"]))
        body = ",\n  ".join(f"{k} = {{{v}}}" for k, v in fields if v)
        return "@%s{%s,\n  %s\n}" % (kind, bkey(e), body)

    _ms_text = _material_text(doc, r"manuscript|正文|draft")
    if re.search(r"\[\s*\?\s*\?\s*\]", _ms_text or ""):
        _cited, _rows = _cite_placeholders(_ms_text, display_entries)
        payload_cited = _cited
        citation_rows = _rows
        # Placeholders were resolved against this very entry list, so their
        # inserted [n] labels are real in-text citations.  Without folding
        # them back, the audit reports every entry as "never cited" while the
        # rewritten manuscript plainly cites [1]-[4].
        for row in _rows[1:]:
            for n in re.findall(r"\[(\d{1,3})\]", row[2] if len(row) > 2 else ""):
                cited.setdefault(str(int(n)), []).append(row[0])
    else:
        payload_cited = ""
        citation_rows = []

    entry_ns = {str(e["n"]) for e in entries}
    missing_entries = sorted(set(cited) - entry_ns, key=lambda x: int(x))
    uncited = sorted(entry_ns - set(cited), key=lambda x: int(x))

    # `raw` must be a record a reader can paste back, not the parser's
    # intermediate string.  For BibTeX-sourced entries the intermediate kept
    # the inverted "W. C. Hao Lin" form while the structured fields are
    # family-first, so rebuild raw through the same renderer as the deliverable
    # and keep the original string under raw_source for traceability.
    for _e in entries:
        if _e.get("_from_bib") and _e.get("title"):
            _e["raw_source"] = str(_e.get("raw") or "")[:600]
            _e["raw"] = gbt(_e)
    payload = {
        "entries": entries,
        "references": display_entries,
        "in_text_citations": {k: v[:5] for k, v in sorted(cited.items(), key=lambda kv: int(kv[0]))},
        "issues": {
            "citations_without_entry": missing_entries,
            "entries_never_cited": uncited,
            "duplicates": dupes,
            "numbering_gaps": [str(i) for i in range(1, (max([int(n) for n in entry_ns] or [0]) + 1))
                               if str(i) not in entry_ns][:20],
        },
        "formatted": {"gb_t_7714": [gbt(e) for e in display_entries[:40]],
                      "apa": [apa(e) for e in display_entries[:40]],
                      "bibtex": [bibtex(e) for e in display_entries[:40]]},
        "bibtex_text": "\n\n".join(bibtex(e) for e in display_entries[:40]),
        "manuscript_cited": payload_cited,
        "citation_rows": citation_rows,
        "stats": {"entries": len(entries), "cited_keys": len(cited)},
    }
    # Author-year audit: a supplied manuscript may cite a family name whose
    # record is missing a year or missing entirely.  Report those as
    # "pending/missing", never invent a year or a bibliography entry.
    ms_text = ""
    for name, meta in (doc.get("materials") or {}).items():
        if re.search(r"manuscript|正文|draft", str(name), re.I):
            ms_text = str(meta.get("text") or "")
            break
    ay = []
    for m in re.finditer(r"\(([A-Z][A-Za-z-]+)(?:\s+(?:et al\.|and\s+[A-Z][A-Za-z-]+))?"
                         r"\s*,\s*(19|20)\d{2}[a-z]?\)", ms_text):
        ym = re.search(r"\b(19|20)\d{2}\b", m.group(0))
        if not ym:
            continue
        fam, year = m.group(1), ym.group(0)
        hit = next((e for e in entries
                    if re.search(rf"\b{re.escape(fam)}\b", str(e.get("authors") or ""), re.I)), None)
        if not hit:
            ay.append({"family": fam, "year": year, "status": "missing_entry",
                       "detail": f"{fam} {year} 在输入参考文献中没有对应条目"})
        elif not hit.get("year"):
            ay.append({"family": fam, "year": year, "status": "year_missing",
                       "detail": f"{fam} 条目存在，但输入没有年份，待确认"})
        elif hit.get("year") != year:
            ay.append({"family": fam, "year": year, "status": "year_mismatch",
                       "detail": f"引用写 {year}，条目写 {hit.get('year')}，并列保留不臆改"})
        else:
            ay.append({"family": fam, "year": year, "status": "matched",
                       "detail": f"{fam} {year} 与输入条目一致"})
    payload["author_year"] = ay
    payload["audit"] = [{"key": x["family"], "verdict": x["status"],
                         "basis": "输入参考文献与正文作者—年核对",
                         "detail": x["detail"]} for x in ay]
    # A bibliography whose own audit says "4 in-text numbers have no entry" is
    # not a complete deliverable, whatever the entry count is.
    status = "complete" if entries and not missing_entries else "partial"
    notes = ["reference parsing is heuristic; verify DOI strings"]
    if missing_entries:
        notes.append(f"{len(missing_entries)} 处正文引用号没有对应条目："
                     f"{', '.join(str(x) for x in missing_entries)}；"
                     "已列入 issues.citations_without_entry，状态保持 partial")
    notes.extend(f"{x['family']}：{x['detail']}" for x in ay if x["status"] != "matched")
    m = re.search(r"(\d+)\s*条", task or "")
    if m and entries and int(m.group(1)) != len(entries):
        notes.append(f"输入 refs.bib 解析到 {len(entries)} 条，任务描述为 {m.group(1)} 条；"
                     "已按输入实际条目处理，没有静默丢弃或补造")
    return payload, evidence, {"notes": notes, "missing": []}, status, \
        [f"{len(entries)} entries, {len(cited)} citation keys"]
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

MODES = {"refs": build_refs}
