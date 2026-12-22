#!/usr/bin/env python3
"""Check that every relative Markdown link in this repo points at a real file.

External URLs (http/https/mailto) and pure in-page anchors are skipped:
this is an offline structural check, not a web crawler. Run from anywhere:

    python3 scripts/check_links.py [repo-root]

Exit 0 = all relative links resolve, 1 = broken links listed on stdout.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

LINK_RE = re.compile(r"!?\[[^\]]*\]\(\s*(<[^>]+>|[^\s)]+)(?:\s+\"[^\"]*\")?\s*\)")
# reference-style link definitions: [label]: target "optional title"
REF_RE = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*(<[^>]+>|\S+)", re.M)
FENCE_RE = re.compile(r"^\s*(```|~~~)")
INLINE_CODE_RE = re.compile(r"`[^`]*`")
SKIP_SCHEMES = {"http", "https", "mailto", "ftp", "data", "tel"}


def strip_code(text: str) -> str:
    """Drop fenced blocks and inline code spans: example links in code
    samples are documentation, not links that must resolve."""
    kept: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if not in_fence:
            kept.append(INLINE_CODE_RE.sub("", line))
    return "\n".join(kept)


def broken_links(root: Path) -> list[str]:
    broken: list[str] = []
    for md in sorted(root.rglob("*.md")):
        if ".git" in md.parts:
            continue
        text = strip_code(md.read_text(encoding="utf-8", errors="replace"))
        for raw in LINK_RE.findall(text) + REF_RE.findall(text):
            target = raw[1:-1] if raw.startswith("<") else raw
            if not target or target.startswith("#"):
                continue
            if urlsplit(target).scheme in SKIP_SCHEMES:
                continue
            path_part = unquote(urlsplit(target).path)
            if not path_part:
                continue
            if path_part.startswith("/"):
                # site-absolute path: not a repo-relative link, and on
                # GitHub it would leave the repo; flag instead of
                # resolving against the local filesystem root.
                broken.append(f"{md.relative_to(root)}: -> {target} (absolute path)")
                continue
            resolved = (md.parent / path_part).resolve()
            if not resolved.is_relative_to(root.resolve()):
                # ../.. past the repo root may exist on this disk but is
                # broken on GitHub; flag instead of passing on local files.
                broken.append(f"{md.relative_to(root)}: -> {target} (escapes repo)")
                continue
            if not resolved.exists():
                broken.append(f"{md.relative_to(root)}: -> {target}")
    return broken


def main(argv: list[str]) -> int:
    root = Path(argv[1]).resolve() if len(argv) > 1 else Path(__file__).resolve().parent.parent
    if not root.is_dir():
        print(f"not a directory: {root}")
        return 2
    broken = broken_links(root)
    if broken:
        print(f"{len(broken)} broken relative link(s):")
        for line in broken:
            print(f"  {line}")
        return 1
    print("all relative Markdown links resolve")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
