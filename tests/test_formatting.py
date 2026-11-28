"""Offline tests for the Markdown → Telegram HTML converter (SPEC FR-1.9)."""

from __future__ import annotations

import unittest

from bot.formatting import markdown_to_telegram_html


class MarkdownToTelegramHtmlTest(unittest.TestCase):
    def test_bold_and_italic_become_html_tags(self) -> None:
        self.assertEqual(markdown_to_telegram_html("**bold** and *it*"), "<b>bold</b> and <i>it</i>")

    def test_inline_code_is_escaped_and_not_reformatted(self) -> None:
        self.assertEqual(
            markdown_to_telegram_html("use `a<b> **x**`"),
            "use <code>a&lt;b&gt; **x**</code>",
        )

    def test_fenced_code_block_keeps_content_literal(self) -> None:
        source = "```python\nx = 1 < 2\n```"
        self.assertEqual(
            markdown_to_telegram_html(source),
            '<pre><code class="language-python">x = 1 &lt; 2</code></pre>',
        )

    def test_link_is_converted(self) -> None:
        self.assertEqual(
            markdown_to_telegram_html("see [docs](https://example.com/a?b=1&c=2)"),
            'see <a href="https://example.com/a?b=1&amp;c=2">docs</a>',
        )

    def test_heading_and_bullets(self) -> None:
        self.assertEqual(
            markdown_to_telegram_html("# Title\n- one\n* two"),
            "<b>Title</b>\n• one\n• two",
        )

    def test_plain_html_characters_are_escaped(self) -> None:
        self.assertEqual(markdown_to_telegram_html("1 < 2 & <script>"), "1 &lt; 2 &amp; &lt;script&gt;")

    def test_unmatched_markers_stay_literal(self) -> None:
        self.assertEqual(markdown_to_telegram_html("2 * 3 = 6"), "2 * 3 = 6")


if __name__ == "__main__":
    unittest.main()
