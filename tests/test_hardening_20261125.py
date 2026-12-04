import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('LINKCOLLECT_DATA_DIR', tempfile.mkdtemp(prefix='lc-test-'))

import linkcollect_pipeline as pipeline  # noqa: E402


class ParseAnalysisJsonTest(unittest.TestCase):
    def test_valid_json_unchanged(self):
        self.assertEqual(pipeline.parse_analysis_json('{"a": "b\\\\c"}'), {'a': 'b\\c'})

    def test_invalid_escape_repaired(self):
        self.assertEqual(pipeline.parse_analysis_json('{"a": "x\\y"}'), {'a': 'x\\y'})

    def test_trailing_comma_and_wrapping_text(self):
        self.assertEqual(pipeline.parse_analysis_json('note {"a": [1, 2,],} end'), {'a': [1, 2]})

    def test_non_object_rejected(self):
        with self.assertRaises(ValueError):
            pipeline.parse_analysis_json('[1, 2]')

    def test_garbage_rejected(self):
        with self.assertRaises(ValueError):
            pipeline.parse_analysis_json('not json at all')


class GeocodeVariantsTest(unittest.TestCase):
    def test_transcription_note_removed(self):
        self.assertIn('잠실역호프', pipeline.geocode_address_variants('잠실역호프 앞이라고 전사됨'))

    def test_floor_suffix_removed(self):
        self.assertIn('서울 관악구 남부순환로 170', pipeline.geocode_address_variants('서울 관악구 남부순환로 170 2층'))

    def test_rogil_typo_variants(self):
        variants = pipeline.geocode_address_variants('서울특별시 용산구 두텁바위로길 69-1')
        self.assertIn('서울특별시 용산구 두텁바위로 69-1', variants)
        self.assertEqual(variants[0], '서울특별시 용산구 두텁바위로길 69-1')

    def test_plain_address_keeps_original_first(self):
        self.assertEqual(pipeline.geocode_address_variants('서울 송파구 올림픽로 300')[0], '서울 송파구 올림픽로 300')


class AIAvailabilityTest(unittest.TestCase):
    def test_hermes_running(self):
        proc = subprocess.CompletedProcess([], 0, stdout=b'true\n')
        with mock.patch.object(pipeline.shutil, 'which', return_value='/usr/bin/docker'), \
                mock.patch.object(pipeline.subprocess, 'run', return_value=proc):
            self.assertTrue(pipeline.ai_available({}))

    def test_hermes_stopped(self):
        proc = subprocess.CompletedProcess([], 0, stdout=b'false\n')
        with mock.patch.object(pipeline.shutil, 'which', return_value='/usr/bin/docker'), \
                mock.patch.object(pipeline.subprocess, 'run', return_value=proc):
            self.assertFalse(pipeline.ai_available({}))

    def test_missing_container(self):
        proc = subprocess.CompletedProcess([], 1, stdout=b'')
        with mock.patch.object(pipeline.shutil, 'which', return_value='/usr/bin/docker'), \
                mock.patch.object(pipeline.subprocess, 'run', return_value=proc):
            self.assertFalse(pipeline.ai_available({}))

    def test_docker_exec_into_stopped_container_is_unavailable(self):
        proc = subprocess.CompletedProcess([], 1, stdout=b'', stderr=b'Error response from daemon: container abc is not running')
        with mock.patch.object(pipeline.subprocess, 'run', return_value=proc):
            with self.assertRaises(pipeline.AIUnavailable):
                pipeline.api_json({}, '/chat/completions', {})

    def test_bridge_failure_is_ordinary_error(self):
        proc = subprocess.CompletedProcess([], 1, stdout=b'', stderr=b'HTTP 500 from model')
        with mock.patch.object(pipeline.subprocess, 'run', return_value=proc):
            with self.assertRaises(RuntimeError) as ctx:
                pipeline.api_json({}, '/chat/completions', {})
            self.assertNotIsInstance(ctx.exception, pipeline.AIUnavailable)


class RetryOnBadJsonTest(unittest.TestCase):
    def _reply(self, text):
        return {'choices': [{'message': {'content': text}}]}

    def test_second_request_recovers_and_uses_lower_temperature(self):
        calls = []

        def fake(config, endpoint, payload, timeout=90):
            calls.append(payload['temperature'])
            return self._reply('{{{ broken' if len(calls) == 1 else '{"title": "ok"}')
        with mock.patch.object(pipeline, 'api_json', side_effect=fake):
            result = pipeline.request_analysis({'LINKCOLLECT_AI_MODEL': 'm'}, 'caption', [], [], '', '')
        self.assertEqual(result['title'], 'ok')
        self.assertEqual(len(calls), 2)
        self.assertLess(calls[1], calls[0])

    def test_two_bad_answers_raise(self):
        with mock.patch.object(pipeline, 'api_json', return_value=self._reply('{{{ broken')):
            with self.assertRaises(ValueError):
                pipeline.request_analysis({'LINKCOLLECT_AI_MODEL': 'm'}, 'caption', [], [], '', '')


if __name__ == '__main__':
    unittest.main()
