"""Read-only JSON views over the Obsidian vault, served by linkcollect_app.py (GET /api/vault/*).

handle(path, root) returns (status, value) and never writes. Every read is confined to
<root>/LinkCollect (resolved, containment checked, symlinks escaping it refused). Notes in the
investment category are never returned. Stdlib only, Python 3.9 compatible.
"""
import json
import os
import re
from pathlib import Path

import obsidian_export as oe

VAULT_ENV = 'LINKCOLLECT_VAULT_DIR'
DEFAULT_VAULT_DIR = '/home/opc/My_Archive/linkcollect-vault'
API_PREFIX = '/api/vault/'
NOTE_PREFIX = API_PREFIX + 'notes/'
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_MERGED = 500
NOTE_ID_RE = re.compile(r'[0-9a-f]{6,64}')
FRONTMATTER_KEY_RE = re.compile(r'[A-Za-z0-9_]+')
NUMBER_RE = re.compile(r'-?[0-9]+(?:\.[0-9]+)?')
WIKILINK_RE = re.compile(r'\[\[([^\]\n]+)\]\]')
INDEX_REL = Path('generated') / 'index.jsonl'
LINKS_REL = Path('generated') / 'links'
CLUSTERS_REL = Path('curated') / '_inbox' / 'clusters' / 'clusters.jsonl'
PROPOSALS_REL = Path('curated') / '_inbox' / 'proposals' / 'proposals.jsonl'
MERGED_REL = Path('curated') / 'merged'
CONNECTIONS_REL = Path('curated') / 'connections'


class TooLarge(Exception):
    """A vault file is over MAX_FILE_BYTES; the request fails rather than reading it whole."""


def vault_base(root):
    """Resolved <root>/LinkCollect, or None when root is empty or the folder is missing."""
    try:
        base = (Path(root) / oe.VAULT_SUBDIR).resolve()
    except (OSError, RuntimeError):
        return None
    return base if base.is_dir() else None


def read_text(base, rel):
    """UTF-8 text of base/rel, or None when missing or resolving outside base."""
    try:
        path = (base / rel).resolve()
    except (OSError, RuntimeError):
        return None
    if not path.is_relative_to(base) or not path.is_file():
        return None
    with path.open('rb') as handle:
        data = handle.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise TooLarge(str(rel))
    return data.decode('utf-8', errors='replace')


def md_names(folder):
    """Sorted names of regular *.md files directly in folder (symlinks are not regular)."""
    if not folder.is_dir():
        return []
    with os.scandir(folder) as entries:
        return sorted(e.name for e in entries
                      if e.name.endswith('.md') and e.is_file(follow_symlinks=False))


def _scalar(raw):
    if raw == 'null':
        return None
    if raw in ('true', 'false'):
        return raw == 'true'
    if raw == '[]':
        return []
    if raw.startswith('"'):
        try:
            return json.loads(raw)
        except ValueError:
            return raw
    if NUMBER_RE.fullmatch(raw):
        return float(raw) if '.' in raw else int(raw)
    return raw


def parse_note(text):
    """(frontmatter dict, body) for the export's flat YAML style. Tolerant: never raises."""
    lines = text.split('\n')
    end = next((i for i in range(1, len(lines)) if lines[i].rstrip('\r') == '---'), None)
    if not lines or lines[0].rstrip('\r') != '---' or end is None:
        return {}, text
    fields, list_key = {}, None
    for line in lines[1:end]:
        if list_key is not None and line.startswith('  - '):
            fields[list_key].append(_scalar(line[4:].strip()))
            continue
        list_key = None
        key, sep, raw = line.partition(':')
        if not sep or not FRONTMATTER_KEY_RE.fullmatch(key):
            continue
        raw = raw.strip()
        if raw == '':
            fields[key] = []
            list_key = key
        else:
            fields[key] = _scalar(raw)
    return fields, '\n'.join(lines[end + 1:]).lstrip('\n')


def _jsonl(base, rel):
    """Object rows of a JSONL file; malformed or non-object lines are skipped."""
    text = read_text(base, rel)
    rows = []
    for line in (text or '').splitlines():
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            rows.append(value)
    return rows


def _index_by_id(base):
    """{id: index row} for every row, investment rows included (used for classification only)."""
    records = {}
    for row in _jsonl(base, INDEX_REL):
        note_id = row.get('id')
        if isinstance(note_id, str) and note_id and note_id not in records:
            records[note_id] = row
    return records


def _is_investment(category):
    return oe.is_investment_category(category)


def _servable(records, note_id):
    """True only for a note the index knows and that is not investment (unknown ids are refused)."""
    row = records.get(note_id)
    return row is not None and not _is_investment(row.get('category'))


def index_notes(base):
    return [row for row in _jsonl(base, INDEX_REL) if not _is_investment(row.get('category'))]


