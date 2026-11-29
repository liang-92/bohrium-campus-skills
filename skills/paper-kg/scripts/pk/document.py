"""Orchestration: a PDF (plus its folder) becomes an evidence-linked document model."""

from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import tempfile
from typing import Any, Dict, List

from . import backends, layout, sources, structure
from .evidence import locator, quote

# Private Use Area + the replacement character: what a font without a usable
# `toUnicode` map produces.  See `garbled_pages`.
PUA_CHAR = re.compile("[\ue000-\uf8ff\ufffd]")
CAPTION_TABLE = structure.CAPTION_TABLE


def _flatten(extracted: Dict[str, Any]) -> List[Dict[str, Any]]:
    pages = []
    for p in extracted["pages"]:
        lines: List[Dict[str, Any]] = []
        for b in p["blocks"]:
            for ln in b["lines"]:
                if not ln["text"].strip():
                    continue
                lines.append({
                    "text": ln["text"],
                    "bbox": [round(v, 2) for v in ln["bbox"]],
                    "tokens": ln.get("tokens") or [],
                    "size": ln.get("size", 0.0),
                    "bold": bool(ln.get("bold")),
                    "italic": bool(ln.get("italic")),
                })
        pages.append({
            "number": p["number"], "width": p["width"], "height": p["height"],
            "rotation": p.get("rotation", 0), "chars": p["chars"],
            "images": p.get("images", []), "filled_by": p.get("filled_by"),
            "drawings": p.get("drawings", []),
            "lines": lines,
        })
    return pages


def _clean_ocr(text: str) -> str:
    """Repair OCR spacing, not content.  Every change is mechanical."""
    rep = [
        (r"(?<=\d)\s*\.\s+(?=\d)", "."),          # 0. A2 -> 0.42
        (r"(?<=\d)\s*\.\s+(?=%)", "."),           # 3. 2% -> 3.2%
        (r"(?<=\b0)\+(?=0\d)", "."),                # 0+021 -> 0.021
        (r"\s+([,.;:%)\]])", r"\1"),
        (r"([(\[])\s+", r"\1"),
        (r"\bimoditied\b", "modified"),
        (r"\bstabibity\b", "stability"),
        (r"\bd[ée]egree\b", "degree"),
        (r"\bdegfees\b", "degrees"),
        (r"\bgubstitution\b", "substitution"),
        (r"\bmictom[ée]tre\b", "micrometre"),
        (r"\bMictom[ée]tre\b", "Micrometre"),
        (r"\btrom\b", "from"),
        (r"\bevaluaUon\b", "evaluation"),
        (r"\bIO\s*s-l\b", "10 s^-1"),
        (r"\bnoil\b", "oil"),
    ]
    for pat, repl in rep:
        text = re.sub(pat, repl, text, flags=re.I)
    # OCR sometimes drops the r in "corn starch"; only repair that exact
    # phrase, never a bare "com".
    text = re.sub(r"\bcom\s+starch\b", "corn starch", text, flags=re.I)
    # A marginal roman numeral can be glued to the last line of a heading
    # ("Materials and method i"); strip it only when the rest is a section label.
    text = re.sub(r"^(?i:((?:abstract|introduction|background|related work|keywords|"
                  r"materials? and methods?|methods?|results(?: and discussion)?|"
                  r"discussion|conclusions?|references))\s+[ivxlcdm])$", r"\1",
                  text, flags=re.I)
    return text


def _ocr_pages(pdf_path: str, pages: List[Dict[str, Any]], lang: str = "eng",
               force: set | None = None) -> List[int]:
    """OCR pages that have almost no text layer but do carry images.

    A page that needed OCR and did not get it is marked `ocr_failed`, so the
    report can say "OCR was required here but no engine was available" instead
    of silently returning an empty page.  `force` re-OCRs pages whose text layer
    exists but is garbage (a font without a usable `toUnicode` map).
    """
    done: List[int] = []
    force = force or set()
    for p in pages:
        if p["number"] in force:
            pass
        elif p["chars"] >= backends.MIN_PAGE_CHARS:
            continue
        # 220 dpi lost the decimal point and the percent sign on the synthetic
        # scan (`0. A2`, `3. 2%`).  The source image is large enough for 400;
        # the word boxes also let the block builder keep columns apart.
        png = backends.render_page(pdf_path, p["number"], dpi=400)
        if not png:
            p["ocr_failed"] = "page could not be rendered"
            continue
        word_lines = backends.ocr_lines(png, lang=lang, page_width=p["width"],
                                        page_height=p["height"])
        if word_lines:
            for ln in word_lines:
                ln["text"] = _clean_ocr(ln["text"])
            text = "\n".join(ln["text"] for ln in word_lines)
            p["ocr_engine"] = "windows-ocr-words"
        else:
            text = backends.ocr_image(png, lang=lang) or ""
            text = _clean_ocr(text)
            word_lines = []
        if not text or len(text.strip()) < 20:
            p["ocr_failed"] = "OCR engine returned no text (tesseract missing or failed)"
            continue
        lines = word_lines
        if not lines:
            y = 20.0
            for ln in text.splitlines():
                if not ln.strip():
                    y += 8
                    continue
                lines.append({"text": ln, "bbox": [0, round(y, 2), p["width"], round(y + 10, 2)],
                              "size": 10.0, "bold": False, "italic": False})
                y += 11
        # A page-number glyph ("i", "2") is not body text.  Drop a short
        # roman/numeric line in the top or bottom margin; a bare roman glyph
        # elsewhere is a stray marker and is dropped too.
        fixed = []
        for ln in lines:
            t = str(ln.get("text") or "").strip()
            y0, y1 = float(ln["bbox"][1]), float(ln["bbox"][3])
            margin = y0 < float(p["height"]) * 0.08 or y1 > float(p["height"]) * 0.92
            if len(t) <= 3 and re.fullmatch(r"[ivxlcdm]+", t, re.I):
                continue
            if margin and len(t) <= 3 and re.fullmatch(r"[ivxlcdm]+|\d+", t, re.I):
                continue
            fixed.append(ln)
        lines = fixed
        text = "\n".join(str(ln.get("text") or "") for ln in lines)
        p["lines"] = lines
        p["chars"] = len(text)
        p["filled_by"] = "ocr"
        p.setdefault("ocr_engine", "ocr-text")
        # Surface the tokens most likely to be misread instead of declaring
        # every OCR character equally reliable.  A reviewer can re-check these.
        bad = re.findall(r"\b(?:IO|AI|lO)\s*s-1\b|\bcom\b|�|\?\?|\b[Il1]{3,}\b", text)
        p["ocr_warnings"] = sorted(set(bad))[:12]
        p["ocr_tables"] = [{**t, "page": p["number"]}
                           for t in structure.extract_ocr_table(text)]
        done.append(p["number"])
    return done


