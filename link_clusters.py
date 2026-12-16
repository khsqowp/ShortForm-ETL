#!/usr/bin/env python3
"""Topic clusters of generated link notes, the input for merge drafts of three or more notes.

Candidate pairs come from link_proposals.build_candidates (the same TF-IDF inverted index and
tag bonus). Pairs are joined greedily in descending score (ties by id): two groups merge only when
the union stays within --max-group. Groups with at least --min-size notes become clusters, written
only under <vault>/LinkCollect/curated/_inbox/clusters/ (<cluster_id>.md plus clusters.jsonl).

Status follows link_proposals: pending, approved, rejected, applied. A settled status is never
reset to pending, and a settled cluster whose file was deleted is not recreated. No network,
no AI calls, deterministic output. Pure stdlib, Python 3.9+ compatible.
"""
import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

import link_proposals as lp
import obsidian_export as oe

CLUSTERS_REL = Path('curated') / '_inbox' / 'clusters'
CLUSTERS_INDEX = 'clusters.jsonl'
DEFAULT_MAX_GROUP = 4
DEFAULT_MIN_SIZE = 3
RECORD_KEYS = ('cluster_id', 'size', 'members', 'notes', 'titles', 'score', 'status')


def cluster_id_for(members):
    """Stable id: sha256 of the sorted member ids (prefixed so it never equals a proposal id)."""
    return hashlib.sha256(json.dumps(['cluster'] + sorted(members), ensure_ascii=False).encode('utf-8')).hexdigest()[:16]


def join_groups(candidates, max_group, min_size):
    """Greedy union of candidate pairs with a size cap.

    Returns [(members, mean_score)] for groups with at least min_size members, members sorted.
    shortcut: union-find over the candidate edges only; a note whose best neighbours are all full
    groups stays alone, so the result depends on the top-k edges, not on a global optimum.
    """
    parent = {}
    size = {}
    accepted = []

    def find(node):
        root = node
        while parent.get(root, root) != root:
            root = parent[root]
        while node != root:
            nxt = parent.get(node, node)
            parent[node] = root
            node = nxt
        return root

    nodes = set()
    for cand in sorted(candidates.values(), key=lambda c: (-c['score'], c['a'], c['b'])):
        a, b = cand['a'], cand['b']
        nodes.update((a, b))
        ra, rb = find(a), find(b)
        if ra == rb:
            accepted.append((a, b, cand['score']))
            continue
        if size.get(ra, 1) + size.get(rb, 1) > max_group:
            continue
        keep, drop = sorted((ra, rb))
        parent[drop] = keep
        size[keep] = size.get(ra, 1) + size.get(rb, 1)
        accepted.append((a, b, cand['score']))
    groups = {}
    for node in nodes:
        groups.setdefault(find(node), []).append(node)
    scores = {}
    for a, b, score in accepted:
        scores.setdefault(find(a), []).append(score)
    result = []
    for root, members in groups.items():
        if len(members) >= min_size:
            scored = scores.get(root, [0.0])
            result.append((sorted(members), round(sum(scored) / len(scored), 4)))
    return sorted(result, key=lambda item: item[0])


def build_clusters(candidates, max_group, min_size):
    """{cluster_id: record} with status pending (the status is decided by run_cluster)."""
    info = {}
    for cand in candidates.values():
        info[cand['a']] = (cand['a_note'], cand['a_title'])
        info[cand['b']] = (cand['b_note'], cand['b_title'])
    clusters = {}
    for members, score in join_groups(candidates, max_group, min_size):
        cid = cluster_id_for(members)
        clusters[cid] = {
            'cluster_id': cid, 'size': len(members), 'members': members,
            'notes': [info[m][0] for m in members], 'titles': [info[m][1] for m in members],
            'score': score, 'status': lp.STATUS_PENDING,
        }
    return clusters


def render_cluster(rec):
    frontmatter = oe.serialize_frontmatter([(k, rec.get(k)) for k in RECORD_KEYS])
    lines = [frontmatter, '', '# 주제 묶음 ({}개)'.format(rec['size']), '']
    lines += ['- {}'.format(lp.wikilink(note, title)) for note, title in zip(rec['notes'], rec['titles'])]
    lines += ['', '- 평균 점수: {:.4f}'.format(rec['score']),
              '- 상태를 `approved`로 바꾸고 `merge_drafts.py --vault <vault> --live`를 실행하면 병합 초안이 만들어진다. '
              '초안 확인 후 `merge_drafts.py --vault <vault> --accept <cluster_id>`로 `curated/merged/`에 넣는다. '
              '거절하려면 `rejected`로 바꾼다.']
    return '\n'.join(lines) + '\n'


