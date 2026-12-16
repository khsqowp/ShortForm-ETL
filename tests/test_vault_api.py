import io
import json
import os
import tempfile
import unittest
from http.server import HTTPServer
from pathlib import Path
import sys
import threading
import types
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

# Python 3.13 removed cgi; the legacy upload parser is not exercised in tests.
if 'cgi' not in sys.modules:
    try:
        import cgi  # noqa: F401
    except ModuleNotFoundError:
        sys.modules['cgi'] = types.ModuleType('cgi')

import linkcollect_app as app
import obsidian_export
import vault_api
from test_obsidian_export import create_fixture_db, insert_sample_job

TOKEN = 'vault-test-token'  # synthetic test value, not a real secret
ALPHA, BETA, GAMMA = 'aaaa11', 'bbbb22', 'cccc33'  # GAMMA is investment


def build_vault(td, include_investment=False):
    """Synthetic export (SQLite -> generated/) plus hand-made curated files. Returns <root>/LinkCollect."""
    db_path = Path(td) / 'linkcollect.sqlite3'
    conn = create_fixture_db(db_path)
    insert_sample_job(conn, ALPHA, title='Alpha Note', category='development', tags=('ml',),
                      url='https://example.com/a', cleaned_content='Alpha body text.')
    insert_sample_job(conn, BETA, title='Beta Note', category='design', tags=('ml',),
                      url='https://example.com/b', cleaned_content='Beta body text.')
    insert_sample_job(conn, GAMMA, title='Gamma Note', category='investment',
                      url='https://example.com/c', cleaned_content='Gamma body text.')
    conn.commit()
    conn.close()
    root = Path(td) / 'vault'
    obsidian_export.export_vault(db_path, root, include_investment=include_investment)
    base = root / obsidian_export.VAULT_SUBDIR
    inbox = base / 'curated' / '_inbox'
    write(inbox / 'clusters' / 'clusters.jsonl', jsonl([
        {'cluster_id': 'c1', 'size': 2, 'members': [ALPHA, BETA], 'notes': ['links/' + ALPHA, 'links/' + BETA],
         'titles': ['stale A', 'stale B'], 'score': 0.5, 'status': 'pending'},
        {'cluster_id': 'c2', 'size': 2, 'members': [ALPHA, GAMMA], 'notes': ['links/' + ALPHA, 'links/' + GAMMA],
         'titles': ['A', 'G'], 'score': 0.4, 'status': 'pending'},
    ]))
    write(inbox / 'proposals' / 'proposals.jsonl', 'not json\n' + jsonl([
        {'proposal_id': 'p1', 'a': ALPHA, 'b': BETA, 'a_title': 'Alpha Note', 'b_title': 'Beta Note',
         'a_note': 'links/' + ALPHA, 'b_note': 'links/' + BETA, 'score': 0.4, 'shared_tags': ['ml'],
         'status': 'pending'},
        {'proposal_id': 'p2', 'a': ALPHA, 'b': GAMMA, 'a_title': 'Alpha Note', 'b_title': 'Gamma Note',
         'a_note': 'links/' + ALPHA, 'b_note': 'links/' + GAMMA, 'score': 0.3, 'shared_tags': [],
         'status': 'pending'},
    ]))
    write(base / 'curated' / 'merged' / 'alpha-beta.md',
          '---\ntitle: "Alpha and Beta"\ncategory: "development"\ntags:\n  - "ml"\n---\n\n'
          '# Alpha and Beta\n\n[[links/' + ALPHA + '|Alpha]] and [[links/' + BETA + '|Beta]]\n')
    write(base / 'curated' / 'merged' / 'gamma.md',
          '---\ntitle: "Gamma"\ncategory: "investment"\n---\n\n[[links/' + GAMMA + ']]\n')
    write(base / 'curated' / 'connections' / 'alpha-link.md',
          '---\ntitle: "Alpha link"\n---\n\n[[links/' + ALPHA + '|Alpha]] [[hubs/category-x]]\n')
    return base


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


