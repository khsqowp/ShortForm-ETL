import io
import json
import os
import sqlite3
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import ai_notes
import obsidian_export


def create_fixture_db(db_path):
    """Create a minimal synthetic SQLite DB matching LinkCollect schema."""
    conn = sqlite3.connect(str(db_path))
    conn.executescript("""
    CREATE TABLE jobs (
      id TEXT PRIMARY KEY,
      source TEXT NOT NULL DEFAULT 'telegram',
      url TEXT NOT NULL DEFAULT '',
      text TEXT NOT NULL DEFAULT '',
      status TEXT NOT NULL DEFAULT 'analyzed',
      created_at TEXT NOT NULL,
      analysis TEXT NOT NULL DEFAULT '',
      tags TEXT NOT NULL DEFAULT '[]',
      source_title TEXT NOT NULL DEFAULT '',
      extracted_caption TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE analyses (
      job_id TEXT PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
      content_type TEXT NOT NULL DEFAULT 'information',
      title TEXT NOT NULL DEFAULT '',
      category TEXT NOT NULL DEFAULT 'other',
      summary TEXT NOT NULL DEFAULT '',
      cleaned_content TEXT NOT NULL DEFAULT '',
      structure_type TEXT NOT NULL DEFAULT 'single_topic',
      location_name TEXT NOT NULL DEFAULT '',
      location_address TEXT NOT NULL DEFAULT '',
      status TEXT NOT NULL DEFAULT 'complete',
      analyzed_at TEXT NOT NULL DEFAULT '2026-12-01T00:00:00+00:00'
    );
    CREATE TABLE knowledge_items (
      id TEXT PRIMARY KEY,
      dedupe_hash TEXT NOT NULL UNIQUE,
      title TEXT NOT NULL,
      category TEXT NOT NULL,
      summary TEXT NOT NULL,
      content TEXT NOT NULL,
      tags TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    );
    CREATE TABLE knowledge_sources (
      knowledge_id TEXT NOT NULL,
      job_id TEXT NOT NULL UNIQUE,
      PRIMARY KEY (knowledge_id, job_id)
    );
    CREATE TABLE places (
      id TEXT PRIMARY KEY,
      dedupe_hash TEXT NOT NULL UNIQUE,
      name TEXT NOT NULL,
      address TEXT NOT NULL DEFAULT '',
      category TEXT NOT NULL DEFAULT '',
      category_group TEXT NOT NULL DEFAULT '기타',
      keywords TEXT NOT NULL DEFAULT '[]',
      latitude REAL,
      longitude REAL,
      naver_map_url TEXT NOT NULL DEFAULT '',
      region_sido TEXT NOT NULL DEFAULT '',
      region_sigungu TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL DEFAULT '2026-12-01T00:00:00+00:00',
      updated_at TEXT NOT NULL DEFAULT '2026-12-01T00:00:00+00:00'
    );
    CREATE TABLE place_sources (
      place_id TEXT NOT NULL,
      job_id TEXT NOT NULL,
      PRIMARY KEY (place_id, job_id)
    );
    CREATE TABLE tags (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      name TEXT NOT NULL UNIQUE
    );
    CREATE TABLE job_tags (
      job_id TEXT NOT NULL,
      tag_id INTEGER NOT NULL,
      PRIMARY KEY (job_id, tag_id)
    );
    CREATE TABLE ai_notes (
      job_id TEXT PRIMARY KEY,
      kind TEXT NOT NULL,
      body TEXT NOT NULL DEFAULT '',
      sources TEXT NOT NULL DEFAULT '[]',
      sources_dead TEXT NOT NULL DEFAULT '[]',
      model TEXT NOT NULL DEFAULT 'sonar',
      status TEXT NOT NULL DEFAULT 'done',
      created_at TEXT NOT NULL DEFAULT '2026-12-01T00:00:00+00:00',
      updated_at TEXT NOT NULL DEFAULT '2026-12-01T00:00:00+00:00'
    );
    """)
    conn.commit()
    return conn