def read_clusters(base):
    """({id: (path, frontmatter)} from cluster md files, {id: row} from clusters.jsonl)."""
    cdir = base / CLUSTERS_REL
    md = {}
    for path in sorted(cdir.glob('*.md')) if cdir.is_dir() else []:
        fm = lp.parse_frontmatter(path.read_text(encoding='utf-8'))
        cid = fm.get('cluster_id')
        if isinstance(cid, str) and cid:
            md[cid] = (path, fm)
    prior = {}
    index = cdir / CLUSTERS_INDEX
    if index.is_file():
        for line in index.read_text(encoding='utf-8').splitlines():
            if line.strip():
                row = json.loads(line)
                prior[row['cluster_id']] = row
    return md, prior


def render_index(records):
    lines = [json.dumps({k: rec.get(k) for k in RECORD_KEYS}, ensure_ascii=False)
             for _, rec in sorted(records.items())]
    return ('\n'.join(lines) + '\n') if lines else ''


def write_index(base, records):
    cdir = base / CLUSTERS_REL
    lp.write_if_changed(cdir / CLUSTERS_INDEX, render_index(records), cdir)


def refresh_index(base):
    """Rewrite clusters.jsonl from the cluster files; rows without a file keep their last status."""
    md, prior = read_clusters(base)
    final = {cid: fm for cid, (_, fm) in md.items()}
    for cid, row in prior.items():
        final.setdefault(cid, row)
    write_index(base, final)


def mark_applied(base, cid):
    """Set a cluster to applied after its merged note was accepted; the file is rewritten, never created."""
    md, _ = read_clusters(base)
    if cid in md:
        path, fm = md[cid]
        if fm.get('status') != lp.STATUS_APPLIED:
            rec = dict(fm, status=lp.STATUS_APPLIED)
            lp.write_if_changed(path, render_cluster(rec), base / CLUSTERS_REL)
    refresh_index(base)


def run_cluster(vault, min_score, top_k, max_group, min_size, dry_run):
    base, records, links = lp.load_vault(vault)
    candidates = lp.build_candidates(records, links, min_score, top_k)
    clusters = build_clusters(candidates, max_group, min_size)
    md, prior = read_clusters(base)
    counts = Counter()
    final, to_write = {}, set()
    for cid, cand in clusters.items():
        if cid in md:
            rec = dict(cand, status=md[cid][1].get('status') or lp.STATUS_PENDING)
            counts['kept'] += 1
        elif prior.get(cid, {}).get('status') in lp.NON_PENDING_STATUSES:
            counts['skipped_settled'] += 1
            continue
        else:
            rec = dict(cand)
            counts['new'] += 1
        final[cid] = rec
        to_write.add(cid)
    for cid, row in prior.items():
        if cid not in final and cid not in md and row.get('status') in lp.NON_PENDING_STATUSES:
            final[cid] = row
    for cid, (_, fm) in md.items():
        final.setdefault(cid, fm)
    if not dry_run:
        cdir = base / CLUSTERS_REL
        for cid in sorted(to_write):
            path = md[cid][0] if cid in md else cdir / (cid + '.md')
            lp.write_if_changed(path, render_cluster(final[cid]), cdir)
        write_index(base, final)
    counts['total'] = len(final)
    return counts


def format_counts(counts, dry_run):
    prefix = '[dry-run] ' if dry_run else ''
    return '{}clusters total={} new={} kept={} skipped_settled={}'.format(
        prefix, counts['total'], counts['new'], counts['kept'], counts['skipped_settled'])


def build_arg_parser():
    parser = argparse.ArgumentParser(
        description='Group generated link notes into topic clusters (no network, no AI calls).')
    parser.add_argument('--vault', required=True, help='Obsidian vault root (must contain LinkCollect/generated/index.jsonl)')
    parser.add_argument('--min-score', type=float, default=lp.DEFAULT_MIN_SCORE, help='Minimum pair score (default %(default)s)')
    parser.add_argument('--top-k', type=int, default=lp.DEFAULT_TOP_K, help='Neighbours per note considered (default %(default)s)')
    parser.add_argument('--max-group', type=int, default=DEFAULT_MAX_GROUP, help='Largest cluster (default %(default)s)')
    parser.add_argument('--min-size', type=int, default=DEFAULT_MIN_SIZE, help='Smallest cluster written (default %(default)s)')
    parser.add_argument('--dry-run', action='store_true', help='Report planned changes without writing')
    return parser


def main(argv=None):
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    if args.top_k < 1:
        parser.error('--top-k must be >= 1')
    if not 2 <= args.min_size <= args.max_group:
        parser.error('need 2 <= --min-size <= --max-group')
    try:
        counts = run_cluster(args.vault, args.min_score, args.top_k, args.max_group, args.min_size, args.dry_run)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        sys.stderr.write('link_clusters error: {}\n'.format(exc))
        return 1
    sys.stdout.write(format_counts(counts, args.dry_run) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