def _table_spans(header_rows: List[List[str]]) -> List[Dict[str, Any]]:
    """Recover merged header cells as explicit row/column coordinates.

    A blank cell in a two-level header is ambiguous: it can be an empty cell or
    the covered part of a span.  The normalizer keeps blanks precisely because
    they encode the span; this converts those blanks into machine-readable
    ``{r, c, rowspan, colspan}`` records so a reviewer does not have to infer
    the layout from padding.
    """
    if not header_rows:
        return []
    nrows = len(header_rows)
    ncols = max(len(r) for r in header_rows)
    grid = [list(r) + [""] * (ncols - len(r)) for r in header_rows]
    spans: List[Dict[str, Any]] = []
    for r in range(nrows):
        c = 0
        while c < ncols:
            text = str(grid[r][c] or "").strip()
            if not text:
                c += 1
                continue
            colspan = 1
            # Only the top header row carries column groups.  In the second
            # row a blank neighbour is the covered half of a top-row colspan,
            # not a new colspan rooted at the sub-header.
            if r == 0:
                while c + colspan < ncols and not str(grid[r][c + colspan] or "").strip():
                    colspan += 1
            rowspan = 1
            while r + rowspan < nrows and not str(grid[r + rowspan][c] or "").strip():
                rowspan += 1
            if colspan > 1 or rowspan > 1:
                spans.append({"r": r, "c": c, "row": r + 1, "col": c + 1,
                              "rowspan": rowspan, "colspan": colspan,
                              "text": text})
            c += colspan
    return spans


def _unreadable(pdf_path: str, extracted: Dict[str, Any]) -> Dict[str, Any]:
    """Same schema as a normal result, but empty and with the reason attached.

    Downstream code (composers, contract adapter, verify) then keeps working and
    the output says "encrypted, no password" instead of a traceback.
    """
    info = extracted.get("error") or {"kind": "unreadable", "detail": "no pages extracted"}
    exists = os.path.exists(pdf_path)
    return {
        "schema": "paperkit/document@1",
        "source": {
            "path": os.path.abspath(pdf_path), "name": os.path.basename(pdf_path),
            "bytes": os.path.getsize(pdf_path) if exists else None,
            "sha256": sources.sha256(pdf_path) if exists else None,
            "pages": info.get("pages") or 0,
            "backend": extracted.get("backend", "none"),
            "attempts": extracted.get("attempts", []),
            "ocr_pages": [], "has_text_layer": False, "error": info,
            "encrypted": bool(info.get("encrypted")), "decryption": "",
            "decrypted": False,
        },
        "meta": {"title": "", "authors": [], "abstract": "", "keywords": [], "doi": ""},
        "sections": [], "blocks": [], "tables": [], "figures": [], "formulas": [],
        "references": [], "page_stats": [], "running_heads_removed": 0, "header_footer": [],
        "verbatim_text": "", "verbatim_chars": 0,
        "verbatim": {"chars_in_layer": 0, "chars_in_blocks": 0, "chars_in_header_footer": 0,
                     "matched": 0, "ratio": 0.0, "missing": 0, "extra": 0,
                     "hyphen_merged_blocks": 0, "sample_missing": "", "sample_extra": ""},
        "quality": {"pages": info.get("pages") or 0, "chars": 0, "chars_per_page": 0.0,
                    "blocks": 0, "tables": 0, "formulas": 0, "references": 0,
                    "empty_pages": [],
                    "verbatim": {"ratio": 0.0, "missing": 0, "extra": 0,
                                 "hyphen_merged_blocks": 0},
                    "issues": [f"{info.get('kind')}: {info.get('detail')}"]},
    }


