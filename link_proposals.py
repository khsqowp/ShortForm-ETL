#!/usr/bin/env python3
"""One-way connection proposals for an Obsidian vault made by obsidian_export.py.

Reads <vault>/LinkCollect/generated/index.jsonl and generated/links/*.md, scores
link-note pairs (TF-IDF cosine over title/tags/places/category/AI note body plus a
tag-Jaccard bonus), and writes proposals only under
<vault>/LinkCollect/curated/_inbox/proposals/. `--apply` turns proposals whose
frontmatter status is `approved` into curated/connections/ notes.

No network, no AI/API calls. Pure stdlib, Python 3.9+ compatible.
"""
import argparse
import hashlib
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import obsidian_export as oe

PROPOSALS_REL = Path('curated') / '_inbox' / 'proposals'
CONNECTIONS_REL = Path('curated') / 'connections'
INDEX_REL = Path('generated') / 'index.jsonl'
LINKS_REL = Path('generated') / 'links'
PROPOSALS_INDEX = 'proposals.jsonl'

STATUS_PENDING = 'pending'
STATUS_APPROVED = 'approved'
STATUS_REJECTED = 'rejected'
STATUS_APPLIED = 'applied'
# A proposal the user touched (even deleted its file) must never come back as pending.
NON_PENDING_STATUSES = (STATUS_APPROVED, STATUS_REJECTED, STATUS_APPLIED)

TAG_BONUS = 0.2
DEFAULT_MIN_SCORE = 0.2
DEFAULT_TOP_K = 3
AI_SOURCES_HEADER = '### 출처'
RECORD_KEYS = ('proposal_id', 'a', 'b', 'a_title', 'b_title', 'a_note', 'b_note',
               'score', 'shared_tags', 'status')

_WORD_RE = re.compile(r'\w+')
_HANGUL_RUN_RE = re.compile(r'[가-힣]+')


def tokenize(text):
    """Lowercased words plus character bigrams inside each Hangul run."""
    tokens = []
    for word in _WORD_RE.findall(text.casefold()):
        tokens.append(word)
        for run in _HANGUL_RUN_RE.findall(word):
            tokens.extend(run[i:i + 2] for i in range(len(run) - 1))
    return tokens


def tfidf_vectors(docs):
    """L2-normalized TF-IDF vectors keyed by note id (sublinear tf, smoothed idf)."""
    df = Counter()
    for tokens in docs.values():
        df.update(set(tokens))
    n_docs = len(docs)
    idf = {term: math.log((1 + n_docs) / (1 + count)) + 1.0 for term, count in df.items()}
    vectors = {}
    for note_id, tokens in docs.items():
        weights = {t: (1 + math.log(c)) * idf[t] for t, c in Counter(tokens).items()}
        norm = math.sqrt(sum(w * w for w in weights.values()))
        vectors[note_id] = {t: w / norm for t, w in weights.items()} if norm else {}
    return vectors


def cosine(u, v):
    if len(u) > len(v):
        u, v = v, u
    return sum(w * v[t] for t, w in u.items() if t in v)


def tag_set(rec):
    return {str(t).strip().casefold() for t in rec.get('tags') or [] if str(t).strip()}


def proposal_id_for(a, b):
    """Stable id: sha256 of the sorted note-id pair, first 16 hex chars."""
    lo, hi = sorted((a, b))
    return hashlib.sha256(json.dumps([lo, hi], ensure_ascii=False).encode('utf-8')).hexdigest()[:16]


def _cosine_table(notes):
    """Dot products for every pair of notes that share a term, computed once per pair via the postings.

    cosine(u, v) sums over the shorter vector's terms in that vector's order. table[x][y] therefore
    holds the sum in x's term order and is kept only when y is at least as long as x; the other
    direction lives in table[y][x]. Reproducing cosine() this way keeps the floats bit-identical.
    """
    postings = {}
    for nid, note in notes.items():
        for term in note['vec']:
            postings.setdefault(term, []).append(nid)
    vecs = {nid: note['vec'] for nid, note in notes.items()}
    table = {}
    for x, vec_x in vecs.items():
        acc = defaultdict(float)
        for term, weight in vec_x.items():
            for y in postings[term]:
                if y != x:
                    acc[y] += weight * vecs[y][term]
        table[x] = {y: value for y, value in acc.items() if len(vecs[y]) >= len(vec_x)}
    return table