def insert_sample_job(
    conn,
    job_id,
    title='Sample Title',
    category='development',
    url='https://example.com/article',
    source='telegram',
    status='analyzed',
    created_at='2026-12-10T01:00:00+00:00',
    summary='Brief summary text.',
    cleaned_content='Detailed cleaned body text.',
    tags=(),
    places=(),
    ai_note=None,
):
    conn.execute(
        'INSERT INTO jobs(id, source, url, text, status, created_at, analysis) VALUES(?,?,?,?,?,?,?)',
        (job_id, source, url, cleaned_content, status, created_at, summary),
    )
    conn.execute(
        'INSERT INTO analyses(job_id, title, category, summary, cleaned_content) VALUES(?,?,?,?,?)',
        (job_id, title, category, summary, cleaned_content),
    )
    for tag in tags:
        conn.execute('INSERT OR IGNORE INTO tags(name) VALUES(?)', (tag,))
        tag_id = conn.execute('SELECT id FROM tags WHERE name=?', (tag,)).fetchone()[0]
        conn.execute('INSERT OR IGNORE INTO job_tags(job_id, tag_id) VALUES(?,?)', (job_id, tag_id))
    for place in places:
        conn.execute(
            '''INSERT OR IGNORE INTO places(
                id, dedupe_hash, name, address, category, category_group,
                keywords, latitude, longitude, naver_map_url
            ) VALUES(?,?,?,?,?,?,?,?,?,?)''',
            (
                place['id'],
                place.get('dedupe_hash', 'hash-' + place['id']),
                place['name'],
                place.get('address', ''),
                place.get('category', ''),
                place.get('category_group', '기타'),
                json.dumps(place.get('keywords', []), ensure_ascii=False),
                place.get('latitude'),
                place.get('longitude'),
                place.get('naver_map_url', ''),
            ),
        )
        conn.execute(
            'INSERT OR IGNORE INTO place_sources(place_id, job_id) VALUES(?,?)',
            (place['id'], job_id),
        )
    if ai_note is not None:
        conn.execute(
            '''INSERT INTO ai_notes(job_id, kind, body, sources, sources_dead, status)
               VALUES(?,?,?,?,?,?)''',
            (
                job_id,
                ai_note.get('kind', 'development'),
                ai_note.get('body', ''),
                json.dumps(ai_note.get('sources', []), ensure_ascii=False),
                json.dumps(ai_note.get('sources_dead', [])),
                ai_note.get('status', 'done'),
            ),
        )
    conn.commit()


def parse_frontmatter(markdown_text):
    """Minimal strict parser for our emitted YAML frontmatter to verify injection safety."""
    lines = markdown_text.splitlines()
    assert lines and lines[0] == '---', 'Missing opening ---'
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx] == '---':
            end_idx = idx
            break
    assert end_idx is not None, 'Missing closing ---'
    fm_lines = lines[1:end_idx]
    data = {}
    current_list_key = None
    for line in fm_lines:
        if line.startswith('  - '):
            assert current_list_key is not None, 'List item without key'
            data[current_list_key].append(json.loads(line[4:]))
            continue
        current_list_key = None
        assert ': ' in line or line.endswith(':'), 'Invalid frontmatter line: ' + line
        if line.endswith(':'):
            key = line[:-1]
            data[key] = []
            current_list_key = key
        else:
            key, raw_val = line.split(': ', 1)
            if raw_val == '[]':
                data[key] = []
            elif raw_val == 'null':
                data[key] = None
            elif raw_val in ('true', 'false'):
                data[key] = raw_val == 'true'
            elif raw_val.startswith('"'):
                data[key] = json.loads(raw_val)
            else:
                data[key] = float(raw_val) if '.' in raw_val else int(raw_val)
    body = '\n'.join(lines[end_idx + 1:])
    return data, body, fm_lines


