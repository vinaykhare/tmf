#!/usr/bin/env python3
"""
Build notes/extracted/runbook.json from the authored notes/runbook.md.

The runbook is written as Markdown and compiled into JSON so the HTML page
never has to parse Markdown at runtime and the content has a single source.

Output shape:
{
  "title": str,
  "steps": [
    { "id", "number", "title", "subsections": [
        { "heading", "blocks": [ block, ... ] }
    ] }
  ],
  "sections": [ ... ]        # top-level "## Appendix" style, no number
}

block = { "type": "p"|"code"|"list"|"callout"|"table"|"h4",
          "text"?, "lang"?, "items"?, "kind"?, "rows"? }
"""

import json
import re
import sys
from pathlib import Path

SRC = Path("notes/runbook.md")
OUT = Path("notes/extracted/runbook.json")

CALLOUT_KINDS = {"note", "warn", "why", "check"}
STEP_RE = re.compile(r"^##\s+(?:(\d+)\.\s+)?(.+?)\s*$")
SUB_RE = re.compile(r"^###\s+(.+?)\s*$")

def parse_table(lines):
    """Parse a GitHub-style pipe table into rows of cells."""
    rows = []
    for line in lines:
        if re.match(r"^\|[\s:|-]+\|$", line.strip()):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        rows.append(cells)
    return rows


def parse_blocks(lines):
    """Turn a run of markdown lines into typed blocks, preserving order.

    Prose and its code are emitted as separate consecutive blocks, but they stay
    inside the same block list, so the page keeps a command next to the sentence
    that describes it.
    """
    blocks = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # Fenced code
        if stripped.startswith("```"):
            lang = stripped[3:].strip() or "text"
            i += 1
            buf = []
            while i < n and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1  # closing fence
            blocks.append({"type": "code", "lang": lang,
                           "text": "\n".join(buf).rstrip("\n")})
            continue

        # Callout: [!kind] rest-of-line
        m = re.match(r"^\[!(\w+)\]\s*(.*)$", stripped)
        if m and m.group(1).lower() == "arch":
            # A marker, not prose: the page renders the interactive
            # architecture diagram in place of it.
            blocks.append({"type": "arch"})
            i += 1
            continue
        if m and m.group(1).lower() in CALLOUT_KINDS:
            kind = m.group(1).lower()
            parts = [m.group(2).strip()] if m.group(2).strip() else []
            i += 1
            while i < n and lines[i].strip() and not lines[i].strip().startswith(("```", "#", "[!")):
                parts.append(lines[i].strip())
                i += 1
            blocks.append({"type": "callout", "kind": kind,
                           "text": " ".join(parts)})
            continue

        # Markdown table
        if stripped.startswith("|"):
            tbl = []
            while i < n and lines[i].strip().startswith("|"):
                tbl.append(lines[i])
                i += 1
            rows = parse_table(tbl)
            if rows:
                blocks.append({"type": "table", "rows": rows})
            continue

        # h4+
        if stripped.startswith("#"):
            level = len(stripped) - len(stripped.lstrip("#"))
            blocks.append({"type": "h4", "text": stripped[level:].strip()})
            i += 1
            continue

        # Bullet or numbered list
        if re.match(r"^[-*]\s+", stripped) or re.match(r"^\d+\.\s+", stripped):
            items = []
            ordered = bool(re.match(r"^\d+\.\s+", stripped))
            while i < n:
                s = lines[i].strip()
                if not s:
                    break
                mm = re.match(r"^(?:[-*]|\d+\.)\s+(.*)$", s)
                if not mm:
                    break
                items.append(mm.group(1).strip())
                i += 1
            blocks.append({"type": "list", "ordered": ordered, "items": items})
            continue

        # Paragraph: gather until a structural line
        para = []
        while i < n:
            s = lines[i].strip()
            if not s:
                break
            if s.startswith(("```", "#", "|", "[!")) or re.match(r"^[-*]\s+", s) or re.match(r"^\d+\.\s+", s):
                break
            para.append(s)
            i += 1
        if para:
            blocks.append({"type": "p", "text": " ".join(para)})

    return blocks


def main():
    if not SRC.exists():
        sys.exit(f"Not found: {SRC}")

    lines = SRC.read_text(encoding="utf-8").splitlines()

    title = "ODA Canvas — Local Setup Runbook"
    steps = []

    # Everything before the first "## " is the file header/front matter.
    current_step = None
    current_sub = None
    header_done = False
    buf = []

    def flush():
        nonlocal buf
        if not buf:
            return
        parsed = parse_blocks(buf)
        if current_sub is not None:
            current_sub["blocks"].extend(parsed)
        elif current_step is not None:
            current_step["subsections"].append({"heading": None, "blocks": parsed})
        buf = []

    for line in lines:
        msub = SUB_RE.match(line)
        mstep = STEP_RE.match(line)

        if mstep:
            flush()
            num, name = mstep.group(1), mstep.group(2)
            current_step = {
                "id": re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-"),
                "number": num,
                "title": name,
                "subsections": [],
            }
            steps.append(current_step)
            current_sub = None
            header_done = True
            continue

        if msub and not mstep:
            flush()
            current_sub = {"heading": msub.group(1), "blocks": []}
            if current_step is not None:
                current_step["subsections"].append(current_sub)
            else:
                steps.append({
                    "id": re.sub(r"[^a-z0-9]+", "-", msub.group(1).lower()).strip("-"),
                    "number": None, "title": msub.group(1), "subsections": [],
                })
                current_sub = steps[-1]["subsections"][-1]
            continue

        if not header_done:
            # Front matter: skip until the first "---" separator.
            if line.strip() == "---":
                header_done = True
            continue

        buf.append(line)

    flush()

    numbered = [s for s in steps if s["number"]]
    unnumbered = [s for s in steps if not s["number"]]

    # Guard the numbering: a missing or duplicated step number is a silent
    # content bug that only a careful reader would notice.
    nums = [int(s["number"]) for s in numbered]
    expected = list(range(1, len(nums) + 1))
    if nums != expected:
        problems = []
        if len(set(nums)) != len(nums):
            dups = sorted({n for n in nums if nums.count(n) > 1})
            problems.append(f"duplicate step number(s) {dups}")
        missing = sorted(set(expected) - set(nums))
        if missing:
            problems.append(f"gap at step(s) {missing}")
        if problems:
            sys.exit("Step numbering is broken: " + "; ".join(problems) +
                     f" (found {nums})")

    payload = {
        "title": title,
        "generatedFrom": SRC.name,
        "steps": numbered,
        "sections": unnumbered,
    }

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    nb = sum(len(sub["blocks"]) for s in numbered for sub in s["subsections"])
    print(f"{SRC.name} -> {OUT} ({len(numbered)} steps, {len(unnumbered)} appendix section(s), {nb} blocks)")


if __name__ == "__main__":
    main()
