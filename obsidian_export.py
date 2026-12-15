#!/usr/bin/env python3
"""One-way read-only exporter from LinkCollect SQLite archive to an Obsidian vault.

Pure Python stdlib, Python 3.9+ compatible.
Generated files live strictly under <vault>/LinkCollect/generated/.
User/AI edited files live under <vault>/LinkCollect/curated/ and are never
overwritten or deleted by this tool.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unicodedata
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import ai_notes
import place_groups

VAULT_SUBDIR = 'LinkCollect'
MANIFEST_VERSION = 1
AI_NOTE_HEADER = '## AI 보강 노트 (자동 생성, 원문 아님)'
AI_NOTE_DISCLAIMER = (
    'AI가 웹 검색으로 보강한 참고 노트입니다. 원문이 아니며 일부 부정확할 수 있습니다. '
    '중요한 사실은 출처에서 직접 확인하세요.'
)
EXCERPT_MAX_CHARS = 240
MAX_SLUG_CHARS = 60
MAX_SLUG_BYTES = 120

_WINDOWS_RESERVED = frozenset({
    'CON', 'PRN', 'AUX', 'NUL',
    'COM1', 'COM2', 'COM3', 'COM4', 'COM5', 'COM6', 'COM7', 'COM8', 'COM9',
    'LPT1', 'LPT2', 'LPT3', 'LPT4', 'LPT5', 'LPT6', 'LPT7', 'LPT8', 'LPT9',
})

_CONTROL_CHAR_RE = re.compile(r'[\x00-\x1f\x7f-\x9f]')
_NEWLINE_CHAR_RE = re.compile(r'[\r\n\t\u0085\u2028\u2029]+')
_FORBIDDEN_FILENAME_RE = re.compile(r'[/\\:*?"<>|^#\[\]\s]+')
_SAFE_ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')

CURATED_README_TEXT = """# LinkCollect Curated Area

이 폴더(`curated/`)는 사람과 AI가 자유롭게 노트를 작성·병합·연결하는 공간입니다.

## 폴더 구조

- `LinkCollect/generated/` — `obsidian_export.py`가 SQLite 아카이브에서 단방향으로 생성하는 자동 생성 영역입니다.
  - `generated/links/` — 링크(job) 1건당 1개 노트 (파일명은 `jobs.id` 기반 안정 ID)
  - `generated/hubs/` — 카테고리(`category-*.md`) 및 태그(`tag-*.md`) 허브 노트
  - `generated/places/` — 장소 집계 노트
  - `generated/index.jsonl` — 임베딩·AI 병합 파이프라인 입력용 메타데이터 인덱스
  - `generated/_orphaned/` — DB에서 사라진 링크·허브·장소 노트가 삭제 대신 이동되는 보관 폴더
- `LinkCollect/curated/` — 이 도구가 최초 1회 초기화한 뒤 절대 수정하거나 삭제하지 않는 영역입니다.
  - `curated/_inbox/` — `generated/` 파일을 외부에서 직접 수정한 경우, 덮어쓰기 대신 새 내보내기 사본(`conflict-*.md`)이 보관됩니다.
  - `curated/merges/` — 여러 링크 노트를 종합·병합한 영구 노트를 작성하는 공간입니다.

## 사용 팁

