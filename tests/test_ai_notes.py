import json
import sqlite3
import unittest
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

    def test_schema_is_idempotent_and_has_expected_columns(self):
        ai_notes.ensure_schema(self.db)
        columns = [row['name'] for row in self.db.execute('PRAGMA table_info(ai_notes)')]
        self.assertEqual(columns, ['job_id', 'kind', 'body', 'sources', 'model', 'status',
                                   'error', 'cost_estimate', 'created_at', 'updated_at',
                                   'prompt_tokens', 'completion_tokens', 'usage'])

    def test_kind_and_weak_content_gates(self):
        self.assertEqual(ai_notes.note_kind('development', '', 'single_topic'), 'development')
        self.assertEqual(ai_notes.note_kind('security', '', 'single_topic'), 'security')
        self.assertEqual(ai_notes.note_kind('travel', '음식점', 'single_topic'), 'restaurant')
        self.assertEqual(ai_notes.note_kind('travel', '', 'ranked_table'), 'list')
        self.assertEqual(ai_notes.note_kind('investment', '', 'single_topic'), '')
        self.assertTrue(ai_notes.should_analyze('short', ''))
        self.assertTrue(ai_notes.should_analyze('x' * 900, '선언 8, 확인 2'))
        self.assertFalse(ai_notes.should_analyze('x' * 900, ''))

    def test_success_records_sources_without_touching_original_tables(self):
        original = {'id': 'j1', 'category': 'development', 'category_group': '',
                    'structure_type': 'single_topic', 'title': 'Tool',
                    'cleaned_content': 'short source', 'summary': 'summary',
                    'completeness_note': ''}
        api = mock.Mock(return_value={'choices': [{'message': {'content': 'Note'}}],
                        'citations': ['https://example.test/source'],
                        'usage': {'prompt_tokens': 100, 'completion_tokens': 20, 'citation_tokens': 3}})
        self.assertTrue(ai_notes.generate(self.db, original, api, {}))
        row = self.db.execute('SELECT * FROM ai_notes WHERE job_id=?', ('j1',)).fetchone()
        self.assertEqual(row['status'], 'done')
        self.assertEqual(row['body'], 'Note')
        self.assertEqual((row['prompt_tokens'], row['completion_tokens']), (100, 20))
        self.assertEqual(json.loads(row['usage'])['citation_tokens'], 3)
        self.assertEqual(json.loads(row['sources']), ['https://example.test/source'])
        self.assertEqual(self.db.execute('SELECT id FROM jobs').fetchone()['id'], 'j1')
        request = api.call_args.args[2]
        self.assertEqual(request['model'], 'sonar')
        self.assertEqual(request['max_tokens'], ai_notes.NOTE_MAX_TOKENS)
        self.assertIn('원문에 있는 사실과 웹 검색으로 보강한 내용', request['messages'][0]['content'])

    def test_failure_is_retryable_and_does_not_store_exception_text(self):
        job = {'id': 'j1', 'category': 'security', 'category_group': '',
               'structure_type': 'single_topic', 'cleaned_content': 'tiny'}
        with self.assertRaisesRegex(RuntimeError, 'private secret'):
            ai_notes.generate(self.db, job, mock.Mock(side_effect=RuntimeError('private secret')), {})
        row = self.db.execute('SELECT status,error FROM ai_notes WHERE job_id=?', ('j1',)).fetchone()
        self.assertEqual(tuple(row), ('failed', 'RuntimeError'))
        self.assertTrue(ai_notes.generate(self.db, job, mock.Mock(return_value={
            'choices': [{'message': {'content': 'retry'}}],
            'citations': ['https://example.test/retry']}), {}))
        self.assertEqual(self.db.execute('SELECT status FROM ai_notes').fetchone()['status'], 'done')

    def test_prompts_cover_security_and_restaurant_evidence(self):
        security = ai_notes.build_prompt('security', 'CVE', 'Details')
        restaurant = ai_notes.build_prompt('restaurant', 'Place', 'Details')
        self.assertIn('바로 실행 가능한 악용 코드', security)
        self.assertIn('근거 부족, 추정', restaurant)
        self.assertIn('협찬·체험단', restaurant)

    def test_restaurant_prompt_gets_saved_location_and_safe_source_urls(self):
        text = ai_notes.source_content({'summary': '맛집', 'location_name': '식당',
                                        'location_address': '서울시'})
        self.assertIn('서울시', text)
        self.assertEqual(ai_notes.extract_sources({'citations': [
            'https://example.test/a', 'javascript:alert(1)', 'http://example.test/b']}),
            ['https://example.test/a'])

    def test_no_sources_fails_without_persisting_body(self):
        job = {'id': 'j1', 'category': 'development', 'cleaned_content': 'short source'}
        result = ai_notes.generate(self.db, job, mock.Mock(return_value={
            'choices': [{'message': {'content': 'analysis'}}]}), {})
        row = self.db.execute('SELECT status,error,body FROM ai_notes').fetchone()
        self.assertFalse(result)
        self.assertEqual(tuple(row), ('failed', 'no_sources', ''))

    def test_faithfulness_rejects_changed_source_number_and_location(self):
        job = {'id': 'j1', 'category': 'development', 'cleaned_content': '이 도구는 12개 항목을 지원합니다.'}
        result = ai_notes.generate(self.db, job, mock.Mock(return_value={
            'choices': [{'message': {'content': '이 도구는 13개 항목을 지원합니다.'}}],
            'citations': ['https://example.test/a']}), {})
        row = self.db.execute('SELECT status,error,body FROM ai_notes').fetchone()
        self.assertFalse(result)
        self.assertEqual(tuple(row), ('failed', 'faithfulness', ''))
        self.assertTrue(ai_notes._faithful_note('저장된 장소 정보: 온달식당 · 서울시',
                                                '온달식당은 인기 장소입니다.'))
        self.assertFalse(ai_notes._faithful_note('저장된 장소 정보: 온달식당 · 서울시',
                                                 '서울 달빛식당은 인기 장소입니다.'))

    def test_ui_numbers_sources_and_escapes_note_and_url(self):
        from pathlib import Path
        source = Path('linkcollect_app.py').read_text()
        self.assertIn('[${i+1}]', source)
        self.assertIn('esc(n.body)', source)
        self.assertIn('esc(x.href)', source)
        self.assertIn("x.protocol==='https:'", source)

    def test_usage_schema_migrates_existing_table_idempotently(self):
        self.db.execute('DROP TABLE ai_notes')
        self.db.execute('''CREATE TABLE ai_notes(job_id TEXT PRIMARY KEY,kind TEXT NOT NULL,body TEXT NOT NULL DEFAULT '',
            sources TEXT NOT NULL DEFAULT '[]',model TEXT NOT NULL DEFAULT '',status TEXT NOT NULL DEFAULT 'pending',
            error TEXT NOT NULL DEFAULT '',cost_estimate REAL NOT NULL DEFAULT 0,created_at TEXT NOT NULL,updated_at TEXT NOT NULL)''')
        ai_notes.ensure_schema(self.db)
        ai_notes.ensure_schema(self.db)
        cols = [row['name'] for row in self.db.execute('PRAGMA table_info(ai_notes)')]
        self.assertTrue({'prompt_tokens', 'completion_tokens', 'usage'}.issubset(cols))

    def test_restaurant_group_wins_across_multiple_places(self):
        self.db.executescript('''CREATE TABLE places(id TEXT PRIMARY KEY,category_group TEXT);
            CREATE TABLE place_sources(place_id TEXT,job_id TEXT);
            INSERT INTO places VALUES('p1','카페'),('p2','음식점');
            INSERT INTO place_sources VALUES('p1','j1'),('p2','j1');''')
        self.assertEqual(ai_notes.job_category_group(self.db, 'j1'), '음식점')


if __name__ == '__main__':
    unittest.main()
