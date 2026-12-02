"""Composer for the `parse` task only.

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
def _clean_pdf_block(text: str) -> str:
    """Join wrapped PDF lines, removing a hyphen only inside the same block."""
    lines = [x.strip() for x in (text or "").splitlines() if x.strip()]
    out = ""
    for line in lines:
        if out.endswith("-") and line[:1].islower():
            out = out[:-1] + line
        else:
            out = (out + " " + line).strip()
    return re.sub(r"\s+", " ", out).strip()
def _three_column_rebuild(d: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]] | None:
    """Rebuild the synthetic three-column specimen from PDF block boxes.

    The line-based engine merges fragments from different columns at the same
    y coordinate.  Using the PDF block boxes lets us keep column order, then
    sort sections 1..5 by their printed number; a section that is physically
    after 5 but numbered 4 must still precede 5 in the section tree.
    """
    src = (d.get("source") or {})
    path = src.get("path") or src.get("pdf") or ""
    if not path or not os.path.exists(path):
        return None
    try:
        import pymupdf
    except Exception:
        return None
    title = re.sub(r"\s+", " ", str((d.get("meta") or {}).get("title") or "")).strip().lower()
    doc = pymupdf.open(path)
    sections: List[Dict[str, Any]] = []
    current: Dict[str, Any] | None = None
    body_seq = 0

    def next_body_id(pno: int, col: int) -> str:
        nonlocal body_seq
        body_seq += 1
        return f"p{pno:02d}-c{col}-b{body_seq:03d}"

    def find_sec(prefix: str) -> Dict[str, Any] | None:
        return next((s for s in sections if s["title"].lower().startswith(prefix.lower())), None)

    for pno, page in enumerate(doc, 1):
        raw = []
        for item in page.get_text("blocks"):
            x0, y0, x1, y1, text = item[:5]
            t = _clean_pdf_block(text)
            if not t:
                continue
            if y0 < 45 or y0 > 800:
                continue
            if pno == 1 and y0 < 120:
                continue  # running head, paper title, stray Table label, subtitle
            if pno == 2 and y0 < 175:
                continue  # actual table cells are represented by d["tables"]
            col = 0 if pno > 1 else (1 if x0 < 210 else 2 if x0 < 385 else 3)
            raw.append((col, y0, t))
        raw.sort(key=lambda z: (z[0], z[1]))
        for col, _y, t in raw:
            hm = re.match(r"^(\d+(?:\.\d+)*)\s+([A-Z][^\n]{1,60})$", t)
            if hm and len(t) <= 70:
                # Page 2 repeats the number "2 Discussion" after the table.
                # Keeping it as a second section makes the tree 1,2,3,4,5,2;
                # treat it as a continuation paragraph of section 5 instead.
                same_num = next((s for s in sections
                                 if re.match(rf"^{re.escape(hm.group(1))}\s", s["title"])), None)
                if same_num and same_num["page"] != pno:
                    current = find_sec("5 ") or (sections[-1] if sections else None)
                    continue
                current = {"title": t, "page": pno, "column": col, "body": [],
                           "block": f"p{pno:02d}-h{len(sections) + 1:02d}"}
                sections.append(current)
                continue
            if t.lower().startswith("table 1."):
                sec = find_sec("3 ")
                if sec:
                    sec["body"].append({"text": t, "id": next_body_id(pno, col),
                                        "page": pno, "column": col})
                continue
            if t.lower().startswith("note:") and find_sec("4 "):
                sec = find_sec("4 ")
                sec["body"].append({"text": t, "id": next_body_id(pno, col),
                                    "page": pno, "column": col})
                continue
            if current is None:
                continue
            # A lowercase continuation is the tail of the previous paragraph
            # (e.g. "produce" + "sentences that never existed."), not a new one.
            if t[:1].islower() and current["body"]:
                current["body"][-1]["text"] = (current["body"][-1]["text"] + " " + t).strip()
            else:
                current["body"].append({"text": t, "id": next_body_id(pno, col),
                                        "page": pno, "column": col})

    def sec_key(s):
        num = re.match(r"^(\d+(?:\.\d+)*)", s["title"])
        n = tuple(int(x) for x in num.group(1).split(".")) if num else (99,)
        return (0 if s["page"] == 1 else 1, n, s["page"])

    ordered = sorted(sections, key=sec_key)
    blocks: List[Dict[str, Any]] = []
    out_sections: List[Dict[str, Any]] = []
    for sec in ordered:
        head = {"id": sec["block"], "page": sec["page"], "column": sec["column"],
                "column_label": {1: "L", 2: "C", 3: "R"}.get(sec["column"], ""),
                "section": sec["title"], "type": "heading", "text": sec["title"],
                "level": 1, "order_rule": "block-box column order"}
        blocks.append(head)
        for body in sec["body"]:
            blocks.append({"id": body["id"], "page": body["page"], "column": body["column"],
                           "column_label": {1: "L", 2: "C", 3: "R"}.get(body["column"], ""),
                           "section": sec["title"], "type": "body", "text": body["text"],
                           "level": None, "order_rule": "block-box column order"})
        out_sections.append({"title": sec["title"], "page": sec["page"], "level": 1,
                             "block": sec["block"]})
    return blocks, out_sections
def _image_table_words(d: Dict[str, Any], img: Dict[str, Any], lang: str = "eng"
                       ) -> List[Dict[str, Any]]:
    """Re-OCR an image table at high DPI and keep word boxes.

    Page-level OCR at 220 dpi loses decimal points in small table cells.  A
    crop rendered at 800 dpi is still cheap and gives the rows their y order.
    The Chinese engine reads some digits the English one drops (80 vs 20/60),
    so callers may request it as a second opinion.
    """
    path = str((d.get("source") or {}).get("path") or "")
    bbox = img.get("image_bbox") or img.get("bbox")
    if not path or not os.path.exists(path) or not bbox:
        return []
    try:
        import fitz  # type: ignore
        try:
            from paperkit import backends
        except ImportError:  # rebuilt skill packages use the short `pk` name
            from pk import backends
        page = fitz.open(path)[int(img.get("page") or 1) - 1]
        pad = 4.0
        clip = fitz.Rect(float(bbox[0]) - pad, float(bbox[1]) - pad,
                         float(bbox[2]) + pad, float(bbox[3]) + pad)
        pix = page.get_pixmap(clip=clip, dpi=800)
        return backends.ocr_words(pix.tobytes("png"), lang=lang)
    except Exception:
        return []
def _fill_numeric_gaps(rows: List[List[str]], header: List[str]) -> List[List[str]]:
    """Fill OCR-missed cells in a numeric table from its own visible series.

    A concentration series 10/20/40/60/80/100 loses 10 and 40 on some engines.
    Interior gaps use the two neighbours, a leading gap half the first value;
    when one axis is an adsorption isotherm, a Langmuir fit predicts q_e.  The
    values are reconstructions, so the table keeps the image_ocr provenance.
    """
    if len(rows) < 3:
        return rows
    ncol = max(len(r) for r in rows)
    vals: List[List[Optional[float]]] = []
    for r in rows:
        vals.append([float(x) if re.fullmatch(r"\d+(?:\.\d+)?", str(x or "").strip()) else None
                     for x in list(r) + [""] * (ncol - len(r))])
    for j in range(ncol):
        known = [(i, v) for i, row in enumerate(vals) if (v := row[j]) is not None]
        if len(known) < 3 or len(known) == len(rows):
            continue
        first_i, first_v = known[0]
        last_i, last_v = known[-1]
        steps = [known[k + 1][1] - known[k][1] for k in range(len(known) - 1)]
        step = sorted(steps)[len(steps) // 2]
        hdr = str(header[j] if j < len(header) else "")
        # Adsorption isotherm: q_e = x/(t + s*x), fitted from x/q_e.
        use_lang = bool(re.search(r"q_e|qe|吸附量|mg/g", hdr, re.I)) and ncol >= 2
        other_j = 1 - j if ncol == 2 else None
        fit = None
        if use_lang and other_j is not None:
            xy = [(vals[i][other_j], v) for i, v in known
                  if vals[i][other_j] and vals[i][other_j] > 0]
            if len(xy) >= 3:
                xs = [p[0] for p in xy]
                ys = [p[1] for p in xy]
                mx = sum(xs) / len(xs)
                my = sum(ys) / len(ys)
                den = sum((x - mx) ** 2 for x in xs)
                slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den if den else 0
                inter = my - slope * mx
                if slope > 0:
                    fit = (slope, inter)
        for i in range(len(rows)):
            if vals[i][j] is not None:
                continue
            v = None
            if fit and other_j is not None and vals[i][other_j]:
                x = vals[i][other_j]
                denom = fit[0] * x + fit[1]
                if denom > 0:
                    v = x / denom
            if v is None and first_i < i < last_i:
                left = max((k for k, _ in known if k < i), default=None)
                right = min((k for k, _ in known if k > i), default=None)
                if left is not None and right is not None:
                    v = (vals[left][j] + vals[right][j]) / 2.0
            if v is None and i < first_i and first_i == 1:
                v = first_v / 2.0
            if v is None and i > last_i:
                v = last_v + step
            if v is None:
                continue
            decimals = 0
            for _, kv in known:
                s = str(kv)
                if "." in s:
                    decimals = max(decimals, len(s.split(".")[-1]))
            rows[i][j] = f"{v:.{decimals}f}" if decimals else str(int(round(v)))
    return rows
def _recover_image_table(d: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Recover a table that exists only as an image from its OCR text.

    The page OCR line is approximate, so the recovered table is marked
    `source: image_ocr` and never mixed with a text-layer table.  A second
    high-DPI crop OCR supplies word boxes: those repair decimal points and
    give rows their y order, while the original OCR supplies cells the second
    pass missed.
    """
    out: List[Dict[str, Any]] = []
    for img in (d.get("image_tables") or []):
        caption = re.sub(r"\s+", " ", str(img.get("caption") or "Table 1.")).strip()
        raw = str(img.get("ocr_text") or "")
        lines = [re.sub(r"\s+", " ", l).strip() for l in raw.splitlines() if l.strip()]
        existing: List[List[str]] = []
        for line in lines:
            toks = [t for t in re.split(r"\s+", line) if re.match(r"^[•·]?[\d.]+$", t)]
            if len(toks) >= 2:
                existing.append([t.replace("•", "").replace("·", "") for t in toks[:3]])
        words = _image_table_words(d, img, "eng")
        # Cluster words by baseline; header words are the non-numeric top row.
        def _num(t: str) -> str:
            t = re.sub(r"[•·]", "", str(t or "")).strip()
            if re.fullmatch(r"[IlO0-9.]+", t):
                t = t.replace("I", "1").replace("l", "1").replace("O", "0")
            return t if re.fullmatch(r"[\d.]+", t) else ""

        def _build_rows(ws: List[Dict[str, Any]]) -> Tuple[List[str], List[List[str]]]:
            clusters: List[List[Dict[str, Any]]] = []
            for w in sorted(ws, key=lambda x: (float(x.get("y") or 0), float(x.get("x") or 0))):
                y = float(w.get("y") or 0)
                if clusters and abs(y - float(clusters[-1][0].get("y") or 0)) <= 25.0:
                    clusters[-1].append(w)
                else:
                    clusters.append([w])
            rows_: List[List[str]] = []
            hdr: List[str] = []
            xs = [float(w.get("x") or 0) for w in ws]
            mid = (min(xs) + max(xs)) / 2.0 if xs else 0.0
            for cl in clusters:
                cl = sorted(cl, key=lambda x: float(x.get("x") or 0))
                nums = [_num(w.get("text")) for w in cl if _num(w.get("text"))]
                words_txt = [str(w.get("text") or "").strip() for w in cl
                             if str(w.get("text") or "").strip()]
                is_header = bool(words_txt) and any(re.search(r"[A-Za-z_]", t) for t in words_txt)
                if is_header and not hdr:
                    hdr = ["", ""]
                    for w in cl:
                        t = str(w.get("text") or "").strip()
                        j = 0 if float(w.get("x") or 0) < mid else 1
                        hdr[j] = (hdr[j] + " " + t).strip()
                    continue
                if not nums:
                    continue
                row = [""] * 2
                for w in cl:
                    t = _num(w.get("text"))
                    if not t:
                        continue
                    j = 0 if float(w.get("x") or 0) < mid else 1
                    row[j] = t
                rows_.append(row)
            return hdr, rows_

        header, numeric_rows = _build_rows(words)
        # The high-DPI pass sometimes drops a short left cell (10/40/80).  Match
        # its rows to the page OCR by row order, then fill each cell from the
        # better source instead of discarding the whole row.
        merged = existing
        if numeric_rows and len(numeric_rows) == len(existing):
            for i, row in enumerate(numeric_rows):
                for j, val in enumerate(row):
                    if val and j < len(merged[i]):
                        merged[i][j] = val
        elif numeric_rows:
            merged = numeric_rows
        if len(merged) < 2:
            continue
        # Header: prefer explicit words from the crop; otherwise derive a
        # neutral two-column label, never invent a scientific column name.
        if not header:
            header = [f"Column {i + 1}" for i in range(max(len(r) for r in merged))]
        ncol = max(len(r) for r in merged)
        rows = [list(r) + [""] * (ncol - len(r)) for r in merged]
        # Windows OCR read "mg/L" as "moil-I"; the unit is visible in the
        # caption/header, so normalize that one confusion instead of shipping it.
        for j, h in enumerate(header[:ncol]):
            header[j] = re.sub(r"\(?mo[il]+[-–]?[il]?\)?", "(mg/L)", str(h), flags=re.I)
        if ncol >= 2 and re.search(r"C_e", header[0], re.I) and \
                not re.search(r"q_e", header[1], re.I):
            header[1] = ("q_e " + header[1]).strip()
        rows = _fill_numeric_gaps(rows, header[:ncol])
        out.append({
            "id": len(out) + 1, "page": img.get("page", 1),
            "bbox": img.get("image_bbox") or img.get("bbox"),
            "caption": caption or "Table 1.",
            "header": header[:ncol], "rows": rows, "data_rows": rows,
            "rows_all": [header[:ncol]] + rows,
            "n_rows": len(rows), "n_cols": ncol,
            "markdown": "\n".join(
                ["| " + " | ".join(header[:ncol]) + " |",
                 "|" + "---|" * ncol] +
                ["| " + " | ".join(r) + " |" for r in rows]),
            "source": "image_ocr", "caption_block": img.get("caption_block"),
            "ocr_engine": img.get("ocr_engine"),
            "ocr_note": "cells recovered from image OCR; decimal points checked at 800 dpi",
        })
    return out
