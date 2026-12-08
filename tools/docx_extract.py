#!/usr/bin/env python3
"""
Convert notes/ODA Notes.docx into machine-readable formats.

A .docx is a ZIP containing WordprocessingML XML. This script uses only the
Python standard library so it runs without installing anything.

Outputs (into notes/extracted/):
  oda-notes.txt   - flattened plain text, one line per paragraph/table row
  oda-notes.json  - structured blocks: {type, style, text, runs, table}
  oda-notes.xml   - simplified, namespace-free XML mirror of the document flow

Usage:
  python tools/docx_extract.py [path-to-docx]
"""

import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = f"{{{W_NS}}}"


def _text_of(element):
    """Concatenate all w:t text inside an element, honouring w:tab / w:br."""
    parts = []
    for node in element.iter():
        tag = node.tag
        if tag == f"{W}t":
            parts.append(node.text or "")
        elif tag == f"{W}tab":
            parts.append("\t")
        elif tag in (f"{W}br", f"{W}cr"):
            parts.append("\n")

        # Detect manual line breaks inside runs too.
        if tag == f"{W}br" and node.attrib.get(f"{W}type") == "page":
            parts.append("\f")
    return "".join(parts)


def _style_of(paragraph):
    ppr = paragraph.find(f"{W}pPr")
    if ppr is None:
        return None
    pstyle = ppr.find(f"{W}pStyle")
    if pstyle is None:
        return None
    return pstyle.attrib.get(f"{W}val")


def _is_bold(paragraph):
    for run in paragraph.findall(f"{W}r"):
        rpr = run.find(f"{W}rPr")
        if rpr is not None and rpr.find(f"{W}b") is not None:
            return True
    return False


def _runs_of(paragraph):
    runs = []
    for run in paragraph.findall(f"{W}r"):
        text = _text_of(run)
        if not text:
            continue
        rpr = run.find(f"{W}rPr")
        bold = rpr is not None and rpr.find(f"{W}b") is not None
        italic = rpr is not None and rpr.find(f"{W}i") is not None
        mono = False
        if rpr is not None:
            fonts = rpr.find(f"{W}rFonts")
            if fonts is not None:
                name = (fonts.attrib.get(f"{W}ascii") or "").lower()
                mono = any(k in name for k in ("consolas", "courier", "mono"))
        runs.append({"text": text, "bold": bold, "italic": italic, "mono": mono})
    return runs


def _list_info(paragraph):
    """Return (is_list_item, nesting_level) from w:numPr, else (False, 0)."""
    ppr = paragraph.find(f"{W}pPr")
    if ppr is None:
        return False, 0
    numpr = ppr.find(f"{W}numPr")
    if numpr is None:
        return False, 0
    ilvl = numpr.find(f"{W}ilvl")
    level = int(ilvl.attrib.get(f"{W}val", "0")) if ilvl is not None else 0
    return True, level


# Word smart characters that break copy-paste of shell commands.
_SMART = {
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2013": "-", "\u2014": "--", "\u2026": "...",
}


def normalize_command(text):
    """Normalise typographic characters in a command line.

    Only apply to lines already classified as code so prose keeps its
    original punctuation. Also strip the literal \ufffd that Word leaves
    behind when a smart quote has no font mapping.
    """
    out = text.replace("\ufffd", "'")
    for bad, good in _SMART.items():
        out = out.replace(bad, good)
    return out


def _table_blocks(table):
    """Return a list of row-lists; each cell holds its paragraph text."""
    rows = []
    for tr in table.findall(f"{W}tr"):
        cells = []
        for tc in tr.findall(f"{W}tc"):
            cell_paras = [_text_of(p) for p in tc.findall(f"{W}p")]
            cells.append("\n".join(t for t in cell_paras if t).strip())
        rows.append(cells)
    return rows


def parse_docx(docx_path):
    with zipfile.ZipFile(docx_path) as zf:
        with zf.open("word/document.xml") as fh:
            tree = ET.parse(fh)

    body = tree.getroot().find(f"{W}body")
    blocks = []

    for child in body:
        if child.tag == f"{W}p":
            text = _text_of(child)
            style = _style_of(child)
            runs = _runs_of(child)
            is_list, level = _list_info(child)
            blocks.append({
                "type": "paragraph",
                "style": style,
                "bold": _is_bold(child),
                "list": is_list,
                "level": level,
                "text": text,
                "runs": runs,
            })
        elif child.tag == f"{W}tbl":
            blocks.append({
                "type": "table",
                "rows": _table_blocks(child),
            })
        elif child.tag == f"{W}sdt":
            # Content controls wrap paragraphs; dig one level.
            for sub in child.iter(f"{W}p"):
                blocks.append({
                    "type": "paragraph",
                    "style": _style_of(sub),
                    "bold": _is_bold(sub),
                    "text": _text_of(sub),
                    "runs": _runs_of(sub),
                })

    return blocks