def score_pairs(notes, min_score, top_k):
    """Return {(a, b): (score, shared_tags)} for each note's top-k neighbours above min_score.

    Candidates are notes sharing a TF-IDF term or a tag with `a` (all others score 0 and are dropped),
    found through inverted postings; the output is identical to the all-pairs scan.
    shortcut: dense shared terms make candidate sets approach n per note, so cost goes toward n^2;
    upgrade to prefix filtering or top-k pruning if the vault grows past a few thousand notes.
    """
    table = _cosine_table(notes)
    reverse = {}
    for x, partners in table.items():
        for y in partners:
            reverse.setdefault(y, []).append(x)
    tag_postings = {}
    for nid, note in notes.items():
        for tag in note['tags']:
            tag_postings.setdefault(tag, []).append(nid)
    pairs = {}
    for a in sorted(notes):
        candidates = set(table[a]) | set(reverse.get(a, []))
        for tag in notes[a]['tags']:
            candidates.update(tag_postings[tag])
        ranked = []
        tags_a = notes[a]['tags']
        row = table[a]
        for b in candidates:
            if b == a:
                continue
            tags_b = notes[b]['tags']
            shared = tags_a & tags_b if tags_a and tags_b else set()
            union = len(tags_a) + len(tags_b) - len(shared)
            jaccard = len(shared) / union if union else 0.0
            # cosine(a, b) as cosine() returns it: the entry from the shorter side, 0 when no term is shared
            cos = row[b] if b in row else table[b].get(a, 0)
            score = round(min(1.0, cos + TAG_BONUS * jaccard), 4)
            if score > 0 and score >= min_score:
                ranked.append((-score, b, sorted(shared)))
        ranked.sort(key=lambda item: (item[0], item[1]))
        for neg_score, b, shared in ranked[:top_k]:
            pairs[tuple(sorted((a, b)))] = (-neg_score, shared)
    return pairs


def parse_scalar(raw):
    if raw == 'null':
        return None
    if raw in ('true', 'false'):
        return raw == 'true'
    if raw == '[]':
        return []
    if raw.startswith('"'):
        return json.loads(raw)
    for kind in (int, float):
        try:
            return kind(raw)
        except ValueError:
            pass
    return raw


def parse_frontmatter(text):
    """Parse the flat YAML frontmatter emitted by obsidian_export.serialize_frontmatter."""
    lines = text.split('\n')
    if not lines or lines[0] != '---':
        return {}
    data, list_key = {}, None
    for line in lines[1:]:
        if line == '---':
            break
        if line.startswith('  - ') and list_key is not None:
            data[list_key].append(json.loads(line[4:]))
            continue
        list_key = None
        key, sep, raw = line.partition(':')
        if not sep:
            continue
        if raw.strip() == '':
            data[key] = []
            list_key = key
        else:
            data[key] = parse_scalar(raw.strip())
    return data


def _ai_body(text):
    """Text of the AI note section in a link note (empty if absent)."""
    lines = text.split('\n')
    if oe.AI_NOTE_HEADER not in lines:
        return ''
    start = lines.index(oe.AI_NOTE_HEADER) + 1
    disclaimer = '> ' + oe.AI_NOTE_DISCLAIMER
    body = []
    for line in lines[start:]:
        if line.startswith(AI_SOURCES_HEADER):
            break
        if line == disclaimer or (not body and not line.strip()):
            continue
        body.append(line)
    return '\n'.join(body).strip()


def load_vault(vault):
    """Return (base, records by id, link notes by id). Refuses vaults without index.jsonl."""
    base = Path(vault).resolve() / 'LinkCollect'
    index = base / INDEX_REL
    if not index.is_file():
        raise ValueError('generated/index.jsonl not found under {} (run obsidian_export.py first)'.format(base))
    records = {}
    for line in index.read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        note_id = str(rec.get('id') or '')
        if not note_id:
            raise ValueError('index.jsonl record without id')
        if note_id in records:
            raise ValueError('duplicate id in index.jsonl: {}'.format(note_id))
        records[note_id] = rec
    links = {}
    links_dir = base / LINKS_REL
    for path in sorted(links_dir.glob('*.md')) if links_dir.is_dir() else []:
        text = path.read_text(encoding='utf-8')
        note_id = parse_frontmatter(text).get('id')
        if isinstance(note_id, str) and note_id and note_id not in links:
            links[note_id] = {'note': 'links/' + path.stem, 'body': _ai_body(text)}
    return base, records, links


def build_candidates(records, links, min_score, top_k):
    """Score eligible notes and return {proposal_id: record} without status."""
    notes = {}
    for note_id, rec in records.items():
        if oe.is_investment_category(rec.get('category', '')) or note_id not in links:
            continue
        text = '\n'.join([
            str(rec.get('title') or ''),
            ' '.join(str(t) for t in rec.get('tags') or []),
            ' '.join(str(p) for p in rec.get('places') or []),
            str(rec.get('category') or ''),
            links[note_id]['body'],
        ])
        notes[note_id] = {'tokens': tokenize(text), 'tags': tag_set(rec), 'rec': rec, 'link': links[note_id]}
    vectors = tfidf_vectors({nid: n['tokens'] for nid, n in notes.items()})
    for nid in notes:
        notes[nid]['vec'] = vectors[nid]
    candidates = {}
    for (a, b), (score, shared) in score_pairs(notes, min_score, top_k).items():
        pid = proposal_id_for(a, b)
        candidates[pid] = {
            'proposal_id': pid, 'a': a, 'b': b,
            'a_title': str(notes[a]['rec'].get('title') or ''), 'b_title': str(notes[b]['rec'].get('title') or ''),
            'a_note': notes[a]['link']['note'], 'b_note': notes[b]['link']['note'],
            'score': score, 'shared_tags': shared,
        }
    return candidates


