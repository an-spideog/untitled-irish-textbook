#!/usr/bin/env python3
"""
generate-audio: make recordings for the book with ABAIR speech synthesis
(https://abair.ie), using the Kerry voice "danny" unless told otherwise.

    python generate-audio.py "is múinteoir é" "an fear"
        make src/audio/is múinteoir é.wav and src/audio/an fear.wav

    python generate-audio.py --missing
        list every *italic* and {{#say}} in the chapters that has no audio
        file, then ask which ones to make

    python generate-audio.py --missing nouns1.md
        the same, for one chapter (or several)

Options:
    --list          with --missing: only show the list
    --all           with --missing: make them all without asking
    --speed 0.8     slower (or, above 1, faster) speech
    --voice neasa   another ABAIR voice
    --overwrite     replace files that already exist

Words that already have a recording are skipped, because ABAIR asks people
not to request the same audio twice. The API key is read from ABAIR_API_KEY,
either in the environment or in the .env file next to this script.
"""

import argparse
import importlib.util
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True

# "wav" must be lower case, although ABAIR's documentation shows "WAV".
API = "https://api.abair.ie/v4/synthesis?outputType=AUDIO&audioEncoding=wav"
ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
AUDIO_DIR = "audio"
MAX_CHARS = 5000  # ABAIR's limit for one request

# Use mdbook-audio's own matching rules, so that a file made here is always
# one the book will find.
_spec = importlib.util.spec_from_file_location("mdbook_audio", ROOT / "mdbook-audio.py")
book_audio = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(book_audio)


class Stop(Exception):
    """A problem that would affect every remaining request too."""


def api_key():
    key = os.environ.get("ABAIR_API_KEY", "")
    env = ROOT / ".env"
    if not key and env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            name, sep, value = line.partition("=")
            if sep and name.strip() == "ABAIR_API_KEY":
                key = value.strip().strip("\"'")
    if not key:
        raise Stop("No API key. Put ABAIR_API_KEY=... in the .env file.")
    return key


def file_name(text):
    """The file name (without .wav) the book looks for, given some text."""
    return book_audio.trim_punctuation(book_audio.plain_text(text)).lower()


def existing(text):
    book_audio._dir_cache.clear()
    return book_audio.find_audio(str(SRC), AUDIO_DIR, book_audio.plain_text(text))


def find_missing(chapters):
    """[(text, chapter)] for playable text with no file, without repeats."""
    seen, found = set(), []
    for path in chapters:
        # Blank out code so tags inside it are not picked up.
        content = book_audio.CODE.sub(" ", path.read_text(encoding="utf-8-sig"))
        for m in book_audio.TAG.finditer(content):
            if m.group("esc"):
                continue
            text = book_audio.plain_text(m.group("itext") or m.group("say"))
            name = file_name(text)
            if name and name not in seen and not existing(text):
                seen.add(name)
                found.append((text, path.name))
    return found


def choose(count):
    """Ask for item numbers such as '1 3-5' or 'all'; returns indexes."""
    while True:
        try:
            answer = input('\nMake which? (e.g. 1 3-5, "all", or Enter for none): ')
        except EOFError:
            return []
        answer = answer.strip().lower()
        if answer == "all":
            return list(range(count))
        picked = []
        for part in re.split(r"[\s,]+", answer):
            m = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
            if not part:
                continue
            first, last = (int(m[1]), int(m[2] or m[1])) if m else (0, 0)
            if not 1 <= first <= last <= count:
                print(f'"{part}" isn\'t a number or range from 1 to {count}.')
                break
            picked += range(first - 1, last)
        else:
            return list(dict.fromkeys(picked))


def synthesise(text, voice, speed, key):
    body = json.dumps({"input": text, "voice": voice, "speed": speed})
    request = urllib.request.Request(API, data=body.encode("utf-8"), headers={
        "Content-Type": "application/json",
        "abair-api-key": key,
        "User-Agent": "mdbook-audio-generator",
    })
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            audio = response.read()
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        try:
            reply = json.loads(detail)
            detail = (reply.get("message") or reply.get("error")
                      or reply.get("detail") or detail)
        except (ValueError, AttributeError):
            pass
        message = f"ABAIR said {e.code}: {str(detail)[:300]}"
        # Bad key, voice not allowed, or limit reached: no point carrying on.
        if e.code in (401, 403, 429):
            raise Stop(message) from None
        raise RuntimeError(message) from None
    except OSError as e:
        raise RuntimeError(f"could not reach ABAIR ({e})") from None
    if audio[:4] != b"RIFF":
        raise RuntimeError("ABAIR's reply was not a WAV file")
    return audio


def make(texts, args):
    """Generate each text. Returns the number that failed."""
    key = api_key()
    made = failed = 0
    done = set()
    for text in texts:
        text = book_audio.plain_text(text)
        name = file_name(text)
        if name in done:
            continue
        done.add(name)
        if not name or re.search(r'[/\\<>:"|?*]', name):
            print(f"  FAILED  {text}: can't be used as a file name")
            failed += 1
            continue
        if len(text) > MAX_CHARS:
            print(f"  FAILED  {name[:40]}...: over {MAX_CHARS} characters")
            failed += 1
            continue
        have = existing(text)
        if have and not args.overwrite:
            print(f"  exists  {have}")
            continue
        # Replacing: keep the current file's name if it is a .wav.
        target = SRC / (have if have and have.lower().endswith(".wav")
                        else f"{AUDIO_DIR}/{name}.wav")
        if made:
            time.sleep(0.3)  # be gentle with a free service
        try:
            audio = synthesise(text, args.voice, args.speed, key)
        except RuntimeError as e:
            print(f"  FAILED  {text}: {e}")
            failed += 1
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(audio)
        made += 1
        print(f"  made    {target.relative_to(SRC).as_posix()}")
    print(f"\n{made} made, {failed} failed.")
    return failed


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("text", nargs="*",
                        help="text to synthesise, or chapter files with --missing")
    parser.add_argument("--missing", action="store_true")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--voice", default="danny")
    parser.add_argument("--speed", type=float, default=1.0)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    if not args.missing:
        if not args.text:
            parser.error("give some text, or use --missing")
        if args.list or args.all:
            parser.error("--list and --all only work with --missing")
        return 1 if make(args.text, args) else 0

    if args.text:
        chapters = [SRC / Path(t).name for t in args.text]
        for path in chapters:
            if not path.is_file():
                parser.error(f"no such chapter: {path.name}")
    else:
        chapters = sorted(p for p in SRC.rglob("*.md") if p.name != "SUMMARY.md")

    missing = find_missing(chapters)
    if not missing:
        print("Nothing is missing audio.")
        return 0
    for i, (text, chapter) in enumerate(missing, 1):
        print(f"{i:4}  {text}   [{chapter}]")
    if args.list:
        return 0
    picked = range(len(missing)) if args.all else choose(len(missing))
    if not picked:
        return 0
    return 1 if make([missing[i][0] for i in picked], args) else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Stop as e:
        sys.exit(f"Stopped: {e}")
    except KeyboardInterrupt:
        sys.exit("\nCancelled.")
