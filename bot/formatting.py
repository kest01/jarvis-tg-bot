"""Convert model Markdown into Telegram-safe HTML (SPEC FR-1.9, parse mode HTML).

Pure text transformation: no aiogram import, so it is testable offline. Code blocks, inline code
and links are stashed before escaping so that their contents are never reformatted.
"""

from __future__ import annotations

import html
import re

_FENCE_RE = re.compile(r"```[ \t]*([\w+.#-]*)[ \t]*\n?(.*?)```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_LINK_RE = re.compile(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)")
_HEADING_RE = re.compile(r"^#{1,6}[ \t]+(.+)$", re.MULTILINE)
_BULLET_RE = re.compile(r"^([ \t]*)[-*][ \t]+", re.MULTILINE)
_BOLD_STAR_RE = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*")
_BOLD_UNDER_RE = re.compile(r"(?<!\w)__(?=\S)(.+?)(?<=\S)__(?!\w)")
_ITALIC_STAR_RE = re.compile(r"(?<![\w*])\*(?=\S)(.+?)(?<=\S)\*(?!\*)")
_ITALIC_UNDER_RE = re.compile(r"(?<!\w)_(?=\S)(.+?)(?<=\S)_(?!\w)")
_STRIKE_RE = re.compile(r"~~(?=\S)(.+?)(?<=\S)~~")
_SLOT_RE = re.compile(r"\x00(\d+)\x00")


def markdown_to_telegram_html(text: str) -> str:
    """Convert Markdown produced by a model into HTML accepted by Telegram.

    Inputs: raw model reply text.
    Output: HTML string using only tags Telegram supports (b, i, s, code, pre, a).
    Failure: none; unmatched markers are left as literal text.
    """
    text = text.replace("\x00", "")
    slots: list[str] = []

    def stash(fragment: str) -> str:
        slots.append(fragment)
        return f"\x00{len(slots) - 1}\x00"

    def fence(match: re.Match[str]) -> str:
        lang = match.group(1)
        code = html.escape(match.group(2).rstrip("\n"), quote=False)
        cls = f' class="language-{html.escape(lang)}"' if lang else ""
        return stash(f"<pre><code{cls}>{code}</code></pre>")

    def inline_code(match: re.Match[str]) -> str:
        return stash(f"<code>{html.escape(match.group(1), quote=False)}</code>")

    def link(match: re.Match[str]) -> str:
        label = html.escape(match.group(1), quote=False)
        url = html.escape(match.group(2), quote=True)
        return stash(f'<a href="{url}">{label}</a>')

    text = _FENCE_RE.sub(fence, text)
    text = _INLINE_CODE_RE.sub(inline_code, text)
    text = _LINK_RE.sub(link, text)

    text = html.escape(text, quote=False)
    text = _BULLET_RE.sub(r"\1• ", text)
    text = _HEADING_RE.sub(r"<b>\1</b>", text)
    text = _BOLD_STAR_RE.sub(r"<b>\1</b>", text)
    text = _BOLD_UNDER_RE.sub(r"<b>\1</b>", text)
    text = _ITALIC_STAR_RE.sub(r"<i>\1</i>", text)
    text = _ITALIC_UNDER_RE.sub(r"<i>\1</i>", text)
    text = _STRIKE_RE.sub(r"<s>\1</s>", text)

    return _SLOT_RE.sub(lambda m: slots[int(m.group(1))], text)