def jsonl(rows):
    return ''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows)


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def send(method, path, host=None, auth=None):
    """Drive the real Handler method for one request; returns {status, body}."""
    handler = app.Handler.__new__(app.Handler)
    handler.command = method
    handler.path = path
    handler.headers = {'Host': host or 'localhost:{}'.format(app.PORT)}
    if auth is not None:
        handler.headers['Authorization'] = 'Bearer ' + auth
    handler.wfile = io.BytesIO()
    result = {}
    handler.json = lambda status, value: result.update(status=status, body=value)
    handler.send_error = lambda status, message=None: result.update(status=status, body=None)
    getattr(handler, 'do_' + method)()
    return result


class VaultApiBase(unittest.TestCase):
    include_investment = False

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.base = build_vault(self.tmp, include_investment=self.include_investment)
        self.root = self.base.parent
        for patcher in (
            patch.dict(os.environ, {vault_api.VAULT_ENV: str(self.root)}),
            patch.object(app, 'load_env', return_value={'LINKCOLLECT_API_TOKEN': TOKEN}),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def get(self, path):
        return send('GET', path, auth=TOKEN)

    def index_rows(self):
        return read_jsonl(self.base / 'generated' / 'index.jsonl')


class VaultEndpointShapeTests(VaultApiBase):
    def test_notes_index_is_index_without_investment(self):
        result = self.get('/api/vault/notes')
        self.assertEqual(result['status'], 200)
        ids = [row['id'] for row in result['body']]
        self.assertEqual(sorted(ids), sorted([ALPHA, BETA]))
        self.assertEqual(result['body'], [row for row in self.index_rows() if row['id'] != GAMMA])

    def test_note_detail_frontmatter_and_body(self):
        result = self.get('/api/vault/notes/' + ALPHA)
        self.assertEqual(result['status'], 200)
        frontmatter = result['body']['frontmatter']
        self.assertEqual(frontmatter['id'], ALPHA)
        self.assertEqual(frontmatter['title'], 'Alpha Note')
        self.assertEqual(frontmatter['category'], 'development')
        self.assertEqual(frontmatter['tags'], ['ml'])
        self.assertEqual(frontmatter['url'], 'https://example.com/a')
        self.assertIsInstance(frontmatter['places'], list)
        self.assertTrue(result['body']['body'].startswith('# Alpha Note'))
        self.assertIn('Alpha body text.', result['body']['body'])

    def test_clusters_titles_resolved_from_index(self):
        clusters = self.get('/api/vault/clusters')['body']
        self.assertEqual([c['cluster_id'] for c in clusters], ['c1'])
        self.assertEqual(clusters[0]['titles'], ['Alpha Note', 'Beta Note'])
        self.assertEqual(clusters[0]['members'], [ALPHA, BETA])
        self.assertEqual(clusters[0]['score'], 0.5)

    def test_proposals_as_is_and_unknown_or_investment_refused(self):
        proposals = self.get('/api/vault/proposals')['body']
        self.assertEqual([p['proposal_id'] for p in proposals], ['p1'])
        self.assertEqual(proposals[0]['a'], ALPHA)
        self.assertEqual(proposals[0]['shared_tags'], ['ml'])

    def test_merged_lists_regular_md_only_without_investment(self):
        merged = self.get('/api/vault/merged')
        self.assertEqual(merged['status'], 200)
        self.assertEqual([m['name'] for m in merged['body']], ['alpha-beta.md'])
        note = merged['body'][0]
        self.assertEqual(note['frontmatter']['title'], 'Alpha and Beta')
        self.assertEqual(note['frontmatter']['tags'], ['ml'])
        self.assertTrue(note['body'].startswith('# Alpha and Beta'))

    def test_graph_nodes_and_edges_deterministic(self):
        graph = self.get('/api/vault/graph')['body']
        self.assertEqual(graph, self.get('/api/vault/graph')['body'])
        kinds = {node['id']: node['kind'] for node in graph['nodes']}
        self.assertEqual(kinds, {ALPHA: 'link', BETA: 'link', 'merged/alpha-beta': 'merged',
                                 'connections/alpha-link': 'connection'})
        self.assertEqual(graph['edges'], [
            {'source': 'connections/alpha-link', 'target': ALPHA},
            {'source': 'merged/alpha-beta', 'target': ALPHA},
            {'source': 'merged/alpha-beta', 'target': BETA},
        ])
        titles = {node['id']: node['title'] for node in graph['nodes']}
        self.assertEqual(titles[ALPHA], 'Alpha Note')
        self.assertEqual(titles['merged/alpha-beta'], 'Alpha and Beta')


class VaultEndpointEdgeTests(VaultApiBase):
    def test_title_fallback_stored_then_id_only_when_both_empty(self):
        rows = self.index_rows()
        for row in rows:
            if row['id'] in (ALPHA, BETA):
                row['title'] = ''
        write(self.base / 'generated' / 'index.jsonl', jsonl(rows))
        clusters_path = self.base / 'curated' / '_inbox' / 'clusters' / 'clusters.jsonl'
        records = read_jsonl(clusters_path)
        records[0]['titles'] = ['stale A', '']
        write(clusters_path, jsonl(records))
        self.assertEqual(self.get('/api/vault/clusters')['body'][0]['titles'], ['stale A', BETA])

    def test_note_id_validation_400(self):
        for bad in ('ABCDEF', 'abc', 'a' * 65, 'zzzzzz', '..%2F..%2Fetc', 'aaaaaa/x', '%2e%2e%2fpasswd'):
            with self.subTest(bad=bad):
                self.assertEqual(self.get('/api/vault/notes/' + bad)['status'], 400)

    def test_missing_note_404_and_unknown_route_404(self):
        self.assertEqual(self.get('/api/vault/notes/ffffff')['status'], 404)
        self.assertEqual(self.get('/api/vault/unknown')['status'], 404)

    def test_investment_note_detail_refused(self):
        self.assertEqual(self.get('/api/vault/notes/' + GAMMA)['status'], 404)

    def test_traversal_symlink_escape_refused(self):
        outside = self.tmp / 'outside-secret.md'
        outside.write_text('---\nid: "ffeedd"\n---\nSECRET\n', encoding='utf-8')
        links = self.base / 'generated' / 'links'
        os.symlink(str(outside), str(links / 'ffeedd.md'))
        os.symlink(str(outside), str(self.base / 'curated' / 'merged' / 'escape.md'))
        self.assertEqual(self.get('/api/vault/notes/ffeedd')['status'], 404)
        merged_names = [m['name'] for m in self.get('/api/vault/merged')['body']]
        self.assertNotIn('escape.md', merged_names)
        graph = self.get('/api/vault/graph')['body']
        self.assertNotIn('ffeedd', [n['id'] for n in graph['nodes']])

    def test_symlink_inside_vault_is_followed(self):
        links = self.base / 'generated' / 'links'
        os.symlink(str(links / (ALPHA + '.md')), str(links / 'ddeeff.md'))
        self.assertEqual(self.get('/api/vault/notes/ddeeff')['status'], 200)

    def test_empty_or_missing_merged_is_empty_list(self):
        merged_dir = self.base / 'curated' / 'merged'
        for path in merged_dir.iterdir():
            path.unlink()
        self.assertEqual(self.get('/api/vault/merged')['body'], [])
        merged_dir.rmdir()
        self.assertEqual(self.get('/api/vault/merged')['body'], [])

    def test_merged_cap_and_oversize_skipped(self):
        with patch.object(vault_api, 'MAX_MERGED', 1):
            self.assertEqual(len(self.get('/api/vault/merged')['body']), 1)
        big = self.base / 'curated' / 'merged' / 'zz-big.md'
        big.write_text('x' * (vault_api.MAX_FILE_BYTES + 1), encoding='utf-8')
        names = [m['name'] for m in self.get('/api/vault/merged')['body']]
        self.assertEqual(names, ['alpha-beta.md'])

    def test_oversize_index_413(self):
        index = self.base / 'generated' / 'index.jsonl'
        index.write_text('x' * (vault_api.MAX_FILE_BYTES + 1), encoding='utf-8')
        self.assertEqual(self.get('/api/vault/notes')['status'], 413)

    def test_malformed_frontmatter_is_tolerated(self):
        fields, body = vault_api.parse_note('---\nbroken: "unterminated\nname: plain\nnum: 3\n'
                                            'flag: true\nempty: null\nnoise line\n---\nbody here')
        self.assertEqual(fields['broken'], '"unterminated')
        self.assertEqual(fields, {'broken': '"unterminated', 'name': 'plain', 'num': 3, 'flag': True, 'empty': None})
        self.assertEqual(body, 'body here')
        self.assertEqual(vault_api.parse_note('no frontmatter'), ({}, 'no frontmatter'))


class VaultInvestmentDefenseTests(VaultApiBase):
    """Vault exported with --include-investment: the endpoints must still never serve investment notes."""
    include_investment = True

    def test_investment_hidden_everywhere(self):
        self.assertTrue(any(row['id'] == GAMMA for row in self.index_rows()))
        ids = [row['id'] for row in self.get('/api/vault/notes')['body']]
        self.assertNotIn(GAMMA, ids)
        self.assertEqual(self.get('/api/vault/notes/' + GAMMA)['status'], 404)
        self.assertEqual([c['cluster_id'] for c in self.get('/api/vault/clusters')['body']], ['c1'])
        self.assertEqual([p['proposal_id'] for p in self.get('/api/vault/proposals')['body']], ['p1'])
        merged_names = [m['name'] for m in self.get('/api/vault/merged')['body']]
        self.assertEqual(merged_names, ['alpha-beta.md'])
        graph = self.get('/api/vault/graph')['body']
        self.assertNotIn(GAMMA, [n['id'] for n in graph['nodes']])
        self.assertTrue(all(GAMMA not in (e['source'], e['target']) for e in graph['edges']))


class VaultConfigAndMethodTests(VaultApiBase):
    def test_unset_or_missing_root_is_503_json(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(vault_api.VAULT_ENV, None)
            with patch.object(app, 'load_env', return_value={'LINKCOLLECT_API_TOKEN': TOKEN}), \
                    patch.object(vault_api, 'DEFAULT_VAULT_DIR', str(self.tmp / 'absent')):
                result = self.get('/api/vault/notes')
                self.assertEqual(result['status'], 503)
                self.assertIn('error', result['body'])
        os.environ[vault_api.VAULT_ENV] = str(self.tmp / 'absent')
        result = self.get('/api/vault/graph')
        self.assertEqual((result['status'], list(result['body'])), (503, ['error']))

    def test_auth_required_same_as_existing_api(self):
        denied = send('GET', '/api/vault/notes', host='evil.example')
        self.assertEqual(denied['status'], 403)
        self.assertEqual(denied['body'], {'error': 'forbidden host or origin'})
        self.assertEqual(send('GET', '/api/vault/notes', host='evil.example', auth='wrong')['status'], 403)
        self.assertEqual(send('GET', '/api/vault/notes', host='evil.example', auth=TOKEN)['status'], 200)
        self.assertEqual(send('POST', '/api/vault/notes', host='evil.example')['status'], 403)

    def test_other_methods_405_and_non_vault_unchanged(self):
        for method in ('POST', 'PUT', 'DELETE', 'PATCH', 'HEAD', 'OPTIONS'):
            with self.subTest(method=method):
                self.assertEqual(send(method, '/api/vault/notes', auth=TOKEN)['status'], 405)
        self.assertEqual(send('PUT', '/api/jobs', auth=TOKEN)['status'], 501)

    def test_real_server_token_auth(self):
        try:
            server = HTTPServer(('127.0.0.1', 0), app.Handler)
        except OSError:
            self.skipTest('loopback sockets are not available in this sandbox')
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = 'http://127.0.0.1:{}'.format(server.server_port)
        with patch.object(app, 'PORT', server.server_port):
            request = Request(base + '/api/vault/notes', headers={'Host': 'evil.example', 'Authorization': 'Bearer ' + TOKEN})
            with urlopen(request) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(len(json.loads(response.read().decode('utf-8'))), 2)
            with self.assertRaises(HTTPError) as denied:
                urlopen(Request(base + '/api/vault/notes', headers={'Host': 'evil.example'}))
            self.assertEqual(denied.exception.code, 403)
            denied.exception.close()
            with self.assertRaises(HTTPError) as method_denied:
                urlopen(Request(base + '/api/vault/notes', data=b'{}', method='POST',
                                headers={'Host': '127.0.0.1:{}'.format(server.server_port),
                                         'Authorization': 'Bearer ' + TOKEN}))
            self.assertEqual(method_denied.exception.code, 405)
            method_denied.exception.close()


if __name__ == '__main__':
    unittest.main()