def classify(blocks):
    """Attach a coarse semantic role used by the HTML view.

    Word docs like these use bold stand-alone lines as visual headings even
    when no Heading style is applied, so both signals are considered.
    """
    for b in blocks:
        if b["type"] != "paragraph":
            continue
        text = b["text"].strip()
        style = (b["style"] or "").lower()
        is_list = b.get("list", False)
        if style.startswith("heading"):
            m = re.search(r"(\d+)", style)
            b["role"] = f"h{min(int(m.group(1)), 6) if m else 2}"
        elif style == "title":
            b["role"] = "h1"
        elif not text:
            b["role"] = "blank"
        elif text.startswith(("/", "http")) and " " not in text:
            b["role"] = "url"
        elif b["bold"] and len(text) < 120 and not text.rstrip().endswith("."):
            b["role"] = "h3"
        elif b["runs"] and all(r["mono"] for r in b["runs"]):
            b["role"] = "code"
        elif re.match(r"^(\$|kubectl|helm|kind|podman|curl|Set-Content|Get-Content|wsl|\[System)", text) or \
             re.match(r"^[A-Za-z0-9_.\-/]+\.(exe|yaml|yml|zip)\b", text):
            b["role"] = "code"
        elif is_list:
            # Preserve list semantics: short, unpunctuated items are topic
            # bullets; longer sentences are instructional list items.
            b["role"] = "li" if (len(text) > 60 or text.endswith(".")) else "bullet"
        else:
            b["role"] = "p"

        # Code lines are copied and run, so normalise Word's smart quotes.
        if b["role"] == "code":
            b["text"] = normalize_command(b["text"])
            for r in b.get("runs", []):
                r["text"] = normalize_command(r["text"])
    return blocks


def to_plain_text(blocks):
    out = []
    for b in blocks:
        if b["type"] == "table":
            for row in b["rows"]:
                out.append(" | ".join(c.replace("\n", " ") for c in row))
            out.append("")
        else:
            out.append(b["text"])
    return "\n".join(out)


def to_simple_xml(blocks):
    def esc(s):
        return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    lines = ['<?xml version="1.0" encoding="UTF-8"?>', "<oda-notes>"]
    for b in blocks:
        if b["type"] == "table":
            lines.append("  <table>")
            for row in b["rows"]:
                lines.append("    <row>")
                for cell in row:
                    lines.append(f"      <cell>{esc(cell)}</cell>")
                lines.append("    </row>")
            lines.append("  </table>")
        else:
            role = b.get("role", "p")
            lines.append(f'  <{role}>{esc(b["text"])}</{role}>')
    lines.append("</oda-notes>")
    return "\n".join(lines)


CODES_ARTIFACT = "oda-notes-corrections.json"


def apply_corrections(blocks, path):
    """Apply explicit, reviewable fixes for docx defects we must not edit.

    The .docx is frozen (the author owns it), so a small set of errata is kept
    in a separate, versioned JSON file and applied at render time. Every entry
    is matched by exact text, so a docx edit that already fixes the problem
    makes its entry stop matching (and is reported) instead of double-applying.

    Returns (applied, unmatched) so the caller can warn loudly.
    """
    if not path.exists():
        return [], []

    spec = json.loads(path.read_text(encoding="utf-8"))
    applied, matched = [], set()

    for i, b in enumerate(blocks):
        if b.get("type") != "paragraph":
            continue
        text = b.get("text") or ""
        for rule in spec.get("corrections", []):
            if rule["id"] in matched:
                continue
            if rule.get("match") and rule["match"] not in text:
                continue
            if rule.get("regex") and not re.search(rule["regex"], text):
                continue
            if not rule.get("match") and not rule.get("regex"):
                continue

            if rule.get("replace") is not None:
                b["text"] = text.replace(rule["match"], rule["replace"])
            else:
                b["text"] = rule.get("replace_regex") and re.sub(
                    rule["regex"], rule["replace_regex"], text) or text
            b.setdefault("corrected_by", [])
            b["corrected_by"].append(rule["id"])
            matched.add(rule["id"])
            applied.append({"id": rule["id"], "block": i, "note": rule.get("note", "")})

    unmatched = [r["id"] for r in spec.get("corrections", []) if r["id"] not in matched]
    return applied, unmatched


def main():
    docx = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("notes/ODA Notes.docx")
    if not docx.exists():
        sys.exit(f"Not found: {docx}")

    blocks = classify(parse_docx(docx))

    outdir = docx.parent / "extracted"
    corrections = outdir / CODES_ARTIFACT
    applied, unmatched = apply_corrections(blocks, corrections)

    outdir.mkdir(exist_ok=True)

    (outdir / "oda-notes.txt").write_text(to_plain_text(blocks), encoding="utf-8")
    (outdir / "oda-notes.json").write_text(
        json.dumps({"source": docx.name, "blocks": blocks}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (outdir / "oda-notes.xml").write_text(to_simple_xml(blocks), encoding="utf-8")

    paras = sum(1 for b in blocks if b["type"] == "paragraph")
    tables = sum(1 for b in blocks if b["type"] == "table")
    roles = {}
    for b in blocks:
        r = b.get("role", "table")
        roles[r] = roles.get(r, 0) + 1
    print(f"{docx.name}: {paras} paragraphs, {tables} tables -> {outdir}")
    print("roles:", dict(sorted(roles.items())))

    if applied:
        print(f"applied {len(applied)} correction(s) from {corrections.name}:")
        for a in applied:
            print(f"  - {a['id']} (block {a['block']}) {a['note']}")
    if unmatched:
        print(f"WARNING: {len(unmatched)} correction(s) no longer match the docx "
              f"(already fixed in Word? remove them from {corrections.name}): {unmatched}")


if __name__ == "__main__":
    main()
