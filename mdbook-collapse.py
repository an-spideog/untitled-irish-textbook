#!/usr/bin/env python3
"""mdBook preprocessor: collapsible sections.

    {{#collapse
    ### Answers
    1. *an fear*
    2. *an b**h**ean*
    }}

becomes a <details> block whose <summary> is the heading that follows the
tag ("Answers"); everything after the heading is the hidden content. Tags may
be nested and may contain other {{#...}} tags. Code is left alone, and
\\{{#collapse ...}} is shown literally.
"""
import html
import json
import re
import sys

OPEN = '{{#collapse'
CODE = re.compile(r'^([ \t]*)(`{3,}|~{3,})[^\n]*\n.*?^\1\2[ \t]*$|(`+)[^`\n].*?\3',
                  re.S | re.M)
HEADING = re.compile(r'[ \t]*#{1,6}[ \t]+(.+?)[ \t#]*$')
DEFAULT_SUMMARY = 'Show'


def warn(chapter, msg):
    print(f'[mdbook-collapse] {chapter}: {msg}', file=sys.stderr)


def find_close(text, start):
    """Index of the '}}' matching the '{{' opened just before `start`."""
    depth, i = 1, start
    while i < len(text) - 1:
        pair = text[i:i + 2]
        if pair == '{{':
            depth += 1
            i += 2
        elif pair == '}}':
            depth -= 1
            if depth == 0:
                return i
            i += 2
        else:
            i += 1
    return -1


PLACEHOLDER = re.compile(r'\x00(\d+)\x00')
_saved = []  # code hidden by process_content, restored by index


def unhide(text):
    return PLACEHOLDER.sub(lambda m: _saved[int(m.group(1))], text)


def plain(text):
    """Heading text as safe HTML for <summary> (markdown markers dropped)."""
    text = unhide(text)
    text = re.sub(r'\\([\\`*_{}\[\]()#+\-.!])', r'\1', text)
    text = re.sub(r'[*_`]', '', text)
    return html.escape(text.strip())


def convert(text, chapter):
    out, i = [], 0
    while True:
        j = text.find(OPEN, i)
        if j < 0:
            out.append(text[i:])
            return ''.join(out)
        after = j + len(OPEN)
        # escaped tag: drop the backslash, keep the tag text
        if j > 0 and text[j - 1] == '\\':
            out.append(text[i:j - 1] + OPEN)
            i = after
            continue
        # must be the whole tag name, e.g. not {{#collapsed}}
        if after < len(text) and not (text[after].isspace() or text[after] == '}'):
            out.append(text[i:after])
            i = after
            continue
        end = find_close(text, after)
        if end < 0:
            warn(chapter, 'unclosed {{#collapse — left as is')
            out.append(text[i:])
            return ''.join(out)

        lines = text[after:end].strip('\n').split('\n')
        while lines and not lines[0].strip():
            lines.pop(0)
        summary = DEFAULT_SUMMARY
        m = HEADING.match(lines[0]) if lines else None
        if m:
            summary = plain(m.group(1))
            lines.pop(0)
        else:
            warn(chapter, f'{{{{#collapse}}}} has no heading after it; using "{DEFAULT_SUMMARY}"')
        body = convert('\n'.join(lines).strip('\n'), chapter)

        out.append(text[i:j])
        out.append(f'\n<details class="mdbook-collapse">\n<summary>{summary}</summary>\n\n'
                   f'{body}\n\n</details>\n')
        i = end + 2


def process_content(content, chapter):
    if OPEN not in content:
        return content
    # hide code so tags inside it are untouched
    _saved.clear()

    def hide(m):
        _saved.append(m.group(0))
        return f'\x00{len(_saved) - 1}\x00'

    return unhide(convert(CODE.sub(hide, content), chapter))


def walk(items):
    for item in items:
        ch = item.get('Chapter') if isinstance(item, dict) else None
        if not ch:
            continue
        if ch.get('content'):
            ch['content'] = process_content(ch['content'], ch.get('path') or ch['name'])
        walk(ch.get('sub_items', []))


def main():
    if len(sys.argv) > 1 and sys.argv[1] == 'supports':
        sys.exit(0)
    sys.stdin.reconfigure(encoding='utf-8')
    sys.stdout.reconfigure(encoding='utf-8')
    _context, book = json.load(sys.stdin)
    walk(book.get('items', book.get('sections', [])))
    json.dump(book, sys.stdout, ensure_ascii=False)


if __name__ == '__main__':
    main()
