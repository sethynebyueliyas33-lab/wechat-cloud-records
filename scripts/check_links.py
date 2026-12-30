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

import html
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

# Bare targets may contain one level of balanced parens (file(1).md);
# titles may be "double", 'single' or (paren) quoted. Without those,
# a broken link with a single-quoted title matched nothing and passed,
# and a valid paren filename was truncated at the first ')'.
_TARGET = (
    r"\(\s*(<[^>]+>|[^\s()]+(?:\([^\s()]*\)[^\s()]*)*)"
    r"(?:\s+(?:\"[^\"]*\"|'[^']*'|\([^)]*\)))?\s*\)"
)
LINK_RE = re.compile(r"!?\[[^\]]*\]" + _TARGET)
# Link text may itself contain a bracketed span: the badge form
# [![alt](img.png)](docs/a.md) and prose like [a [b] c](docs/a.md).
# LINK_RE matches the inner image but never the outer target, so a
# renamed badge destination passed silently. This second pattern
# allows one nested [...] inside the text; matches without a nested
# bracket are already covered by LINK_RE and filtered out below.
NESTED_LINK_RE = re.compile(r"!?\[(?:[^\[\]]|\[[^\]]*\])+\]" + _TARGET)
# reference-style link definitions: [label]: target "optional title"
# Footnote definitions ([^1]: text...) are not links: their first word
# is prose, so exclude labels starting with '^' or every footnote
# would be flagged as a broken relative link.
REF_RE = re.compile(r"^\s{0,3}\[(?!\^)([^\]]+)\]:\s*(<[^>]+>|\S+)", re.M)
# Full/collapsed reference usages: [text][label] and [label][].
# A usage whose label has no definition renders as literal bracket
# text on GitHub, yet no target exists for the checks below to flag,
# so it passed silently. Shortcut references ([label] alone) are not
# checked: bracketed prose and checkboxes would false-flag.
REF_USE_RE = re.compile(r"!?\[([^\]]+)\]\[([^\]]*)\]")
# Raw HTML in Markdown renders on GitHub too: <a href>/<img src> pointing
# at a renamed file 404s exactly like a Markdown link, but LINK_RE never
# sees it, so it passed silently. <video poster> is fetched the same
# way, and embed/track/input carry src. Extraction uses a real HTML
# parser, not regexes: the regex version flagged data-src (lazy-load
# placeholder, not fetched) and href= inside a title value, yet missed
# a real href after a '>' inside a quoted attribute value.
# Tag -> URL-bearing attributes fetched or navigated to on GitHub.
# Scoped per tag: form/button/input submit targets, object data and
# quote cite attributes 404 exactly like href, but an action= on an
# unrelated tag is inert markup, not a link.
HTML_TAG_ATTRS = {
    "a": ("href",), "link": ("href",),
    "img": ("src",), "script": ("src",), "source": ("src",),
    "audio": ("src",), "iframe": ("src",), "embed": ("src",),
    "track": ("src",), "video": ("src", "poster"),
    "input": ("src", "formaction"), "button": ("formaction",),
    "form": ("action",), "object": ("data",),
    "blockquote": ("cite",), "q": ("cite",),
    "del": ("cite",), "ins": ("cite",),
}


class _HtmlTargets(HTMLParser):
    """href/src/poster values (entity-decoded by the parser, as the
    browser sees them) plus <img>/<source> srcset candidates, which
    are fetched exactly like src."""

    def __init__(self) -> None:
        super().__init__()
        self.targets: list[str] = []

    def handle_starttag(self, tag, attrs):
        wanted = HTML_TAG_ATTRS.get(tag)
        if wanted is None and tag not in ("img", "source"):
            return
        for name, value in attrs:
            if not value:
                continue
            if wanted and name in wanted:
                self.targets.append(value)
            elif name == "srcset" and tag in ("img", "source"):
                self.targets += srcset_urls(value)


def html_targets(text: str) -> list[str]:
    parser = _HtmlTargets()
    parser.feed(text)
    parser.close()
    return parser.targets


def srcset_urls(value: str) -> list[str]:
    """Candidate URLs from a srcset attribute value.

    Follows the HTML parsing shape: a URL runs to whitespace (so a
    data: URI keeps its comma), a trailing comma means no
    descriptors, otherwise descriptors run to the next comma.
    Splitting naively on commas would shred data: URIs into bogus
    relative paths and false-flag them.
    """
    urls: list[str] = []
    i, n = 0, len(value)
    while i < n:
        while i < n and value[i] in " \t\n\r\f,":
            i += 1
        if i >= n:
            break
        start = i
        while i < n and value[i] not in " \t\n\r\f":
            i += 1
        url = value[start:i]
        if url.endswith(","):
            url = url.rstrip(",")
        else:
            while i < n and value[i] != ",":
                i += 1
        if url:
            urls.append(url)
    return urls
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
# Code span: a run of N backticks closes only with a run of exactly N,
# so ``code with ` inside`` is one span, not two empty ones leaking
# the example link between them into the check.
INLINE_CODE_RE = re.compile(r"(`+)(?:(?!\1).)*?\1(?!`)")
SKIP_SCHEMES = {"http", "https", "mailto", "ftp", "data", "tel"}


