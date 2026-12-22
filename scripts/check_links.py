#!/usr/bin/env python3
"""Check that every relative Markdown link in this repo points at a real file.

External URLs (http/https/mailto) are skipped: this is an offline
structural check, not a web crawler. In-page and cross-file `#anchor`
fragments are checked against the target file's headings (GitHub slug
rules), so a renamed heading breaks CI instead of silently 404-ing
the jump. Run from anywhere:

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
# Footnote definitions ([^1]: text...) are not links: their first word
# is prose, so exclude labels starting with '^' or every footnote
# would be flagged as a broken relative link.
REF_RE = re.compile(r"^\s{0,3}\[(?!\^)[^\]]+\]:\s*(<[^>]+>|\S+)", re.M)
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


def _slug(heading: str) -> str:
    # GitHub anchor slug: link syntax collapses to its text, then
    # lowercase, drop punctuation (CJK kept), spaces to '-'.
    heading = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def anchors_for(md: Path, cache: dict[Path, set[str]]) -> set[str]:
    if md not in cache:
        text = strip_code(md.read_text(encoding="utf-8", errors="replace"))
        seen: dict[str, int] = {}
        out: set[str] = set()
        for heading in re.findall(r"^#{1,6}\s+(.*)$", text, re.M):
            base = _slug(heading)
            n = seen.get(base, 0)
            seen[base] = n + 1
            out.add(base if n == 0 else f"{base}-{n}")
        cache[md] = out
    return cache[md]


def broken_links(root: Path) -> list[str]:
    broken: list[str] = []
    anchor_cache: dict[Path, set[str]] = {}
    for md in sorted(root.rglob("*.md")):
        if ".git" in md.parts:
            continue
        text = strip_code(md.read_text(encoding="utf-8", errors="replace"))
        for raw in LINK_RE.findall(text) + REF_RE.findall(text):
            target = raw[1:-1] if raw.startswith("<") else raw
            if not target:
                continue
            if urlsplit(target).scheme in SKIP_SCHEMES:
                continue
            fragment = unquote(urlsplit(target).fragment)
            path_part = unquote(urlsplit(target).path)
            if not path_part:
                # pure in-page anchor: must match a heading in this file
                if fragment and fragment not in anchors_for(md, anchor_cache):
                    broken.append(
                        f"{md.relative_to(root)}: -> {target} (no such heading)"
                    )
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
            elif (
                fragment
                and resolved.suffix == ".md"
                and fragment not in anchors_for(resolved, anchor_cache)
            ):
                broken.append(
                    f"{md.relative_to(root)}: -> {target} (no such heading)"
                )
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
