# TASKS — 작업 목록

갱신: 2026-12-21. 우선순위 P0(먼저) / P1 / P2. 담당은 시작할 때 `STATUS.md` claim에 적는다.

## 진행 중

| ID | 우선 | 작업 | 메모 |
|---|---|---|---|
| T14 | P0 | 전국 행정구역 표 기준 장소 태그 정밀 검토·커밋·운영 반영·DB 보정 | 로컬 대조/수정 구현 완료. 커밋·푸시 후 서버 source 검증과 백업을 거쳐 128개 표기 정규화, 2개 시군구 세분화를 수동 적용. 22개 판정불가 값 보존. Oracle 작업 전 토큰 재발급 확인 필요 |

## 예정

| ID | 우선 | 작업 | 메모 |
|---|---|---|---|
| T1 | P0 | **[완료 2026-12-02]** 서버 커밋 `e0c6b7e`를 Mac·GitHub에 반영(`1836f3a`, fast-forward 푸시). 서버 git 이력 정리만 T10으로 이관. 원래 메모: | 서버가 앞서 있다. 서버에서 `git format-patch -1 e0c6b7e`로 받거나 서버에서 푸시한 뒤 Mac에서 pull. 푸시는 사용자 승인 후. 푸시 시 `git -c credential.helper='!gh auth git-credential' push` |
| T2 | P0 | **[완료 2026-12-02]** Mac `oracleserver` SSH 별칭 복구 | 키 경로가 깨짐(`TROUBLESHOOTING.md` TS-01). `~/.ssh/config` 수정은 사용자 승인 후 |
| T3 | P1 | **[완료 2026-12-02]** Open Agent Bridge 연결(Claude `.mcp.json`, Codex, agy, Gemini CLI) | `.mcp.json`이 생기므로 사용자 확인 후. `WORKFLOW.md` 참고 |
| T4 | P1 | **[완료 2026-12-02]** 장소 좌표 재집계: resolved 152, no_result 14 | area-only(precision) 기준 재집계는 미실시 |
| T5 | P1 | NCP Search API 구독 | **사용자 작업.** 구독되면 코드 변경 없이 이름 검색이 동작한다 |
| T6 | P2 | 키워드 검증 누출 보강 | `place_keywords.py`의 일반어·서술형 필터. 테스트부터 추가 |
| T7 | P2 | 서버 작업별 소요 시간 조회(성능) | 읽기 전용 SQL/로그 분석 |
| T8 | P2 | Mac `.fast/` 정리 또는 `.gitignore` 추가 | 사용자 지시 대기 |
| T10 | P1 | 서버 git 이력 정리(`reset --soft origin/main`) | `WORKFLOW.md` 동기화 기준. 사용자 승인 후, 서버 파일 SHA-256이 GitHub와 같을 때만 |
| T11 | P2 | README 정정: openai 모드 영상 프레임 추출 설명(낡음), 운영 제공자 | 코드 확인 결과는 `ARCHITECTURE.md` |
| T12 | P1 | 다른 Codex 세션의 "장소 지역검색 요구사항" 고유 작업 내역 확인·반영 | 사용자 대화의 제품 요구사항은 `CONTEXT.md`에 반영(2026-12-02). 해당 Codex 세션의 자체 조사·수정 내역은 OAB 활성 에이전트 0명이라 확인 불가; 재접속 시 검토 후 보완 |
| T13 | P2 | 지식 균형 실데이터 검증: 묶음·병합·분할을 서버 볼트에서 dry-run 후 소액 `--live`로 확인 | 실제 요율·파트 크기·URL 보존을 mock 밖에서 확인. 비용이 드는 일이므로 사용자 승인 후 |
| T9 | P2 | README의 환경 변수 표에 `LINKCOLLECT_WHISPER_CACHE`, `LINKCOLLECT_NCP_SEARCH_API_KEY_ID`/`_KEY`, `LINKCOLLECT_API_TOKEN` 실사용 여부 대조 | 코드 grep 후 갱신 |

## 완료 (최근순, 커밋 기준)

| 날짜 | 작업 | 커밋 |
|---|---|---|
| 2026-12-04 | AI 추가분석 노트 1단계(파일럿·백필 도구 포함), main 병합 및 전체 테스트 | `ea4ba96`, `5509ea9`, `29e2800` |
| 2026-12-02 | 서버 하드닝 Mac·GitHub 동기화, SSH 별칭 복구, OAB·Handoff 연결, 운영 설정·좌표·실패 원인 검증 | `1836f3a` + 문서 커밋 |
| 2026-12-02 | 공통 컨텍스트 문서 체계(`AGENTS.md`, `.agents/*`) 신설 | 문서 커밋 참조 |
| 2026-11-25 | AI 장애 처리, JSON 파싱, DB 동시성, 지오코딩 재시도 하드닝 (서버만) | `e0c6b7e` |
| 2026-11-13 | STT 충실도 가드, 다운로드 오류 분류·재시도, Naver Local Search 폴백 | `17df34f` |
| 2026-11-13 | 장소 키워드 정규화·개수 제한 | `e588515` |
| 2026-11-13 | 키워드 검증(유형어, 일반어, 원문 근거) | `534c0e2` |
| 2026-11-13 | 키워드 백필 도구와 테스트 | `cb8d7d2`, `b0565ab`, `fb820b6`, `20580dc` |
| 2026-11-13 | 개인 장소 지도, 카테고리 그룹, 키워드, precision | `3bf3493`, `ec31950` |
| 이전 | 비전 입력 백필, gallery-dl 폴백, 캐러셀 분석, STT 자막 보존, 프레임 샘플링 등 | `git log` 참고 |
