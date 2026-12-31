#!/usr/bin/env python3
"""Fail if the Errors page table drifted from the vendored error catalog.

If BITLYNC_CORE points at a bitlync-core checkout, also compare the vendored
codes and HTTP statuses with core's build_error_catalog(), minus the excluded
public-export code sandbox_reset_disabled.
"""
from __future__ import annotations

import ast
import json
import re
import os
import subprocess
import sys
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "scripts" / "error-catalog.json"


PAGE = ROOT / "concepts" / "errors" / "index.html"
TARGET = "/concepts/errors/"
REDIRECT = ROOT / "docs" / "errors" / "index.html"
ADDITIONAL = {
    "internal_error",
    "contact_match_ambiguous",
    "psa_contact_create_refused",
    "psa_contact_delete_refused",
    "password_record_refused",
    "stack_key_field",
}


class Element:
    def __init__(self, tag: str, attrs: dict, parent=None):
        self.tag = tag
        self.attrs = attrs
        self.parent = parent
        self.children = []
        self.text = ""

    def content(self) -> str:
        return self.text + "".join(child.content() for child in self.children)

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()


class Parser(HTMLParser):
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input",
            "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self, text: str):
        super().__init__(convert_charrefs=True)
        self.root = Element("root", {})
        self.current = self.root
        self.feed(text)
        self.close()
        self.elements = list(self.root.walk())[1:]

    def handle_starttag(self, tag, attrs):
        element = Element(tag, {k: v or "" for k, v in attrs}, self.current)
        self.current.children.append(element)
        if tag not in self.VOID:
            self.current = element

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        node = self.current
        while node.parent is not None:
            if node.tag == tag:
                self.current = node.parent
                return
            node = node.parent

    def handle_data(self, data):
        # Keep script and text order by storing text as a leaf.
        leaf = Element("#text", {}, self.current)
        leaf.text = data
        self.current.children.append(leaf)


def check_anchors() -> int:
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    codes = [row["code"] for row in catalog["errors"]]
    errors = []
    page = Parser(PAGE.read_text(encoding="utf-8")).elements
    ids = Counter(e.attrs["id"] for e in page if "id" in e.attrs)
    for value, count in sorted(ids.items()):
        if count > 1:
            errors.append(f"duplicate id on Errors page: {value}")

    rows = []
    for e in page:
        if e.tag == "tr" and any(child.tag == "td" for child in e.children):
            rows.append(e)
    for code in codes:
        if ids[code] != 1:
            errors.append(f"expected one anchor for error code {code}, found {ids[code]}")
            continue
        matches = []
        for row in rows:
            cells = [child for child in row.children if child.tag == "td"]
            if len(cells) >= 2 and cells[1].content().strip() == code:
                matches.append(row)
        if len(matches) != 1 or matches[0].attrs.get("id") != code:
            errors.append(f"anchor for {code} is not on its error code table row")
    for code in sorted(ADDITIONAL):
        if ids[code] != 1:
            errors.append(f"expected one anchor for {code}, found {ids[code]}")

    if not REDIRECT.is_file():
        errors.append("missing redirect: docs/errors/index.html")
    else:
        redirect = Parser(REDIRECT.read_text(encoding="utf-8")).elements
        refresh = [
            e.attrs.get("content", "")
            for e in redirect
            if e.tag == "meta" and e.attrs.get("http-equiv", "").lower() == "refresh"
        ]
        if len(refresh) != 1 or not re.fullmatch(
            r"\s*\d+\s*;\s*url\s*=\s*" + re.escape(TARGET), refresh[0], re.I
        ):
            errors.append(f"docs/errors/index.html needs a meta refresh to {TARGET}")
        scripts = "\n".join(e.content() for e in redirect if e.tag == "script")
        if "/concepts/errors/" not in scripts or "location.hash" not in scripts or "location.replace" not in scripts:
            errors.append("docs/errors/index.html needs a script that redirects with the fragment")

    for error in errors:
        print(error, file=sys.stderr)
    if errors:
        return 1
    print(f"ok: {len(codes)} error code anchors and {len(ADDITIONAL)} additional anchors; /docs/errors redirects to {TARGET}")
    return 0


def check_core_links(core: str) -> int:
    """Check literal error documentation links defined by core."""
    page = Parser(PAGE.read_text(encoding="utf-8")).elements
    ids = {e.attrs["id"] for e in page if "id" in e.attrs}
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    excluded = {row["code"] for row in catalog.get("excluded", [])}
    links = set()
    root = Path(core)
    for folder in ("api", "canonical", "connect", "connectors", "routing"):
        for path in sorted((root / folder).rglob("*.py")):
            text = path.read_text(encoding="utf-8")
            if "/docs/errors" not in text:
                continue
            try:
                tree = ast.parse(text)
            except SyntaxError as exc:
                print(f"could not parse {path}: {exc}", file=sys.stderr)
                return 1
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    if re.fullmatch(r"/docs/errors(?:#[a-z0-9_]+)?", node.value):
                        links.add(node.value)
    errors = []
    for link in sorted(links):
        parts = urlsplit(link)
        code = parts.fragment
        if not code or code in excluded or code in ids:
            continue
        errors.append(link)
    if errors:
        print("core doc_url links without an Errors page anchor: " + ", ".join(errors), file=sys.stderr)
        return 1
    print(f"ok: {len(links)} literal core error documentation links resolve")
    return 0

def main() -> int:
    gen = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "gen_error_codes.py"), "--check"],
        cwd=ROOT,
    )
    if gen.returncode != 0:
        return gen.returncode
    if check_anchors() != 0:
        return 1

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
    return check_core_links(core)


if __name__ == "__main__":
    raise SystemExit(main())
