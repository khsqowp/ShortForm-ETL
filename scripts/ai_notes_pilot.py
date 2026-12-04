#!/usr/bin/env python3
"""Read-only pilot: preview prompts by default; --live writes report files only."""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ai_notes
import linkcollect_pipeline as pipeline


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('job_ids', nargs='+')
    parser.add_argument('--db', default=str(ROOT / 'data' / 'linkcollect.sqlite3'))
    parser.add_argument('--limit', type=int, default=10)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--output', default='ai_notes_pilot')
    args = parser.parse_args()
    if args.limit < 1 or len(args.job_ids) > args.limit:
        parser.error('job count exceeds positive --limit')
    db = sqlite3.connect('file:{}?mode=ro'.format(Path(args.db).resolve()), uri=True)
    db.row_factory = sqlite3.Row
    rows = []
    for job_id in args.job_ids:
        row = db.execute('''SELECT j.id,j.text,a.title,a.category,a.summary,a.cleaned_content,a.completeness_note,
            a.structure_type,a.location_name,a.location_address FROM jobs j LEFT JOIN analyses a ON a.job_id=j.id WHERE j.id=?''',
            (job_id,)).fetchone()
        if row:
            rows.append(dict(row))
    db.close()
    category_db = sqlite3.connect('file:{}?mode=ro'.format(Path(args.db).resolve()), uri=True)
    notes = []
    for job in rows:
        job['category_group'] = ai_notes.job_category_group(category_db, job['id'])
        kind = ai_notes.note_kind(job.get('category'), job.get('category_group'), job.get('structure_type'))
        body = ai_notes.source_content(job)
        if kind and ai_notes.should_analyze(body, job.get('completeness_note')):
            notes.append({'job_id': job['id'], 'kind': kind,
                          'prompt': ai_notes.build_prompt(kind, job.get('title'), body, job.get('completeness_note'))})
    category_db.close()
    print(json.dumps({'count': len(notes), 'cost_estimate': len(notes) * ai_notes.COST_PER_REQUEST_ESTIMATE,
                      'notes': notes}, ensure_ascii=False, indent=2))
    if args.live:
        import linkcollect_app
        config = linkcollect_app.load_env()
        output = Path(args.output)
        output.with_suffix('.json').write_text(json.dumps({'notes': notes}, ensure_ascii=False, indent=2), encoding='utf-8')
        markdown = []
        for item in notes:
            result = pipeline.api_json(config, '/chat/completions', {'model': ai_notes.NOTE_MODEL,
                'max_tokens': ai_notes.NOTE_MAX_TOKENS,
                'messages': [{'role': 'user', 'content': item['prompt']}], 'temperature': 0.2}, timeout=120)
            item['status'] = 'failed' if ai_notes.response_truncated(result) else 'done'
            item['error'] = 'truncated' if item['status'] == 'failed' else ''
            item['body'] = '' if item['status'] == 'failed' else (result.get('choices') or [{}])[0].get('message', {}).get('content', '')
            item['sources'] = [] if item['status'] == 'failed' else ai_notes.extract_sources(result)
            item['usage'] = result.get('usage') or {}
            item['cost_estimate'] = (item['usage'].get('prompt_tokens', 0) * ai_notes.INPUT_COST_PER_MILLION_ESTIMATE +
                item['usage'].get('completion_tokens', 0) * ai_notes.OUTPUT_COST_PER_MILLION_ESTIMATE) / 1000000
            markdown.extend(['## ' + item['job_id'], item['body'],
                             '\n'.join('- ' + url for url in item['sources']), ''])
        output.with_suffix('.json').write_text(json.dumps({'notes': notes,
            'cost_estimate': sum(item.get('cost_estimate', 0) for item in notes)}, ensure_ascii=False, indent=2), encoding='utf-8')
        output.with_suffix('.md').write_text('\n'.join(markdown), encoding='utf-8')


if __name__ == '__main__':
    main()