- 자동 생성 노트를 직접 수정하기보다 `curated/merges/`에서 `[[links/...]]` 위키링크로 연결해 확장하는 방식을 권장합니다.
- 만약 `generated/` 아래 파일을 직접 수정했더라도 재실행 시 덮어쓰지 않고 `curated/_inbox/`에 충돌 사본을 남깁니다.
"""


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def compact_utc_stamp(iso_timestamp=None):
    if iso_timestamp:
        try:
            dt = datetime.fromisoformat(iso_timestamp)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        except ValueError:
            pass
    return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_text(text):
    return sha256_bytes(text.encode('utf-8'))


def sanitize_yaml_scalar(text):
    """Strip newlines and control characters for single-line YAML scalars without altering URLs/IDs."""
    value = unicodedata.normalize('NFC', str(text or ''))
    value = _NEWLINE_CHAR_RE.sub(' ', value)
    value = _CONTROL_CHAR_RE.sub('', value)
    return value.strip()


def sanitize_inline(text, max_len=None):
    """Sanitize metadata text for safe single-line YAML and Markdown usage."""
    value = sanitize_yaml_scalar(text)
    while '[[' in value:
        value = value.replace('[[', '[')
    while ']]' in value:
        value = value.replace(']]', ']')
    value = re.sub(r'-{3,}', '--', value)
    value = re.sub(r'\s+', ' ', value).strip()
    if max_len is not None and len(value) > max_len:
        value = value[:max_len].rstrip()
    return value


def sanitize_wikilink_alias(text):
    """Sanitize display alias used inside [[target|alias]]."""
    value = sanitize_inline(text, max_len=160)
    value = value.replace('|', ' - ').replace('[', '(').replace(']', ')')
    return re.sub(r'\s+', ' ', value).strip()


def sanitize_multiline(text):
    """Normalize line endings and strip dangerous control characters while keeping text."""
    value = unicodedata.normalize('NFC', str(text or ''))
    value = value.replace('\r\n', '\n').replace('\r', '\n')
    value = value.replace('\u2028', '\n').replace('\u2029', '\n').replace('\u0085', '\n')
    # Strip C0/C1 control chars except newline and tab.
    value = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]', '', value)
    return value.strip()


def safe_http_url(url):
    """Allow only syntactically valid http(s) URLs with no whitespace or control chars."""
    text = str(url or '').strip()
    if not text:
        return ''
    if _CONTROL_CHAR_RE.search(text) or re.search(r'\s', text):
        return ''
    if '<' in text or '>' in text:
        return ''
    try:
        parsed = urllib.parse.urlsplit(text)
    except ValueError:
        return ''
    if parsed.scheme.lower() not in ('http', 'https') or not parsed.netloc:
        return ''
    return text


def markdown_link_target(url):
    """Escape parentheses so a safe http(s) URL cannot break Markdown link syntax."""
    safe = safe_http_url(url)
    if not safe:
        return ''
    return safe.replace('(', '%28').replace(')', '%29')


def _truncate_utf8(text, max_chars, max_bytes):
    trimmed = text[:max_chars]
    while len(trimmed.encode('utf-8')) > max_bytes and trimmed:
        trimmed = trimmed[:-1]
    return trimmed.rstrip('-.')


def safe_stable_id(raw_id):
    """Convert jobs.id into a deterministic, path-safe filename stem."""
    raw = str(raw_id or '')
    if _SAFE_ID_RE.match(raw) and raw.upper() not in _WINDOWS_RESERVED:
        return raw
    cleaned = re.sub(r'[^A-Za-z0-9_-]+', '-', raw)
    cleaned = re.sub(r'-{2,}', '-', cleaned).strip('-_')
    if cleaned.upper() in _WINDOWS_RESERVED:
        cleaned = ''
    digest = sha256_text(raw)[:12]
    prefix = cleaned[:36].rstrip('-_')
    if prefix:
        return '{}-{}'.format(prefix, digest)
    return 'job-{}'.format(digest)


def safe_slug(text, fallback='item', max_chars=MAX_SLUG_CHARS):
    """Create a filesystem- and Obsidian-safe slug preserving Unicode words."""
    raw = unicodedata.normalize('NFC', str(text or ''))
    raw = _CONTROL_CHAR_RE.sub('', raw)
    # Lowercase ASCII letters only; keep Hangul and other scripts readable.
    lowered = ''.join(ch.lower() if 'A' <= ch <= 'Z' else ch for ch in raw)
    slug = _FORBIDDEN_FILENAME_RE.sub('-', lowered)
    slug = re.sub(r'\.{2,}', '-', slug)
    slug = re.sub(r'-{2,}', '-', slug).strip('-.')
    slug = _truncate_utf8(slug, max_chars, MAX_SLUG_BYTES)
    if not slug or slug in ('.', '..') or slug.upper() in _WINDOWS_RESERVED:
        return '{}-{}'.format(fallback, sha256_text(str(text or ''))[:8])
    return slug


def yaml_quote(value):
    """Serialize any string as a guaranteed single-line YAML 1.2 double-quoted scalar."""
    cleaned = sanitize_yaml_scalar(value)
    return json.dumps(cleaned, ensure_ascii=False)


def serialize_frontmatter(fields):
    """Serialize ordered (key, value) pairs into injection-safe YAML frontmatter."""
    lines = ['---']
    for key, value in fields:
        if not re.fullmatch(r'[A-Za-z0-9_]+', str(key)):
            raise ValueError('Invalid YAML frontmatter key: {}'.format(key))
        if value is None:
            lines.append('{}: null'.format(key))
        elif isinstance(value, bool):
            lines.append('{}: {}'.format(key, 'true' if value else 'false'))
        elif isinstance(value, (int, float)):
            lines.append('{}: {}'.format(key, value))
        elif isinstance(value, (list, tuple)):
            if not value:
                lines.append('{}: []'.format(key))
            else:
                lines.append('{}:'.format(key))
                for item in value:
                    lines.append('  - {}'.format(yaml_quote(item)))
        else:
            lines.append('{}: {}'.format(key, yaml_quote(value)))
    lines.append('---')
    return '\n'.join(lines)


def ensure_within(root_dir, target_path):
    """Verify target_path resolves strictly inside root_dir."""
    root_resolved = Path(root_dir).resolve()
    target_resolved = Path(target_path).resolve()
    try:
        target_resolved.relative_to(root_resolved)
    except ValueError:
        raise ValueError('Refusing path outside vault root: {}'.format(target_path))
    return target_resolved


def atomic_write_text(path, content, root_dir):
    """Atomically write UTF-8 text inside root_dir."""
    target = ensure_within(root_dir, path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix='.lc_tmp_', dir=str(target.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as handle:
            handle.write(content)
        os.replace(tmp_name, str(target))
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def open_db_readonly(db_path):
    """Open SQLite DB strictly in read-only mode (no writes, no creation)."""
    resolved = Path(db_path).resolve()
    if not resolved.is_file():
        raise FileNotFoundError('SQLite database not found: {}'.format(db_path))
    uri = resolved.as_uri() + '?mode=ro'
    conn = sqlite3.connect(uri, uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA query_only = ON')
    return conn


def _table_set(db):
    return {
        row[0]
        for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }


def _column_set(db, table_name):
    return {
        row[1]
        for row in db.execute('PRAGMA table_info({})'.format(table_name)).fetchall()
    }


def _col_expr(alias, columns, column_name, default_sql="''"):
    if column_name in columns:
        return 'COALESCE({}.{}, {})'.format(alias, column_name, default_sql)
    return default_sql


def _parse_json_list(raw):
    if isinstance(raw, list):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return []
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return parsed if isinstance(parsed, list) else []


def is_investment_category(category, knowledge_category='', place_groups_list=()):
    """Match ai_notes.py investment detection across category and category_group."""
    candidates = [category, knowledge_category] + list(place_groups_list or ())
    for item in candidates:
        normalized = str(item or '').strip().lower()
        if 'investment' in normalized or '투자' in normalized:
            return True
    return False


def _dedupe_inline_list(values):
    result = []
    seen = set()
    for value in values:
        cleaned = sanitize_inline(value)
        if not cleaned:
            continue
        key = cleaned.casefold()
        if key not in seen:
            seen.add(key)
            result.append(cleaned)
    return result


def _demote_markdown_headings(text):
    """Demote H1/H2 headings inside AI note body so they nest under the fixed H2 header."""
    output = []
    in_fence = False
    for line in text.split('\n'):
        stripped = line.lstrip()
        if stripped.startswith('```') or stripped.startswith('~~~'):
            in_fence = not in_fence
            output.append(line)
            continue
        if not in_fence:
            match = re.match(r'^(#{1,2})(\s+.+)$', line)
            if match:
                output.append('###' + match.group(2))
                continue
        output.append(line)
    return '\n'.join(output)


def _ai_note_excerpt(body):
    cleaned = sanitize_multiline(body)
    if not cleaned:
        return ''
    plain_lines = []
    for line in cleaned.split('\n'):
        line = re.sub(r'^#{1,6}\s*', '', line.strip())
        line = re.sub(r'^[-*+]\s*', '', line)
        if line:
            plain_lines.append(line)
    joined = re.sub(r'\s+', ' ', ' '.join(plain_lines)).strip()
    if len(joined) > EXCERPT_MAX_CHARS:
        return joined[:EXCERPT_MAX_CHARS - 3].rstrip() + '...'
    return joined


def load_archive_data(db, include_investment=False, only_job=None):
    """Read jobs, analyses, knowledge_items, places, tags, and ai_notes from DB (read-only)."""
    tables = _table_set(db)
    if 'jobs' not in tables:
        raise RuntimeError('Database does not contain a jobs table')

    job_cols = _column_set(db, 'jobs')
    has_analyses = 'analyses' in tables
    analysis_cols = _column_set(db, 'analyses') if has_analyses else set()

    select_parts = [
        'j.id AS id',
        "{} AS source".format(_col_expr('j', job_cols, 'source')),
        "{} AS url".format(_col_expr('j', job_cols, 'url')),
        "{} AS text".format(_col_expr('j', job_cols, 'text')),
        "{} AS status".format(_col_expr('j', job_cols, 'status', "'received'")),
        "{} AS created_at".format(_col_expr('j', job_cols, 'created_at')),
        "{} AS job_analysis".format(_col_expr('j', job_cols, 'analysis')),
        "{} AS job_tags_json".format(_col_expr('j', job_cols, 'tags', "'[]'")),
        "{} AS source_title".format(_col_expr('j', job_cols, 'source_title')),
        "{} AS extracted_caption".format(_col_expr('j', job_cols, 'extracted_caption')),
    ]
    if has_analyses:
        select_parts.extend([
            "{} AS analysis_title".format(_col_expr('a', analysis_cols, 'title')),
            "{} AS analysis_category".format(_col_expr('a', analysis_cols, 'category')),
            "{} AS analysis_summary".format(_col_expr('a', analysis_cols, 'summary')),
            "{} AS cleaned_content".format(_col_expr('a', analysis_cols, 'cleaned_content')),
            "{} AS location_name".format(_col_expr('a', analysis_cols, 'location_name')),
            "{} AS location_address".format(_col_expr('a', analysis_cols, 'location_address')),
            "{} AS analysis_status".format(_col_expr('a', analysis_cols, 'status')),
            "{} AS structure_type".format(_col_expr('a', analysis_cols, 'structure_type')),
        ])
        from_sql = 'FROM jobs j LEFT JOIN analyses a ON a.job_id = j.id'
    else:
        select_parts.extend([
            "'' AS analysis_title",
            "'' AS analysis_category",
            "'' AS analysis_summary",
            "'' AS cleaned_content",
            "'' AS location_name",
            "'' AS location_address",
            "'' AS analysis_status",
            "'' AS structure_type",
        ])
        from_sql = 'FROM jobs j'

    params = []
    where_sql = ''
    if only_job is not None:
        where_sql = ' WHERE j.id = ?'
        params.append(only_job)

    sql = 'SELECT {} {}{} ORDER BY j.created_at DESC, j.id ASC'.format(
        ', '.join(select_parts), from_sql, where_sql
    )
    job_rows = db.execute(sql, params).fetchall()

    # Knowledge metadata by job_id
    knowledge_by_job = {}
    if 'knowledge_sources' in tables and 'knowledge_items' in tables:
        k_cols = _column_set(db, 'knowledge_items')
        k_sql = (
            "SELECT ks.job_id, {title} AS title, {category} AS category, "
            "{summary} AS summary, {content} AS content, {tags} AS tags "
            "FROM knowledge_sources ks JOIN knowledge_items k ON k.id = ks.knowledge_id"
        ).format(
            title=_col_expr('k', k_cols, 'title'),
            category=_col_expr('k', k_cols, 'category'),
            summary=_col_expr('k', k_cols, 'summary'),
            content=_col_expr('k', k_cols, 'content'),
            tags=_col_expr('k', k_cols, 'tags'),
        )
        for row in db.execute(k_sql).fetchall():
            knowledge_by_job[row['job_id']] = dict(row)

    # Tags by job_id
    tags_by_job = {}
    if 'job_tags' in tables and 'tags' in tables:
        tag_rows = db.execute(
            'SELECT jt.job_id, t.name FROM job_tags jt JOIN tags t ON t.id = jt.tag_id '
            'ORDER BY t.name ASC'
        ).fetchall()
        for row in tag_rows:
            tags_by_job.setdefault(row['job_id'], []).append(row['name'])

    # Places by job_id
    places_by_job = {}
    places_by_id = {}
    if 'place_sources' in tables and 'places' in tables:
        p_cols = _column_set(db, 'places')
        p_sql = (
            "SELECT ps.job_id, p.id AS id, {name} AS name, {address} AS address, "
            "{category} AS category, {category_group} AS category_group, "
            "{keywords} AS keywords, {lat} AS latitude, {lon} AS longitude, "
            "{map_url} AS naver_map_url, {sido} AS region_sido, {sigungu} AS region_sigungu "
            "FROM place_sources ps JOIN places p ON p.id = ps.place_id "
            "ORDER BY p.name ASC, p.id ASC"
        ).format(
            name=_col_expr('p', p_cols, 'name'),
            address=_col_expr('p', p_cols, 'address'),
            category=_col_expr('p', p_cols, 'category'),
            category_group=_col_expr('p', p_cols, 'category_group'),
            keywords=_col_expr('p', p_cols, 'keywords', "'[]'"),
            lat='p.latitude' if 'latitude' in p_cols else 'NULL',
            lon='p.longitude' if 'longitude' in p_cols else 'NULL',
            map_url=_col_expr('p', p_cols, 'naver_map_url'),
            sido=_col_expr('p', p_cols, 'region_sido'),
            sigungu=_col_expr('p', p_cols, 'region_sigungu'),
        )
        for row in db.execute(p_sql).fetchall():
            place_id = str(row['id'])
            if place_id not in places_by_id:
                raw_name = sanitize_inline(row['name']) or place_id
                raw_category = sanitize_inline(row['category'])
                raw_group = sanitize_inline(row['category_group'])
                if not raw_group:
                    raw_group = place_groups.classify_group(raw_name, raw_category)
                raw_keywords = _dedupe_inline_list(
                    [k for k in _parse_json_list(row['keywords']) if isinstance(k, str)]
                )
                lat = row['latitude']
                lon = row['longitude']
                if isinstance(lat, bool) or not isinstance(lat, (int, float)):
                    lat = None
                if isinstance(lon, bool) or not isinstance(lon, (int, float)):
                    lon = None
                places_by_id[place_id] = {
                    'id': place_id,
                    'name': raw_name,
                    'address': sanitize_inline(row['address']),
                    'category': raw_category,
                    'category_group': raw_group,
                    'keywords': raw_keywords,
                    'latitude': lat,
                    'longitude': lon,
                    'naver_map_url': safe_http_url(row['naver_map_url']),
                    'region_sido': sanitize_inline(row['region_sido']),
                    'region_sigungu': sanitize_inline(row['region_sigungu']),
                }
            places_by_job.setdefault(row['job_id'], []).append(place_id)

    # AI notes by job_id
    ai_notes_by_job = {}
    if 'ai_notes' in tables:
        n_cols = _column_set(db, 'ai_notes')
        n_sql = (
            "SELECT job_id, {kind} AS kind, {body} AS body, {sources} AS sources, "
            "{sources_dead} AS sources_dead, {status} AS status, {model} AS model "
            "FROM ai_notes"
        ).format(
            kind=_col_expr('ai_notes', n_cols, 'kind'),
            body=_col_expr('ai_notes', n_cols, 'body'),
            sources=_col_expr('ai_notes', n_cols, 'sources', "'[]'"),
            sources_dead=_col_expr('ai_notes', n_cols, 'sources_dead', "'[]'"),
            status=_col_expr('ai_notes', n_cols, 'status', "'pending'"),
            model=_col_expr('ai_notes', n_cols, 'model'),
        )
        for row in db.execute(n_sql).fetchall():
            ai_notes_by_job[row['job_id']] = dict(row)

    exported_jobs = []
    excluded_investment = 0

    for row in job_rows:
        job_id = str(row['id'])
        knowledge = knowledge_by_job.get(job_id) or {}
        linked_place_ids = places_by_job.get(job_id, [])
        linked_places = [places_by_id[pid] for pid in linked_place_ids if pid in places_by_id]

        raw_category = sanitize_inline(row['analysis_category'])
        k_category = sanitize_inline(knowledge.get('category'))
        place_group_values = [p['category_group'] for p in linked_places]

        if not include_investment and is_investment_category(
            raw_category, k_category, place_group_values
        ):
            excluded_investment += 1
            continue

        category = raw_category
        if not category or category.lower() == 'unknown':
            category = k_category or category or 'other'

        title_candidates = [
            sanitize_inline(row['analysis_title']),
            sanitize_inline(knowledge.get('title')),
            sanitize_inline(row['source_title']),
        ]
        title = next((t for t in title_candidates if t and t != '제목 없음'), '')
        if not title:
            title = next((t for t in title_candidates if t), '') or job_id
        aliases = _dedupe_inline_list([title] + [t for t in title_candidates if t and t != '제목 없음'])

        # Combine tags from job_tags, jobs.tags JSON, and knowledge_items.tags
        raw_tag_list = list(tags_by_job.get(job_id, []))
        for t in _parse_json_list(row['job_tags_json']):
            if isinstance(t, str):
                raw_tag_list.append(t)
        k_tags_str = str(knowledge.get('tags') or '')
        if k_tags_str:
            raw_tag_list.extend(part.strip() for part in k_tags_str.split(','))
        tags = _dedupe_inline_list(raw_tag_list)

        summary = sanitize_multiline(
            row['analysis_summary'] or knowledge.get('summary') or row['job_analysis']
        )
        cleaned_content = sanitize_multiline(
            row['cleaned_content'] or knowledge.get('content') or row['extracted_caption'] or row['text']
        )

        # Keywords from linked places
        place_keywords = _dedupe_inline_list(
            [kw for p in linked_places for kw in p['keywords']]
        )

        # Evaluate AI note eligibility using ai_notes.ENABLED_NOTE_KINDS
        raw_note = ai_notes_by_job.get(job_id)
        ai_note_status = 'none'
        ai_note_kind = ''
        ai_note_body = ''
        ai_note_sources = []
        ai_note_sources_dead = []
        if raw_note and str(raw_note.get('status') or '') == 'done':
            note_kind = sanitize_inline(raw_note.get('kind'))
            note_body = sanitize_multiline(raw_note.get('body'))
            if note_kind in ai_notes.ENABLED_NOTE_KINDS and note_body:
                ai_note_status = 'done'
                ai_note_kind = note_kind
                ai_note_body = note_body
                raw_sources = _parse_json_list(raw_note.get('sources'))
                ai_note_sources = [str(item or '').strip() for item in raw_sources]
                raw_dead = _parse_json_list(raw_note.get('sources_dead'))
                ai_note_sources_dead = sorted({
                    int(item) for item in raw_dead
                    if isinstance(item, int) and not isinstance(item, bool) and item > 0
                })

        stable_id = safe_stable_id(job_id)
        safe_url = safe_http_url(row['url'])
        loc_name = sanitize_inline(row['location_name'])
        loc_addr = sanitize_inline(row['location_address'])

        place_names = _dedupe_inline_list(
            [p['name'] for p in linked_places] + ([loc_name] if not linked_places and loc_name else [])
        )

        canonical_payload = {
            'id': job_id,
            'stable_id': stable_id,
            'title': title,
            'aliases': aliases,
            'url': safe_url,
            'source': sanitize_inline(row['source']),
            'category': category,
            'tags': tags,
            'places': [
                {
                    'id': p['id'],
                    'name': p['name'],
                    'address': p['address'],
                    'category_group': p['category_group'],
                    'keywords': p['keywords'],
                    'latitude': p['latitude'],
                    'longitude': p['longitude'],
                    'naver_map_url': p['naver_map_url'],
                }
                for p in linked_places
            ],
            'location_name': loc_name,
            'location_address': loc_addr,
            'created_at': sanitize_inline(row['created_at']),
            'status': sanitize_inline(row['status']),
            'summary': summary,
            'cleaned_content': cleaned_content,
            'keywords': place_keywords,
            'ai_note': ai_note_status,
            'ai_note_kind': ai_note_kind,
            'ai_note_body': ai_note_body,
            'ai_note_sources': ai_note_sources,
            'ai_note_sources_dead': ai_note_sources_dead,
        }
        content_sha256 = sha256_text(
            json.dumps(canonical_payload, ensure_ascii=False, sort_keys=True)
        )

        exported_jobs.append({
            'id': job_id,
            'stable_id': stable_id,
            'title': title,
            'aliases': aliases,
            'url': safe_url,
            'source': sanitize_inline(row['source']),
            'category': category,
            'tags': tags,
            'places': linked_places,
            'place_names': place_names,
            'location_name': loc_name,
            'location_address': loc_addr,
            'created_at': sanitize_inline(row['created_at']),
            'status': sanitize_inline(row['status']),
            'summary': summary,
            'cleaned_content': cleaned_content,
            'keywords': place_keywords,
            'ai_note_status': ai_note_status,
            'ai_note_kind': ai_note_kind,
            'ai_note_body': ai_note_body,
            'ai_note_sources': ai_note_sources,
            'ai_note_sources_dead': ai_note_sources_dead,
            'ai_note_excerpt': _ai_note_excerpt(ai_note_body) if ai_note_status == 'done' else '',
            'content_sha256': content_sha256,
        })

    # Disambiguate stable_id if two distinct job IDs collide case-insensitively
    id_counts = {}
    for job in exported_jobs:
        key = job['stable_id'].casefold()
        id_counts[key] = id_counts.get(key, 0) + 1
    for job in exported_jobs:
        if id_counts[job['stable_id'].casefold()] > 1:
            job['stable_id'] = '{}-{}'.format(job['stable_id'][:48], sha256_text(job['id'])[:8])

    return {
        'jobs': exported_jobs,
        'excluded_investment': excluded_investment,
        'found_total': len(job_rows),
    }


def build_slug_maps(jobs):
    """Build collision-safe filename slugs for categories, tags, and places."""
    # Categories
    cat_labels = sorted({job['category'] for job in jobs if job['category']})
    cat_base = {label: safe_slug(label, fallback='cat') for label in cat_labels}
    cat_counts = {}
    for slug in cat_base.values():
        key = slug.casefold()
        cat_counts[key] = cat_counts.get(key, 0) + 1
    category_slugs = {}
    for label in cat_labels:
        base = cat_base[label]
        if cat_counts[base.casefold()] > 1:
            category_slugs[label] = '{}-{}'.format(base, sha256_text(label)[:8])
        else:
            category_slugs[label] = base

    # Tags
    tag_labels = sorted({tag for job in jobs for tag in job['tags']})
    tag_base = {label: safe_slug(label, fallback='tag') for label in tag_labels}
    tag_counts = {}
    for slug in tag_base.values():
        key = slug.casefold()
        tag_counts[key] = tag_counts.get(key, 0) + 1
    tag_slugs = {}
    for label in tag_labels:
        base = tag_base[label]
        if tag_counts[base.casefold()] > 1:
            tag_slugs[label] = '{}-{}'.format(base, sha256_text(label)[:8])
        else:
            tag_slugs[label] = base

    # Places (append place id suffix on name/slug collision)
    places_map = {}
    for job in jobs:
        for place in job['places']:
            places_map[place['id']] = place
    place_base = {}
    place_counts = {}
    for place_id, place in sorted(places_map.items()):
        base = safe_slug(place['name'], fallback='place-{}'.format(safe_stable_id(place_id)))
        place_base[place_id] = base
        key = base.casefold()
        place_counts[key] = place_counts.get(key, 0) + 1
    place_slugs = {}
    for place_id in sorted(places_map.keys()):
        base = place_base[place_id]
        if place_counts[base.casefold()] > 1:
            place_slugs[place_id] = '{}-{}'.format(base, safe_stable_id(place_id))
        else:
            place_slugs[place_id] = base

    return category_slugs, tag_slugs, place_slugs, places_map


def render_link_note(job, exported_at, category_slugs, tag_slugs, place_slugs):
    """Render a single link note with safe YAML frontmatter and Markdown body."""
    frontmatter = serialize_frontmatter([
        ('id', job['id']),
        ('title', job['title']),
        ('aliases', job['aliases']),
        ('url', job['url']),
        ('source', job['source']),
        ('category', job['category']),
        ('tags', job['tags']),
        ('places', job['place_names']),
        ('created', job['created_at']),
        ('exported', exported_at),
        ('content_sha256', job['content_sha256']),
        ('ai_note', job['ai_note_status']),
        ('ai_note_kind', job['ai_note_kind']),
        ('type', 'link'),
        ('status', job['status']),
    ])

    lines = [frontmatter, '', '# {}'.format(job['title']), '']

    if job['url']:
        link_target = markdown_link_target(job['url'])
        lines.append('- 원문 링크: [{}]({})'.format(job['url'], link_target))
    meta_bits = []
    if job['source']:
        meta_bits.append('출처: {}'.format(job['source']))
    if job['status']:
        meta_bits.append('상태: {}'.format(job['status']))
    if job['created_at']:
        meta_bits.append('수집: {}'.format(job['created_at']))
    if meta_bits:
        lines.append('- ' + ' | '.join(meta_bits))

    hub_links = []
    cat_slug = category_slugs.get(job['category'])
    if cat_slug:
        hub_links.append('[[hubs/category-{}]]'.format(cat_slug))
    for tag in job['tags']:
        t_slug = tag_slugs.get(tag)
        if t_slug:
            hub_links.append('[[hubs/tag-{}]]'.format(t_slug))
    if hub_links:
        lines.append('- 허브: ' + ' · '.join(hub_links))

    if job['summary']:
        lines.extend(['', '## 요약', '', job['summary']])

    if job['cleaned_content']:
        lines.extend(['', '## 정제 본문', '', job['cleaned_content']])

    if job['places'] or job['location_name']:
        lines.extend(['', '## 장소', ''])
        if job['places']:
            for place in job['places']:
                p_slug = place_slugs.get(place['id'])
                label = sanitize_wikilink_alias(place['name'])
                entry = '- [[places/{}|{}]]'.format(p_slug, label) if p_slug else '- {}'.format(place['name'])
                details = []
                if place['category_group']:
                    details.append(place['category_group'])
                if place['address']:
                    details.append(place['address'])
                if details:
                    entry += ' ({})'.format(' · '.join(details))
                lines.append(entry)
        elif job['location_name']:
            loc = job['location_name']
            if job['location_address']:
                loc += ' ({})'.format(job['location_address'])
            lines.append('- {}'.format(loc))

    keywords_display = job['keywords'] if job['keywords'] else job['tags']
    if keywords_display:
        lines.extend(['', '## 키워드', '', ', '.join(keywords_display)])

    if job['ai_note_status'] == 'done':
        lines.extend([
            '',
            '---',
            '',
            AI_NOTE_HEADER,
            '',
            '> {}'.format(AI_NOTE_DISCLAIMER),
            '',
            _demote_markdown_headings(job['ai_note_body']),
        ])
        if job['ai_note_sources']:
            dead_set = set(job['ai_note_sources_dead'])
            lines.extend(['', '### 출처', ''])
            for idx, raw_src in enumerate(job['ai_note_sources'], 1):
                if idx in dead_set:
                    lines.append('- [{}] (접속 불가)'.format(idx))
                else:
                    safe_src = safe_http_url(raw_src)
                    if safe_src:
                        lines.append('- [{}] {}'.format(idx, safe_src))
                    else:
                        lines.append('- [{}] (유효하지 않은 출처)'.format(idx))

    return '\n'.join(lines).rstrip() + '\n'


def render_hub_note(hub_kind, label, linked_jobs):
    """Render a category or tag hub note."""
    frontmatter = serialize_frontmatter([
        ('type', 'hub'),
        ('hub_kind', hub_kind),
        ('name', label),
        ('count', len(linked_jobs)),
    ])
    heading_prefix = '카테고리' if hub_kind == 'category' else '태그'
    lines = [frontmatter, '', '# {}: {}'.format(heading_prefix, label), '']
    for job in linked_jobs:
        alias = sanitize_wikilink_alias(job['title'])
        date_part = job['created_at'][:10] if job['created_at'] else ''
        suffix = ' ({})'.format(date_part) if date_part else ''
        lines.append('- [[links/{}|{}]]{}'.format(job['stable_id'], alias, suffix))
    return '\n'.join(lines).rstrip() + '\n'


def render_place_note(place, linked_jobs):
    """Render a place aggregation note with address, coords, map URL, and linked jobs."""
    frontmatter = serialize_frontmatter([
        ('type', 'place'),
        ('id', place['id']),
        ('name', place['name']),
        ('address', place['address']),
        ('category', place['category']),
        ('category_group', place['category_group']),
        ('region_sido', place['region_sido']),
        ('region_sigungu', place['region_sigungu']),
        ('keywords', place['keywords']),
        ('latitude', place['latitude']),
        ('longitude', place['longitude']),
        ('map_url', place['naver_map_url']),
        ('count', len(linked_jobs)),
    ])
    lines = [frontmatter, '', '# {}'.format(place['name']), '']
    if place['category_group'] or place['category']:
        parts = [p for p in (place['category_group'], place['category']) if p]
        lines.append('- 분류: {}'.format(' / '.join(parts)))
    if place['address']:
        lines.append('- 주소: {}'.format(place['address']))
    if place['latitude'] is not None and place['longitude'] is not None:
        lines.append('- 좌표: {}, {}'.format(place['latitude'], place['longitude']))
    if place['naver_map_url']:
        target = markdown_link_target(place['naver_map_url'])
        lines.append('- 지도: [네이버 지도]({})'.format(target))
    if place['keywords']:
        lines.append('- 키워드: {}'.format(', '.join(place['keywords'])))

    lines.extend(['', '## 관련 링크', ''])
    for job in linked_jobs:
        alias = sanitize_wikilink_alias(job['title'])
        date_part = job['created_at'][:10] if job['created_at'] else ''
        suffix = ' ({})'.format(date_part) if date_part else ''
        lines.append('- [[links/{}|{}]]{}'.format(job['stable_id'], alias, suffix))
    return '\n'.join(lines).rstrip() + '\n'


def render_index_jsonl(jobs):
    """Render generated/index.jsonl (one JSON object per exported link)."""
    lines = []
    for job in jobs:
        record = {
            'id': job['id'],
            'title': job['title'],
            'url': job['url'],
            'category': job['category'],
            'tags': job['tags'],
            'places': job['place_names'],
            'created_at': job['created_at'],
            'summary': job['summary'],
            'ai_note_status': job['ai_note_status'],
            'ai_note_excerpt': job['ai_note_excerpt'],
            'content_sha256': job['content_sha256'],
        }
        lines.append(json.dumps(record, ensure_ascii=False))
    return ('\n'.join(lines) + '\n') if lines else ''


def load_manifest(manifest_path):
    if not manifest_path.is_file():
        return {
            'version': MANIFEST_VERSION,
            'last_run_at': '',
            'curated_initialized': False,
            'files': {},
            'jobs': {},
        }
    try:
        data = json.loads(manifest_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {
            'version': MANIFEST_VERSION,
            'last_run_at': '',
            'curated_initialized': False,
            'files': {},
            'jobs': {},
        }
    if not isinstance(data, dict):
        data = {}
    return {
        'version': MANIFEST_VERSION,
        'last_run_at': str(data.get('last_run_at') or ''),
        'curated_initialized': bool(data.get('curated_initialized', False)),
        'files': data.get('files') if isinstance(data.get('files'), dict) else {},
        'jobs': data.get('jobs') if isinstance(data.get('jobs'), dict) else {},
    }


def _unique_dest_path(directory, stem, ext):
    candidate = directory / '{}{}'.format(stem, ext)
    if not candidate.exists():
        return candidate
    counter = 1
    while True:
        candidate = directory / '{}-{}{}'.format(stem, counter, ext)
        if not candidate.exists():
            return candidate
        counter += 1


def export_vault(db_path, vault_dir, include_investment=False, dry_run=False, only_job=None):
    """Export LinkCollect SQLite archive to <vault_dir>/LinkCollect/ (one-way)."""
    run_ts = utc_now()
    run_stamp = compact_utc_stamp(run_ts)

    base_dir = Path(vault_dir).resolve() / VAULT_SUBDIR
    generated_dir = base_dir / 'generated'
    curated_dir = base_dir / 'curated'
    inbox_dir = curated_dir / '_inbox'
    merges_dir = curated_dir / 'merges'
    orphaned_dir = generated_dir / '_orphaned'
    manifest_path = base_dir / '.linkcollect' / 'manifest.json'

    manifest = load_manifest(manifest_path)
    prev_files = dict(manifest['files'])
    prev_jobs = dict(manifest['jobs'])

    conn = open_db_readonly(db_path)
    try:
        loaded = load_archive_data(
            conn,
            include_investment=include_investment,
            only_job=only_job,
        )
    finally:
        conn.close()

    jobs = loaded['jobs']
    excluded_investment = loaded['excluded_investment']
    found_total = loaded['found_total']

    report = {
        'dry_run': bool(dry_run),
        'only_job': only_job,
        'exported_jobs': len(jobs),
        'excluded_investment': excluded_investment,
        'not_found': bool(only_job is not None and found_total == 0),
        'created': [],
        'updated': [],
        'unchanged': [],
        'conflicts': [],
        'orphaned': [],
        'curated_initialized': False,
    }

    if report['not_found']:
        return report

    category_slugs, tag_slugs, place_slugs, places_map = build_slug_maps(jobs)

    # Build desired generated files map: rel_path -> dict(content, kind, conflict_id, job_id?, source_sha256?, exported_at?)
    desired_files = {}
    new_jobs_manifest = dict(prev_jobs) if only_job is not None else {}

    for job in jobs:
        prev_job_meta = prev_jobs.get(job['id'])
        if (
            isinstance(prev_job_meta, dict)
            and prev_job_meta.get('source_sha256') == job['content_sha256']
            and prev_job_meta.get('exported_at')
        ):
            exported_at = str(prev_job_meta['exported_at'])
        else:
            exported_at = run_ts

        rel_path = 'generated/links/{}.md'.format(job['stable_id'])
        content = render_link_note(job, exported_at, category_slugs, tag_slugs, place_slugs)
        desired_files[rel_path] = {
            'content': content,
            'kind': 'link',
            'conflict_id': job['stable_id'],
            'job_id': job['id'],
            'source_sha256': job['content_sha256'],
            'exported_at': exported_at,
        }
        new_jobs_manifest[job['id']] = {
            'stable_id': job['stable_id'],
            'path': rel_path,
            'source_sha256': job['content_sha256'],
            'exported_at': exported_at,
        }

    # Hubs, places, and index.jsonl are generated on full runs (not --only-job)
    if only_job is None:
        jobs_by_category = {}
        jobs_by_tag = {}
        jobs_by_place = {}
        for job in jobs:
            if job['category']:
                jobs_by_category.setdefault(job['category'], []).append(job)
            for tag in job['tags']:
                jobs_by_tag.setdefault(tag, []).append(job)
            for place in job['places']:
                jobs_by_place.setdefault(place['id'], []).append(job)

        for cat_label, cat_jobs in sorted(jobs_by_category.items()):
            slug = category_slugs[cat_label]
            rel_path = 'generated/hubs/category-{}.md'.format(slug)
            desired_files[rel_path] = {
                'content': render_hub_note('category', cat_label, cat_jobs),
                'kind': 'hub',
                'conflict_id': 'category-{}'.format(slug),
            }

        for tag_label, tag_jobs in sorted(jobs_by_tag.items()):
            slug = tag_slugs[tag_label]
            rel_path = 'generated/hubs/tag-{}.md'.format(slug)
            desired_files[rel_path] = {
                'content': render_hub_note('tag', tag_label, tag_jobs),
                'kind': 'hub',
                'conflict_id': 'tag-{}'.format(slug),
            }

        for place_id, p_jobs in sorted(jobs_by_place.items()):
            place = places_map[place_id]
            slug = place_slugs[place_id]
            rel_path = 'generated/places/{}.md'.format(slug)
            desired_files[rel_path] = {
                'content': render_place_note(place, p_jobs),
                'kind': 'place',
                'conflict_id': 'place-{}'.format(slug),
            }

        desired_files['generated/index.jsonl'] = {
            'content': render_index_jsonl(jobs),
            'kind': 'index',
            'conflict_id': 'index',
        }

    # Initialize curated/ once only (never touch afterwards)
    need_curated_init = not manifest['curated_initialized']
    curated_readme = curated_dir / 'README.md'
    if need_curated_init:
        report['curated_initialized'] = True
        if not dry_run:
            ensure_within(base_dir, inbox_dir).mkdir(parents=True, exist_ok=True)
            ensure_within(base_dir, merges_dir).mkdir(parents=True, exist_ok=True)
            if not curated_readme.exists():
                atomic_write_text(curated_readme, CURATED_README_TEXT, base_dir)

    new_files_manifest = dict(prev_files)
    manifest_dirty = False
    if need_curated_init:
        manifest_dirty = True

    # Write or conflict-protect each desired file
    for rel_path in sorted(desired_files.keys()):
        spec = desired_files[rel_path]
        content = spec['content']
        desired_sha = sha256_text(content)
        target_path = ensure_within(base_dir, base_dir / rel_path)
        prev_meta = prev_files.get(rel_path)
        prev_sha = prev_meta.get('sha256') if isinstance(prev_meta, dict) else None

        if target_path.exists():
            disk_sha = sha256_bytes(target_path.read_bytes())
            if disk_sha == desired_sha:
                report['unchanged'].append(rel_path)
                # Ensure manifest records current hash if it wasn't recorded yet
                if prev_sha != desired_sha:
                    entry = {'sha256': desired_sha, 'kind': spec['kind']}
                    if 'job_id' in spec:
                        entry['job_id'] = spec['job_id']
                    new_files_manifest[rel_path] = entry
                    manifest_dirty = True
                continue

            if prev_sha is not None and disk_sha == prev_sha:
                # Safe to update: file matches what we last wrote
                report['updated'].append(rel_path)
                if not dry_run:
                    atomic_write_text(target_path, content, base_dir)
                entry = {'sha256': desired_sha, 'kind': spec['kind']}
                if 'job_id' in spec:
                    entry['job_id'] = spec['job_id']
                new_files_manifest[rel_path] = entry
                manifest_dirty = True
            else:
                # External modification detected: never overwrite!
                ext = '.jsonl' if rel_path.endswith('.jsonl') else '.md'
                conflict_stem = 'conflict-{}-{}'.format(
                    safe_slug(spec['conflict_id'], fallback='note'), run_stamp
                )
                conflict_path = _unique_dest_path(inbox_dir, conflict_stem, ext)
                conflict_rel = str(conflict_path.relative_to(base_dir))
                report['conflicts'].append({
                    'target': rel_path,
                    'inbox_path': conflict_rel,
                })
                if not dry_run:
                    ensure_within(base_dir, inbox_dir).mkdir(parents=True, exist_ok=True)
                    atomic_write_text(conflict_path, content, base_dir)
                # Preserve previous job manifest metadata so it reflects what is on disk
                if 'job_id' in spec and spec['job_id'] in prev_jobs:
                    new_jobs_manifest[spec['job_id']] = prev_jobs[spec['job_id']]
        else:
            report['created'].append(rel_path)
            if not dry_run:
                atomic_write_text(target_path, content, base_dir)
            entry = {'sha256': desired_sha, 'kind': spec['kind']}
            if 'job_id' in spec:
                entry['job_id'] = spec['job_id']
            new_files_manifest[rel_path] = entry
            manifest_dirty = True

    # Handle orphaned files on full runs only
    if only_job is None:
        stale_paths = sorted(set(prev_files.keys()) - set(desired_files.keys()))
        for rel_path in stale_paths:
            src_path = ensure_within(base_dir, base_dir / rel_path)
            if src_path.is_file():
                kind = (prev_files.get(rel_path) or {}).get('kind', '')
                base_name = src_path.stem
                ext = src_path.suffix or '.md'
                if kind == 'place' and not base_name.startswith('place-'):
                    orphan_stem = 'place-{}'.format(base_name)
                else:
                    orphan_stem = base_name
                dest_path = _unique_dest_path(orphaned_dir, orphan_stem, ext)
                dest_rel = str(dest_path.relative_to(base_dir))
                report['orphaned'].append({'from': rel_path, 'to': dest_rel})
                if not dry_run:
                    ensure_within(base_dir, orphaned_dir).mkdir(parents=True, exist_ok=True)
                    shutil.move(str(src_path), str(ensure_within(base_dir, dest_path)))
            new_files_manifest.pop(rel_path, None)
            manifest_dirty = True

    if new_jobs_manifest != prev_jobs:
        manifest_dirty = True

    if not dry_run and (manifest_dirty or not manifest_path.is_file()):
        updated_manifest = {
            'version': MANIFEST_VERSION,
            'last_run_at': run_ts,
            'curated_initialized': True,
            'files': new_files_manifest,
            'jobs': new_jobs_manifest,
        }
        atomic_write_text(
            manifest_path,
            json.dumps(updated_manifest, ensure_ascii=False, indent=2, sort_keys=True) + '\n',
            base_dir,
        )

    return report


def format_report(report):
    """Format concise report with counts and relative paths only (no body/secrets)."""
    mode = 'DRY-RUN' if report['dry_run'] else 'EXPORT'
    lines = [
        '[{}] jobs={} excluded_investment={} created={} updated={} unchanged={} conflicts={} orphaned={}'.format(
            mode,
            report['exported_jobs'],
            report['excluded_investment'],
            len(report['created']),
            len(report['updated']),
            len(report['unchanged']),
            len(report['conflicts']),
            len(report['orphaned']),
        )
    ]
    if report['not_found']:
        lines.append('  not_found: job_id={}'.format(sanitize_inline(report['only_job'])))
    if report['curated_initialized']:
        prefix = 'would_init' if report['dry_run'] else 'init'
        lines.append('  {}: curated/README.md, curated/_inbox/, curated/merges/'.format(prefix))
    for path in report['created']:
        lines.append('  + {}'.format(path))
    for path in report['updated']:
        lines.append('  ~ {}'.format(path))
    for item in report['conflicts']:
        lines.append('  ! conflict {} -> {}'.format(item['target'], item['inbox_path']))
    for item in report['orphaned']:
        lines.append('  > orphan {} -> {}'.format(item['from'], item['to']))
    return '\n'.join(lines)


def build_arg_parser():
    parser = argparse.ArgumentParser(
        description='One-way read-only export from LinkCollect SQLite DB to Obsidian vault.'
    )
    parser.add_argument('--db', required=True, help='Path to LinkCollect SQLite database')
    parser.add_argument('--vault', required=True, help='Path to Obsidian vault root directory')
    parser.add_argument(
        '--include-investment',
        action='store_true',
        help='Include investment category jobs (excluded by default)',
    )
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Print planned changes without writing to the vault',
    )
    parser.add_argument(
        '--only-job',
        default=None,
        help='Export only a single job ID without touching other notes or orphans',
    )
    return parser


def main(argv=None):
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    try:
        report = export_vault(
            db_path=args.db,
            vault_dir=args.vault,
            include_investment=args.include_investment,
            dry_run=args.dry_run,
            only_job=args.only_job,
        )
    except Exception as exc:
        sys.stderr.write('obsidian_export error: {}\n'.format(exc))
        return 1
    sys.stdout.write(format_report(report) + '\n')
    return 1 if report['not_found'] else 0


if __name__ == '__main__':
    sys.exit(main())
