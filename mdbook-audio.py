#!/usr/bin/env python3
"""
mdbook-audio: an mdBook preprocessor that makes words play audio when clicked.

    *an cailín*              asterisk italics: plays src/audio/an cailín.mp3
                             if that file exists, else stays normal italics
    *an b**h**ean*           bold inside is shown, ignored for the file name
    _an cailín_              underscore italics are never touched
    {{#say an t-úll}}        explicit tag, for text that isn't in italics

The file is found automatically: src/<audio-dir>/<text>.<ext>, trying
mp3, ogg, opus, m4a, aac, wav, webm and flac. Letter case is ignored, and so
is punctuation around the text: *an fear.* and *(an fear)* both play "an fear".
Asterisk italics with no matching file are left alone silently (most
italics aren't meant to be audio); {{#say}} with no file warns.

Write \\{{#say ...}} to show the tag literally. Text inside code blocks
and inline code is left alone.

Setup in book.toml:

    [preprocessor.audio]
    command = "python mdbook-audio.py"

Optional settings in the same table:

    audio-dir = "audio"          # folder under src/ to look in
    say-italics = true           # make *asterisk italics* playable
    warn-missing = true          # warn when {{#say}} has no audio file
    list-silent-italics = false  # list *italics* that have no audio file,
                                 # e.g. as a to-record list
"""

import html
import json
import os
import posixpath
import re
import sys
import urllib.parse

TAG = re.compile(
    r'(?P<esc>\\?)\{\{#say\s+(?P<say>[^}]+?)\s*\}\}'     # {{#say text}}
    # *asterisk italics*, CommonMark-style: the opening * is not escaped, not
    # part of ** and not mid-word, and is followed by a non-space; the closing
    # * is preceded by a non-space and not followed by another *. **bold**
    # inside is allowed (*an b**h**ean*). Bullets ("* item") and maths
    # ("2 * 3") never match because of the spaces.
    r'|(?P<ital>(?<![*\\\w])\*(?![\s*])'
    r'(?P<itext>(?:\*\*(?!\s)[^*\n]+?(?<!\s)\*\*|[^*\n])+?)'
    r'(?<![\s\\])\*(?!\*))'
)

AUDIO_EXTS = ["mp3", "ogg", "opus", "m4a", "aac", "wav", "webm", "flac"]

# Fenced code blocks (``` or ~~~) and inline code spans: never rewrite these.
CODE = re.compile(
    r'(^[ \t]*(`{3,}|~{3,})[^\n]*\n.*?^[ \t]*\2[^\n]*$)'  # fenced block
    r'|(`+)(?:.+?)\3',                                     # inline code
    re.MULTILINE | re.DOTALL,
)

ASSETS = """

<style>
.mdbook-audio-text{cursor:pointer;border-radius:3px;
text-decoration:underline dotted;text-decoration-color:var(--links,#4183c4);
text-underline-offset:.2em}
.mdbook-audio-text:hover,.mdbook-audio-text:focus-visible{color:var(--links,#4183c4);
background:var(--theme-hover,rgba(0,0,0,.05));outline:none}
.mdbook-audio-text[data-state=playing]{color:var(--links,#4183c4);text-decoration-style:solid;
background:var(--theme-hover,rgba(0,0,0,.05))}
.mdbook-audio-text[data-state=error]{text-decoration-color:#c33;cursor:help}
</style>

<script>
(function(){
  if (window.__mdbookAudio) return; window.__mdbookAudio = true;
  var current = null;
  function reset(b){ b.dataset.state = "idle"; }
  function fail(b){
    b.dataset.state = "error"; b.title = "Could not play " + decodeURI(b.dataset.src);
    if (current === b) current = null;
  }
  function toggle(b){
    if (!b._audio) {
      // Paths are relative to the book root; mdBook defines path_to_root on
      // every page ("" or "../" etc.), so this works on print.html too.
      var root = (typeof path_to_root !== "undefined") ? path_to_root : "";
      b._audio = new Audio(root + b.dataset.src);
      b._audio.addEventListener("ended", function(){ reset(b); if (current === b) current = null; });
      b._audio.addEventListener("error", function(){ fail(b); });
    }
    var a = b._audio;
    if (a.paused) {
      if (current && current !== b) { current._audio.pause(); reset(current); }
      a.currentTime = 0;
      b.dataset.state = "playing"; b.title = "Play";
      a.play().catch(function(err){
        // NotAllowedError = autoplay blocked; leave it usable, not red.
        if (err && err.name === "NotAllowedError") reset(b); else fail(b);
      });
      current = b;
    } else {
      a.pause(); reset(b); current = null;
    }
  }
  function target(e){ return e.target.closest && e.target.closest(".mdbook-audio-text"); }
  document.addEventListener("click", function(e){
    var b = target(e);
    if (!b) return;
    e.preventDefault();
    toggle(b);
  });
  // The clickable text is a <span role=button>, so give it button keys too.
  document.addEventListener("keydown", function(e){
    var b = target(e);
    if (!b) return;
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(b); }
  });
})();
</script>
"""


def log(msg):
    print(f"[mdbook-audio] {msg}", file=sys.stderr)


