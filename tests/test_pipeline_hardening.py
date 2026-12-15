import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
import urllib.error

import linkcollect_pipeline as pipeline


class PipelineHardeningTests(unittest.TestCase):
    def test_download_classification_and_retry_schedule(self):
        cases = [
            ("This content isn't available to everyone", 'audience-restricted', 1),
            ('Login required', 'login-required', 1),
            ('Unsupported URL', 'unsupported-url', 1),
            ('HTTP Error 429: Too Many Requests', 'transient-rate-limit', 3),
            ('extractor exploded', 'other', 1),
        ]
        for stderr, category, count in cases:
            with self.subTest(category=category), tempfile.TemporaryDirectory() as temp:
                binary = Path(temp) / 'yt-dlp'
                binary.touch()
                sleeps = []
                results = [mock.Mock(returncode=1, stderr=(stderr + ' https://x.test/?token=secret').encode()) for _ in range(3)]
                with mock.patch.object(pipeline, 'MEDIA', Path(temp) / 'media'), \
                        mock.patch.object(pipeline.subprocess, 'run', side_effect=results) as run:
                    result, error = pipeline.download_public_post(
                        {'id': 'job1', 'url': 'https://www.youtube.com/watch?v=abc'},
                        {'LINKCOLLECT_YTDLP_BIN': str(binary)}, sleep_fn=sleeps.append)
                self.assertIsNone(result)
                self.assertIn('[{}]'.format(category), error)
                self.assertNotIn('secret', error)
                self.assertEqual(run.call_count, count)
                self.assertEqual(sleeps, [30, 90][:count - 1])

    def test_transient_network_errors_are_retried_then_classified(self):
        with tempfile.TemporaryDirectory() as temp:
            binary = Path(temp) / 'yt-dlp'
            binary.touch()
            sleeps = []
            results = [mock.Mock(returncode=1, stderr=b'HTTP Error 503: Service Unavailable') for _ in range(3)]
            with mock.patch.object(pipeline, 'MEDIA', Path(temp) / 'media'), \
                    mock.patch.object(pipeline.subprocess, 'run', side_effect=results) as run:
                result, error = pipeline.download_public_post(
                    {'id': 'job2', 'url': 'https://www.youtube.com/watch?v=abc'},
                    {'LINKCOLLECT_YTDLP_BIN': str(binary)}, sleep_fn=sleeps.append)
        self.assertIsNone(result)
        self.assertTrue(error.startswith('[transient-network] '))
        self.assertEqual(run.call_count, 3)
        self.assertEqual(sleeps, [30, 90])

    def test_download_error_detail_is_redacted_capped_and_keeps_error_line(self):
        stderr = ('Reading URLs from STDIN - EOF (Ctrl+D) to end: ERROR: [Instagram] X: empty media response '
                  'cookie=abc123 Authorization: Bearer tok123 https://example.test/p?sessionid=zz '
                  'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789abcdef ' + 'word ' * 200)
        error = pipeline._download_error('msg', stderr, 1)
        raw = error.split(' | raw: ', 1)[1]
        self.assertTrue(error.startswith('[empty-media] msg | raw: '))
        self.assertNotIn('Reading URLs', raw)
        for secret in ('abc123', 'tok123', 'zz', 'example.test', 'ABCDEFGHIJKLMNOP'):
            self.assertNotIn(secret, raw)
        self.assertLessEqual(len(raw), 500 + len(' rc=1'))

    def test_download_error_class_reads_stored_prefix(self):
        self.assertEqual(pipeline.download_error_class('[transient-network] x | raw: y'), 'transient-network')
        self.assertEqual(pipeline.download_error_class('old message without class'), 'unclassified')
        self.assertEqual(pipeline.download_error_class(None), 'unclassified')

    def _run_process_one_with_download_error(self, attempts, download_error):
        class Result:
            def __init__(self, row):
                self.row = row
            def fetchone(self):
                return self.row
        class Db:
            def __init__(self):
                self.writes = []
            def execute(self, query, params=()):
                if query.startswith('SELECT * FROM jobs'):
                    return Result({'id': 'j1', 'url': 'https://www.instagram.com/p/x/', 'text': '', 'media_path': ''})
                if query.startswith('SELECT analysis_attempts'):
                    return Result({'analysis_attempts': attempts})
                self.writes.append((query, params))
                return Result(None)
            def commit(self):
                pass
        db = Db()
        class Context:
            def __enter__(self):
                return db
            def __exit__(self, *args):
                return False
        app = mock.Mock()
        app.db_conn.return_value = Context()
        app.load_env.return_value = {}
        with mock.patch.object(pipeline, 'download_public_post', return_value=(None, download_error)), \
                mock.patch.object(pipeline, 'ensure_schema'):
            outcome = pipeline.process_one(app, 'j1')
        return outcome, db.writes

    def test_process_one_requeues_transient_download_failure_once(self):
        outcome, writes = self._run_process_one_with_download_error(0, '[transient-network] x | raw: y')
        self.assertEqual(outcome, 'download_retrying')
        self.assertIn((1, 'j1'), [params for query, params in writes if "analysis_attempts=?" in query])
        self.assertTrue(any("status='received'" in query for query, _ in writes))
        self.assertFalse(any("'download_failed'" in query for query, _ in writes))

    def test_process_one_gives_up_on_transient_download_after_second_attempt(self):
        outcome, writes = self._run_process_one_with_download_error(1, '[transient-network] x | raw: y')
        self.assertEqual(outcome, 'download_failed')
        self.assertTrue(any("status='download_failed'" in query for query, _ in writes))

    def test_process_one_does_not_retry_permanent_download_failure(self):
        outcome, writes = self._run_process_one_with_download_error(0, '[login-required] x | raw: y')
        self.assertEqual(outcome, 'download_failed')
        self.assertFalse(any("status='received'" in query for query, _ in writes))

    def test_tiktok_photo_short_link_falls_back_to_gallery_dl_on_resolved_url(self):
        canonical = 'https://www.tiktok.com/@user/photo/7713632308913392917?_r=1'
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            binary = temp_path / 'yt-dlp'
            gallery = temp_path / 'gallery-dl'
            binary.touch()
            gallery.touch()

            def fake_run(command, **_kwargs):
                if command[0] == str(binary):
                    return mock.Mock(returncode=1, stderr=b'ERROR: Unsupported URL: https://www.tiktok.com/@user/photo/1')
                directory = Path(command[command.index('--directory') + 1])
                (directory / 'slide_1.jpg').write_bytes(b'jpg')
                return mock.Mock(returncode=0, stderr=b'')

            with mock.patch.object(pipeline, 'DATA', temp_path), \
                    mock.patch.object(pipeline, 'MEDIA', temp_path / 'media'), \
                    mock.patch.object(pipeline.urllib.request, 'urlopen') as urlopen, \
                    mock.patch.object(pipeline.subprocess, 'run', side_effect=fake_run) as run:
                urlopen.return_value.geturl.return_value = canonical
                result, error = pipeline.download_public_post(
                    {'id': 'job2', 'url': 'https://lite.tiktok.com/t/ZSGfJ6hsV'},
                    {'LINKCOLLECT_YTDLP_BIN': str(binary), 'LINKCOLLECT_GALLERYDL_BIN': str(gallery)},
                    sleep_fn=lambda _seconds: None)
        self.assertEqual(error, '')
        self.assertEqual(result['media_name'], 'slide_1.jpg')
        self.assertEqual(run.call_args_list[1][0][0][-1], canonical)
        self.assertEqual(run.call_count, 2)

    def test_resolve_tiktok_short_link_rejects_non_public_target(self):
        with mock.patch.object(pipeline.urllib.request, 'urlopen') as urlopen:
            urlopen.return_value.geturl.return_value = 'http://169.254.169.254/latest/meta-data/'
            self.assertEqual(pipeline.resolve_tiktok_short_link('https://lite.tiktok.com/t/abc'),
                             'https://lite.tiktok.com/t/abc')
        with mock.patch.object(pipeline.urllib.request, 'urlopen', side_effect=urllib.error.URLError('down')):
            self.assertEqual(pipeline.resolve_tiktok_short_link('https://lite.tiktok.com/t/abc'),
                             'https://lite.tiktok.com/t/abc')

    def test_transcribe_cache_argument_and_nonzero_log_metadata_only(self):
        with tempfile.TemporaryDirectory() as temp:
            with mock.patch.object(pipeline, 'DATA', Path(temp)), \
                    mock.patch.object(pipeline.subprocess, 'run', return_value=mock.Mock(returncode=0, stdout=b'[]')) as run:
                self.assertEqual(pipeline.transcribe_audio('audio.wav', {
                    'LINKCOLLECT_WHISPER_MODEL': 'medium', 'LINKCOLLECT_WHISPER_CACHE': '/cache/path'}), ('', []))
                args = run.call_args.args[0]
                self.assertEqual(args[-1], '/cache/path')
                self.assertIn('download_root', args[2])
                log = (Path(temp) / 'logs' / 'stt_debug.log').read_text()
                self.assertIn('empty-output', log)
                self.assertNotIn('audio', log)

    def test_transcribe_missing_path_and_nonzero_rc_are_logged(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(pipeline, 'DATA', Path(temp)):
            self.assertEqual(pipeline.transcribe_audio('', {}), ('', []))
            with mock.patch.object(pipeline.subprocess, 'run', return_value=mock.Mock(returncode=7, stdout=b'')):
                self.assertEqual(pipeline.transcribe_audio('a.wav', {}), ('', []))
            log = (Path(temp) / 'logs' / 'stt_debug.log').read_text()
            self.assertIn('missing-audio-path', log)
            self.assertIn('nonzero-return-code-7', log)

    def test_transcribe_low_confidence_and_exception_reasons(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(pipeline, 'DATA', Path(temp)):
            low_confidence = [{'text': 'sample transcript with enough words', 'no_speech_prob': 0.9,
                               'avg_logprob': -0.1, 'start': 0, 'end': 1}]
            with mock.patch.object(pipeline.subprocess, 'run', return_value=mock.Mock(
                    returncode=0, stdout=json.dumps(low_confidence).encode())):
                self.assertEqual(pipeline.transcribe_audio('audio.wav', {}), ('', []))
            with mock.patch.object(pipeline.subprocess, 'run', side_effect=OSError('private detail')):
                self.assertEqual(pipeline.transcribe_audio('audio.wav', {}), ('', []))
            log = (Path(temp) / 'logs' / 'stt_debug.log').read_text()
            self.assertIn('filtered-low-confidence', log)
            self.assertIn('exception-OSError', log)
            self.assertNotIn('sample transcript', log)
            self.assertNotIn('private detail', log)

    def test_hard_transcript_correction_is_discarded_without_text_log(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(pipeline, 'DATA', Path(temp)), \
                mock.patch.object(pipeline, 'api_json', return_value={'choices': [{'message': {'content': '완전히 다른 내용입니다'}}]}):
            corrected = pipeline.correct_transcript_typos({'LINKCOLLECT_AI_PROVIDER': 'hermes'},
                '오늘 날씨가 참 좋습니다.', job_id='job-1')
            self.assertEqual(corrected, '오늘 날씨가 참 좋습니다.')
            log = (Path(temp) / 'logs' / 'stt_debug.log').read_text()
            self.assertIn('job=job-1', log)
            self.assertIn('length_ratio=', log)
            self.assertNotIn('오늘', log)

    def test_geocode_search_401_disables_search_for_process(self):
        pipeline._NAVER_SEARCH_DISABLED = False
        config = {'LINKCOLLECT_NCP_SEARCH_API_KEY_ID': 'sid', 'LINKCOLLECT_NCP_SEARCH_API_KEY': 'skey',
                  'LINKCOLLECT_NCP_MAP_API_KEY_ID': 'mid', 'LINKCOLLECT_NCP_MAP_API_KEY': 'mkey'}
        calls = []
        def urlopen(request, timeout):
            calls.append(request.full_url)
            if 'search/v1/local' in request.full_url:
                raise urllib.error.HTTPError(request.full_url, 401, 'no', {}, None)
            return _Response({'addresses': []})
        with mock.patch.object(pipeline.urllib.request, 'urlopen', side_effect=urlopen):
            self.assertIsNone(pipeline.naver_geocode(config, 'Seoul address', 'Cafe'))
            self.assertIsNone(pipeline.naver_geocode(config, 'Seoul address', 'Cafe'))
        self.assertEqual(sum('search/v1/local' in url for url in calls), 1)
        pipeline._NAVER_SEARCH_DISABLED = False

    def test_geocode_map_key_fallback_search_match_and_missing_keys(self):
        pipeline._NAVER_SEARCH_DISABLED = False
        with mock.patch.object(pipeline.urllib.request, 'urlopen', return_value=_Response({'items': [
                {'title': 'Cafe', 'address': 'Seoul', 'roadAddress': '', 'mapx': '1271234567', 'mapy': '375123456'}]})):
            self.assertEqual(pipeline.naver_geocode({'LINKCOLLECT_NCP_MAP_API_KEY_ID': 'id',
                'LINKCOLLECT_NCP_MAP_API_KEY': 'key'}, 'Seoul', 'Cafe'), (37.5123456, 127.1234567))
        pipeline._NAVER_SEARCH_DISABLED = False
        with mock.patch.object(pipeline.urllib.request, 'urlopen') as urlopen:
            self.assertIsNone(pipeline.naver_geocode({}, 'Seoul', 'Cafe'))
            urlopen.assert_not_called()


class _Response:
    def __init__(self, body):
        self.body = body
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def read(self):
        return json.dumps(self.body).encode()


if __name__ == '__main__':
    unittest.main()
