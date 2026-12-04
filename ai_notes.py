"""Optional web-grounded notes that never alter archived source content."""
import json
import re
from urllib.parse import urlparse
from datetime import datetime, timezone
from faithfulness_guard import assess_faithfulness
from faithfulness_guard import numeric_tokens

CONTENT_MIN_CHARS = 500
NOTE_MODEL = 'sonar'
NOTE_MAX_TOKENS = 1200
COST_PER_REQUEST_ESTIMATE = 0.01
# 추정 Perplexity Sonar 요금(입력/출력 1M 토큰당 USD); 실제 과금 단가와 다를 수 있음.
INPUT_COST_PER_MILLION_ESTIMATE = 3.0
OUTPUT_COST_PER_MILLION_ESTIMATE = 15.0
LIST_TYPES = ('multi_item_list', 'ranked_table')
TEMPLATES = {
    'development': '기술 또는 도구의 원리, 기능, 장단점, 최근 동향, 실제 사용 시 특징과 대안을 설명하라.',
    'security': '취약점과 기법의 개념, 안전한 재현 흐름(PoC 단계만), 도구의 장단점과 할 수 있는 일, 학습 이유와 선행 지식을 설명하라. 바로 실행 가능한 악용 코드나 공격 절차는 쓰지 말라.',
    'restaurant': '장소가 특정되면 상세 위치, 대표 메뉴, 주차 등 편의와 후기를 종합하라. 극단적 호평·혹평 각 약 10%를 제외한 나머지를 중심으로 판단하고, 협찬·체험단 표기, 반복 문구, 단기 후기 급증 등 바이럴 신호를 확인하라. 확인 근거가 부족하면 반드시 "근거 부족, 추정"이라고 쓰고 사실처럼 단정하지 말라. 충분하면 "후기 근거 충분"이라고 표시하라.',
    'list': '원문 목록의 각 항목을 빠짐없이 개별 설명하고, 원문 순서와 제목을 유지하라.',
    'general': '주제를 설명하고 독립적인 근거와 실용적 맥락을 보강하라.'}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def ensure_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS ai_notes (
        job_id TEXT PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
        kind TEXT NOT NULL, body TEXT NOT NULL DEFAULT '', sources TEXT NOT NULL DEFAULT '[]',
        model TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending'
            CHECK(status IN ('pending','done','failed')),
        error TEXT NOT NULL DEFAULT '', cost_estimate REAL NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL)''')
    columns = {row[1] for row in db.execute('PRAGMA table_info(ai_notes)')}
    for name, definition in (('prompt_tokens', 'INTEGER NOT NULL DEFAULT 0'),
                             ('completion_tokens', 'INTEGER NOT NULL DEFAULT 0'),
                             ('usage', "TEXT NOT NULL DEFAULT '{}'") ):
        if name not in columns:
            db.execute('ALTER TABLE ai_notes ADD COLUMN {} {}'.format(name, definition))


def note_kind(category, category_group, structure_type):
    category = str(category or '').strip().lower()
    if 'investment' in category or '투자' in category:
        return ''
    if category in ('development', 'security'):
        return category
    if category_group == '음식점':
        return 'restaurant'
    if structure_type in LIST_TYPES:
        return 'list'
    return 'general'


def should_analyze(content, completeness_note):
    return len(str(content or '').strip()) < CONTENT_MIN_CHARS or bool(str(completeness_note or '').strip())


def source_content(job):
    content = str(job.get('cleaned_content') or job.get('summary') or job.get('text') or '')
    location = ' · '.join(str(job.get(key) or '').strip() for key in ('location_name', 'location_address')
                           if str(job.get(key) or '').strip())
    return content + ('\n\n저장된 장소 정보: ' + location if location else '')


def build_prompt(kind, title, content, completeness_note=''):
    return ('원문에 있는 사실과 웹 검색으로 보강한 내용을 구분하라. 불확실한 내용에는 "추정"을 표시하라. '
            '출처 URL을 빠짐없이 제공하라. 원문은 수정하거나 재작성하지 말라.\n\n' + TEMPLATES[kind] +
            '\n\n제목: ' + str(title or '') + '\n불완전성 메모: ' + str(completeness_note or '') +
            '\n원문:\n' + str(content or '')[:20000])


def extract_sources(response):
    urls = response.get('citations') or response.get('sources') or []
    if isinstance(urls, list):
        return list(dict.fromkeys(url for url in (
            str(item.get('url') if isinstance(item, dict) else item) for item in urls if item)
            if urlparse(url).scheme == 'https' and urlparse(url).netloc))
    return []


def job_category_group(db, job_id):
    return '음식점' if db.execute('''SELECT 1 FROM place_sources ps JOIN places p ON p.id=ps.place_id
        WHERE ps.job_id=? AND p.category_group='음식점' LIMIT 1''', (job_id,)).fetchone() else ''


def _faithful_note(source, note):
    assessment = assess_faithfulness(source, note)
    source_values, _ = numeric_tokens(source)
    note_values, _ = numeric_tokens(note)
    # The shared guard's numeric-value-change signal is meaningful even when
    # a web-grounded note naturally differs in length and wording.
    if 'numeric-value-change' in assessment['reasons'] and not all(
            value in note_values for value in source_values):
        return False
    remaining = list(note_values)
    for value in source_values:
        if value not in remaining:
            return False
        remaining.remove(value)
    # Proper-name candidates are title-case Latin names and explicit saved places.
    names = set(re.findall(r'\b[A-Z][a-zA-Z0-9]*(?:\s+[A-Z][a-zA-Z0-9]*)*\b', source))
    if '저장된 장소 정보: ' in source:
        location_name = source.split('저장된 장소 정보: ', 1)[1].split(' · ', 1)[0].strip()
        if location_name:
            names.add(location_name)
    return all(name.casefold() in note.casefold() for name in names)


def generate(db, job, api_json, config):
    kind = note_kind(job.get('category'), job.get('category_group'), job.get('structure_type'))
    base_content = job.get('cleaned_content') or job.get('summary') or job.get('text') or ''
    if not kind or not should_analyze(base_content, job.get('completeness_note')):
        return False
    content = source_content(job)
    now = utc_now()
    db.execute('''INSERT INTO ai_notes(job_id,kind,status,error,cost_estimate,created_at,updated_at)
        VALUES(?,?,'pending','',?,?,?) ON CONFLICT(job_id) DO UPDATE SET kind=excluded.kind,
        status='pending',error='',body='',sources='[]',updated_at=excluded.updated_at''',
        (job['id'], kind, COST_PER_REQUEST_ESTIMATE, now, now))
    db.commit()
    try:
        payload = {'model': NOTE_MODEL, 'max_tokens': NOTE_MAX_TOKENS,
                   'messages': [{'role': 'user', 'content': build_prompt(
            kind, job.get('title'), content, job.get('completeness_note'))}], 'temperature': 0.2}
        response = api_json(config, '/chat/completions', payload, timeout=120)
        choices = response.get('choices') or []
        body = str(choices[0]['message']['content']) if choices else ''
        if not body.strip():
            raise ValueError('empty AI note')
        sources = extract_sources(response)
        if not sources:
            db.execute("UPDATE ai_notes SET status='failed',error='no_sources',body='',updated_at=? WHERE job_id=?",
                       (utc_now(), job['id']))
            db.commit()
            return False
        if not _faithful_note(content, body):
            db.execute("UPDATE ai_notes SET status='failed',error='faithfulness',body='',updated_at=? WHERE job_id=?",
                       (utc_now(), job['id']))
            db.commit()
            return False
        usage = response.get('usage') or {}
        prompt_tokens = int(usage.get('prompt_tokens') or 0)
        completion_tokens = int(usage.get('completion_tokens') or 0)
        db.execute("""UPDATE ai_notes SET body=?,sources=?,model=?,status='done',error='',usage=?,
            prompt_tokens=?,completion_tokens=?,cost_estimate=?,updated_at=? WHERE job_id=?""",
                   (body, json.dumps(sources, ensure_ascii=False), NOTE_MODEL,
                    json.dumps(usage, ensure_ascii=False), prompt_tokens, completion_tokens,
                    (prompt_tokens * INPUT_COST_PER_MILLION_ESTIMATE + completion_tokens * OUTPUT_COST_PER_MILLION_ESTIMATE) / 1000000,
                    utc_now(), job['id']))
    except Exception as exc:
        # Persist only exception type to avoid provider responses or credentials in logs/database.
        db.execute("UPDATE ai_notes SET status='failed',error=?,updated_at=? WHERE job_id=?",
                   (type(exc).__name__, utc_now(), job['id']))
        db.commit()
        raise
    db.commit()
    return True
