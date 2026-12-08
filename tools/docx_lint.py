#!/usr/bin/env python3
"""
Lint notes/extracted/oda-notes.json for defects that would break a reader
who copies commands out of the runbook.

Checks:
  ENC   - replacement char (U+FFFD) anywhere: Word lost a smart quote
  FLAG  - a Helm flag with a single hyphen (e.g. -wait instead of --wait)
  CRD   - `kubectl delete crd (` shell grouping, invalid in PowerShell
  PS    - backtick/ls-style comments that PowerShell will not run
  PLACE - angle-bracket placeholder left in a runnable command
  STATE - contradictory service-type claims (NodePort sample + ClusterIP cmd)

Exit code 1 if any error-level finding exists.
"""

import json
import re
import sys
from pathlib import Path

JSON_PATH = Path("notes/extracted/oda-notes.json")

# Helm flags that are only valid with a double dash.
HELM_FLAGS = (
    "wait", "timeout", "set", "create-namespace", "install", "upgrade",
    "version", "namespace", "values", "atomic", "debug", "repo", "reuse-values",
)

PLACEHOLDER = re.compile(r"<[A-Za-z][^<>]*>")


def command_lines(blocks):
    """Yield (index, text) for blocks a reader would copy and run."""
    for i, b in enumerate(blocks):
        if b.get("type") != "paragraph":
            continue
        if b.get("role") in ("code", "li"):
            yield i, b.get("text") or ""


def main():
    data = json.loads(JSON_PATH.read_text(encoding="utf-8"))
    blocks = data["blocks"]
    findings = []

    def add(level, code, idx, msg, text=""):
        findings.append({"level": level, "code": code, "block": idx,
                         "message": msg, "text": text.strip()[:120]})

    # Text-level checks over every paragraph (encoding can hit prose too).
    for i, b in enumerate(blocks):
        if b.get("type") != "paragraph":
            continue
        text = b.get("text") or ""
        if "\ufffd" in text:
            add("error", "ENC", i, "Replacement char U+FFFD - Word lost a quote/apostrophe", text)
    for i, text in command_lines(blocks):
        # Single-hyphen Helm flags, ignoring --set values and negative numbers.
        for flag in HELM_FLAGS:
            bad = re.compile(rf"(?<![\w-])-{flag}(?![\w-])")
            if bad.search(text):
                add("error", "FLAG", i, f"'{flag}' uses a single hyphen; Helm needs '--{flag}'", text)
                break

        if re.search(r"kubectl\s+delete\s+crd\s*\(", text):
            add("error", "CRD", i, "Shell grouping '(...)' is invalid in PowerShell", text)

        if text.lstrip().startswith("#") and "kubectl" in text:
            add("error", "PS", i, "Inline shell comment will not run in PowerShell", text)

        for m in PLACEHOLDER.finditer(text):
            add("warn", "PLACE", i, f"Placeholder {m.group(0)} must be replaced before running", text)

    # Contradiction: a NodePort sample must not sit under a ClusterIP command.
    joined = "\n".join((b.get("text") or "") for b in blocks
                       if b.get("type") == "paragraph")
    if "service.type=ClusterIP" in joined and re.search(r"istio-ingress\s+NodePort", joined):
        add("error", "STATE", -1,
            "NodePort sample contradicts the ClusterIP command above it", "")

    errors = [f for f in findings if f["level"] == "error"]
    warns = [f for f in findings if f["level"] == "warn"]

    for f in findings:
        loc = f"block {f['block']}" if f["block"] >= 0 else "document"
        print(f"[{f['level'].upper():5}] {f['code']:5} {loc:12} {f['message']}")
        if f["text"]:
            print(f"        {f['text']}")

    print(f"\n{len(errors)} error(s), {len(warns)} warning(s)")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