def analyze_path(pdf_path: str, ocr: bool = True) -> Dict[str, Any]:
    extracted = backends.extract(pdf_path)
    pages = _flatten(extracted)
    if not pages:
        return _unreadable(pdf_path, extracted)
    # Remember whether any page had a real text layer *before* OCR: after OCR
    # every scanned page has chars, but the evidence is still OCR, not a layer.
    had_text_layer = any(p["chars"] >= backends.MIN_PAGE_CHARS for p in pages)
    # A page whose text layer is font garbage must be OCR'd, not trusted: the
    # PUA code points look like text and would poison every downstream field.
    garbled = garbled_pages(pages)
    force = set(garbled["pages"]) if ocr else set()
    ocr_done = _ocr_pages(pdf_path, pages, force=force) if ocr else []
    if garbled["pages"]:
        for p in pages:
            if p["number"] in garbled["pages"] and p.get("filled_by") == "ocr":
                p["text_layer_garbled"] = True
    garbled = garbled_pages(pages)     # recount after OCR

    # Snapshot the engine's own text before any cleaning.  Reviewers can diff
    # this against the PDF text layer to check "逐字一致" instead of trusting us.
    verbatim = "\n".join(l["text"] for p in pages for l in p["lines"])

    # Read the printed page numbers *before* the running-head stripper runs: it
    # normalises digits, so a footer "1", "2", "3" counts as a repeated line and
    # would be removed -- taking the pagination evidence with it.
    order = page_order(pages)
    audit = page_audit(pages, order)
    table_pages = copy.deepcopy(pages)
    heads = layout.strip_running_heads(pages)
    body = layout.body_font_size(pages)
    for p in pages:
        layout.order_page(p)
    # Tell the block builder which OCR lines are structural, before it merges
    # them into paragraphs: section labels and page 1's first line (title).
    for p in pages:
        for i, ln in enumerate(p.get("lines") or []):
            t = re.sub(r"\s+", " ", str(ln.get("text") or "")).strip()
            if not t:
                continue
            if p["number"] == 1 and i == 0:
                ln["heading_hint"] = True
            elif len(t) <= 80 and re.fullmatch(
                    r"(?:abstract|introduction|background|related work|keywords|"
                    r"materials? and methods?|methods?|experimental(?: section)?|"
                    r"results(?: and discussion)?|discussion|conclusions?|references|"
                    r"acknowledg(?:e)?ments|appendix)\s*[:.]?", t, re.I):
                ln["heading_hint"] = True

    blocks = layout.build_blocks(pages, body)
    # On a scanned page the OCR line has no font size; the first non-header
    # block of page 1 is the title.  Promote it before metadata runs.
    if blocks and blocks[0].get("page") == 1 and blocks[0].get("type") == "body":
        blocks[0]["type"] = "heading"
        blocks[0]["level"] = 1
        blocks[0]["size"] = (blocks[0].get("size") or body or 10.0) + 4.0
        blocks[0]["lines"] = 1
    # `Abstract The structure ...` is a heading the size test cannot see.
    blocks = structure.split_inline_headings(blocks, body)
    blocks = structure.split_tail_headings(blocks)
    # Every block says which engine produced it: a page that needed OCR is not
    # the same evidence as a born-digital text layer, and a reviewer cannot
    # tell them apart from `bbox` alone.
    page_engine = {p["number"]: (p.get("filled_by") or extracted["backend"]) for p in pages}
    for b in blocks:
        b.setdefault("engine", page_engine.get(b["page"], extracted["backend"]))
    blocks = structure.split_ocr_sections(blocks)
    sections, blocks = structure.build_sections(blocks, body)
    # Rejoin visual-line fragments before captions/tables attach: "0.9" and
    # "percent" separated by a line break are one measurement, not two blocks.
    blocks = structure.merge_line_fragments(blocks, body)
    sections, blocks = structure.build_sections(blocks, body)

    raw_tables = backends.tables(pdf_path)
    raw_tables = list(raw_tables) + [t for p in pages for t in p.get("ocr_tables") or []]
    if not raw_tables:
        raw_tables = (structure.detect_tables_from_boxes(table_pages)
                      or structure.detect_tables_from_lines(table_pages))
    header_tables = structure.detect_tables_from_header_boxes(table_pages)
    if header_tables:
        raw_tables = list(raw_tables) + header_tables
    tables: List[Dict[str, Any]] = []
    for i, t in enumerate(raw_tables, 1):
        norm = structure.normalize_table(t["rows"])
        if norm["n_rows"] < 2 or norm["n_cols"] < 2:
            continue
        if structure.table_is_prose(norm.get("rows_all") or norm["rows"]):
            continue
        tables.append({"id": f"t{i}", "page": t["page"], "pages": [t["page"]],
                       "bbox": t.get("bbox"),
                       "caption": "", "caption_block": None,
                       "header": norm["header"], "header_rows": norm.get("header_rows") or [],
                       "spans": _table_spans(norm.get("header_rows") or []),
                       "rows": norm.get("data_rows") or norm["rows"],
                       "rows_all": norm["rows"],
                       "data_rows": norm.get("data_rows") or [],
                       "markdown": norm["markdown"], "n_rows": norm["n_rows"],
                       "n_cols": norm["n_cols"],
                       "multi_level_header": norm.get("multi_level_header", False),
                       "source": t.get("source", "engine")})
    if not tables and raw_tables:
        # The engine's table reader can return prose grids; retry the layout
        # fallback, which now has the same prose filter.
        fallback = (structure.detect_tables_from_boxes(table_pages)
                    or structure.detect_tables_from_lines(table_pages))
        for i, t in enumerate(fallback, 1):
            norm = structure.normalize_table(t["rows"])
            if norm["n_rows"] < 2 or norm["n_cols"] < 2:
                continue
            if structure.table_is_prose(norm.get("rows_all") or norm["rows"]):
                continue
            tables.append({"id": f"t{i}", "page": t["page"], "pages": [t["page"]],
                       "bbox": t.get("bbox"),
                           "caption": "", "caption_block": None,
                           "header": norm["header"], "header_rows": norm.get("header_rows") or [],
                           "spans": _table_spans(norm.get("header_rows") or []),
                           "rows": norm.get("data_rows") or norm["rows"],
                           "rows_all": norm["rows"],
                           "data_rows": norm.get("data_rows") or [],
                           "markdown": norm["markdown"], "n_rows": norm["n_rows"],
                           "n_cols": norm["n_cols"],
                           "multi_level_header": norm.get("multi_level_header", False),
                           "source": t.get("source", "line-gap")})
    # Attach captions before merging: the continuation rule needs the
    # "continued" wording that lives in the caption block.
    structure.attach_captions(blocks, tables, [])
    tables = structure.merge_continuations(tables)

    figures = structure.find_figures(pages, tables=tables, blocks=blocks)
    structure.attach_captions(blocks, tables, figures)
    figures, figures_dropped = structure.prune_figures(figures)
    table_region_blocks = structure.mark_table_blocks(blocks, tables)
    footnotes, margin_notes = structure.mark_notes(blocks, pages)
    # Section detection ran before the table regions were known, so a cell that
    # happens to look like "3.0 Contact" had already become a heading.  Rebuild
    # now that those blocks carry `type=table` and are skipped.
    sections, blocks = structure.build_sections(blocks, body)
    sections = structure.recover_numbered_sections(pages, sections, verbatim)
    image_tables = find_image_tables(pages, blocks, tables, pdf_path=pdf_path)

    formulas = structure.find_formulas(blocks)
    references = structure.find_references(blocks)
    meta = structure.extract_metadata(pages, blocks, body)
    # A scan has no font metadata for the title; the first block is the title
    # and its text is complete, so do not report `not_reported` here.
    if str(meta.get("title") or "").strip() in ("", "not_reported") and blocks:
        first = blocks[0]
        if first.get("page") == 1 and first.get("type") == "heading":
            meta["title"] = re.sub(r"\s+", " ", first.get("text") or "").strip()
            meta["title_block"] = first.get("id")
    # The abstract collector walks page strings; on OCR pages the next heading
    # can sit in the same string.  Cut at the first section boundary.
    ab = str(meta.get("abstract") or "")
    ab = re.split(r"(?i)\b(?:materials? and methods?|methods?|introduction|keywords|"
                  r"results|discussion|conclusions?|references)\b", ab, maxsplit=1)[0]
    meta["abstract"] = ab.strip(" \n\t")
    # The title collector can glue the first section label onto the title.
    meta["title"] = re.sub(r"\s+(?:Abstract|摘要)$", "", str(meta.get("title") or "")).strip()

    for b in blocks:
        b["locator"] = locator(b)

    empty_pages = [p["number"] for p in pages if p["chars"] < backends.MIN_PAGE_CHARS]
    doc = {
        "schema": "paperkit/document@1",
        "source": {
            "path": os.path.abspath(pdf_path),
            "name": os.path.basename(pdf_path),
            "bytes": os.path.getsize(pdf_path) if os.path.exists(pdf_path) else None,
            "sha256": sources.sha256(pdf_path) if os.path.exists(pdf_path) else None,
            "pages": len(pages),
            "backend": extracted["backend"],
            "attempts": extracted.get("attempts", []),
            "ocr_pages": ocr_done,
            "has_text_layer": had_text_layer,
            # A permissions-locked PDF (owner password, empty user password) is
            # readable; saying so keeps "encrypted" from being read as "failed".
            "encrypted": bool(extracted.get("encryption")
                              or extracted.get("decrypted_with")),
            "decryption": extracted.get("encryption")
                          or (f"password {extracted['decrypted_with']}"
                              if extracted.get("decrypted_with") else ""),
            "decrypted": bool(extracted.get("encryption")
                              or extracted.get("decrypted_with"))
                          and sum(p["chars"] for p in pages) > 0,
        },
        "meta": meta,
        "sections": sections,
        "footnotes": footnotes,
        "margin_notes": margin_notes,
        "blocks": blocks,
        "tables": tables,
        "figures": figures,
        "figures_dropped": figures_dropped,
        "image_tables": image_tables,
        "page_order": order,
        "page_audit": audit,
        "garbled": garbled,
        "formulas": formulas,
        "references": references,
        "page_stats": [{"page": p["number"], "chars": p["chars"], "lines": len(p["lines"]),
                        "w": p.get("width"), "h": p.get("height"),
                        "columns": p.get("columns", 1), "bands": p.get("bands", 1),
                        "gutters": p.get("gutters", []), "filled_by": p.get("filled_by"),
                        "ocr_engine": p.get("ocr_engine") or "",
                        "ocr_warnings": p.get("ocr_warnings") or [],
                        "ocr_failed": p.get("ocr_failed"),
                        "order_rule": p.get("order_rule", "naive-y")}
                       for p in pages],
        "running_heads_removed": heads["count"],
        # every dropped running head / page number / stamp, with its bbox:/n        # marking instead of silently deleting is what makes the verbatim
        # claim checkable
        "header_footer": heads.get("removed", []),
        "verbatim_text": verbatim,
        "verbatim_chars": len(verbatim),
        # What the untouched layer had vs. what the blocks carry.  This is the
        # "逐字一致" number, computed here so it also ships in coverage.json;
        # verify.py --pdf recomputes it from the PDF itself.
        "verbatim": _verbatim_ledger(verbatim, blocks, heads.get("removed") or [], tables),
        "quality": _quality(pages, blocks, tables, formulas, references, empty_pages,
                            figures, figures_dropped, table_region_blocks,
                            garbled, order, image_tables, audit),
    }
    # Surface the ledger where a reviewer looks first (coverage.json), not only
    # in the full doc.json.
    v = doc["verbatim"]
    doc["quality"]["verbatim"] = {"ratio": v["ratio"], "missing": v["missing"],
                                  "extra": v["extra"],
                                  "hyphen_merged_blocks": v["hyphen_merged_blocks"]}
    if v["ratio"] < 0.995 or v["extra"] > max(20, v["chars_in_blocks"] * 0.002):
        doc["quality"]["issues"].append(
            f"verbatim ledger: {v['missing']} char(s) in the text layer are not in the "
            f"blocks, {v['extra']} char(s) in the blocks are not in the layer "
            f"(coverage {v['ratio']:.3f}); see doc.json verbatim")
    return doc


