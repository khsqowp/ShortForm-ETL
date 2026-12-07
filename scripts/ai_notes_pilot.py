#!/usr/bin/env python3
"""Read-only pilot: preview by default; live writes report files only."""
import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ai_notes
import linkcollect_pipeline as pipeline


def private_write(path, text):
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        stream.write(text)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('job_ids', nargs='+')
    parser.add_argument('--db', default=str(ROOT / 'data' / 'linkcollect.sqlite3'))
    parser.add_argument('--limit', type=int, default=10)
    parser.add_argument('--max-cost', type=float, default=0.10)
    parser.add_argument('--sleep', type=float, default=5.0)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--output', default='ai_notes_pilot')
    args = parser.parse_args()
    if args.limit < 1 or len(args.job_ids) > args.limit or args.max_cost < 0 or args.sleep < 0:
        parser.error('invalid limit, cost, sleep, or job count')
    db = sqlite3.connect('file:{}?mode=ro'.format(Path(args.db).resolve()), uri=True)
    db.row_factory = sqlite3.Row
    notes = []
    for job_id in args.job_ids:
        row = db.execute('''SELECT j.id,j.text,a.title,a.category,a.summary,a.cleaned_content,a.completeness_note,
            a.structure_type,a.location_name,a.location_address FROM jobs j LEFT JOIN analyses a ON a.job_id=j.id WHERE j.id=?''',
            (job_id,)).fetchone()
        if row:
            job = dict(row)
            job['category_group'] = ai_notes.job_category_group(db, job_id)
            kind = ai_notes.note_kind(job.get('category'), job.get('category_group'), job.get('structure_type'))
            content = ai_notes.source_content(job)
            if kind and ai_notes.should_analyze(content, job.get('completeness_note')):
                notes.append({'job_id': job_id, 'kind': kind, 'prompt': ai_notes.build_prompt(kind, job.get('title'), content, job.get('completeness_note')), 'sources_dead': [], '_job': job})
    db.close()
    config = {}
    if args.live:
        import linkcollect_app
        config = linkcollect_app.load_env()
        total = 0.0
        for i, item in enumerate(notes):
            result = ai_notes.run_note(config, item['_job'], pipeline.api_json)
            total += result['cost_estimate']
            item.update(result)
            if total > args.max_cost:
                item['budget_exceeded'] = True
                break
            if i + 1 < len(notes):
                import time
                time.sleep(args.sleep)
    for item in notes:
        item.pop('_job', None)
    print(json.dumps({'count': len(notes), 'notes': notes}, ensure_ascii=False, indent=2))
    if args.live:
        output = Path(args.output)
        private_write(output.with_suffix('.json'), json.dumps({'notes': notes}, ensure_ascii=False, indent=2))
        markdown = '\n'.join('## {}\nsources_dead: {}\n{}\n{}'.format(n['job_id'], json.dumps(n.get('sources_dead', [])), n.get('body', ''), '\n'.join('- [{}] {}'.format(i + 1, '(접속 불가)' if i + 1 in n.get('sources_dead', []) else u) for i, u in enumerate(n.get('sources', [])))) for n in notes)
        private_write(output.with_suffix('.md'), markdown)


if __name__ == '__main__':
    main()
