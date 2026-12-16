#!/usr/bin/env python3
"""Read-only view of the knowledge pipeline in one Obsidian vault.

  status  counts per stage: generated, proposals, clusters, drafts, merged (by size band), split drafts
  plan    the same counts plus the next recommended action (the command to run or the folder to review)

Nothing is written, no network, no AI calls. The stages follow the workflow in README.md:
export -> link proposals and clusters -> review -> merge drafts -> accept -> size check -> split drafts -> accept.
Pure stdlib, Python 3.9+ compatible.
"""
import argparse
import sys
from collections import Counter
from pathlib import Path

import knowledge_size as ks
import link_clusters as lc
import link_proposals as lp
import merge_drafts as md
import split_drafts as sd

DRAFTS_REL = md.DRAFTS_REL
SPLIT_REL = sd.SPLIT_REL


def _status_counts(rows):
    return Counter(str(fm.get('status') or '-') for fm in rows)


def _read_fm(path):
    return lp.parse_frontmatter(path.read_text(encoding='utf-8'))


def _split_state(statuses):
    if not statuses:
        return 'empty'
    if all(s == md.DRAFT_APPLIED for s in statuses):
        return 'applied'
    if all(s == md.DRAFT_APPROVED for s in statuses):
        return 'approved'
    if all(s == md.DRAFT_PENDING for s in statuses):
        return 'pending'
    return 'mixed'


def collect(vault, window):
    """Counts for every stage. Raises ValueError when the vault has no LinkCollect/ folder."""
    base = Path(vault).resolve() / 'LinkCollect'
    if not base.is_dir():
        raise ValueError('no LinkCollect/ folder under {}'.format(Path(vault).resolve()))
    index = base / lp.INDEX_REL
    generated = sum(1 for line in index.read_text(encoding='utf-8').splitlines() if line.strip()) if index.is_file() else 0
    proposals = [fm for _, fm in lp.read_proposals(base)[0].values()]
    clusters = [fm for _, fm in lc.read_clusters(base)[0].values()]
    drafts_dir = base / DRAFTS_REL
    drafts = [_read_fm(p) for p in sorted(drafts_dir.glob('*.md'))] if drafts_dir.is_dir() else []
    split_dir = base / SPLIT_REL
    split_states = Counter()
    if split_dir.is_dir():
        for folder in sorted(p for p in split_dir.iterdir() if p.is_dir()):
            split_states[_split_state([_read_fm(p).get('status') for p in sorted(folder.glob('part-*.md'))])] += 1
    bands = Counter(band for _, _, band in ks.scan(base / ks.MERGED_REL, *window))
    return {
        'generated': generated,
        'proposals': _status_counts(proposals),
        'clusters': _status_counts(clusters),
        'drafts': _status_counts(drafts),
        'waiting_for_draft': len(md.approved_without_draft(base)),
        'merged': {name: bands.get(name, 0) for name in ks.BANDS},
        'split': split_states,
    }


def next_action(stages, vault):
    """(message) for the first stage that needs a person or a command, in workflow order."""
    v = str(vault)
    if stages['generated'] == 0:
        return 'run obsidian_export.py to create LinkCollect/generated/ from the archive'
    if not stages['proposals'] and not stages['clusters']:
        return 'run link_proposals.py and link_clusters.py to propose connections and topic groups'
    if stages['proposals'].get('pending'):
        return 'review pending proposals in curated/_inbox/proposals/ (set approved or rejected)'
    if stages['clusters'].get('pending'):
        return 'review pending clusters in curated/_inbox/clusters/ (set approved or rejected)'
    if stages['waiting_for_draft']:
        return 'dry-run then draft: merge_drafts.py --vault {} (add --live to call the provider)'.format(v)
    if stages['drafts'].get(md.DRAFT_PENDING):
        return 'review pending merge drafts in curated/_inbox/merge_drafts/ (set approved to accept)'
    if stages['drafts'].get(md.DRAFT_APPROVED):
        return 'accept an approved draft: merge_drafts.py --vault {} --accept <id>'.format(v)
    if stages['merged']['over']:
        return 'split oversize notes: split_drafts.py --vault {} (dry-run, then --live)'.format(v)
    if stages['split'].get('approved'):
        return 'accept an approved split: split_drafts.py --vault {} --accept <note-name>'.format(v)
    if stages['split'].get('pending') or stages['split'].get('mixed'):
        return 'review split parts in curated/_inbox/split_drafts/ (every part must be approved)'
    return 'nothing pending; re-run obsidian_export.py after new captures'


def format_status(stages):
    def fmt(counter):
        return ' '.join('{}={}'.format(k, v) for k, v in sorted(counter.items())) or '-'
    merged = stages['merged']
    return '\n'.join([
        'generated       {}'.format(stages['generated']),
        'proposals       {}'.format(fmt(stages['proposals'])),
        'clusters        {}'.format(fmt(stages['clusters'])),
        'drafts          {} waiting_for_draft={}'.format(fmt(stages['drafts']), stages['waiting_for_draft']),
        'merged          under={} within={} over={}'.format(merged['under'], merged['within'], merged['over']),
        'split drafts    {}'.format(fmt(stages['split'])),
    ]) + '\n'


def build_arg_parser():
    parser = argparse.ArgumentParser(description='Read-only status and next action for a vault pipeline.')
    parser.add_argument('command', choices=('status', 'plan'))
    parser.add_argument('--vault', required=True, help='Obsidian vault root (contains LinkCollect/)')
    parser.add_argument('--target-min-chars', type=int, default=ks.TARGET_MIN_CHARS, help='Size window lower bound')
    parser.add_argument('--target-max-chars', type=int, default=ks.TARGET_MAX_CHARS, help='Size window upper bound')
    return parser


def main(argv=None):
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    try:
        ks.check_window(args.target_min_chars, args.target_max_chars)
    except ValueError as exc:
        parser.error(str(exc))
    try:
        stages = collect(args.vault, (args.target_min_chars, args.target_max_chars))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        sys.stderr.write('vault_pipeline error: {}\n'.format(exc))
        return 1
    sys.stdout.write(format_status(stages))
    if args.command == 'plan':
        sys.stdout.write('next: ' + next_action(stages, args.vault) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