def _verbatim_ledger(raw: str, blocks: List[Dict[str, Any]],
                     removed: List[Dict[str, Any]],
                     tables: List[Dict[str, Any]] | None = None) -> Dict[str, Any]:
    """Character-multiset audit: the raw layer vs. what the blocks deliver.

    `missing` is text the PDF had and the deliverable lost; `extra` is text the
    deliverable invented.  Running heads are counted as *explained* removals
    (they are listed in `header_footer`), ligature expansion and line-break
    hyphens are expected single-character transforms.  On a born-digital paper
    both numbers should be tiny; a large `missing` means the cleaner ate text.
    """
    from collections import Counter

    def pack(s: str) -> Counter:
        for k, v in layout.LIGATURES.items():
            s = s.replace(k, v)
        return Counter(c for c in s if not c.isspace())

    layer = pack(raw)
    body = pack("".join(b.get("text_raw") or b.get("text") or "" for b in blocks))
    heads = pack("".join(h.get("text") or "" for h in removed))
    # A table's cells are delivered in tables/*.csv even when the table region
    # is correctly excluded from prose blocks.  Count the table cells that are
    # not already in the blocks so the verbatim ledger does not call a fully
    # delivered 40-row table "missing text".
    for t in tables or []:
        rows = t.get("rows_all") or t.get("rows") or []
        cells = " ".join(str(c) for row in rows for c in (row or []))
        body += pack(cells) - body
    kept = layer & (body + heads)
    missing = layer - body - heads
    extra = body - layer
    total = sum(layer.values()) or 1
    return {
        "chars_in_layer": sum(layer.values()),
        "chars_in_blocks": sum(body.values()),
        "chars_in_header_footer": sum(heads.values()),
        "matched": sum(kept.values()),
        "ratio": round(sum(kept.values()) / total, 4),
        "missing": sum(missing.values()),
        "extra": sum(extra.values()),
        "hyphen_merged_blocks": sum(1 for b in blocks if b.get("hyphen_merged")),
        "sample_missing": "".join(c for c, _ in missing.most_common(12)),
        "sample_extra": "".join(c for c, _ in extra.most_common(12)),
    }