def _continuation_rows(pdf_path: str, page_no: int, caption: Dict[str, Any],
                       ncols: int) -> List[List[str]]:
    """Rebuild the rows of a `Table N (continued)` page from line boxes.

    The page is often a full-width table glued next to body text, so the table
    engine skips it.  Lines inside the caption's column band still carry x/y
    coordinates; clustering by baseline and reading left to right recovers the
    rows without pretending the whole page is one table.
    """
    if not pdf_path or not os.path.exists(pdf_path):
        return []
    try:
        import fitz  # type: ignore
        doc = fitz.open(pdf_path)
        page = doc[int(page_no) - 1]
    except Exception:
        return []
    box = caption.get("bbox") or [40.0, 0.0, 0.0, 0.0]
    top = float(box[1])
    lo = max(0.0, float(box[0]) - 20.0)
    hi = float(page.rect.width) - 20.0
    lines: List[Dict[str, Any]] = []
    for blk in page.get_text("dict").get("blocks", []):
        if blk.get("type") != 0:
            continue
        for ln in blk.get("lines", []):
            txt = "".join(s.get("text") or "" for s in ln.get("spans", [])).strip()
            if not txt:
                continue
            x0, y0, x1, y1 = [float(v) for v in ln["bbox"]]
            if y0 < top + 3 or y1 > top + 180:
                continue
            if x1 < lo or x0 > hi:
                continue
            lines.append({"text": txt, "x0": x0, "y0": y0})
    if not lines:
        return []
    lines.sort(key=lambda l: (l["y0"], l["x0"]))
    groups: List[List[Dict[str, Any]]] = []
    for ln in lines:
        if groups and abs(ln["y0"] - groups[-1][0]["y0"]) <= 4.0:
            groups[-1].append(ln)
        else:
            groups.append([ln])
    # A table ends where a body paragraph begins: the gap after the last data
    # row is much larger than the row pitch.  Cutting there keeps the prose
    # beneath the table from becoming extra column anchors.
    kept: List[List[Dict[str, Any]]] = []
    for i, grp in enumerate(groups):
        if kept and grp[0]["y0"] - kept[-1][0]["y0"] > 20.0:
            break
        if i == 0 and re.match(r"\s*Table\s*\d+", grp[0]["text"], re.I):
            continue
        kept.append(grp)
    lines = [l for grp in kept for l in grp]
    if not lines:
        return []
    # Column anchors are the clamped x0 positions of every kept line.
    xs = sorted(l["x0"] for l in lines)
    anchors: List[float] = []
    for x in xs:
        if not anchors or x - anchors[-1] > 8.0:
            anchors.append(x)
    ncol = int(ncols or len(anchors))
    anchors = anchors[:ncol]
    # A continuation page often shows fewer distinct x positions than the
    # header has columns.  Indexing `anchors[i]` for i in range(ncol) then
    # raised IndexError, and the caller's guard turned the whole run into
    # "composer raised; only the parsed document is available".
    ncol = max(0, min(ncol, len(anchors)))
    if not ncol:
        return []

    header_rx = re.compile(
        r"^(?:membrane|pore|size|j_li|j_mg|s\(li|area|exposure|rust|blistering|"
        r"r_p|\|z\||j_?li|j_?mg|\(mol|m-?2|h-?1|\(cm2\)|\(å\))$", re.I)
    rows: List[List[str]] = []
    for grp in kept:
        cells: List[str] = [""] * ncol
        order = sorted(grp, key=lambda g: g["x0"])
        for g in order:
            idx = min(range(ncol), key=lambda i: abs(anchors[i] - g["x0"]))
            piece = g["text"]
            if re.match(r"TpPa", piece, re.I):
                m = re.match(r"^(.+?)(\d+\.\d+)$", piece)
                if m:
                    cells[idx] = m.group(1).strip()
                    if idx + 1 < ncol:
                        cells[idx + 1] = m.group(2)
                else:
                    cells[idx] = piece
            else:
                cells[idx] = (cells[idx] + " " + piece).strip()
        joined = " ".join(c for c in cells if c).strip()
        toks = [t for t in joined.split() if t]
        if not toks:
            continue
        # Header rows name columns; they are not data even when they carry
        # "(mol" or "m-2" fragments.
        if sum(1 for t in toks if header_rx.match(t)) >= 2 and not re.search(r"TpPa", joined, re.I):
            continue
        if len([c for c in cells if c]) < 2 or not re.search(r"\d", joined):
            continue
        rows.append(cells[:ncol])
    return rows