def note_detail(base, note_id):
    """{frontmatter, body} for generated/links/<id>.md, or None when absent or investment."""
    row = _index_by_id(base).get(note_id)
    if row is not None and _is_investment(row.get('category')):
        return None
    text = read_text(base, LINKS_REL / (note_id + '.md'))
    if text is None:
        return None
    frontmatter, body = parse_note(text)
    if _is_investment(frontmatter.get('category')):
        return None
    return {'frontmatter': frontmatter, 'body': body}


def _title(records, member, stored):
    """Index title, else the cluster's stored title, else the id (only when both are empty)."""
    for candidate in (records[member].get('title'), stored):
        if isinstance(candidate, str) and candidate.strip():
            return candidate
    return member


def clusters(base):
    records = _index_by_id(base)
    result = []
    for rec in _jsonl(base, CLUSTERS_REL):
        members = rec.get('members')
        if not isinstance(members, list) or not members:
            continue
        if not all(isinstance(m, str) and _servable(records, m) for m in members):
            continue
        stored = rec.get('titles') if isinstance(rec.get('titles'), list) else []
        titles = [_title(records, m, stored[i] if i < len(stored) else None)
                  for i, m in enumerate(members)]
        result.append(dict(rec, titles=titles))
    return result


def proposals(base):
    records = _index_by_id(base)
    return [rec for rec in _jsonl(base, PROPOSALS_REL)
            if isinstance(rec.get('a'), str) and isinstance(rec.get('b'), str)
            and _servable(records, rec['a']) and _servable(records, rec['b'])]


def merged(base):
    result = []
    for name in md_names(base / MERGED_REL):
        if len(result) >= MAX_MERGED:
            break
        try:
            text = read_text(base, MERGED_REL / name)
        except TooLarge:
            continue
        if text is None:
            continue
        frontmatter, body = parse_note(text)
        if _is_investment(frontmatter.get('category')):
            continue
        result.append({'name': name, 'frontmatter': frontmatter, 'body': body})
    return result


def _graph_sources(base):
    """(node id, kind, title, body) for every servable note in the three graph folders."""
    records = _index_by_id(base)
    sources = []
    for rel, prefix, kind in ((LINKS_REL, '', 'link'),
                              (MERGED_REL, 'merged/', 'merged'),
                              (CONNECTIONS_REL, 'connections/', 'connection')):
        for name in md_names(base / rel):
            try:
                text = read_text(base, rel / name)
            except TooLarge:
                continue
            if text is None:
                continue
            stem = name[:-3]
            frontmatter, body = parse_note(text)
            if _is_investment(frontmatter.get('category')):
                continue
            row = records.get(stem, {}) if kind == 'link' else {}
            if _is_investment(row.get('category')):
                continue
            title = next((t for t in (row.get('title'), frontmatter.get('title'))
                          if isinstance(t, str) and t.strip()), stem)
            sources.append((prefix + stem, kind, title, body))
    return sources


def graph(base):
    sources = _graph_sources(base)
    nodes = {node_id: {'id': node_id, 'title': title, 'kind': kind}
             for node_id, kind, title, _body in sources}
    edges = set()
    for node_id, _kind, _title, body in sources:
        for inner in WIKILINK_RE.findall(body):
            target = inner.split('|', 1)[0].split('#', 1)[0].strip()
            if target.startswith('links/'):
                target = target[len('links/'):]
            if target in nodes and target != node_id:
                edges.add((node_id, target))
    return {
        'nodes': [nodes[key] for key in sorted(nodes)],
        'edges': [{'source': s, 'target': t} for s, t in sorted(edges)],
    }


def _route(base, path):
    if path == API_PREFIX + 'notes':
        return 200, index_notes(base)
    if path.startswith(NOTE_PREFIX):
        note_id = path[len(NOTE_PREFIX):]
        if not NOTE_ID_RE.fullmatch(note_id):
            return 400, {'error': 'note id must be 6-64 lowercase hex characters'}
        note = note_detail(base, note_id)
        return (200, note) if note is not None else (404, {'error': 'note not found'})
    routes = {
        API_PREFIX + 'clusters': clusters,
        API_PREFIX + 'proposals': proposals,
        API_PREFIX + 'merged': merged,
        API_PREFIX + 'graph': graph,
    }
    if path in routes:
        return 200, routes[path](base)
    return 404, {'error': 'not found'}


def handle(path, root):
    """(status, value) for a GET on an /api/vault path. root empty means DEFAULT_VAULT_DIR."""
    base = vault_base(root or DEFAULT_VAULT_DIR)
    if base is None:
        return 503, {'error': 'vault not configured or missing'}
    try:
        return _route(base, path)
    except TooLarge:
        return 413, {'error': 'vault file exceeds 2MB limit'}
    except (OSError, ValueError):
        return 500, {'error': 'vault read failed'}