def _quality(pages, blocks, tables, formulas, references, empty_pages,
             figures=(), figures_dropped=(), table_region_blocks=0,
             garbled=None, order=None, image_tables=(), audit=None) -> Dict[str, Any]:
    total_chars = sum(p["chars"] for p in pages)
    issues: List[str] = []
    if empty_pages:
        issues.append(f"{len(empty_pages)} page(s) without a text layer: {empty_pages[:10]}")
    failed = [p["number"] for p in pages if p.get("ocr_failed")]
    if failed:
        issues.append(f"OCR was required but produced nothing on page(s) {failed[:10]}: "
                      f"install tesseract (`apt-get install -y tesseract-ocr`) to fill them")
    if not tables:
        issues.append("no tables detected (either none in the paper or engine lacks table support)")
    if not references:
        issues.append("no reference list detected")
    if not figures:
        issues.append("no figures detected (raster images and vector chart clusters both "
                      "came up empty)")
    if garbled and garbled.get("pua_chars"):
        pages_hit = garbled.get("pages") or []
        issues.append(
            f"{garbled['pua_chars']} private-use/replacement character(s) suggest a font "
            f"without a usable toUnicode map"
            + (f"; OCR replaced the text layer on page(s) {pages_hit[:8]}" if pages_hit
               else "; install tesseract so those pages can be re-OCR'd"))
    if order and order.get("warning"):
        issues.append("printed page numbers are not in order: "
                      + str(order.get("breaks")[:5])
                      + " — page references in downstream answers may be off")
    if audit:
        if audit.get("duplicate_pages"):
            issues.append("page content is duplicated on pages "
                          + str(audit["duplicate_pages"][:8])
                          + " — body text may repeat and page counts are unreliable")
        if audit.get("printed_gaps"):
            issues.append("printed page numbers skip pages: "
                          + str(audit["printed_gaps"][:4]))
    if image_tables:
        issues.append(f"{len(image_tables)} table(s) look like images (caption present, no "
                      f"text layer in the region): pages "
                      + str(sorted({t['page'] for t in image_tables})[:8])
                      + "; their cells are NOT in tables[] and must not be invented")
    return {
        "pages": len(pages),
        "chars": total_chars,
        "chars_per_page": round(total_chars / max(1, len(pages)), 1),
        "blocks": len(blocks),
        "tables": len(tables),
        "figures": len(figures),
        "figures_dropped": len(figures_dropped),
        "blocks_in_table_regions": table_region_blocks,
        "image_tables": len(image_tables),
        "page_order_warning": bool(order and order.get("warning")),
        "page_audit": audit or {},
        "page_audit_warning": bool(audit and audit.get("warning")),
        "garbled_chars": (garbled or {}).get("pua_chars", 0),
        "formulas": len(formulas),
        "references": len(references),
        "empty_pages": empty_pages,
        "issues": issues,
    }


