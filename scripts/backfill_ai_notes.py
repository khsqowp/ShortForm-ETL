#!/usr/bin/env python3
"""Budgeted, resumable AI-note backfill. Defaults to prompt-only dry-run."""
import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ai_notes
import linkcollect_pipeline as pipeline


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--db', default=str(ROOT / 'data' / 'linkcollect.sqlite3'))
    parser.add_argument('--limit', type=int, default=10)
    parser.add_argument('--max-cost', type=float, default=0.10)
    parser.add_argument('--sleep', type=float, default=5.0)
    parser.add_argument('--live', action='store_true')
    args = parser.parse_args()
    if args.limit < 1 or args.max_cost < 0 or args.sleep < 0:
        parser.error('--limit must be positive; --max-cost and --sleep cannot be negative')
    db = sqlite3.connect(('file:{}?mode=ro'.format(Path(args.db).resolve()) if not args.live
                          else str(Path(args.db).resolve())), uri=not args.live, timeout=20)
    db.row_factory = sqlite3.Row
    has_notes = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ai_notes'").fetchone()
    if args.live:
        ai_notes.ensure_schema(db)
    note_join = 'LEFT JOIN ai_notes n ON n.job_id=j.id' if has_notes else ''
    note_filter = "COALESCE(n.status,'')!='done'" if has_notes else '1=1'
    rows = db.execute('''SELECT j.id,j.text,a.title,a.category,a.summary,a.cleaned_content,a.completeness_note,
        a.structure_type,a.location_name,a.location_address,
        COALESCE((SELECT p.category_group FROM place_sources ps JOIN places p ON p.id=ps.place_id
        WHERE ps.job_id=j.id LIMIT 1),'') AS category_group
        FROM jobs j JOIN analyses a ON a.job_id=j.id {note_join}
        WHERE {note_filter} ORDER BY j.created_at LIMIT ?'''.format(
        note_join=note_join, note_filter=note_filter), (args.limit,)).fetchall()
    selected = []
    for row in rows:
        job = dict(row)
        kind = ai_notes.note_kind(job.get('category'), job.get('category_group'), job.get('structure_type'))
        content = ai_notes.source_content(job)
        if kind and ai_notes.should_analyze(content, job.get('completeness_note')):
            selected.append((job, kind, content))
    if len(selected) * ai_notes.COST_PER_REQUEST_ESTIMATE > args.max_cost:
        selected = selected[:int(args.max_cost / ai_notes.COST_PER_REQUEST_ESTIMATE)]
    print('count={} cost_estimate={:.4f}'.format(len(selected), len(selected) * ai_notes.COST_PER_REQUEST_ESTIMATE))
    if not args.live:
        for job, kind, content in selected:
            print('\n--- {} ---\n{}'.format(job['id'], ai_notes.build_prompt(
                kind, job.get('title'), content, job.get('completeness_note'))))
        db.close()
        return
    import linkcollect_app
    config = linkcollect_app.load_env()
    for index, (job, unused_kind, unused_content) in enumerate(selected):
        try:
            ai_notes.generate(db, job, pipeline.api_json, config)
        except Exception as exc:
            print('{} failed: {}'.format(job['id'], type(exc).__name__), file=sys.stderr)
        if index + 1 < len(selected):
            time.sleep(args.sleep)
    db.close()


if __name__ == '__main__':
    main()
