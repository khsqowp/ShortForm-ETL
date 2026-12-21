import unittest

from scripts.build_region_reference import parse_mapping, parse_regions


class BuildRegionReferenceTests(unittest.TestCase):
    def test_parses_hierarchy_and_parent_codes(self):
        source = [
            {'법정동코드': '1100000000', '시도명': '서울특별시', '생성일자': '19880423'},
            {'법정동코드': '1111000000', '시도명': '서울특별시', '시군구명': '종로구', '생성일자': '19880423'},
            {'법정동코드': '1111010100', '시도명': '서울특별시', '시군구명': '종로구', '읍면동명': '청운동', '생성일자': '19880423'},
            {'법정동코드': '1111010101', '시도명': '서울특별시', '시군구명': '종로구', '읍면동명': '청운동', '동리명': '청운1리', '생성일자': '19880423'},
        ]
        rows = parse_regions(source, '법정동코드', ('시도명', '시군구명', '읍면동명', '동리명'), 'legal')
        self.assertEqual([row['level'] for row in rows], ['sido', 'sigungu', 'eupmyeondong', 'ri'])
        self.assertEqual(rows[2]['parent_code'], '1111000000')
        self.assertEqual(rows[3]['full_name'], '서울특별시 종로구 청운동 청운1리')

    def test_maps_admin_codes_to_existing_legal_codes(self):
        admin = parse_regions([
            {'행정동코드': '1100000000', '시도명': '서울특별시', '생성일자': '19880423'},
            {'행정동코드': '1111000000', '시도명': '서울특별시', '시군구명': '종로구', '생성일자': '19880423'},
            {'행정동코드': '1111051500', '시도명': '서울특별시', '시군구명': '종로구', '읍면동명': '청운효자동', '생성일자': '20081101'},
        ], '행정동코드', ('시도명', '시군구명', '읍면동명'), 'administrative')
        legal = parse_regions([
            {'법정동코드': '1100000000', '시도명': '서울특별시', '생성일자': '19880423'},
            {'법정동코드': '1111000000', '시도명': '서울특별시', '시군구명': '종로구', '생성일자': '19880423'},
            {'법정동코드': '1111010100', '시도명': '서울특별시', '시군구명': '종로구', '읍면동명': '청운동', '생성일자': '19880423'},
        ], '법정동코드', ('시도명', '시군구명', '읍면동명', '동리명'), 'legal')
        rows = parse_mapping([{
            '행정동코드': '1111051500', '법정동코드': '1111010100', '생성일자': '20081101'}],
            {row['code'] for row in admin}, {row['code'] for row in legal})
        self.assertEqual(rows, [{
            'admin_code': '1111051500', 'legal_code': '1111010100', 'created_at': '20081101'}])

    def test_ignores_legacy_branch_office_pseudo_legal_code(self):
        rows = parse_mapping([{
            '행정동코드': '2811400000', '법정동코드': '2811400000', '생성일자': '20060712'}],
            {'2811400000'}, set())
        self.assertEqual(rows, [])

    def test_preserves_multiword_sigungu_and_sejong_parent(self):
        rows = parse_regions([
            {'법정동코드': '3611000000', '시도명': '세종특별자치시', '생성일자': '20120701'},
            {'법정동코드': '3611025000', '시도명': '세종특별자치시', '읍면동명': '조치원읍', '생성일자': '20120701'},
            {'법정동코드': '4146000000', '시도명': '경기도', '시군구명': '용인시 처인구', '생성일자': '20051031'},
            {'법정동코드': '4146125000', '시도명': '경기도', '시군구명': '용인시 처인구', '읍면동명': '포곡읍', '생성일자': '20051031'},
        ], '법정동코드', ('시도명', '시군구명', '읍면동명', '동리명'), 'legal')
        self.assertEqual(rows[1]['parent_code'], '3611000000')
        self.assertEqual(rows[2]['name'], '용인시 처인구')
        self.assertEqual(rows[3]['parent_code'], '4146000000')

    def test_resolves_duplicate_sejong_sido_alias_to_closest_code(self):
        rows = parse_regions([
            {'법정동코드': '3600000000', '시도명': '세종특별자치시', '생성일자': '20120701'},
            {'법정동코드': '3611000000', '시도명': '세종특별자치시', '생성일자': '20120701'},
            {'법정동코드': '3611025000', '시도명': '세종특별자치시', '읍면동명': '조치원읍', '생성일자': '20120701'},
        ], '법정동코드', ('시도명', '시군구명', '읍면동명', '동리명'), 'legal')
        self.assertEqual(rows[2]['parent_code'], '3611000000')


if __name__ == '__main__':
    unittest.main()
