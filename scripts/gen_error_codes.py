#!/usr/bin/env python3
"""Write the public error-code table on concepts/errors/index.html.

The source is scripts/error-catalog.json, a vendored export of
bitlync-core api/dx/error_catalog.py. sandbox_reset_disabled is excluded
because the public OpenAPI export drops POST /sandbox/reset.

Usage:
  python3 scripts/gen_error_codes.py          # rewrite the table
  python3 scripts/gen_error_codes.py --check  # fail if the table drifted
"""
from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "scripts" / "error-catalog.json"
PAGE = ROOT / "concepts" / "errors" / "index.html"
START = "<!-- error-codes:start -->"
END = "<!-- error-codes:end -->"


def load_catalog() -> dict:
    return json.loads(CATALOG.read_text(encoding="utf-8"))


def render(catalog: dict) -> str:
    rows = []
    for row in catalog["errors"]:
        code = html.escape(row["code"])
        status = html.escape(str(row["http_status"]))
        meaning = html.escape(row["meaning"])
        rows.append(
            f'      <tr id="{code}">'
            f'<td><code>{status}</code></td>'
            f'<td><code>{code}</code></td>'
            f"<td>{meaning}</td>"
            "</tr>"
        )
    body = "\n".join(rows)
    return (
        f"{START}\n"
        '  <div class="cov-wrap err-wrap">\n'
        '  <table class="cov err-table">\n'
        "    <thead><tr>"
        '<th scope="col">HTTP</th>'
        '<th scope="col">Code</th>'
        '<th scope="col">Meaning</th>'
        "</tr></thead>\n"
        "    <tbody>\n"
        f"{body}\n"
        "    </tbody>\n"
        "  </table>\n"
        "  </div>\n"
        f"  {END}"
    )


def current_block(page: str) -> str | None:
    if START not in page or END not in page:
        return None
    start = page.index(START)
    end = page.index(END) + len(END)
    return page[start:end]


def apply(page: str, block: str) -> str:
    if START in page and END in page:
        start = page.index(START)
        end = page.index(END) + len(END)
        return page[:start] + block + page[end:]
    raise SystemExit("error code markers are missing from concepts/errors/index.html")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    catalog = load_catalog()
    errors = catalog["errors"]
    if len(errors) != 60:
        print(f"expected 60 public error codes, found {len(errors)}", file=sys.stderr)
        return 1
    codes = [row["code"] for row in errors]
    if len(set(codes)) != len(codes):
        print("duplicate error codes in scripts/error-catalog.json", file=sys.stderr)
        return 1
    excluded = {row["code"] for row in catalog.get("excluded", [])}
    if "sandbox_reset_disabled" not in excluded:
        print("sandbox_reset_disabled must stay listed as excluded", file=sys.stderr)
        return 1
    if "sandbox_reset_disabled" in codes:
        print("sandbox_reset_disabled is not a public docs code", file=sys.stderr)
        return 1
    block = render(catalog)
    page = PAGE.read_text(encoding="utf-8")
    found = current_block(page)
    if args.check:
        if found != block:
            print("error code table drifted from scripts/error-catalog.json", file=sys.stderr)
            print("FIX: python3 scripts/gen_error_codes.py", file=sys.stderr)
            return 1
        print(f"ok: error code table matches scripts/error-catalog.json ({len(errors)} codes)")
        return 0
    PAGE.write_text(apply(page, block), encoding="utf-8")
    print(f"wrote {len(errors)} error codes to concepts/errors/index.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