def render_text(src, text):
    # The text is left unescaped on purpose so Markdown inside it (*italic*,
    # **bold**) still renders; mdBook parses Markdown between inline HTML tags.
    return (
        f'<span class="mdbook-audio-text" role="button" tabindex="0" '
        f'data-state="idle" data-src="{html.escape(src, quote=True)}" '
        f'title="Play">{text}</span>'
    )


def plain_text(text):
    """Strip Markdown emphasis/code marks so '*an t-úll*' -> 'an t-úll'."""
    text = text.strip().strip('"').strip()
    return re.sub(r"[*_`]", "", text).strip()


# Punctuation ignored at either end of the text. Hyphens and apostrophes are
# not here because they are part of the word in Irish (t-, h-, d', 'sea).
EDGE_PUNCT = ' .,;:!?¿¡…()[]{}"“”«»–—'
QUOTE_PAIRS = {"'": "'", "‘": "’"}


def trim_punctuation(name):
    """'(An fear.)' -> 'An fear'. Single quotes go only as a pair around it."""
    name = name.strip(EDGE_PUNCT)
    while len(name) > 2 and QUOTE_PAIRS.get(name[0]) == name[-1]:
        name = name[1:-1].strip(EDGE_PUNCT)
    return name


_dir_cache = {}


def find_audio(src_dir, audio_dir, name):
    """Return the path (relative to src/) of audio_dir/name.<ext>, or None.
    Matching ignores letter case, so it behaves the same on every OS. A file
    named exactly like the text wins; otherwise edge punctuation is ignored."""
    folder = os.path.join(src_dir, audio_dir)
    if folder not in _dir_cache:
        try:
            _dir_cache[folder] = os.listdir(folder)
        except OSError:
            _dir_cache[folder] = []
    files = {f.casefold(): f for f in _dir_cache[folder]}
    for candidate in dict.fromkeys((name, trim_punctuation(name))):
        for ext in AUDIO_EXTS:
            hit = candidate and files.get(f"{candidate}.{ext}".casefold())
            if hit:
                return posixpath.join(audio_dir, hit)
    return None


def process_chapter(chapter, src_dir, cfg):
    content = chapter.get("content") or ""
    italics_on = cfg.get("say-italics", True)
    if "{{#say" not in content and not (italics_on and "*" in content):
        return

    where = chapter.get("path") or chapter.get("source_path") or chapter.get("name")
    audio_dir = cfg.get("audio-dir", "audio").strip("/")
    used = False

    def replace(m):
        nonlocal used
        if m.group("ital") is not None:
            if not italics_on:
                return m.group(0)
            name = plain_text(m.group("itext"))
            # Skip anything that can't be a plain file name.
            if re.search(r'[/\\<>:"|?]', trim_punctuation(name) or "?"):
                return m.group(0)
            found = find_audio(src_dir, audio_dir, name) if src_dir else None
            if not found:
                if cfg.get("list-silent-italics", False):
                    log(f"{where}: no audio for *{name}*")
                return m.group(0)  # ordinary italics
            used = True
            # Keep the original *...* inside so mdBook still renders the italics.
            return render_text(urllib.parse.quote(found), m.group(0))

        if m.group("esc"):
            return m.group(0)[1:]  # drop the backslash, keep the tag as text

        shown = m.group("say").strip().strip('"').strip()
        name = plain_text(shown)
        found = find_audio(src_dir, audio_dir, name) if src_dir else None
        if not found:
            if cfg.get("warn-missing", True):
                log(f"{where}: no audio for {{{{#say {shown}}}}} "
                    f"(looked for {audio_dir}/{name}.{{{','.join(AUDIO_EXTS)}}})")
            return shown  # still readable, just not clickable
        used = True
        return render_text(urllib.parse.quote(found), shown)

    # Rewrite only the text between code regions.
    out, last = [], 0
    for m in CODE.finditer(content):
        out.append(TAG.sub(replace, content[last:m.start()]))
        out.append(m.group(0))
        last = m.end()
    out.append(TAG.sub(replace, content[last:]))
    new = "".join(out)

    if used:
        new += ASSETS
    chapter["content"] = new


def walk(items, src_dir, cfg):
    for item in items:
        if isinstance(item, dict) and "Chapter" in item:
            ch = item["Chapter"]
            process_chapter(ch, src_dir, cfg)
            walk(ch.get("sub_items", []), src_dir, cfg)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "supports":
        # Clickable audio only makes sense in HTML output.
        renderer = sys.argv[2] if len(sys.argv) > 2 else ""
        sys.exit(0 if renderer == "html" else 1)

    # Read raw bytes so Windows console encodings don't mangle UTF-8.
    context, book = json.loads(sys.stdin.buffer.read().decode("utf-8"))

    root = context.get("root", "")
    src = context.get("config", {}).get("book", {}).get("src", "src")
    src_dir = os.path.join(root, src) if root else ""
    cfg = context.get("config", {}).get("preprocessor", {}).get("audio", {})

    # mdBook < 0.5 uses "sections"; 0.5+ uses "items".
    for key in ("items", "sections"):
        if key in book:
            walk(book[key], src_dir, cfg)

    sys.stdout.buffer.write(json.dumps(book, ensure_ascii=False).encode("utf-8"))


if __name__ == "__main__":
    main()
