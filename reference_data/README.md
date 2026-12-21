# Korean administrative area reference

Source: Ministry of the Interior and Safety, `jscode20260720.zip`, effective 2026-07-20.
The archive is retained unchanged; SHA-256 is `18b5c31bf8bbc341828513c35dcbd6265d934f27be41c3fc77984ddf1d377783`.

Run `python3 scripts/build_region_reference.py` to regenerate the CSV files.

- `kr_legal_regions_20260720.csv`: active legal-dong hierarchy, including ri rows.
- `kr_admin_regions_20260720.csv`: active administrative-dong hierarchy.
- `kr_admin_legal_mapping_20260720.csv`: official administrative-to-legal mappings.
- `branch_office` rows are source records named 출장소, not 시도. Duplicate Sejong province codes remain as source aliases; child parent codes select the closest matching prefix.
- KIKmix has seven legacy 출장소 rows whose pseudo legal codes do not exist in the active legal-code file; those rows are excluded from the mapping CSV.

Current generated row counts: 20,570 legal, 3,924 administrative, and 21,829 mappings. The 20,570 legal rows contain 16 distinct real 시도 names; Sejong is represented by two source codes. Counts include lower-level 법정리 rows and should not be read as counts of unique names.