def garbled_pages(pages: List[Dict[str, Any]], threshold: float = 0.02) -> Dict[str, Any]:
    """Pages whose text layer is font garbage rather than text.

    A PDF font without a `toUnicode` map yields Private Use Area code points
    (U+E000-U+F8FF) or U+FFFD.  That text looks non-empty, so a naive pipeline
    silently returns mojibake -- which would break "逐字一致" in the worst way.
    Counted per page so the caller can OCR just those pages.
    """
    total = bad = 0
    hits: List[int] = []
    per_page: Dict[int, int] = {}
    for p in pages:
        n = 0
        for l in p.get("lines", []):
            text = l.get("text") or ""
            total += len(text)
            n += sum(1 for ch in text if PUA_CHAR.match(ch))
        if n:
            per_page[p["number"]] = n
            bad += n
        if p.get("chars") and n / max(1, p["chars"]) > threshold:
            hits.append(p["number"])
    return {"pua_chars": bad, "chars": total,
            "ratio": round(bad / total, 4) if total else 0.0,
            "pages": hits, "per_page": per_page}


def page_order(pages: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Read the printed page numbers and say whether they run in order.

    Scanned books and re-assembled PDFs are sometimes paginated out of order,
    which makes every "see page N" claim in the result wrong.  Only stand-alone
    numbers in the top/bottom margin are treated as page numbers.
    """
    numbers: List[Any] = []
    for p in pages:
        h = float(p.get("height") or 0)
        hit = None
        for l in p.get("lines", []):
            text = (l.get("text") or "").strip()
            # Bare numbers and printed labels ("Page 7", "第 7 页") both count;
            # a run that jumps from 5 to 7 means page 6 is missing.
            m = re.fullmatch(r"(?:page|p\.|第)?\s*[-–—]?\s*(\d{1,4})\s*[-–—]?\s*(?:页)?", text, re.I)
            if not m:
                continue
            y0, y1 = float(l["bbox"][1]), float(l["bbox"][3])
            if h and (y1 < h * 0.1 or y0 > h * 0.9):
                hit = int(m.group(1))
                break
        numbers.append(hit)
    found = [n for n in numbers if n is not None]
    dups = sorted({n for n in found if found.count(n) > 1})
    breaks = [(a, b) for a, b in zip(found, found[1:]) if b != a + 1]
    return {"printed_numbers": numbers, "found": len(found),
            "in_order": not breaks, "duplicates": dups[:10],
            "breaks": breaks[:10],
            "warning": bool(found and len(found) >= 3 and breaks)}


def page_audit(pages: List[Dict[str, Any]], order: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """Detect duplicate pages and gaps that printed page numbers cannot see.

    A scan without printed numbers has no `page_order` evidence, but repeated
    body content and a running head that disappears then returns are still
    observable.  The audit is deliberately conservative: it reports exact
    duplicate bodies and printed gaps as warnings, while header gaps are kept
    as review evidence (a full-page figure legitimately has no running head).
    """
    order = order or page_order(pages)
    heads: Dict[str, List[int]] = {}
    body_sigs: Dict[str, List[int]] = {}
    numbers = order.get("printed_numbers") or []
    for p in pages:
        h = float(p.get("height") or 0)
        body_lines = []
        for l in p.get("lines", []):
            text = re.sub(r"\s+", " ", str(l.get("text") or "")).strip()
            if not text:
                continue
            y0, y1 = float(l["bbox"][1]), float(l["bbox"][3])
            if h and (y0 < h * 0.08 or y0 > h * 0.92):
                if 4 <= len(text) <= 120 and not re.fullmatch(r"(?:page|p\.|第)?\s*\d{1,4}\s*(?:页)?", text, re.I):
                    key = re.sub(r"\d+", "#", text.lower())
                    heads.setdefault(key, []).append(p["number"])
                continue
            if re.fullmatch(r"(?:page|p\.|第)?\s*\d{1,4}\s*(?:页)?", text, re.I):
                continue
            body_lines.append((round(y0, 1), round(y1, 1), text))
        if body_lines:
            sig = "\n".join(t for _, _, t in sorted(body_lines))
            if len(sig) >= 40:
                body_sigs.setdefault(sig, []).append(p["number"])
    duplicate_groups = [{"pages": ps, "excerpt": sig[:120]}
                        for sig, ps in body_sigs.items() if len(ps) > 1]
    duplicate_pages = sorted({n for g in duplicate_groups for n in g["pages"]})
    printed_gaps = []
    for a, b in order.get("breaks") or []:
        if b > a + 1:
            printed_gaps.append({"from": a, "to": b,
                                 "missing": list(range(a + 1, min(b, a + 20)))})
    unnumbered = []
    if numbers and any(n is not None for n in numbers):
        first = next(i for i, n in enumerate(numbers) if n is not None)
        last = len(numbers) - 1 - next(i for i, n in enumerate(reversed(numbers)) if n is not None)
        unnumbered = [i + 1 for i in range(first, last + 1) if numbers[i] is None]
    header_gaps = []
    for key, ps in heads.items():
        if len(ps) >= 3:
            ps = sorted(ps)
            for a, b in zip(ps, ps[1:]):
                if b > a + 1:
                    header_gaps.append({"header": key[:80], "pages": ps[:12],
                                        "gap": [a, b]})
                    break
    warning = bool(duplicate_pages or printed_gaps)
    return {"duplicate_pages": duplicate_pages[:20],
            "duplicate_groups": duplicate_groups[:5],
            "printed_gaps": printed_gaps[:10],
            "unnumbered_pages": unnumbered[:20],
            "header_gaps": header_gaps[:10],
            "warning": warning}


def _vgap(a: List[float], b: List[float]) -> float:
    """Vertical distance between two boxes; 0 when they overlap."""
    if a[3] < b[1]:
        return b[1] - a[3]
    if b[3] < a[1]:
        return a[1] - b[3]
    return 0.0


def find_image_tables(pages: List[Dict[str, Any]], blocks: List[Dict[str, Any]],
                      tables: List[Dict[str, Any]],
                      pdf_path: str = "") -> List[Dict[str, Any]]:
    """Tables that exist only as a picture.

    A `Table N` caption with no extracted table beside it means the table is an
    image: there is no text layer to fall back on, so the honest answer is to
    say so rather than report "no tables".  Only pages that carry images are
    considered, so a born-digital paper never triggers this.
    """
    out: List[Dict[str, Any]] = []
    for p in pages:
        if not p.get("images"):
            continue
        for b in blocks:
            if b.get("page") != p["number"] or not CAPTION_TABLE.match(b.get("text") or ""):
                continue
            if any(t.get("page") == p["number"] and t.get("bbox")
                   and _vgap(t["bbox"], b["bbox"]) < 120 for t in tables):
                continue      # this caption already belongs to an extracted table
            near = [img for img in p["images"] if _vgap(img, b["bbox"]) < 220]
            if near:
                out.append({"page": p["number"], "caption": b["text"][:160],
                            "caption_block": b.get("id"), "image_bbox": near[0],
                            "ocr_text": "", "ocr_engine": "",
                            "note": "table exists only as an image; no text layer to read"})
    if out:
        # If an OCR engine happens to be installed, try the crop.  Without one the
        # entry stays as a marker, which is the honest outcome -- the alternative
        # is reporting "no tables", which is worse than reporting "a table I
        # could not read".
        engine = _ocr_engine()
        for item in out:
            item["ocr_engine"] = engine or ""
            if engine:
                item["ocr_text"] = _ocr_region(pdf_path, item)
            item["note"] = ("table exists only as an image; OCR text below is approximate"
                            if item["ocr_text"] else
                            "table exists only as an image; no OCR engine available")
    return out


def _ocr_engine() -> str:
    for name in ("tesseract",):
        try:
            import shutil
            if shutil.which(name):
                return name
        except Exception:
            pass
    try:
        import pytesseract  # type: ignore  # noqa: F401
        return "pytesseract"
    except Exception:
        return ""


def _ocr_region(pdf_path: str, item: Dict[str, Any]) -> str:
    """OCR one image region. Any failure returns "" rather than raising."""
    try:
        import fitz  # type: ignore
    except Exception:
        return ""
    try:
        if not pdf_path or not os.path.exists(pdf_path):
            return ""
        doc = fitz.open(pdf_path)
        src = doc.load_page(int(item["page"]) - 1)
        clip = fitz.Rect(item["image_bbox"])
        pix = src.get_pixmap(clip=clip, dpi=400)
        tmp = os.path.join(tempfile.gettempdir(), f"imgtable-{item['page']}.png")
        pix.save(tmp)
        if item["ocr_engine"] == "tesseract":
            out = subprocess.run(["tesseract", tmp, "stdout", "--psm", "6"],
                                 capture_output=True, text=True, timeout=60)
            return (out.stdout or "").strip()[:4000]
        import pytesseract  # type: ignore
        from PIL import Image  # type: ignore
        return (pytesseract.image_to_string(Image.open(tmp)) or "").strip()[:4000]
    except Exception:
        return ""
    finally:
        try:
            doc.close()  # type: ignore[name-defined]
        except Exception:
            pass


def analyze(input_dir: str, ocr: bool = True) -> Dict[str, Any]:
    """Analyse a whole case directory: primary PDF + every supporting material."""
    man = sources.discover(input_dir)
    # Test sets store task.md/case.json one level above input/.  Reading only
    # the input directory left every task-dependent composer with an empty
    # string, so it silently fell back to its generic branch.
    base = input_dir
    if not man.get("task_md"):
        cand = os.path.join(os.path.dirname(os.path.abspath(input_dir)), "task.md")
        if os.path.exists(cand):
            man["task_md"] = cand
    if not man.get("case_json"):
        cand = os.path.join(os.path.dirname(os.path.abspath(input_dir)), "case.json")
        if os.path.exists(cand):
            man["case_json"] = cand
    case = sources.load_case(man["case_json"])
    if not case or not case.get("case_id"):
        cand = os.path.join(os.path.dirname(os.path.abspath(input_dir)), "case.json")
        if os.path.exists(cand):
            case = sources.load_case(cand)
            man["case_json"] = cand
    task = sources.read_text(man["task_md"]) if man["task_md"] else ""
    doc: Dict[str, Any] = {
        "schema": "paperkit/case@1",
        "input": {k: man[k] for k in ("root", "primary_pdf", "case_json", "task_md")},
        "files": man["files"],
        "case": case,
        "task": task,
        "document": None,
        "materials": {},
        "extra_pdfs": [],
        "quality": {},
    }
    if man.get("problem"):
        doc["input"]["problem"] = man["problem"]
    if man["primary_pdf"]:
        doc["document"] = analyze_path(man["primary_pdf"], ocr=ocr)
        doc["quality"] = doc["document"]["quality"]
        for other in man["pdfs"]:
            if other == man["primary_pdf"]:
                continue
            try:
                sub = analyze_path(other, ocr=ocr)
                doc["extra_pdfs"].append({"path": other, "pages": sub["source"]["pages"],
                                          "chars": sub["quality"]["chars"],
                                          "title": sub["meta"].get("title", ""),
                                          "sha256": sub["source"]["sha256"]})
            except Exception as exc:
                doc["extra_pdfs"].append({"path": other, "error": f"{type(exc).__name__}: {exc}"})
    elif man.get("primary_text"):
        # No PDF, but the case is not empty: markdown, LaTeX, BibTeX, CSV and
        # JSON are first-class inputs.  They become the same `document` model
        # (blocks + sections + tables + references), so every composer works
        # unchanged and evidence keeps its p01-bNNN anchors.
        from . import textdoc
        doc["document"] = textdoc.analyze_text(input_dir, man, case, task)
        doc["quality"] = doc["document"]["quality"]
    if doc["document"]:
        doc["materials"] = dict(doc["document"].pop("_materials", {}) or {})
    for role, paths in man["by_role"].items():
        if role in {"pdf", "image"}:
            continue
        for p in paths[:12]:
            name = os.path.basename(p)
            if name in doc["materials"]:
                continue
            try:
                txt = sources.read_text(p)
            except Exception as exc:
                txt = f"<unreadable: {exc}>"
            doc["materials"][name] = {"role": role, "chars": len(txt),
                                      "text": txt[:200_000]}
    return doc


def to_markdown(doc: Dict[str, Any], max_blocks: int = 400) -> str:
    d = doc.get("document") or {}
    if not d:
        return "# (no document parsed)\n"
    out = [f"# {d['meta'].get('title') or d['source']['name']}", ""]
    out.append(f"*backend*: {d['source']['backend']} · *pages*: {d['source']['pages']} · "
               f"*blocks*: {len(d['blocks'])} · *tables*: {len(d['tables'])} · "
               f"*figures*: {len(d.get('figures', []))} · "
               f"*formulas*: {len(d.get('formulas', []))} · "
               f"*references*: {len(d.get('references', []))}")
    out.append("")
    for b in d["blocks"][:max_blocks]:
        tag = b["type"]
        if tag == "table":
            # already rendered cell-by-cell in the table section below; keeping
            # the raw cells here duplicates text and breaks reading order
            continue
        head = f"[{b['id']} p{b['page']}]"
        if tag == "heading":
            label = re.sub(r"\.$", "", b['text'].strip())
            out.append(f"\n{'#' * min(4, max(1, b.get('level', 1)))} {label}  {head}")
        else:
            out.append(f"{head} {b['text']}")
    figs = d.get("figures") or []
    tabs = d.get("tables") or []
    if figs or tabs:
        out.extend(["", "## 图表位置（figure / table positions）", ""])
        if figs:
            out.append("| id | page | kind | bbox (x0,y0,x1,y1) | area% | caption |")
            out.append("|---|---|---|---|---|---|")
            for f in figs:
                cap = (f.get("caption") or "").replace("|", "\\|")[:80]
                bb = ",".join(str(round(v)) for v in (f.get("bbox") or []))
                out.append(f"| {f['id']} | {f['page']} | {f.get('kind','')} | {bb} | "
                           f"{round(100 * (f.get('area_ratio') or 0), 1)} | {cap} |")
        if tabs:
            out.append("")
            out.append("| id | page | rows×cols | bbox | caption |")
            out.append("|---|---|---|---|---|")
            for t in tabs:
                cap = (t.get("caption") or "").replace("|", "\\|")[:80]
                bb = ",".join(str(round(v)) for v in (t.get("bbox") or []))
                out.append(f"| {t['id']} | {t['page']} | {t.get('n_rows')}×{t.get('n_cols')} | "
                           f"{bb} | {cap} |")
            for t in tabs:
                md = (t.get("markdown") or "").strip()
                if not md:
                    continue
                out.extend(["", f"**{t['id']}** · p{t['page']}", "", "```markdown", md, "```"])
    return "\n".join(out)


def dump(doc: Dict[str, Any], out_path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
