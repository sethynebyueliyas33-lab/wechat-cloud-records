#!/usr/bin/env python3
"""Unit tests for check_links.broken_links. Run: python3 -m unittest discover -s scripts"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_links import broken_links  # noqa: E402


class BrokenLinksTest(unittest.TestCase):
    def run_repo(self, files: dict[str, str]) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, content in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
            return broken_links(root)

    def test_valid_relative_link(self):
        self.assertEqual(
            self.run_repo({"README.md": "[a](docs/a.md)", "docs/a.md": "# a"}), []
        )

    def test_broken_relative_link(self):
        broken = self.run_repo({"README.md": "[a](docs/missing.md)"})
        self.assertEqual(len(broken), 1)
        self.assertIn("docs/missing.md", broken[0])

    def test_external_skipped_anchor_checked(self):
        self.assertEqual(
            self.run_repo(
                {"README.md": "# Top\n\n[a](https://example.com) [b](#top)"}
            ),
            [],
        )
        broken = self.run_repo({"README.md": "# Top\n\n[b](#missing)"})
        self.assertEqual(len(broken), 1)
        self.assertIn("no such heading", broken[0])

    def test_link_in_fenced_code_ignored(self):
        md = "```\n[example](no/such/file.md)\n```\n"
        self.assertEqual(self.run_repo({"README.md": md}), [])

    def test_link_in_inline_code_ignored(self):
        self.assertEqual(self.run_repo({"README.md": "`[x](missing.md)`"}), [])

    def test_reference_definition_checked(self):
        broken = self.run_repo({"README.md": "[a][r]\n\n[r]: docs/missing.md\n"})
        self.assertEqual(len(broken), 1)
        self.assertEqual(
            self.run_repo(
                {"README.md": "[a][r]\n\n[r]: docs/a.md\n", "docs/a.md": "# a"}
            ),
            [],
        )

    def test_link_escaping_repo_flagged(self):
        # ../outside.md exists on disk next to the repo but is broken on
        # GitHub; it must be flagged, not passed on the local file.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            (Path(tmp) / "outside.md").write_text("# outside", encoding="utf-8")
            (root / "README.md").write_text("[a](../outside.md)", encoding="utf-8")
            broken = broken_links(root)
        self.assertEqual(len(broken), 1)
        self.assertIn("escapes repo", broken[0])

    def test_cross_file_anchor_checked(self):
        files = {
            "README.md": "[a](docs/a.md#故障-恢复) [b](docs/a.md#dup-1)",
            "docs/a.md": "# 故障 恢复\n\n## Dup\n\n## Dup\n",
        }
        self.assertEqual(self.run_repo(files), [])
        files["README.md"] = "[a](docs/a.md#renamed-away)"
        broken = self.run_repo(files)
        self.assertEqual(len(broken), 1)
        self.assertIn("no such heading", broken[0])

    def test_footnote_definition_not_a_link(self):
        md = "claim[^1]\n\n[^1]: see the guard notes for details\n"
        self.assertEqual(self.run_repo({"README.md": md}), [])

    def test_protocol_relative_and_heading_forms(self):
        # //host is an external URL; setext and closed-ATX headings
        # get GitHub anchors like plain ATX headings do.
        md = (
            "[a](//example.com/x) [b](#setext-title) [c](#closed-title)\n\n"
            "Setext Title\n============\n\n## Closed Title ##\n"
        )
        self.assertEqual(self.run_repo({"README.md": md}), [])
        # A table header over a --- separator is not a heading.
        md = "[a](#a--b)\n\n| A | B |\n|---|---|\n| 1 | 2 |\n"
        self.assertEqual(len(self.run_repo({"README.md": md})), 1)

    def test_code_span_and_fence_lengths(self):
        # Double-backtick span and a ```` fence wrapping a ``` example:
        # the example links are documentation, not broken links.
        md = "``[x](missing.md)``\n"
        self.assertEqual(self.run_repo({"README.md": md}), [])
        md = "````markdown\n```\n[x](missing.md)\n```\n````\n"
        self.assertEqual(self.run_repo({"README.md": md}), [])

    def test_title_forms_and_paren_filename(self):
        # Single-quoted / paren titles must not make a broken link
        # invisible; a balanced-paren filename must not truncate.
        for md in ("[x](missing.md 'title')", "[x](missing.md (title))"):
            self.assertEqual(len(self.run_repo({"README.md": md})), 1, md)
        files = {"README.md": "[x](docs/a(1).md)", "docs/a(1).md": "# a"}
        self.assertEqual(self.run_repo(files), [])

    def test_absolute_path_flagged(self):
        broken = self.run_repo({"README.md": "[a](/etc/hosts)"})
        self.assertEqual(len(broken), 1)
        self.assertIn("absolute path", broken[0])

    def test_undefined_reference_flagged(self):
        # [text][label] with no definition renders as literal brackets
        # on GitHub; there is no target for the link check to flag.
        for md in ("[a][missing]\n", "[missing][]\n", "![img][missing]\n"):
            broken = self.run_repo({"README.md": md})
            self.assertEqual(len(broken), 1, md)
            self.assertIn("undefined reference", broken[0])
        # Labels match case-insensitively with whitespace collapsed,
        # and a defined collapsed reference passes.
        md = "[a][My  Ref] [my ref][]\n\n[my ref]: docs/a.md\n"
        files = {"README.md": md, "docs/a.md": "# a"}
        self.assertEqual(self.run_repo(files), [])
        # Footnote references are not reference links.
        md = "claim[^1]\n\n[^1]: note text\n"
        self.assertEqual(self.run_repo({"README.md": md}), [])

    def test_html_href_src_checked(self):
        # Raw HTML renders on GitHub: a renamed target behind
        # <a href>/<img src> must flag like a Markdown link would.
        md = '<a href="docs/missing.md">x</a> <img src=\'img/gone.png\'>\n'
        broken = self.run_repo({"README.md": md})
        self.assertEqual(len(broken), 2)
        # Valid relative, external, in-page anchor and unquoted values
        # pass; HTML inside a fence is an example, not a link.
        md = (
            '# Top\n\n<a href="docs/a.md">x</a> <img src=docs/a.md> '
            '<a href="https://example.com">y</a> <a href="#top">z</a>\n\n'
            '```\n<a href="docs/missing.md">example</a>\n```\n'
        )
        files = {"README.md": md, "docs/a.md": "# a"}
        self.assertEqual(self.run_repo(files), [])

    def test_html_srcset_checked(self):
        # srcset candidates are fetched like src: a renamed
        # responsive image must flag even when src itself is fine.
        md = '<img src="img/ok.png" srcset="img/ok.png 1x, img/gone@2x.png 2x">\n'
        broken = self.run_repo({"README.md": md, "img/ok.png": "x"})
        self.assertEqual(len(broken), 1)
        self.assertIn("gone@2x.png", broken[0])
        # Valid candidates, external URLs and data: URIs (whose comma
        # is part of the URL, not a candidate separator) pass.
        md = (
            '<source srcset="img/ok.png 480w, https://example.com/x.png 800w">\n'
            '<img srcset="data:image/png;base64,iVBORw0KGgo= 1x, img/ok.png 2x">\n'
        )
        self.assertEqual(self.run_repo({"README.md": md, "img/ok.png": "x"}), [])

    def test_html_poster_and_entities_checked(self):
        # <video poster> is fetched like src; embed/track carry src.
        # None were in the tag/attribute list, so a renamed poster
        # 404-ed while CI stayed green.
        md = (
            '<video poster="img/gone.jpg"></video> '
            '<embed src="docs/gone.html"> <track src="cap/gone.vtt">\n'
        )
        self.assertEqual(len(self.run_repo({"README.md": md})), 3)
        # Attribute values are entity-decoded by the browser:
        # href="a&amp;b.md" points at file a&b.md, not a&amp;b.md.
        md = '<a href="docs/a&amp;b.md">x</a> <video poster="img/ok.jpg"></video>\n'
        files = {"README.md": md, "docs/a&b.md": "# ab", "img/ok.jpg": "x"}
        self.assertEqual(self.run_repo(files), [])

    def test_second_attribute_on_same_tag_checked(self):
        # One regex match per tag stopped at the first attribute:
        # <video src="ok" poster="gone"> passed with a broken poster.
        md = '<video src="v/ok.mp4" poster="img/gone.jpg"></video>\n'
        broken = self.run_repo({"README.md": md, "v/ok.mp4": "x"})
        self.assertEqual(len(broken), 1)
        self.assertIn("gone.jpg", broken[0])
        md = '<video poster="img/ok.jpg" src="v/ok.mp4"></video>\n'
        files = {"README.md": md, "v/ok.mp4": "x", "img/ok.jpg": "x"}
        self.assertEqual(self.run_repo(files), [])

    def test_nested_badge_outer_target_checked(self):
        # [![alt](img)](docs/a.md): the inner image matched LINK_RE
        # but the outer destination never did, so a renamed badge
        # target passed silently. Nested-bracket prose text likewise.
        md = "[![alt](img/ok.png)](docs/gone.md) [a [b] c](docs/gone2.md)\n"
        broken = self.run_repo({"README.md": md, "img/ok.png": "x"})
        self.assertEqual(len(broken), 2)
        md = "[![alt](img/ok.png)](docs/a.md)\n"
        files = {"README.md": md, "img/ok.png": "x", "docs/a.md": "# a"}
        self.assertEqual(self.run_repo(files), [])

    def test_html_comment_links_ignored(self):
        # Commented-out markup renders as nothing on GitHub; it was
        # flagged as broken, and a commented heading created an
        # anchor that does not exist when rendered.
        md = "<!-- [x](gone.md) <a href=\"gone2.md\"> -->\n\n# Top\n\n[a](#top)\n"
        self.assertEqual(self.run_repo({"README.md": md}), [])
        md = "<!--\n## Hidden\n-->\n\n[a](#hidden)\n"
        self.assertEqual(len(self.run_repo({"README.md": md})), 1)

    def test_html_attributes_parsed_not_regexed(self):
        # data-src is a lazy-load placeholder the browser does not
        # fetch, and href= inside a title value is not an attribute;
        # both false-flagged under regex extraction. A '>' inside a
        # quoted value hid the real href after it.
        md = (
            '<img data-src="img/gone.png" src="img/ok.png"> '
            '<a title="href=gone.md" href="docs/a.md">x</a>\n'
        )
        files = {"README.md": md, "img/ok.png": "x", "docs/a.md": "# a"}
        self.assertEqual(self.run_repo(files), [])
        md = '<a title="a>b" href="gone.md">x</a>\n'
        broken = self.run_repo({"README.md": md})
        self.assertEqual(len(broken), 1)
        self.assertIn("gone.md", broken[0])


    def test_heading_slug_uses_rendered_text(self):
        # GitHub slugs the rendered heading: inline HTML tags and
        # entities vanish/decode. The raw-text slug invented anchors
        # like 使用-codecheck_linkscode-amp-ci, so a link to the real
        # GitHub anchor false-flagged as broken.
        md = (
            "## 使用 <code>check_links</code> &amp; CI\n\n"
            "[a](#使用-check_links--ci)\n"
            "## A &amp; B\n\n[b](#a--b)\n"
            "## 上<br>下\n\n[c](#上-下)\n"
        )
        self.assertEqual(self.run_repo({"README.md": md}), [])
        # The invented raw-text anchor does not exist on GitHub.
        md = "## A &amp; B\n\n[b](#a-amp-b)\n"
        self.assertEqual(len(self.run_repo({"README.md": md})), 1)


    def test_indented_atx_heading_anchor(self):
        # CommonMark allows up to three leading spaces before an ATX
        # heading; GitHub anchors it like a flush-left heading, so a
        # link to it must not false-flag. Four spaces is an indented
        # code block instead: no heading, no anchor.
        md = "  ## Indented Title\n\n[a](#indented-title)\n"
        self.assertEqual(self.run_repo({"README.md": md}), [])
        md = "    ## Code Block\n\n[a](#code-block)\n"
        self.assertEqual(len(self.run_repo({"README.md": md})), 1)

    def test_duplicate_heading_anchor_collision(self):
        # GitHub slugger de-duplicates against every anchor already
        # issued, not just repeats of the same base: headings
        # A / A / A-1 anchor as a / a-1 / a-1-1, and A / A-1 / A
        # anchors as a / a-1 / a-2. Counting per base only issued
        # a-1 twice and false-flagged the real third anchor.
        md = "## A\n\n## A\n\n## A-1\n\n[a](#a) [b](#a-1) [c](#a-1-1)\n"
        self.assertEqual(self.run_repo({"README.md": md}), [])
        md = "## A\n\n## A-1\n\n## A\n\n[a](#a) [b](#a-1) [c](#a-2)\n"
        self.assertEqual(self.run_repo({"README.md": md}), [])
        # A fourth repeat that GitHub never issued still flags.
        md = "## A\n\n## A\n\n[a](#a-2)\n"
        self.assertEqual(len(self.run_repo({"README.md": md})), 1)


    def test_html_submit_and_cite_targets_checked(self):
        # form action, button/input formaction, object data and
        # blockquote cite navigate/fetch like href; pointing them at
        # a renamed file passed silently before. Attributes are
        # tag-scoped: action= on an unrelated tag stays inert.
        md = (
            '<form action="gone.md"></form>\n'
            '<button formaction="gone2.md">x</button>\n'
            '<object data="gone3.md"></object>\n'
            '<blockquote cite="gone4.md">q</blockquote>\n'
        )
        self.assertEqual(len(self.run_repo({"README.md": md})), 4)
        md = (
            '<form action="docs/a.md"></form>\n'
            '<div action="gone.md" cite="gone2.md"></div>\n'
        )
        files = {"README.md": md, "docs/a.md": "# a"}
        self.assertEqual(self.run_repo(files), [])


if __name__ == "__main__":
    unittest.main()