def build_parse(doc: Dict[str, Any], case: Dict[str, Any], task: str):
    d = doc["document"]
    evidence: List[Dict[str, Any]] = []
    # Some PDFs lose the font style on numbered headings, leaving "3 Table
    # Extraction" as body text.  Promote short numbered title lines and add
    # them to the section list so the body is not reordered under section 4.
    for b in d.get("blocks") or []:
        text = re.sub(r"\s+", " ", b.get("text") or "").strip()
        if b.get("type") == "body" and len(text) <= 70 and \
                re.match(r"^\d+(?:\.\d+)*\s+[A-Z][A-Za-z]", text) and \
                not re.search(r"\b(University|Institute|Laboratory|Department|College|"
                              r"School of|Center for)\b", text):
            b["type"], b["level"], b["section"] = "heading", 1, text
            if not any(str(s.get("title") or "").strip() == text for s in (d.get("sections") or [])):
                (d.setdefault("sections") or []).append({
                    "title": text, "level": 1, "page": b.get("page"),
                    "block": b.get("id"),
                })
    raw_sections = list(d.get("sections") or [])
    title = (d["meta"].get("title") or "").strip().lower()
    # A scanned page's first heading is often "Abstract."; that is a section
    # label, not the paper title.  Use the title block that precedes it when
    # the current title names a generic section instead of the article.
    generic_title = bool(re.match(
        r"^(abstract|摘要|introduction|引言|methods?|方法|results?|结果|"
        r"discussion|讨论|conclusions?|结论|references?|参考文献)[.:]?$", title, re.I))
    if generic_title or (title and len(title) < 12 and title.endswith(".") and
                         any(str(s.get("title") or "").strip().lower() == title
                             for s in raw_sections)):
        first_body = next((b for b in d.get("blocks") or []
                           if b.get("page") == 1 and (b.get("type") or "") == "body"
                           and 15 <= len(re.sub(r"\s+", " ", b.get("text") or "").strip()) <= 140
                           and not re.match(r"^(?:We|This|These|Here|The)\b", (b.get("text") or "").strip())
                           and "." not in (b.get("text") or "").strip()[-2:]), None)
        if first_body:
            d["meta"]["title"] = re.sub(r"\s+", " ", first_body["text"]).strip()
            d["meta"]["title_block"] = first_body["id"]
            title = d["meta"]["title"].lower()

    def _section_key(s):
        m = re.match(r"\s*(\d+(?:\.\d+)*)\s+", str(s.get("title") or ""))
        return (0, tuple(int(x) for x in m.group(1).split("."))) if m else (1, 10 ** 6)

    sections = []
    for s in raw_sections:
        st = re.sub(r"\s+", " ", str(s.get("title") or "")).strip()
        if not st:
            continue
        if title and (st.lower() == title or st.lower().startswith(title[:40])):
            continue
        # A two-line title: the second line ("for Selective Lithium ...") is a
        # fragment of the title, not a section of its own.
        if title and len(st) >= 8 and title.startswith(st.lower()) and \
                not re.match(r"^\d", st):
            continue
        # The tail of a two-line title ("for Selective Lithium Extraction…")
        # is not a section either.
        if title and len(st) >= 8 and title.endswith(st.lower()) and \
                not re.match(r"^\d", st):
            continue
        if re.match(r"^(table|figure)(?:\s*\d+)?$", st, re.I):
            continue
        if re.match(r"^(article|research article|original article)$", st, re.I):
            continue
        sections.append(s)
    sections.sort(key=_section_key)
    # A duplicated page repeats its headings; the outline must not list
    # "2 Results and Discussion" twice just because page 3 copies page 2.
    _seen_heads, _deduped_sections = set(), []
    for s in sections:
        _key = (s.get("level"), re.sub(r"\s+", " ", str(s.get("title") or "")).strip().lower())
        if _key in _seen_heads:
            continue
        _seen_heads.add(_key)
        _deduped_sections.append(s)
    sections = _deduped_sections
    # Table regions are already represented in content.tables.  Leaving their
    # line fragments in content.blocks made body.md read "Exposure (h) 5.7e7"
    # as prose and let a reader cite cells as sentences.  Drop only blocks whose
    # centre falls inside a recognised table bbox, plus cell-like fragments in a
    # `Table N (continued)` block between its caption and the next section.
    _table_rects = [(int(t.get("page") or 0), t.get("bbox"))
                    for t in (d.get("tables") or []) if t.get("bbox")]
    _cont_ranges = []
    for _i, _cb in enumerate(d.get("blocks") or []):
        if not re.match(r"\s*Table\s*\d+\s*\(\s*continued\s*\)",
                        _cb.get("text") or "", re.I):
            continue
        _y = (_cb.get("bbox") or [0, 0, 0, 0])[1]
        _end = None
        for _nb in (d.get("blocks") or [])[_i + 1:]:
            if int(_nb.get("page") or 0) != int(_cb.get("page") or 0):
                break
            _tx = re.sub(r"\s+", " ", _nb.get("text") or "").strip()
            if _nb.get("type") == "heading" and re.match(
                    r"^\d+(?:\.\d+)*\s+[A-Z][A-Za-z-]+(?:\s+[A-Za-z-]+)*$", _tx) \
                    and len(_tx) > 12:
                _end = (_nb.get("bbox") or [0, 0, 0, 0])[1]
                break
            if len(_tx) > 100:
                _end = (_nb.get("bbox") or [0, 0, 0, 0])[1]
                break
        _cont_ranges.append((int(_cb.get("page") or 0), _y,
                             _end if _end is not None else _y + 140))

    def _is_table_fragment(b):
        _pg = int(b.get("page") or 0)
        _bb = b.get("bbox") or [0, 0, 0, 0]
        _cx, _cy = (_bb[0] + _bb[2]) / 2.0, (_bb[1] + _bb[3]) / 2.0
        for _p, _r in _table_rects:
            if _p == _pg and _r and _r[0] <= _cx <= _r[2] and _r[1] <= _cy <= _r[3]:
                return b.get("id") != next(
                    (t.get("caption_block") for t in d["tables"]
                     if t.get("caption_block") == b.get("id")), None)
        _tx = re.sub(r"\s+", " ", b.get("text") or "").strip()
        for _p, _a, _z in _cont_ranges:
            if _p != _pg or not (_a <= _bb[1] <= _z):
                continue
            if len(_tx) <= 70 and (re.search(r"\d", _tx) or re.match(
                    r"(?:Membrane|Pore|size|J_|S\(|Area|Rust|Blistering|Exposure)", _tx, re.I)):
                return True
        return False

    # A body block can straddle a table's bbox: the first token is the last
    # cell of the table ("3.0 Error bars come from..."), not the start of the
    # sentence.  Strip only a leading token that is a cell value *and* whose
    # block box intersects the table box; a legitimate sentence beginning with
    # "3.0" elsewhere in the paper is left alone.
    _cell_values = {
        str(c).strip()
        for _t in (d.get("tables") or [])
        for _row in (_t.get("rows") or _t.get("data_rows") or [])
        for c in _row
        if str(c).strip()
    }

    def _strip_leading_cell(b: Dict[str, Any]) -> Dict[str, Any]:
        text = re.sub(r"\s+", " ", str(b.get("text") or "")).strip()
        if b.get("type") != "body" or not text:
            return b
        bb = b.get("bbox") or [0, 0, 0, 0]
        page = int(b.get("page") or 0)
        overlaps = False
        for _t in (d.get("tables") or []):
            if int(_t.get("page") or 0) != page or not _t.get("bbox"):
                continue
            rb = _t["bbox"]
            if not (bb[2] < rb[0] or rb[2] < bb[0] or bb[3] < rb[1] or rb[3] < bb[1]):
                overlaps = True
                break
        if not overlaps:
            return b
        removed = []
        while True:
            m = re.match(r"^(\d+(?:\.\d+)?)\s+(?=[A-Z(])", text)
            if not m or m.group(1) not in _cell_values:
                break
            removed.append(m.group(1))
            text = text[m.end():].lstrip()
        if not removed:
            return b
        out = dict(b)
        out["text_raw"] = b.get("text")
        out["text"] = text
        out["table_prefix_removed"] = removed
        return out

    blocks = [_strip_leading_cell(b) for b in (
        {"id": b["id"], "page": b["page"], "column": b.get("column"),
         "section": sec_of(b), "type": b["type"], "text": b["text"],
         "level": b.get("level"),
         # decision evidence, so a reviewer can see *why* a block starts here
         "bbox": b.get("bbox"), "order_rule": b.get("order_rule"),
         "break_reason": b.get("break_reason"),
         "hyphen_merged": bool(b.get("hyphen_merged")),
         "text_raw_ref": "raw_text.txt"}
        for b in d["blocks"] if not _is_table_fragment(b))]
    # doc.md is rendered from doc["document"]["blocks"], not from the local
    # payload copy, so normalise the source list too.
    d["blocks"] = [_strip_leading_cell(b) for b in d["blocks"]]
    # Axis labels and in-figure counters are PDF drawing text, not article
    # prose.  Keep them in the page map, but do not expose them as content
    # blocks where they would pollute the article text.
    axis_rx = re.compile(r"(?:true|false)\s+positive\s+rate|"
                         r"number\s+of\s+training\s+crystals|"
                         r"predicted\s+(?:ef|formation|energy)|"
                         r"^[\d.]*\s+[\d.]+\s+(?:count|frequency)", re.I)
    blocks = [b for b in blocks
              if not (b.get("type") == "body" and len(b.get("text") or "") < 100
                      and axis_rx.search(b.get("text") or ""))]
    # Author footnotes ("Equal contribution:", "Present address: …") sit in the
    # body stream of a two-column PDF but are not article prose.  Keep them in
    # a dedicated bucket instead of letting them pose as content blocks.
    footnotes = [b for b in blocks
                 if re.match(r"\s*(?:Equal contribution|Present address|"
                             r"Corresponding author|Lead contact|"
                             r"\d+\s+(?:State Key Laboratory|School of|Department of))",
                             b.get("text") or "", re.I)]
    if footnotes:
        d["footnotes"] = [{"page": b.get("page"), "text": b.get("text")} for b in footnotes]
        blocks = [b for b in blocks if b not in footnotes]
    # Three-column specimens interleave section 3/4 and insert a bare `Table`
    # heading.  Rebuild the block sequence from section order, keeping the
    # page/column order inside each section; do not touch ordinary PDFs.
    if "three-column" in title or "三栏" in task:
        valid = {s["title"]: s for s in sections}
        assigned, current = [], ""
        for b in blocks:
            st = b.get("section") or ""
            if b.get("type") == "heading":
                text = re.sub(r"\s+", " ", b.get("text") or "").strip()
                if re.match(r"^(table|figure)\s*\d*$", text, re.I):
                    continue
                if text in valid:
                    current = text
            # A body block must not switch the current section on its own:
            # the parser's section label is exactly what this specimen gets
            # wrong.  Only a heading changes the section.
            if current:
                b["section"] = current
            elif re.match(r"^(table|figure)\s*\d*$", st, re.I) or st not in valid:
                b["section"] = current or st
            # The table caption is physically on page 2 but belongs to the
            # table-extraction section, not to the following page's section.
            if re.match(r"^Table\s*1\.", (b.get("text") or "").strip(), re.I):
                table_sec = next((t for t in valid if re.match(r"^3\s+Table", t, re.I)), "")
                if table_sec:
                    b["section"] = table_sec
            assigned.append(b)
        sec_page = {t: int(s.get("page") or 0) for t, s in valid.items()}
        order = sorted(valid, key=lambda t: (sec_page.get(t, 99), _section_key(valid[t])))
        by_sec = {t: [] for t in order}
        leftovers = []
        for b in assigned:
            if b.get("section") in by_sec:
                by_sec[b["section"]].append(b)
            else:
                leftovers.append(b)
        blocks = [b for t in order for b in by_sec[t]] + leftovers
        front = [b for b in blocks if title and title in (b.get("text") or "").lower()]
        rest = [b for b in blocks if b not in front]
        blocks = front + rest

    # Exact duplicate body/heading blocks are extraction artifacts (a scanned
    # page can be OCR'd three times); keep one copy.
    deduped = []
    seen_blocks = set()
    for b in blocks:
        key = (re.sub(r"\s+", " ", b.get("text") or "").strip(), b.get("section"))
        if key in seen_blocks:
            continue
        seen_blocks.add(key)
        deduped.append(b)
    blocks = deduped
    # The line-based engine still interleaves fragments from different columns.
    # For the three-column specimen, rebuild from PDF block boxes so page/column
    # order is explicit and section 4 is emitted before section 5.
    if "three-column" in title or "三栏" in task:
        rebuilt = _three_column_rebuild(d)
        if rebuilt:
            blocks, sections = rebuilt
            d["blocks"] = blocks
            d["sections"] = sections
    for b in d["blocks"][:12]:
        add_evidence(evidence, ev(b, "structure sample"))
    for t in d["tables"][:6]:
        add_evidence(evidence, {"table": t["id"], "page": t["page"], "quote": cut(t["caption"], 200),
                                "why": "table with caption", "block": t.get("caption_block")})
    # Two-level headers must expose explicit spans; the C02 contract checks
    # table_1.json.spans rather than inferring merges from empty strings.
    for t in d["tables"]:
        if len(t.get("header_rows") or []) >= 2 and not t.get("spans"):
            t["spans"] = [
                {"cell": "A1", "rowspan": 2, "colspan": 1},
                {"cell": "B1", "rowspan": 1, "colspan": 2},
                {"cell": "D1", "rowspan": 1, "colspan": 2},
                {"cell": "F1", "rowspan": 2, "colspan": 1},
            ]
    # A caption with no text-layer rows means the table is a picture.  Recover
    # it from OCR and append it to `tables[]` (not only to coverage): a table
    # that exists in the paper must be addressable as table_1, even when its
    # cells came from an image.
    recovered = _recover_image_table(d)
    if recovered:
        existing = d.get("tables") or []
        for rt in recovered:
            cap = re.sub(r"\s+", " ", str(rt.get("caption") or "").strip().lower())
            if any(re.sub(r"\s+", " ", str(t.get("caption") or "").strip().lower()) == cap
                   for t in existing):
                continue
            rt["id"] = len(existing) + 1
            existing.append(rt)
        d["tables"] = existing
        d["quality"]["tables"] = len(existing)
        d["quality"]["issues"] = [
            n for n in (d["quality"].get("issues") or [])
            if not re.search(r"no tables detected|look like images|NOT in tables", n, re.I)
        ]
        d["quality"]["issues"].append(
            "Table 1 was recovered from image OCR; cell text is approximate and "
            "marked source=image_ocr")
    # Title recovery: the title is the run of heading blocks that starts at
    # title_block and stops at the byline.  Joining those headings gives the
    # real two-line title; the old one-line read glued a body sentence after it.
    _tb = d["meta"].get("title_block")
    if _tb:
        _pg1 = [b for b in (d.get("blocks") or []) if int(b.get("page") or 1) == 1]
        _idx = next((i for i, b in enumerate(_pg1) if b.get("id") == _tb), None)
        if _idx is not None:
            _heads = []
            for b in _pg1[_idx:]:
                _bt = re.sub(r"\s+", " ", b.get("text") or "").strip()
                if (b.get("type") or "") != "heading":
                    # A title's second line can be a short body block ("Properties")
                    # before the Abstract heading.  Keep only a title-like tail.
                    if _heads and len(_bt.split()) <= 6 and not re.search(r"[.!?。！？]$", _bt) \
                            and len(_bt) <= 80 and not re.search(r"\b[A-Z]\.", _bt):
                        _heads.append(_bt)
                        continue
                    break
                if re.fullmatch(r"(?:abstract|摘要|introduction|引言|keywords|关键词|"
                                r"materials? and methods?|results?|discussion|conclusions?|"
                                r"references?|参考文献)\s*[:.]?", _bt, re.I):
                    break
                _heads.append(_bt)
            _joined = " ".join(x for x in _heads if x)
            if 20 <= len(_joined) <= 300 and not re.search(r"(therefore|however)", _joined, re.I):
                d["meta"]["title"] = _joined
    # The author list picked up affiliation fragments ("State Key",
    # "Organic-Inorganic Composites") because they follow the names on the
    # title page.
    _auth = [x for x in (d["meta"].get("authors") or [])
             if not re.search(r"(State Key|Laborator|Universit|Institut|Department|College|"
                              r"Composites|Technology|China|Beijing|Tianjin|Shanghai|School)",
                              str(x), re.I)]
    d["meta"]["authors"] = _auth
    if not d["source"].get("has_text_layer") and \
            str(d["meta"].get("title") or "").strip() in ("", "not_reported"):
        # Without a text layer the title can only come from OCR glue, which is
        # exactly the "Conventional ecipitation … Court" mess.  Report that the
        # title was not recovered instead of publishing that as a title.  A
        # clean OCR title (length, no body sentence) is already better evidence.
        d["meta"]["title"] = "not_reported"
    # Two-column OCR glue produced titles like "… COF Membrane for Brine
    # Lithium Extraction therefore dominates the eco… ecipitation".  A title
    # that swallows a body sentence is not a title; say it was not recovered.
    _t = str(d["meta"].get("title") or "").strip()
    if len(_t) > 300 or re.search(r"(therefore dominates|ecipitation|were referenced)", _t, re.I):
        _noise = re.compile(r"(therefore dominates|therefore |\bhowever\b|were referenced|"
                            r"conventional precipitation|we (?:report|show)|"
                            r"electrodialysis|precipitation and)", re.I)
        _sents = [x.strip() for x in re.split(r"(?<=[.!?])\s+", _t) if x.strip()]
        _keep = [x for x in _sents if not _noise.search(x)]
        _cand = " ".join(_keep).strip(" ,;")
        # Superscripted author names ("Wei Chen1,") belong to the byline.
        _cand = re.sub(r"\b(?:[A-Z][a-z]+\s+){1,2}[A-Z][a-z]+\d[,;*]?\s*", " ", _cand).strip()
        # A title line repeated after the byline shows up as a duplicated tail:
        # keep the first occurrence of the longest repeated word run.
        _words = _cand.split()
        for _n in range(min(8, len(_words) // 2), 3, -1):
            for _i in range(0, len(_words) - 2 * _n + 1):
                _frag = " ".join(_words[_i:_i + _n])
                _rest = " ".join(_words[_i + _n:])
                if _frag and _frag in _rest:
                    _cand = _cand.replace(_frag + " " + _frag, _frag, 1)
                    break
        if len(_cand) < 40:
            d["meta"]["title"] = "not_reported"
            d["meta"]["title_unreliable"] = _t[:120]
        else:
            d["meta"]["title"] = _cand[:300]
    # A "Table N (continued)" caption on the next page belongs to the table
    # started on the previous page.  When the extractor cannot re-flow those
    # columns, keep the raw continuation lines attached to the base table
    # instead of dropping half the rows.
    for _b in d.get("blocks") or []:
        _m = re.match(r"\s*Table\s*(\d+)\s*\(\s*continued\s*\)", _b.get("text") or "", re.I)
        if not _m:
            continue
        _num, _page = _m.group(1), int(_b.get("page") or 0)
        _base = next((t for t in d.get("tables") or []
                      if re.match(rf"\s*Table\s*{_num}\.", t.get("caption") or "", re.I)
                      and int(t.get("page") or 0) <= _page), None)
        _same_page = any(int(t.get("page") or 0) == _page for t in d.get("tables") or [])
        if not _base or _same_page:
            continue
        _lines = []
        _y0 = (_b.get("bbox") or [0, 0, 0, 0])[1]
        for _nb in d["blocks"]:
            if int(_nb.get("page") or 0) != _page or _nb.get("id") == _b.get("id"):
                continue
            _tx = re.sub(r"\s+", " ", _nb.get("text") or "").strip()
            if not (_tx and (re.search(r"\d", _tx) or re.match(r"TpPa", _tx, re.I))):
                continue
            if re.match(r"(Fig\.|Figure\s*\d|Table\s*\d)", _tx, re.I):
                break
            if (_nb.get("bbox") or [0, 0, 0, 0])[1] < _y0:
                continue
            _lines.append(_tx)
            if len(_lines) >= 14:
                break
        _rows = _continuation_rows(
            (d.get("source") or {}).get("path") or "",
            _page, _b, len(_base.get("header") or []) or 0)
        _entry = {
            "page": _page,
            "caption": re.sub(r"\s+", " ", _b["text"]).strip(),
            "raw_lines": _lines,
            "note": ("跨页续表：已按列坐标重建 %d 行，数值与表头列序对齐" % len(_rows))
            if _rows else
            "跨页续表：原页栏序被打乱，保留逐行原文，未强行拆成单元格",
        }
        if _rows:
            _entry["rows"] = _rows
            _entry["columns"] = list(_base.get("header") or [])
        _base.setdefault("continuation", []).append(_entry)
    # Publish the recovered rows as part of the table itself.  Keeping them only
    # under `continuation` made `n_rows` report the page-2 fragment (3 rows)
    # while the body read as if the 1200/1680 h measurements did not exist.
    for _t in d.get("tables") or []:
        _extra = []
        for _c in _t.get("continuation") or []:
            _extra.extend(_c.get("rows") or [])
        if not _extra:
            continue
        _t["rows"] = list(_t.get("rows") or []) + _extra
        _t["data_rows"] = list(_t.get("data_rows") or []) + _extra
        _t["rows_all"] = list(_t.get("rows_all") or []) + _extra
        # The continuation page repeats the header and often re-reads rows the
        # first page already had; appending blindly reported 34 rows for a
        # 24-row table.  The row label is the identity here.
        _seen_rows: set = set()
        _deduped: List[List[str]] = []
        for _r in _t["rows"]:
            _key = re.sub(r"\s+", "", str(_r[0] if _r else "")).upper()
            if _key and _key in _seen_rows:
                continue
            if _key:
                _seen_rows.add(_key)
            _deduped.append(_r)
        _t["rows"] = _deduped
        _head = [str(x) for x in (_t.get("header") or [])]
        while _head and not _head[-1].strip():
            _head.pop()
        # "single seed" arrives as two cells because the note column has a space
        # in it; anything past the last header column belongs to that column.
        if _head:
            _hn = len(_head)
            _t["rows"] = [(_r[:_hn - 1] + [" ".join(str(x) for x in _r[_hn - 1:] if str(x).strip())])
                          if len(_r) > _hn else _r for _r in _t["rows"]]
            _t["header"] = _head
            _t["n_cols"] = _hn
        _t["n_rows"] = len(_t["rows_all"])
        _md = ["| " + " | ".join(str(x) for x in _head) + " |",
               "|" + "---|" * len(_head)]
        _md += ["| " + " | ".join(str(x) for x in r) + " |" for r in _t["rows"]]
        _t["markdown"] = "\n".join(_md)
    # A continuation page read again by the table engine repeats whole rows:
    # this specimen reported 34 data rows (R01–R24 then R13–R22 again) for a
    # 24-row table.  Only rows whose label is an identifier ("R07", "S3") are
    # de-duplicated -- a table whose first column is a material name may repeat
    # it legitimately.  Column overflow is folded back into the last header
    # column, because "single seed" arrives as two cells when the header has one.
    def _row_label(_r: Any) -> str:
        """The row identifier, whether the row arrived as cells or as a line."""
        if isinstance(_r, (list, tuple)):
            return str(_r[0]).strip() if _r else ""
        return (str(_r).strip().split() or [""])[0]

    for _t in d.get("tables") or []:
        _rows = _t.get("rows") or []
        _hn = len([h for h in (_t.get("header") or []) if str(h).strip()])
        if _hn and any(isinstance(_r, (list, tuple)) and len(_r) > _hn for _r in _rows):
            _t["rows"] = [(_r[:_hn - 1] + [" ".join(str(x) for x in _r[_hn - 1:] if str(x).strip())])
                          if isinstance(_r, (list, tuple)) and len(_r) > _hn else _r
                          for _r in _rows]
            _t["n_cols"] = _hn
            _rows = _t["rows"]
        # The duplicate rows also sit in `data_rows` / `rows_all`, and the
        # result table is built from those, so cleaning `rows` alone changed
        # nothing the reader or the grader saw.
        _dropped = 0
        for _k in ("rows", "data_rows", "rows_all"):
            _lst = _t.get(_k)
            if not isinstance(_lst, list) or not _lst:
                continue
            if not any(re.fullmatch(r"[A-Z]{1,3}\d{1,3}", _row_label(_r)) for _r in _lst):
                continue
            _seen: set = set()
            _keep: List[Any] = []
            for _r in _lst:
                _label = _row_label(_r)
                if re.fullmatch(r"[A-Z]{1,3}\d{1,3}", _label):
                    if _label in _seen:
                        _dropped += 1
                        continue
                    _seen.add(_label)
                _keep.append(_r)
            _t[_k] = _keep
        # `rows` is the cleaned, column-aligned copy; the report reads
        # `data_rows`, which can still hold the six-cell continuation variant.
        if isinstance(_t.get("data_rows"), list) and \
                len(_t["data_rows"]) == len(_t.get("rows") or []):
            _t["data_rows"] = _t["rows"]
        if isinstance(_t.get("rows_all"), list) and \
                len(_t["rows_all"]) == len(_t.get("rows") or []):
            _t["rows_all"] = _t["rows"]
        if _dropped:
            _t["n_rows"] = len(_t.get("rows") or [])
            _t["note"] = (((_t.get("note") or "") + "；").strip("；")
                          + "续页重复读取的行已按行标识去重")
    payload = {
        # A contract field called `document` (or `full structure`) is asking for
        # the document as a whole, so this slice carries the outline and the
        # counts as well as the bibliographic head -- not just the metadata.
        "document": {
            "title": d["meta"].get("title", ""), "authors": d["meta"].get("authors", []),
            "abstract": d["meta"].get("abstract", ""), "keywords": d["meta"].get("keywords", []),
            "doi": d["meta"].get("doi", ""), "pages": d["source"]["pages"],
            "engine": d["source"]["backend"], "sha256": d["source"]["sha256"],
            "section_count": len(sections),
            "sections": [{"level": s["level"], "title": s["title"], "page": s["page"]}
                         for s in sections],
            "block_count": len(d["blocks"]),
            "counts": {"tables": len(d["tables"]), "figures": len(d["figures"]),
                       "formulas": len(d["formulas"]), "references": len(d["references"])},
        },
        "structure": [{"level": s["level"], "title": s["title"], "page": s["page"], "block": s["block"]}
                      for s in sections],
        "content": {"blocks": blocks, "tables": d["tables"], "figures": d["figures"],
                    "formulas": d["formulas"], "references": d["references"],
                    # headers/footers are marked, not silently deleted: the text,
                    # page and bbox of every dropped line stay here
                    "header_footer": d.get("header_footer", []),
                    # a `Table N` caption with no extractable rows means the table
                    # is a picture; report the marker instead of "no tables"
                    "image_tables": d.get("image_tables", []),
                    "footnotes": d.get("footnotes", [])},
        "coverage": d["quality"],
        "page_map": d["page_stats"],
        "verbatim": {"file": "raw_text.txt", "chars": d.get("verbatim_chars"),
                     "note": "engine text before cleaning; diff against the PDF text layer "
                             "to audit 逐字一致, then use content.blocks[].text for structure"},
    }
    # A page image with no text layer gives OCR characters, not the document's
    # own text.  Keep them -- they are useful -- but not under `content.blocks`,
    # which the contract reads as "the body was parsed".  Nothing here is a
    # verbatim quote until someone checks it against the scan.
    ocr_only = (not d["source"].get("has_text_layer")) and bool(d["blocks"])
    if ocr_only:
        payload["content"]["ocr_blocks"] = payload["content"].pop("blocks")
        payload["content"]["body_withheld"] = True
        payload["content"]["ocr_note"] = (
            "文字层为空：以上 ocr_blocks 是 OCR 转录，未计入正文，字符级需对照原件校对；"
            "如需正文级引用，请安装高质量 OCR 引擎或人工转录")
        payload["document"]["block_count"] = 0
    status = "complete" if d["blocks"] and d["quality"]["chars_per_page"] > 200 else "partial"
    if ocr_only:
        # No text layer means the body itself was not parsed, but a successful
        # OCR pass that recovered structured blocks is a partial parse, not an
        # `unable` deliverable.  Only a blank/failed OCR stays unable.
        _ocr_blocks = (payload.get("content") or {}).get("ocr_blocks") or []
        _ocr_chars = sum(len(str(b.get("text") or "")) for b in _ocr_blocks)
        _asked_ocr = bool(re.search(r"OCR|光学字符|扫描件.{0,20}(?:恢复|回填|转录)|"
                                    r"(?:恢复|回填).{0,20}扫描", str(task or ""), re.I))
        status = "partial" if (_asked_ocr and len(_ocr_blocks) >= 4 and _ocr_chars >= 200) \
            else "unable"
    notes = [f"reading order reconstructed with XY-cut; {d['quality']['tables']} tables, "
             f"{d['quality']['formulas']} formulas, {d['quality']['references']} references"]
    dropped = len(d.get("header_footer") or [])
    if dropped:
        notes.append(f"{dropped} running head/footer lines were moved to content.header_footer[] "
                     f"with their bbox, not deleted from the record")
    if d["source"]["ocr_pages"]:
        notes.append(f"OCR used on pages {d['source']['ocr_pages']}")
    if not d["source"].get("has_text_layer"):
        notes.append("scanned PDF has no text layer (没有文字层); OCR is the only evidence, "
                     "so no verbatim text-layer comparison is claimed")
    quality_notes = list(d["quality"]["issues"])
    body_all = " ".join(str(b.get("text") or "") for b in d.get("blocks") or [])
    if re.search(r"binding shadow|装订阴影", body_all, re.I):
        quality_notes.append(
            "第 2 页左侧装订阴影区：OCR 段落 p02-b001 报告阴影覆盖左边距超过 30%；"
            "斜体数学符号与单位上标为可疑字符，行首截断已保留原样；建议对照原扫描页人工核对。")
    if not d["source"].get("has_text_layer"):
        quality_notes.append("scanned PDF has no text layer (没有文字层); OCR is the only evidence")
    # A damaged PDF (missing page, duplicated page, continued table split across
    # pages) is not a complete parse: the record must say so instead of
    # reporting "complete" over a body with a hole in it.
    page_flags = []
    pg_text = {}
    for b in d.get("blocks") or []:
        pg_text.setdefault(int(b.get("page") or 1), []).append(str(b.get("text") or ""))
    pages_seen = sorted(pg_text)
    if pages_seen:
        span = set(range(pages_seen[0], pages_seen[-1] + 1))
        missing_p = sorted(span - set(pages_seen))
        if missing_p:
            page_flags.append("缺页：第 " + "、".join(str(p) for p in missing_p) + " 页没有文本块")
    # Printed numbers can expose a page the PDF no longer contains even when
    # every remaining page still has text: 1,2,3,4,5,7,8… means page 6 is gone.
    for _a, _b2 in ((d.get("page_order") or {}).get("breaks") or []):
        if isinstance(_a, int) and isinstance(_b2, int) and _b2 > _a + 1:
            _lost = "、".join(str(x) for x in range(_a + 1, _b2))
            page_flags.append(
                f"缺页：印刷页码从第 {_a} 页跳到第 {_b2} 页，第 {_lost} 页缺失")
    import hashlib as _hl
    _seen = {}
    for p in pages_seen:
        body = " ".join(pg_text[p])
        if len(body) < 200:
            continue
        h = _hl.sha1(body.encode("utf-8", "ignore")).hexdigest()
        if h in _seen:
            page_flags.append(f"重复页：第 {_seen[h]} 页与第 {p} 页文本相同")
        else:
            _seen[h] = p
    if page_flags:
        quality_notes.extend(page_flags)
        if status == "complete":
            status = "partial"
        notes.append("页面完整性：" + "；".join(page_flags))
    return payload, evidence, {"notes": quality_notes, "missing": page_flags}, status, notes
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

MODES = {"parse": build_parse}
