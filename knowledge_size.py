#!/usr/bin/env python3
"""Size policy for curated knowledge notes under <vault>/LinkCollect/curated/merged/.

A note's size is its body length in characters: frontmatter and the source sections (the
`## 원본 노트`, `## 원본 출처 URL`, `## 관련 파트` and `### 출처` blocks) are not counted, so adding
sources never pushes a note over the window. Bands: under (< min), within (min..max, inclusive),
over (> max). Read-only; prints a count per band. --list prints each note's band.

The window is the module constants below; --target-min-chars / --target-max-chars override them for
one run. merge_drafts.py and split_drafts.py read the same window to tell the model where to aim.
No network, no AI calls. Pure stdlib, Python 3.9+ compatible.
"""
import argparse
import sys
from collections import Counter
from pathlib import Path

TARGET_MIN_CHARS = 800
TARGET_MAX_CHARS = 2500
MERGED_REL = Path('curated') / 'merged'
SOURCE_HEADINGS = frozenset({'## 원본 노트', '## 원본 출처 URL', '## 관련 파트', '### 출처', '## 출처'})
BANDS = ('under', 'within', 'over')


def strip_frontmatter(text):
    """Text after a leading `---` frontmatter block (the whole text when there is none)."""
    lines = text.split('\n')
    if lines and lines[0] == '---' and '---' in lines[1:]:
        return '\n'.join(lines[lines.index('---', 1) + 1:])
    return text


def body_text(text):
    """Note body with the frontmatter and source sections removed."""
    kept, skipping = [], False
    for line in strip_frontmatter(text).split('\n'):
        stripped = line.strip()
        if stripped in SOURCE_HEADINGS:
            skipping = True
        elif skipping and stripped.startswith(('# ', '## ', '### ')):
            skipping = False
        if not skipping:
            kept.append(line)
    return '\n'.join(kept).strip()


def measure(text):
    """Characters in the note body (see module doc)."""
    return len(body_text(text))


def band(chars, min_chars=TARGET_MIN_CHARS, max_chars=TARGET_MAX_CHARS):
    if chars < min_chars:
        return 'under'
    return 'over' if chars > max_chars else 'within'


def check_window(min_chars, max_chars):
    if min_chars < 0 or max_chars < min_chars:
        raise ValueError('need 0 <= target-min-chars <= target-max-chars, got {} and {}'.format(min_chars, max_chars))


def guidance(min_chars=TARGET_MIN_CHARS, max_chars=TARGET_MAX_CHARS):
    """Prompt sentence asking for a body inside the window (counted the way measure() counts)."""
    return ('본문은 출처 목록을 제외하고 공백을 뺀 글자 수가 {}자 이상 {}자 이하가 되도록 쓴다. '
            '내용이 많으면 짧게 줄이지 말고 중복만 정리하라.').format(min_chars, max_chars)


def scan(merged_dir, min_chars=TARGET_MIN_CHARS, max_chars=TARGET_MAX_CHARS):
    """[(stem, chars, band)] for every .md note in merged_dir, sorted by stem."""
    if not Path(merged_dir).is_dir():
        return []
    rows = []
    for path in sorted(Path(merged_dir).glob('*.md')):
        chars = measure(path.read_text(encoding='utf-8'))
        rows.append((path.stem, chars, band(chars, min_chars, max_chars)))
    return rows


def count_bands(rows):
    counts = Counter(row[2] for row in rows)
    return {name: counts.get(name, 0) for name in BANDS}


def format_report(rows, min_chars, max_chars, show_list):
    counts = count_bands(rows)
    lines = ['window={}..{} chars · notes={} · under={} within={} over={}'.format(
        min_chars, max_chars, len(rows), counts['under'], counts['within'], counts['over'])]
    if show_list:
        lines += ['{:>6}  {:<6}  {}'.format(chars, name, stem) for stem, chars, name in rows]
    return '\n'.join(lines) + '\n'


def build_arg_parser():
    parser = argparse.ArgumentParser(description='Measure curated/merged notes against the size window (read-only).')
    parser.add_argument('--vault', required=True, help='Obsidian vault root (contains LinkCollect/)')
    parser.add_argument('--target-min-chars', type=int, default=TARGET_MIN_CHARS,
                        help='Lower bound of the window (default %(default)s)')
    parser.add_argument('--target-max-chars', type=int, default=TARGET_MAX_CHARS,
                        help='Upper bound of the window (default %(default)s)')
    parser.add_argument('--list', action='store_true', help='Print each note with its band')
    return parser


def main(argv=None):
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    try:
        check_window(args.target_min_chars, args.target_max_chars)
    except ValueError as exc:
        parser.error(str(exc))
    base = Path(args.vault).resolve() / 'LinkCollect'
    rows = scan(base / MERGED_REL, args.target_min_chars, args.target_max_chars)
    sys.stdout.write(format_report(rows, args.target_min_chars, args.target_max_chars, args.list))
    return 0


if __name__ == '__main__':
    sys.exit(main())
