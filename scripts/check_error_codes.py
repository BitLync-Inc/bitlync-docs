#!/usr/bin/env python3
"""Fail if the Errors page table drifted from the vendored error catalog.

If BITLYNC_CORE points at a bitlync-core checkout, also compare the vendored
codes and HTTP statuses with core's build_error_catalog(), minus the excluded
public-export code sandbox_reset_disabled.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "scripts" / "error-catalog.json"


def main() -> int:
    gen = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "gen_error_codes.py"), "--check"],
        cwd=ROOT,
    )
    if gen.returncode != 0:
        return gen.returncode

    core = os.environ.get("BITLYNC_CORE", "").strip()
    if not core:
        sibling = ROOT.parent / "bitlync-core"
        if (sibling / "api" / "dx" / "error_catalog.py").is_file():
            core = str(sibling)
    if not core:
        print("note: core catalog compare skipped (no BITLYNC_CORE checkout)")
        return 0

    catalog_py = Path(core) / "api" / "dx" / "error_catalog.py"
    if not catalog_py.is_file():
        print(f"BITLYNC_CORE does not contain api/dx/error_catalog.py: {core}", file=sys.stderr)
        return 1

    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "import json; from api.dx.error_catalog import build_error_catalog; "
            "print(json.dumps([{'code': r['code'], 'http_status': r['http_status']} "
            "for r in build_error_catalog()]))",
        ],
        cwd=core,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        print(proc.stderr, file=sys.stderr)
        print("could not read core error catalog", file=sys.stderr)
        return 1
    core_rows = json.loads(proc.stdout)
    vendored = json.loads(CATALOG.read_text(encoding="utf-8"))
    excluded = {row["code"] for row in vendored.get("excluded", [])}
    core_public = {
        row["code"]: row["http_status"]
        for row in core_rows
        if row["code"] not in excluded
    }
    docs_public = {row["code"]: row["http_status"] for row in vendored["errors"]}
    if core_public != docs_public:
        missing = sorted(set(core_public) - set(docs_public))
        extra = sorted(set(docs_public) - set(core_public))
        changed = sorted(
            code for code in set(core_public) & set(docs_public)
            if core_public[code] != docs_public[code]
        )
        print("vendored error catalog drifted from core", file=sys.stderr)
        if missing:
            print("missing from docs:", ", ".join(missing), file=sys.stderr)
        if extra:
            print("extra in docs:", ", ".join(extra), file=sys.stderr)
        if changed:
            print("status changed:", ", ".join(changed), file=sys.stderr)
        return 1
    print(f"ok: vendored error catalog matches core ({len(docs_public)} public codes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