def wikilink(note, title):
    return '[[{}|{}]]'.format(note, oe.sanitize_wikilink_alias(title or note))


def render_proposal(rec):
    frontmatter = oe.serialize_frontmatter([(k, rec.get(k)) for k in RECORD_KEYS])
    lines = [
        frontmatter, '',
        '# 연결 제안', '',
        '- {}'.format(wikilink(rec['a_note'], rec['a_title'])),
        '- {}'.format(wikilink(rec['b_note'], rec['b_title'])), '',
        '- 점수: {:.4f} · 공유 태그: {}'.format(rec['score'], ', '.join(rec['shared_tags']) or '없음'),
        '- 상태를 `approved`로 바꾸고 `link_proposals.py --vault <vault> --apply`를 실행하면 '
        '`curated/connections/`에 연결 노트가 만들어진다. 거절하려면 `rejected`로 바꾼다.',
    ]
    return '\n'.join(lines) + '\n'


def read_proposals(base):
    """Return ({id: (path, record)} from proposal md files, {id: record} from prior proposals.jsonl)."""
    pdir = base / PROPOSALS_REL
    md = {}
    for path in sorted(pdir.glob('*.md')) if pdir.is_dir() else []:
        fm = parse_frontmatter(path.read_text(encoding='utf-8'))
        pid = fm.get('proposal_id')
        if isinstance(pid, str) and pid:
            md[pid] = (path, fm)
    prior = {}
    index = pdir / PROPOSALS_INDEX
    if index.is_file():
        for line in index.read_text(encoding='utf-8').splitlines():
            if line.strip():
                rec = json.loads(line)
                prior[rec['proposal_id']] = rec
    return md, prior


def write_if_changed(path, content, root):
    if path.is_file() and path.read_text(encoding='utf-8') == content:
        return False
    oe.atomic_write_text(str(path), content, root)
    return True


def render_index(records):
    lines = [json.dumps({k: rec.get(k) for k in RECORD_KEYS}, ensure_ascii=False)
             for _, rec in sorted(records.items())]
    return ('\n'.join(lines) + '\n') if lines else ''


def run_propose(vault, min_score, top_k, dry_run):
    base, records, links = load_vault(vault)
    candidates = build_candidates(records, links, min_score, top_k)
    md, prior = read_proposals(base)
    counts = Counter()
    final, to_write = {}, set()
    for pid, cand in candidates.items():
        if pid in md:
            rec = dict(cand, status=md[pid][1].get('status') or STATUS_PENDING)
            counts['kept'] += 1
        elif prior.get(pid, {}).get('status') in NON_PENDING_STATUSES:
            counts['skipped_settled'] += 1
            continue
        else:
            rec = dict(cand, status=STATUS_PENDING)
            counts['new'] += 1
        final[pid] = rec
        to_write.add(pid)
    for pid, rec in prior.items():
        if pid not in final and pid not in md and rec.get('status') in NON_PENDING_STATUSES:
            final[pid] = rec
    for pid, (_, fm) in md.items():
        final.setdefault(pid, fm)
    if not dry_run:
        pdir = base / PROPOSALS_REL
        for pid in sorted(to_write):
            path = md[pid][0] if pid in md else pdir / (pid + '.md')
            write_if_changed(path, render_proposal(final[pid]), pdir)
        write_if_changed(pdir / PROPOSALS_INDEX, render_index(final), pdir)
    counts['total'] = len(final)
    return counts


def ai_section(rec):
    pid = rec['proposal_id']
    return '\n'.join([
        '<!-- link-proposals:begin {} -->'.format(pid),
        '## AI 제안 연결 (자동 생성, 원문 아님)', '',
        '- 제안 ID: {} · 점수: {:.4f} · 공유 태그: {}'.format(pid, rec['score'], ', '.join(rec['shared_tags']) or '없음'),
        '- {} ↔ {}'.format(wikilink(rec['a_note'], rec['a_title']), wikilink(rec['b_note'], rec['b_title'])),
        '<!-- link-proposals:end {} -->'.format(pid),
    ]) + '\n'


