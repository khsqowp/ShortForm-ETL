#!/usr/bin/env python3
"""Normalize the MOIS Korean administrative-code archive into CSV tables."""
import argparse
import csv
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path


NS = {'x': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
CODE_RE = re.compile(r'^\d{10}$')
DATE_RE = re.compile(r'^\d{8}$')


def _column_index(reference):
    value = 0
    for char in re.match(r'[A-Z]+', reference).group(0):
        value = value * 26 + ord(char) - ord('A') + 1
    return value - 1


def read_xlsx_rows(data):
    """Read the first worksheet using only the standard library."""
    with zipfile.ZipFile(io.BytesIO(data)) as workbook:
        shared = []
        if 'xl/sharedStrings.xml' in workbook.namelist():
            root = ET.fromstring(workbook.read('xl/sharedStrings.xml'))
            shared = [''.join(node.text or '' for node in item.findall('.//x:t', NS))
                      for item in root.findall('x:si', NS)]
        sheet = ET.fromstring(workbook.read('xl/worksheets/sheet1.xml'))
    result = []
    headers = None
    for row in sheet.findall('.//x:sheetData/x:row', NS):
        cells = {}
        for cell in row.findall('x:c', NS):
            value = cell.find('x:v', NS)
            if value is None:
                inline = cell.find('x:is', NS)
                text = ''.join(node.text or '' for node in inline.findall('.//x:t', NS)) if inline is not None else ''
            elif cell.get('t') == 's':
                text = shared[int(value.text)]
            else:
                text = value.text or ''
            cells[_column_index(cell.get('r', 'A1'))] = text.strip()
        if headers is None:
            headers = [cells.get(index, '') for index in range(max(cells, default=-1) + 1)]
            continue
        result.append({header: cells.get(index, '') for index, header in enumerate(headers) if header})
    return result


def parse_regions(records, code_field, hierarchy_fields, source_kind):
    rows = []
    for record in records:
        code = record.get(code_field, '')
        if not code:
            continue
        if not CODE_RE.fullmatch(code):
            raise ValueError('invalid {} code: {}'.format(source_kind, code))
        names = [record.get(field, '').strip() for field in hierarchy_fields]
        named = [(field, name) for field, name in zip(hierarchy_fields, names) if name]
        if not named:
            raise ValueError('missing {} name: {}'.format(source_kind, code))
        if record.get('말소일자', '').strip():
            continue
        created = record.get('생성일자', '').strip()
        if not DATE_RE.fullmatch(created):
            raise ValueError('invalid {} creation date: {}'.format(source_kind, code))
        rows.append({
            'kind': source_kind,
            'code': code,
            'field': named[-1][0],
            'name': named[-1][1],
            'full_name': ' '.join(name for _, name in named),
            'path': tuple(name for _, name in named),
            'created_at': created,
        })
    codes = {row['code'] for row in rows}
    paths = {}
    for row in rows:
        paths.setdefault(row['path'], []).append(row['code'])
    if len(codes) != len(rows):
        raise ValueError('duplicate {} code'.format(source_kind))
    for row in rows:
        parents = paths.get(row['path'][:-1], ()) if len(row['path']) > 1 else ()
        row['parent_code'] = max(parents, key=lambda code: _common_prefix(code, row['code'])) if parents else ''
        field = row.pop('field')
        row['level'] = ('branch_office' if row['name'].endswith('출장소') else
                        {'시도명': 'sido', '시군구명': 'sigungu', '읍면동명': 'eupmyeondong',
                         '동리명': 'ri'}[field])
        row.pop('path')
    if any(row['parent_code'] and row['parent_code'] not in codes for row in rows):
        raise ValueError('missing parent {} code'.format(source_kind))
    return rows


def _common_prefix(left, right):
    for index, (a, b) in enumerate(zip(left, right)):
        if a != b:
            return index
    return min(len(left), len(right))


def parse_mapping(records, admin_codes, legal_codes):
    rows = []
    for record in records:
        admin_code = record.get('행정동코드', '')
        legal_code = record.get('법정동코드', '')
        if not admin_code and not legal_code:
            continue
        if admin_code not in admin_codes:
            raise ValueError('mapping references missing code')
        # KIKmix includes seven legacy 출장소 rows whose pseudo legal code is not in KIKcd_B.
        if legal_code not in legal_codes:
            continue
        rows.append({'admin_code': admin_code, 'legal_code': legal_code,
                     'created_at': record.get('생성일자', '')})
    if len({(row['admin_code'], row['legal_code']) for row in rows}) != len(rows):
        raise ValueError('duplicate admin-to-legal mapping')
    return rows


def write_csv(path, rows, fields):
    with path.open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def build(source_zip, output_dir):
    with zipfile.ZipFile(source_zip) as archive:
        legal = parse_regions(
            read_xlsx_rows(archive.read('KIKcd_B.20260720.xlsx')),
            '법정동코드', ('시도명', '시군구명', '읍면동명', '동리명'), 'legal')
        admin = parse_regions(
            read_xlsx_rows(archive.read('KIKcd_H.20260720.xlsx')),
            '행정동코드', ('시도명', '시군구명', '읍면동명'), 'administrative')
        mapping = parse_mapping(
            read_xlsx_rows(archive.read('KIKmix.20260720.xlsx')),
            {row['code'] for row in admin}, {row['code'] for row in legal})
    output_dir.mkdir(parents=True, exist_ok=True)
    fields = ('kind', 'code', 'parent_code', 'level', 'name', 'full_name', 'created_at')
    write_csv(output_dir / 'kr_legal_regions_20260720.csv', legal, fields)
    write_csv(output_dir / 'kr_admin_regions_20260720.csv', admin, fields)
    write_csv(output_dir / 'kr_admin_legal_mapping_20260720.csv', mapping,
              ('admin_code', 'legal_code', 'created_at'))
    return len(legal), len(admin), len(mapping)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path('reference_data/jscode20260720.zip'))
    parser.add_argument('--output-dir', type=Path, default=Path('reference_data'))
    args = parser.parse_args()
    print('legal, administrative, mappings = {}'.format(build(args.source, args.output_dir)))


if __name__ == '__main__':
    main()
