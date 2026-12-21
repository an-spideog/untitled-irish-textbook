#!/usr/bin/env python3
"""
mdbook-breaks: an mdBook preprocessor that makes a single line break in
Markdown show as a line break on the page, the way chat apps and Obsidian
do. Normally Markdown joins

    A man *fear*, the man *an fear*
    A road *bóthar*, the road *an bóthar*

into one line; with this preprocessor they stay on separate lines.
A blank line still starts a new paragraph.

It works by ending each such line with two spaces (Markdown's own "hard
line break"), so nothing else about the Markdown changes. Left alone:
fenced code blocks, lines that already end in a hard break, and the last
line before a blank line. Callout lines such as "> [!Note]" are skipped
too, so mdBook still recognises them.

Setup in book.toml:

    [preprocessor.breaks]
    command = "python mdbook-breaks.py"
    before = ["audio"]      # optional; run before mdbook-audio
"""

import json
import re
import sys

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
CALLOUT = re.compile(r"^\s*>\s*\[![A-Za-z]+\]\s*$")


def add_breaks(text):
    # Files saved with Windows (CRLF) line endings would otherwise get the
    # two spaces after the hidden \r, which breaks tables and paragraphs.
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out = []
    fence = None  # the opening fence string while inside a code block

    for i, line in enumerate(lines):
        m = FENCE.match(line)
        if fence:
            # Inside code: copy as-is; a fence of the same kind and at least
            # the same length closes it.
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) \
                    and not line.strip()[len(m.group(1)):].strip():
                fence = None
            out.append(line)
            continue
        if m:
            fence = m.group(1)
            out.append(line)
            continue

        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if (
            line.strip()                       # this line has text
            and nxt.strip()                    # and the next one too
            and not FENCE.match(nxt)           # next isn't a code fence
            and not line.endswith(("  ", "\\"))  # not already a hard break
            and not CALLOUT.match(line)        # keep "> [!Note]" intact
        ):
            line += "  "
        out.append(line)
    return "\n".join(out)


def walk(items):
    for item in items:
        if isinstance(item, dict) and "Chapter" in item:
            ch = item["Chapter"]
            if ch.get("content"):
                ch["content"] = add_breaks(ch["content"])
            walk(ch.get("sub_items", []))


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "supports":
        sys.exit(0)  # plain Markdown change: fine for every renderer

    context, book = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    for key in ("items", "sections"):  # mdBook 0.5+ / older
        if key in book:
            walk(book[key])
    sys.stdout.buffer.write(json.dumps(book, ensure_ascii=False).encode("utf-8"))


if __name__ == "__main__":
    main()