def strip_code(text: str) -> str:
    """Drop fenced blocks and inline code spans: example links in code
    samples are documentation, not links that must resolve."""
    kept: list[str] = []
    fence: tuple[str, int] | None = None  # (char, opening run length)
    for line in text.splitlines():
        m = FENCE_RE.match(line)
        if fence is None:
            if m and not (m.group(1).startswith("`") and "`" in m.group(2)):
                fence = (m.group(1)[0], len(m.group(1)))
                continue
        elif (
            m
            and m.group(1)[0] == fence[0]
            and len(m.group(1)) >= fence[1]
            and not m.group(2).strip()
        ):
            # A ```` fence showing a ``` example inside stays open
            # until its own length closes it; toggling on any fence
            # line leaked the inner example into the check.
            fence = None
            continue
        if fence is None:
            kept.append(INLINE_CODE_RE.sub("", line))
    # HTML comments render as nothing on GitHub: a commented-out link
    # (or heading) is not a link that must resolve. Done after code
    # stripping so a <!-- inside a code sample stays documentation.
    # An unterminated comment swallows the rest of the file, as it
    # does in the browser.
    return re.sub(r"<!--.*?(?:-->|\Z)", "", "\n".join(kept), flags=re.S)


def _slug(heading: str) -> str:
    # GitHub anchor slug: slug the rendered heading text, then
    # lowercase, drop punctuation (CJK kept), spaces to '-'.
    # Link syntax collapses to its text (inline and reference form).
    heading = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)
    heading = re.sub(r"\[([^\]]*)\]\[[^\]]*\]", r"\1", heading)
    # Inline HTML renders as its text only: "使用 <code>x</code> 检查"
    # anchors as 使用-x-检查, not 使用-codexcode-检查. <br> is a
    # rendered break, i.e. a space. Autolinks (<https://...>) are
    # text, not tags, so a scheme after '<' is not stripped.
    heading = re.sub(r"<br\s*/?>", " ", heading, flags=re.I)
    heading = re.sub(r"</?[a-zA-Z](?![a-zA-Z0-9+.-]*:)[^>]*>", "", heading)
    # Entities render decoded: "A &amp; B" anchors as a--b (the '&'
    # drops, both surrounding spaces hyphenate), not a-amp-b. Done
    # after tag stripping so &lt;code&gt; stays literal text.
    heading = html.unescape(heading)
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def anchors_for(md: Path, cache: dict[Path, set[str]]) -> set[str]:
    if md not in cache:
        text = strip_code(md.read_text(encoding="utf-8", errors="replace"))
        seen: dict[str, int] = {}
        out: set[str] = set()

        def add(heading: str) -> None:
            # ATX closing sequence ("## Title ##") is not part of the
            # heading text GitHub slugs.
            heading = re.sub(r"\s+#+\s*$", "", heading)
            base = _slug(heading)
            # github-slugger de-duplicates against every anchor
            # already issued: A / A / A-1 -> a / a-1 / a-1-1 and
            # A / A-1 / A -> a / a-1 / a-2. Counting repeats of the
            # same base only issued a-1 twice in both shapes.
            slug = base
            while slug in seen:
                seen[base] += 1
                slug = f"{base}-{seen[base]}"
            seen[slug] = 0
            out.add(slug)

        lines = text.splitlines()
        for i, line in enumerate(lines):
            # Up to three leading spaces still make an ATX heading
            # (four would be an indented code block, no anchor).
            m = re.match(r" {0,3}#{1,6}\s+(.*)$", line)
            if m:
                add(m.group(1))
            elif (
                i + 1 < len(lines)
                and re.fullmatch(r"\s*(=+|-+)\s*", lines[i + 1])
                and line.strip()
                and "|" not in line  # table header row, not a heading
                and not line.lstrip().startswith(("#", "-", "*", ">"))
            ):
                # Setext heading: text underlined with === or ---.
                # Without this, links to such headings false-flag.
                add(line.strip())
        cache[md] = out
    return cache[md]


def broken_links(root: Path) -> list[str]:
    broken: list[str] = []
    anchor_cache: dict[Path, set[str]] = {}
    for md in sorted(root.rglob("*.md")):
        if ".git" in md.parts:
            continue
        text = strip_code(md.read_text(encoding="utf-8", errors="replace"))
        defs = REF_RE.findall(text)
        # Markdown labels match case-insensitively, whitespace collapsed.
        defined = {" ".join(label.split()).casefold() for label, _ in defs}
        for text_part, label in REF_USE_RE.findall(text):
            label = label or text_part  # collapsed form: [label][]
            if " ".join(label.split()).casefold() not in defined:
                broken.append(
                    f"{md.relative_to(root)}: -> [{label}] (undefined reference)"
                )
        nested = [
            m.group(1)
            for m in NESTED_LINK_RE.finditer(text)
            if m.group(0)[: m.group(0).rfind("](")].count("[") > 1
        ]
        targets = (
            LINK_RE.findall(text)
            + nested
            + [t for _, t in defs]
            + html_targets(text)
        )
        for raw in targets:
            target = raw[1:-1] if raw.startswith("<") else raw
            if not target:
                continue
            if urlsplit(target).scheme in SKIP_SCHEMES:
                continue
            if target.startswith("//"):
                # Protocol-relative external URL, not a repo path.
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
