#!/usr/bin/env python3
"""mdBook preprocessor: highlights grammar markers in colour, with a small
tooltip on hover or keyboard focus:

    (l.)  -> "lenites"      yellow
    (e.)  -> "eclipses"     yellow
    (h-)  -> "h- prefixes"  yellow
    (f.)  -> "feminine"     pink
    (m.)  -> "masculine"    blue

Code is left alone. Write \\(l.) to show a marker without highlighting.
"""
import json
import re
import sys

# marker: (tooltip, kind); the kind picks the colour in ASSETS
MARKERS = {
    'l.': ('lenites', 'mutation'),
    'e.': ('eclipses', 'mutation'),
    'h-': ('h- prefixes', 'mutation'),
    'f.': ('feminine', 'feminine'),
    'm.': ('masculine', 'masculine'),
}
TAG = re.compile(r'(\\?)\((' + '|'.join(map(re.escape, MARKERS)) + r')\)')
CODE = re.compile(r'^([ \t]*)(`{3,}|~{3,})[^\n]*\n.*?^\1\2[ \t]*$|(`+)[^`\n].*?\3'
                  r'|<(script|style)\b.*?</\4>',
                  re.S | re.M)

ASSETS = '''
<style>
.mdbook-mutation{position:relative;color:var(--mutation-color,#b58a00);font-weight:600;
cursor:help;white-space:nowrap}
.coal .mdbook-mutation,.navy .mdbook-mutation,.ayu .mdbook-mutation{--mutation-color:#f2c94c}
.mdbook-mutation[data-kind=feminine]{--mutation-color:#c2307a}
.mdbook-mutation[data-kind=masculine]{--mutation-color:#1f6fc4}
:is(.coal,.navy,.ayu) .mdbook-mutation[data-kind=feminine]{--mutation-color:#ff8ac4}
:is(.coal,.navy,.ayu) .mdbook-mutation[data-kind=masculine]{--mutation-color:#6cb6ff}
.mdbook-mutation::after{content:attr(data-tip);position:absolute;left:50%;bottom:calc(100% + 4px);
transform:translateX(-50%);padding:2px 7px;border-radius:4px;font-size:.75em;font-weight:400;
white-space:nowrap;color:var(--bg);background:var(--fg);pointer-events:none;opacity:0;
transition:opacity .12s;z-index:10}
.mdbook-mutation:hover::after,.mdbook-mutation:focus-visible::after{opacity:1}
.mdbook-mutation:focus-visible{outline:1px dotted var(--mutation-color,#b58a00);outline-offset:1px}
</style>
'''


def render(m):
    if m.group(1):           # escaped: drop the backslash, no highlight
        return f'({m.group(2)})'
    tip, kind = MARKERS[m.group(2)]
    return (f'<span class="mdbook-mutation" data-kind="{kind}" data-tip="{tip}" aria-label="({m.group(2)}) {tip}" '
            f'tabindex="0">({m.group(2)})</span>')


def process(content):
    if not TAG.search(content):
        return content
    out, last = [], 0
    for m in CODE.finditer(content):
        out += [TAG.sub(render, content[last:m.start()]), m.group(0)]
        last = m.end()
    out.append(TAG.sub(render, content[last:]))
    result = ''.join(out)
    return result + ('\n' + ASSETS if 'mdbook-mutation"' in result else '')


def walk(items):
    for item in items:
        ch = item.get('Chapter') if isinstance(item, dict) else None
        if not ch:
            continue
        if ch.get('content'):
            ch['content'] = process(ch['content'])
        walk(ch.get('sub_items', []))


def main():
    if len(sys.argv) > 1 and sys.argv[1] == 'supports':
        sys.exit(0 if sys.argv[2:3] == ['html'] else 1)
    sys.stdin.reconfigure(encoding='utf-8')
    sys.stdout.reconfigure(encoding='utf-8')
    _context, book = json.load(sys.stdin)
    walk(book.get('items', book.get('sections', [])))
    json.dump(book, sys.stdout, ensure_ascii=False)


if __name__ == '__main__':
    main()
