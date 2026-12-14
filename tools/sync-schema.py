#!/usr/bin/env python3
"""Copy app/schema.sql into the chart so Helm can ship it as a ConfigMap.

The schema is authored once, in app/schema.sql (where it is also applied by the
init container). Helm cannot read files outside the chart directory, so it is
copied at build time instead of duplicated by hand.

Usage:  python tools/sync-schema.py        (idempotent; run before helm install)
"""
import shutil
import sys
from pathlib import Path

SRC = Path("components/service-catalog/app/schema.sql")
DST = Path("components/service-catalog/chart/files/schema.sql")

def main():
    if not SRC.exists():
        sys.exit(f"Not found: {SRC}")
    DST.parent.mkdir(parents=True, exist_ok=True)
    if DST.exists() and DST.read_bytes() == SRC.read_bytes():
        print(f"up to date: {DST}")
        return
    shutil.copyfile(SRC, DST)
    print(f"copied {SRC} -> {DST}")

if __name__ == "__main__":
    main()
