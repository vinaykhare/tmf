#!/usr/bin/env python3
"""
Validate notes/extracted/architecture.json before the page renders it.

Catches the mistakes that silently produce a broken diagram:
  - edges pointing at node ids that do not exist
  - flowPaths referencing missing nodes
  - nodes drawn outside the viewBox
  - nodes overlapping each other
  - layers whose boxes fall outside the band

Exit code 1 on any error. Run in CI or before committing a diagram change.
"""

import json
import re
import sys
from pathlib import Path

ARCH = Path("notes/extracted/architecture.json")


def boxes_overlap(a, b, pad=4):
    return not (
        a["x"] + a["w"] + pad <= b["x"]
        or b["x"] + b["w"] + pad <= a["x"]
        or a["y"] + a["h"] + pad <= b["y"]
        or b["y"] + b["h"] + pad <= a["y"]
    )


def main():
    if not ARCH.exists():
        sys.exit(f"Not found: {ARCH}")

    d = json.loads(ARCH.read_text(encoding="utf-8"))
    m = re.match(r"^0 0 (\d+) (\d+)$", d["viewBox"])
    if not m:
        sys.exit(f"Bad viewBox: {d['viewBox']!r}")
    vw, vh = int(m.group(1)), int(m.group(2))

    nodes = {n["id"]: n for n in d["nodes"]}
    errors = []

    for e in d["edges"]:
        for side in ("from", "to"):
            if e[side] not in nodes:
                errors.append(f"edge {e['from']} -> {e['to']}: unknown node '{e[side]}'")

    for flow, path in d["flowPaths"].items():
        for nid in path:
            if nid not in nodes:
                errors.append(f"flowPath '{flow}': unknown node '{nid}'")

    flow_ids = {f["id"] for f in d["flows"]}
    for flow in d["flowPaths"]:
        if flow not in flow_ids:
            errors.append(f"flowPaths has '{flow}' but no matching entry in flows")

    for n in d["nodes"]:
        if n["x"] < 0 or n["y"] < 0 or n["x"] + n["w"] > vw or n["y"] + n["h"] > vh:
            errors.append(f"node '{n['id']}' is outside the viewBox")

    ids = list(nodes.values())
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if boxes_overlap(a, b):
                errors.append(f"nodes '{a['id']}' and '{b['id']}' overlap")

    for L in d["layers"]:
        top, bottom = L["y"] + 6, L["y"] + L["h"] - 6
        for n in d["nodes"]:
            if n["layer"] != L["id"]:
                continue
            if n["y"] < top or n["y"] + n["h"] > bottom:
                errors.append(f"node '{n['id']}' escapes its layer band '{L['id']}'")

    for n in d["nodes"]:
        if not (n.get("doc") or "").strip():
            errors.append(f"node '{n['id']}' has no doc text (details panel would be empty)")

    if errors:
        for e in errors:
            print(f"[ERROR] {e}")
        print(f"\n{len(errors)} error(s)")
        sys.exit(1)

    print(f"architecture.json OK: {len(d['nodes'])} nodes, {len(d['edges'])} edges, "
          f"{len(d['flows'])} flows, viewBox {vw}x{vh}")


if __name__ == "__main__":
    main()