def ensure_ai_augmented(text):
    """Add `ai_augmented: true` to an existing note's frontmatter without touching other text."""
    lines = text.split('\n')
    if lines and lines[0] == '---' and '---' in lines[1:]:
        end = lines.index('---', 1)
        if any(line.startswith('ai_augmented:') for line in lines[1:end]):
            return text
        lines.insert(end, 'ai_augmented: true')
        return '\n'.join(lines)
    return '---\nai_augmented: true\n---\n\n' + text


def new_connection_note(rec, section):
    frontmatter = oe.serialize_frontmatter([
        ('type', 'connection'), ('ai_augmented', True), ('proposal_id', rec['proposal_id']),
        ('a', rec['a']), ('b', rec['b']), ('score', rec['score']),
        ('shared_tags', rec['shared_tags']), ('created', oe.utc_now()),
    ])
    lines = [frontmatter, '', '# 연결: {} ↔ {}'.format(rec['a_title'], rec['b_title']), '',
             '## 원문 노트', '',
             '- {}'.format(wikilink(rec['a_note'], rec['a_title'])),
             '- {}'.format(wikilink(rec['b_note'], rec['b_title'])), '', section]
    return '\n'.join(lines)


def connection_path(base, rec):
    slug = oe.safe_slug('{}-{}'.format(rec['a_title'], rec['b_title']), fallback='connection')
    return base / CONNECTIONS_REL / '{}-{}.md'.format(slug, rec['proposal_id'][:8])


def run_apply(vault, dry_run):
    base, _, _ = load_vault(vault)
    md, _ = read_proposals(base)
    counts = Counter()
    for pid in sorted(md):
        path, fm = md[pid]
        rec = dict(fm)
        if rec.get('status') != STATUS_APPROVED:
            continue
        counts['approved'] += 1
        target = connection_path(base, rec)
        section = ai_section(rec)
        marker = '<!-- link-proposals:begin {} -->'.format(pid)
        if target.is_file():
            text = target.read_text(encoding='utf-8')
            new_text = ensure_ai_augmented(text)
            if marker in text:
                counts['already_in_note'] += 1
            else:
                new_text = new_text.rstrip('\n') + '\n\n' + section
                counts['appended'] += 1
        else:
            new_text = new_connection_note(rec, section)
            counts['created'] += 1
        if not dry_run:
            if new_text != (target.read_text(encoding='utf-8') if target.is_file() else None):
                oe.atomic_write_text(str(target), new_text, base / CONNECTIONS_REL)
            rec['status'] = STATUS_APPLIED
            pdir = base / PROPOSALS_REL
            write_if_changed(path, render_proposal(rec), pdir)
        counts['applied'] += 1
    if not dry_run and counts['applied']:
        refresh_index(base)
    return counts


def refresh_index(base):
    """Rewrite proposals.jsonl from the proposal files; rows without a file keep their last status."""
    md, prior = read_proposals(base)
    final = {pid: fm for pid, (_, fm) in md.items()}
    for pid, rec in prior.items():
        final.setdefault(pid, rec)
    pdir = base / PROPOSALS_REL
    write_if_changed(pdir / PROPOSALS_INDEX, render_index(final), pdir)


def format_counts(counts, dry_run, apply_mode):
    prefix = '[dry-run] ' if dry_run else ''
    if apply_mode:
        return '{}approved={} created={} appended={} already_in_note={} applied={}'.format(
            prefix, counts['approved'], counts['created'], counts['appended'],
            counts['already_in_note'], counts['applied'])
    return '{}proposals total={} new={} kept={} skipped_settled={}'.format(
        prefix, counts['total'], counts['new'], counts['kept'], counts['skipped_settled'])


def build_arg_parser():
    parser = argparse.ArgumentParser(
        description='Propose connections between link notes of an Obsidian vault (no network, no AI calls).')
    parser.add_argument('--vault', required=True, help='Obsidian vault root (must contain LinkCollect/generated/index.jsonl)')
    parser.add_argument('--min-score', type=float, default=DEFAULT_MIN_SCORE, help='Minimum proposal score (default %(default)s)')
    parser.add_argument('--top-k', type=int, default=DEFAULT_TOP_K, help='Neighbours kept per note (default %(default)s)')
    parser.add_argument('--apply', action='store_true', help='Write connection notes for approved proposals')
    parser.add_argument('--dry-run', action='store_true', help='Report planned changes without writing')
    return parser


def main(argv=None):
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    if args.top_k < 1:
        parser.error('--top-k must be >= 1')
    try:
        if args.apply:
            counts = run_apply(args.vault, args.dry_run)
        else:
            counts = run_propose(args.vault, args.min_score, args.top_k, args.dry_run)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        sys.stderr.write('link_proposals error: {}\n'.format(exc))
        return 1
    sys.stdout.write(format_counts(counts, args.dry_run, args.apply) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