class TestObsidianExport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db_path = self.root / 'archive.sqlite3'
        self.vault_dir = self.root / 'vault'
        self.vault_dir.mkdir()
        self.conn = create_fixture_db(self.db_path)

    def tearDown(self):
        try:
            self.conn.close()
        except Exception:
            pass
        self.tmp.cleanup()

    def test_01_file_generation_structure_and_stable_id(self):
        insert_sample_job(
            self.conn,
            'abc123def456',
            title='SQLite WAL Guide',
            category='development',
            url='https://example.com/wal',
            tags=['sqlite', 'python'],
            places=[{
                'id': 'p001',
                'name': '모던 카페',
                'address': '서울 성동구 연무장길 10',
                'category': '작업카페',
                'category_group': '카페',
                'keywords': ['핸드드립', '조용한'],
                'latitude': 37.5445,
                'longitude': 127.0567,
                'naver_map_url': 'https://map.naver.com/p/search/%EB%AA%A8%EB%8D%98',
            }, {
                'id': 'p002',
                'name': '모던 카페',
                'address': '부산 수영구 광안해변로 20',
                'category': '뷰카페',
                'category_group': '카페',
                'keywords': ['오션뷰'],
                'latitude': 35.1532,
                'longitude': 129.1186,
                'naver_map_url': 'https://map.naver.com/p/search/busan',
            }],
        )

        report = obsidian_export.export_vault(self.db_path, self.vault_dir)
        self.assertEqual(report['exported_jobs'], 1)
        self.assertTrue(report['curated_initialized'])

        base = self.vault_dir / 'LinkCollect'
        link_file = base / 'generated' / 'links' / 'abc123def456.md'
        self.assertTrue(link_file.is_file())
        self.assertTrue((base / 'generated' / 'hubs' / 'category-development.md').is_file())
        self.assertTrue((base / 'generated' / 'hubs' / 'tag-sqlite.md').is_file())
        self.assertTrue((base / 'generated' / 'hubs' / 'tag-python.md').is_file())
        # Colliding place names must include id suffix
        place1 = base / 'generated' / 'places' / '모던-카페-p001.md'
        place2 = base / 'generated' / 'places' / '모던-카페-p002.md'
        self.assertTrue(place1.is_file())
        self.assertTrue(place2.is_file())
        self.assertTrue((base / 'generated' / 'index.jsonl').is_file())
        self.assertTrue((base / 'curated' / 'README.md').is_file())
        self.assertTrue((base / 'curated' / '_inbox').is_dir())
        self.assertTrue((base / 'curated' / 'merges').is_dir())
        self.assertTrue((base / '.linkcollect' / 'manifest.json').is_file())

        fm, body, _ = parse_frontmatter(link_file.read_text(encoding='utf-8'))
        for required_key in (
            'id', 'title', 'aliases', 'url', 'source', 'category', 'tags',
            'places', 'created', 'exported', 'content_sha256', 'ai_note',
            'ai_note_kind', 'type', 'status',
        ):
            self.assertIn(required_key, fm)
        self.assertEqual(fm['id'], 'abc123def456')
        self.assertEqual(fm['type'], 'link')
        self.assertEqual(fm['ai_note'], 'none')
        self.assertIn('[[hubs/category-development]]', body)
        self.assertIn('[[hubs/tag-sqlite]]', body)
        self.assertIn('[[places/모던-카페-p001|모던 카페]]', body)

        p1_text = place1.read_text(encoding='utf-8')
        self.assertIn('서울 성동구 연무장길 10', p1_text)
        self.assertIn('37.5445, 127.0567', p1_text)
        self.assertIn('https://map.naver.com/p/search/', p1_text)
        self.assertIn('[[links/abc123def456|SQLite WAL Guide]]', p1_text)

        # Changing the title keeps the filename identical
        self.conn.execute("UPDATE analyses SET title='Renamed WAL Guide' WHERE job_id='abc123def456'")
        self.conn.commit()
        report2 = obsidian_export.export_vault(self.db_path, self.vault_dir)
        self.assertIn('generated/links/abc123def456.md', report2['updated'])
        self.assertEqual(len(list((base / 'generated' / 'links').glob('*.md'))), 1)
        fm2, _, _ = parse_frontmatter(link_file.read_text(encoding='utf-8'))
        self.assertEqual(fm2['title'], 'Renamed WAL Guide')

    def test_02_idempotent_rerun_preserves_mtime(self):
        insert_sample_job(self.conn, 'job001', title='Idempotent Note', tags=['alpha'])
        first = obsidian_export.export_vault(self.db_path, self.vault_dir)
        self.assertGreater(len(first['created']), 0)

        base = self.vault_dir / 'LinkCollect'
        tracked_files = sorted(p for p in base.rglob('*') if p.is_file())
        mtimes_before = {}
        past = time.time() - 120
        for path in tracked_files:
            os.utime(str(path), (past, past))
            mtimes_before[path] = path.stat().st_mtime_ns

        second = obsidian_export.export_vault(self.db_path, self.vault_dir)
        self.assertEqual(second['created'], [])
        self.assertEqual(second['updated'], [])
        self.assertEqual(second['conflicts'], [])
        self.assertEqual(second['orphaned'], [])
        self.assertFalse(second['curated_initialized'])
        self.assertGreater(len(second['unchanged']), 0)

        for path, old_mtime in mtimes_before.items():
            self.assertEqual(path.stat().st_mtime_ns, old_mtime, 'mtime changed for ' + str(path))

    def test_03_external_edit_conflict_goes_to_inbox_and_keeps_original(self):
        insert_sample_job(self.conn, 'job_conf', title='Original Title', summary='Original summary')
        obsidian_export.export_vault(self.db_path, self.vault_dir)

        base = self.vault_dir / 'LinkCollect'
        link_file = base / 'generated' / 'links' / 'job_conf.md'
        user_edited = link_file.read_text(encoding='utf-8') + '\n## 내 메모\n직접 추가한 내용\n'
        link_file.write_text(user_edited, encoding='utf-8')

        # Update DB so new content differs as well
        self.conn.execute("UPDATE analyses SET summary='Updated DB summary' WHERE job_id='job_conf'")
        self.conn.commit()

        report = obsidian_export.export_vault(self.db_path, self.vault_dir)
        self.assertEqual(len(report['conflicts']), 1)
        self.assertEqual(report['conflicts'][0]['target'], 'generated/links/job_conf.md')
        # Original user-edited file must stay completely intact
        self.assertEqual(link_file.read_text(encoding='utf-8'), user_edited)

        inbox_path = base / report['conflicts'][0]['inbox_path']
        self.assertTrue(inbox_path.is_file())
        self.assertTrue(inbox_path.name.startswith('conflict-job_conf-'))
        self.assertTrue(inbox_path.name.endswith('.md'))
        self.assertIn('Updated DB summary', inbox_path.read_text(encoding='utf-8'))

    def test_04_curated_area_never_modified_or_deleted(self):
        insert_sample_job(self.conn, 'job_cur', title='Curated Guard')
        obsidian_export.export_vault(self.db_path, self.vault_dir)

        base = self.vault_dir / 'LinkCollect'
        readme = base / 'curated' / 'README.md'
        custom_readme = '# My Custom Curated Guide\nDo not touch!\n'
        readme.write_text(custom_readme, encoding='utf-8')

        merge_note = base / 'curated' / 'merges' / 'synthesis.md'
        merge_note.write_text('# Combined Insight\nLinks [[links/job_cur]]\n', encoding='utf-8')

        inbox_note = base / 'curated' / '_inbox' / 'draft.md'
        inbox_note.write_text('User draft\n', encoding='utf-8')

        past = time.time() - 300
        for p in (readme, merge_note, inbox_note):
            os.utime(str(p), (past, past))

        # Re-export after DB changes
        self.conn.execute("UPDATE analyses SET summary='Changed' WHERE job_id='job_cur'")
        self.conn.commit()
        obsidian_export.export_vault(self.db_path, self.vault_dir)

        self.assertEqual(readme.read_text(encoding='utf-8'), custom_readme)
        self.assertEqual(merge_note.read_text(encoding='utf-8'), '# Combined Insight\nLinks [[links/job_cur]]\n')
        self.assertEqual(inbox_note.read_text(encoding='utf-8'), 'User draft\n')
        self.assertEqual(int(readme.stat().st_mtime), int(past))

        # Even if user deletes curated/README.md after initialization, exporter does not recreate it
        readme.unlink()
        obsidian_export.export_vault(self.db_path, self.vault_dir)
        self.assertFalse(readme.exists())

    def test_05_orphaned_files_moved_not_deleted(self):
        insert_sample_job(self.conn, 'keep01', title='Keep Me', tags=['common'])
        insert_sample_job(self.conn, 'gone02', title='Delete Me Later', tags=['unique_tag'])
        obsidian_export.export_vault(self.db_path, self.vault_dir)

        base = self.vault_dir / 'LinkCollect'
        gone_path = base / 'generated' / 'links' / 'gone02.md'
        self.assertTrue(gone_path.is_file())
        original_content = gone_path.read_text(encoding='utf-8')

        self.conn.execute("DELETE FROM job_tags WHERE job_id='gone02'")
        self.conn.execute("DELETE FROM analyses WHERE job_id='gone02'")
        self.conn.execute("DELETE FROM jobs WHERE id='gone02'")
        self.conn.commit()

        report = obsidian_export.export_vault(self.db_path, self.vault_dir)
        self.assertFalse(gone_path.exists())
        orphaned_link = base / 'generated' / '_orphaned' / 'gone02.md'
        self.assertTrue(orphaned_link.is_file())
        self.assertEqual(orphaned_link.read_text(encoding='utf-8'), original_content)
        self.assertTrue(any(item['from'] == 'generated/links/gone02.md' for item in report['orphaned']))
        self.assertTrue((base / 'generated' / 'links' / 'keep01.md').is_file())

    def test_06_investment_excluded_by_default_and_included_with_flag(self):
        insert_sample_job(self.conn, 'dev01', title='Dev Item', category='development')
        insert_sample_job(self.conn, 'inv01', title='Synthetic Category A', category='investment')
        insert_sample_job(self.conn, 'inv02', title='Synthetic Category B', category='투자')

        report_default = obsidian_export.export_vault(self.db_path, self.vault_dir)
        self.assertEqual(report_default['exported_jobs'], 1)
        self.assertEqual(report_default['excluded_investment'], 2)
        base = self.vault_dir / 'LinkCollect'
        self.assertTrue((base / 'generated' / 'links' / 'dev01.md').is_file())
        self.assertFalse((base / 'generated' / 'links' / 'inv01.md').exists())
        self.assertFalse((base / 'generated' / 'links' / 'inv02.md').exists())
        self.assertIn('excluded_investment=2', obsidian_export.format_report(report_default))

        # With --include-investment in a separate temporary vault
        vault_inc = self.root / 'vault_inc'
        vault_inc.mkdir()
        report_inc = obsidian_export.export_vault(
            self.db_path, vault_inc, include_investment=True
        )
        self.assertEqual(report_inc['exported_jobs'], 3)
        self.assertEqual(report_inc['excluded_investment'], 0)
        self.assertTrue((vault_inc / 'LinkCollect' / 'generated' / 'links' / 'inv01.md').is_file())
        self.assertTrue((vault_inc / 'LinkCollect' / 'generated' / 'links' / 'inv02.md').is_file())

    def test_07_yaml_markdown_url_and_path_traversal_defense(self):
        evil_id = '../../etc/passwd\x00evil'
        evil_title = 'Safe?\n---\nevil_key: true\n[[ForgedLink]]\x07'
        evil_tag = 'tag\n---\n[[InjectedTag]]'
        insert_sample_job(
            self.conn,
            evil_id,
            title=evil_title,
            category='development',
            url='javascript:alert(1)',
            tags=[evil_tag],
        )

        report = obsidian_export.export_vault(self.db_path, self.vault_dir)
        self.assertEqual(report['exported_jobs'], 1)
        base = self.vault_dir / 'LinkCollect'
        links_dir = (base / 'generated' / 'links').resolve()
        link_files = list(links_dir.glob('*.md'))
        self.assertEqual(len(link_files), 1)
        # Ensure strictly inside generated/links with no traversal
        link_files[0].resolve().relative_to(links_dir)
        self.assertNotIn('..', link_files[0].name)

        text = link_files[0].read_text(encoding='utf-8')
        fm, body, fm_lines = parse_frontmatter(text)
        self.assertNotIn('evil_key', fm)
        # No raw --- or [[ or ]] inside frontmatter lines
        for line in fm_lines:
            self.assertNotIn('---', line)
            self.assertNotIn('[[', line)
            self.assertNotIn(']]', line)
            self.assertNotIn('\x00', line)
            self.assertNotIn('\x07', line)
        # Non-http(s) URL must not be exported or rendered as a link
        self.assertEqual(fm['url'], '')
        self.assertNotIn('javascript:', text)
        self.assertNotIn('[[ForgedLink]]', body)
        self.assertNotIn('[[InjectedTag]]', body)

    def test_08_index_jsonl_line_count_and_fields(self):
        insert_sample_job(
            self.conn,
            'idx01',
            title='First Item',
            category='development',
            url='https://example.com/1',
            tags=['t1', 't2'],
            summary='Summary 1',
            ai_note={
                'kind': 'development',
                'body': '## 핵심 실체와 작동 원리\n검증된 보강 설명입니다 [1].',
                'sources': ['https://docs.example.com/1'],
                'sources_dead': [],
                'status': 'done',
            },
        )
        insert_sample_job(
            self.conn,
            'idx02',
            title='Second Item',
            category='security',
            url='https://example.com/2',
            summary='Summary 2',
        )
        obsidian_export.export_vault(self.db_path, self.vault_dir)

        index_file = self.vault_dir / 'LinkCollect' / 'generated' / 'index.jsonl'
        lines = [line for line in index_file.read_text(encoding='utf-8').splitlines() if line.strip()]
        self.assertEqual(len(lines), 2)

        required_fields = {
            'id', 'title', 'url', 'category', 'tags', 'places',
            'created_at', 'summary', 'ai_note_status', 'ai_note_excerpt',
            'content_sha256',
        }
        records = {rec['id']: rec for rec in (json.loads(line) for line in lines)}
        for rec in records.values():
            self.assertEqual(set(rec.keys()), required_fields)
            self.assertEqual(len(rec['content_sha256']), 64)

        self.assertEqual(records['idx01']['ai_note_status'], 'done')
        self.assertIn('검증된 보강 설명', records['idx01']['ai_note_excerpt'])
        self.assertEqual(records['idx02']['ai_note_status'], 'none')
        self.assertEqual(records['idx02']['ai_note_excerpt'], '')

    def test_09_ai_note_rendering_dead_sources_and_enabled_kinds(self):
        self.assertEqual(ai_notes.ENABLED_NOTE_KINDS, ('development', 'security'))

        # 1) Enabled kind done with 1 live source + 1 dead source + 1 non-http source
        insert_sample_job(
            self.conn,
            'ai_ok',
            title='Security Tool',
            category='security',
            ai_note={
                'kind': 'security',
                'body': '## 핵심 개념과 작동 원리\n보안 도구 분석 내용 [1][2].',
                'sources': [
                    'https://official.example.org/docs',
                    'https://dead.example.org/404',
                    'javascript:evil()',
                ],
                'sources_dead': [2],
                'status': 'done',
            },
        )
        # 2) Failed AI note -> ai_note: none
        insert_sample_job(
            self.conn,
            'ai_fail',
            title='Failed Note Job',
            category='development',
            ai_note={
                'kind': 'development',
                'body': 'Should not be exported',
                'sources': ['https://example.com'],
                'status': 'failed',
            },
        )
        # 3) Disabled kind (restaurant) even if status=done -> ai_note: none, body not exported
        insert_sample_job(
            self.conn,
            'ai_rest',
            title='Restaurant Note Job',
            category='other',
            ai_note={
                'kind': 'restaurant',
                'body': 'Restaurant note should never be exported',
                'sources': ['https://example.com/rest'],
                'status': 'done',
            },
        )

        obsidian_export.export_vault(self.db_path, self.vault_dir)
        links = self.vault_dir / 'LinkCollect' / 'generated' / 'links'

        ok_text = (links / 'ai_ok.md').read_text(encoding='utf-8')
        fm_ok, body_ok, _ = parse_frontmatter(ok_text)
        self.assertEqual(fm_ok['ai_note'], 'done')
        self.assertEqual(fm_ok['ai_note_kind'], 'security')
        self.assertIn(obsidian_export.AI_NOTE_HEADER, body_ok)
        self.assertIn(obsidian_export.AI_NOTE_DISCLAIMER, body_ok)
        self.assertIn('- [1] https://official.example.org/docs', body_ok)
        self.assertIn('- [2] (접속 불가)', body_ok)
        self.assertNotIn('https://dead.example.org/404', body_ok)
        self.assertNotIn('javascript:evil()', body_ok)

        fail_text = (links / 'ai_fail.md').read_text(encoding='utf-8')
        fm_fail, body_fail, _ = parse_frontmatter(fail_text)
        self.assertEqual(fm_fail['ai_note'], 'none')
        self.assertEqual(fm_fail['ai_note_kind'], '')
        self.assertNotIn(obsidian_export.AI_NOTE_HEADER, body_fail)
        self.assertNotIn('Should not be exported', body_fail)

        rest_text = (links / 'ai_rest.md').read_text(encoding='utf-8')
        fm_rest, body_rest, _ = parse_frontmatter(rest_text)
        self.assertEqual(fm_rest['ai_note'], 'none')
        self.assertEqual(fm_rest['ai_note_kind'], '')
        self.assertNotIn(obsidian_export.AI_NOTE_HEADER, body_rest)
        self.assertNotIn('Restaurant note should never be exported', body_rest)

    def test_10_dry_run_writes_nothing(self):
        insert_sample_job(self.conn, 'dry01', title='Dry Run Item', tags=['dry'])
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            rc = obsidian_export.main([
                '--db', str(self.db_path),
                '--vault', str(self.vault_dir),
                '--dry-run',
            ])
        self.assertEqual(rc, 0)
        self.assertEqual(stderr.getvalue(), '')
        out = stdout.getvalue()
        self.assertIn('[DRY-RUN]', out)
        self.assertIn('generated/links/dry01.md', out)
        # Output must not leak note body content
        self.assertNotIn('Detailed cleaned body text.', out)
        # Vault must remain completely untouched
        self.assertEqual(list(self.vault_dir.iterdir()), [])

    def test_11_only_job_and_readonly_db_mode(self):
        insert_sample_job(self.conn, 'j1', title='Job One', category='development')
        insert_sample_job(self.conn, 'j2', title='Job Two', category='security')
        self.conn.close()

        # Make DB strictly read-only on filesystem to confirm mode=ro works without writes
        os.chmod(str(self.db_path), 0o444)
        try:
            obsidian_export.export_vault(self.db_path, self.vault_dir)
            base = self.vault_dir / 'LinkCollect'
            self.assertTrue((base / 'generated' / 'links' / 'j1.md').is_file())
            self.assertTrue((base / 'generated' / 'links' / 'j2.md').is_file())

            # --only-job j1 must not orphan j2
            rep = obsidian_export.export_vault(self.db_path, self.vault_dir, only_job='j1')
            self.assertEqual(rep['exported_jobs'], 1)
            self.assertEqual(rep['orphaned'], [])
            self.assertTrue((base / 'generated' / 'links' / 'j2.md').is_file())

            # Missing --only-job returns non-zero exit code via CLI
            stdout = io.StringIO()
            stderr = io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                rc = obsidian_export.main([
                    '--db', str(self.db_path),
                    '--vault', str(self.vault_dir),
                    '--only-job', 'nonexistent_id',
                ])
            self.assertEqual(rc, 1)
        finally:
            os.chmod(str(self.db_path), 0o644)

    def test_12_legacy_minimal_schema_without_optional_tables(self):
        legacy_db = self.root / 'legacy.sqlite3'
        conn = sqlite3.connect(str(legacy_db))
        conn.executescript("""
        CREATE TABLE jobs (
          id TEXT PRIMARY KEY,
          source TEXT NOT NULL,
          url TEXT NOT NULL,
          text TEXT NOT NULL,
          status TEXT NOT NULL,
          created_at TEXT NOT NULL
        );
        CREATE TABLE analyses (
          job_id TEXT PRIMARY KEY,
          title TEXT NOT NULL,
          category TEXT NOT NULL,
          summary TEXT NOT NULL,
          cleaned_content TEXT NOT NULL
        );
        """)
        conn.execute(
            "INSERT INTO jobs VALUES('leg01','telegram','https://example.com/old','raw','analyzed','2026-11-01T00:00:00+00:00')"
        )
        conn.execute(
            "INSERT INTO analyses VALUES('leg01','Legacy Note','development','Legacy summary','Legacy content')"
        )
        conn.commit()
        conn.close()

        legacy_vault = self.root / 'legacy_vault'
        legacy_vault.mkdir()
        report = obsidian_export.export_vault(legacy_db, legacy_vault)
        self.assertEqual(report['exported_jobs'], 1)
        note_path = legacy_vault / 'LinkCollect' / 'generated' / 'links' / 'leg01.md'
        self.assertTrue(note_path.is_file())
        fm, body, _ = parse_frontmatter(note_path.read_text(encoding='utf-8'))
        self.assertEqual(fm['ai_note'], 'none')
        self.assertIn('Legacy content', body)


if __name__ == '__main__':
    unittest.main()
