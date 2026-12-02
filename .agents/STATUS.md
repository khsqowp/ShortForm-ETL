# STATUS — 현재 상태

최종 갱신: 2026-12-02 (Claude Code 2차 세션: 동기화·SSH·OAB 반영). 확인 방법을 각 항목에 적었다. `[추정]`은 확인하지 못한 내용.

## 진행 중 작업 (claim 표)

작업 시작 전 한 줄 추가, 끝나면 상태를 "완료"로 바꾼다. 다른 에이전트의 "진행 중" 행에 걸린 영역은 건드리지 않는다.

| 에이전트 | 범위 | 시작 | 상태 | 비고 |
|---|---|---|---|---|
| Claude Code (Sonnet 5.5) | OAB/Handoff 연결, 서버 `e0c6b7e` 병합(non-force), SSH 별칭 복구, 문서 커밋, 정합성 검증 | 2026-12-02 | 완료 | 다른 Codex 세션은 읽기 전용 검증만 수행 |
| Claude Code (Sonnet 5.5) | `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.agents/*` 신설 | 2026-12-02 | 완료 | 소스코드·설정은 변경하지 않음 |
| Codex | LinkCollect 공통 문서 대조 및 장소 지역검색 요구사항 인수인계 | 2026-12-02 | 진행 중 | 문서만 변경; 소스·서버·Git refs는 변경하지 않음 |

## 저장소 상태 (확인: 2026-12-02, `git`, `ssh` 읽기 전용)

| 위치 | HEAD | 비고 |
|---|---|---|
| Mac `/Users/user/CODE/LinkCollect` | `1836f3a` | `git am`으로 서버 하드닝 반영(아래). 테스트 51개 통과. 미추적: `.DS_Store`, `.fast/`, `.mcp.json`, `.gemini/`, 문서 체계 |
| GitHub `origin/main` | `1836f3a` | 2026-12-02 fast-forward 푸시(`17df34f..1836f3a`), 강제 푸시 없음 |
| 서버 `/home/opc/My_Archive/TELEGRAM_KHSQOWP_LinkCollectbot` | `e0c6b7e` | 작업 트리 깨끗. 서비스 재시작·재배포 안 함 |

**2026-12-02 해소:** 서버 `e0c6b7e`를 `git format-patch` → Mac `git am --3way`로 가져와 `1836f3a`로 반영했다. 파일 3개(`linkcollect_app.py`, `linkcollect_pipeline.py`, `tests/test_hardening_20261125.py`)의 SHA-256이 서버와 일치함을 확인했다(내용 동일, 커밋 해시만 다름). **남은 문제:** 서버 git 이력(`e0c6b7e`)과 GitHub(`1836f3a`)가 같은 내용으로 갈라져 있다. 서버에서 `git pull`이 합쳐지지 않는다. 정리 방법은 `WORKFLOW.md` "동기화 기준"에 있고 사용자 승인 전에는 서버 git을 건드리지 않는다.

**(해소 전 기록, 보존) 불일치:** 서버가 `17df34f` 위에 커밋 1개(`e0c6b7e`, 2026-11-25, 3파일 +242/-32: `linkcollect_app.py`, `linkcollect_pipeline.py`, `tests/test_hardening_20261125.py`)를 더 갖고 있다. Mac에는 이 변경이 없다. Mac에서 서버로 코드를 배포하면 이 변경이 덮어써진다. 먼저 서버 커밋을 가져와 맞춘다(`TASKS.md` T1, `WORKFLOW.md`).

## 서비스 상태 (확인: 2026-12-02 서버 조회)

- `linkcollect.service`(systemd user): active, 2026-11-25 15:07 KST부터 실행 중.
- 일일 백업 `linkcollect-backup.timer`: 매일 약 04:12 KST. 최신 백업 `linkcollect-20261202-041321.sqlite3`.
- Hermes 컨테이너: Up(9일). LinkCollect가 AI 호출·ffmpeg에 사용.
- DB 건수: jobs 196, analyses 196(complete 186, download_failed 10), knowledge_items 158, places 166, place_sources 173, tags 1590.
- 서버 자원: 2 vCPU, RAM 10Gi(사용 1.8Gi), 디스크 173G 중 24% 사용.
- 최근 24시간 로그에 Telegram 폴링 일시 실패 후 재시도 기록 1건(2026-12-02 10:14, 자동 복구). 그 외 오류는 확인하지 못했다.

## 기능 구현 상태

| 기능 | 상태 | 비고 |
|---|---|---|
| Telegram 수신, 큐 워커, 분석 파이프라인 | 동작 | 서버 확인 |
| 다운로드(yt-dlp, X 이미지는 gallery-dl 폴백) | 동작 | 실패 10건은 비공개·로그인 필요 등 `[추정]`, 사유는 `analyses.error`에 분류되어 있음 |
| STT(faster-whisper medium, 언어 자동 감지) + 충실도 가드 | 동작 | |
| 지식·장소 분류, 중복 병합, 재분류 API | 동작 | |
| 네이버 지오코딩 | 동작 | 이름 검색(Local Search)은 구독 미비로 401 `[2026-11-13 기준, 이후 재확인 안 함]` |
| `/map` 개인 지도 | 배포됨 | 실제 네이버 지도 타일 렌더링은 사용자가 확인한 적 없음. NCP 콘솔에 서비스 URL `http://localhost:18787` 등록 필요 |
| 장소 카테고리 그룹·키워드·precision | 동작 | 키워드 누출 사례 일부 남음(`TROUBLESHOOTING.md`) |
| 숨김 상태(`archive/visibility`) | 동작 | |

## 미해결 문제

1. 서버 `e0c6b7e`가 Mac·GitHub에 없음(위 불일치).
2. 장소 좌표 미해결: 2026-11-13 기준 이름 검색 불가로 `no_result` 15건, 지역만 있는 좌표 28건. 이후 요약에서는 13건이 남은 것으로 기록됨 `[추정, 재집계 필요]`. 해결하려면 사용자가 NCP에서 Search API 구독을 추가해야 한다(사용자 작업).
3. 다운로드 실패 10건: 대부분 영구 실패. `f5ecdb55`는 성공으로 오분류된 기록이었다(2026-11-13 메모).
4. 키워드 검증 누출: `이색적인 분위기`, `어둡고 조용해요`, `총 3층 규모`, `야키토리 전문점` 사례.
5. Mac의 `~/.ssh/config` `oracleserver` 별칭 키 경로가 깨져 있음(`TROUBLESHOOTING.md` TS-01).
6. Open Agent Bridge 레지스트리 꺼짐, 프로젝트 `.mcp.json` 없음(`WORKFLOW.md` 세션 간 통신).
7. Mac 저장소의 `.fast/`는 fast-anything 스캔 산출물. 삭제·`.gitignore` 추가는 사용자 지시 대기.

## 성능 참고

fast-anything 스캔(2026-12-01) 결과 상위 후보는 `load_env`, `naver_map_client_id`, `ensure_schema`로 환경 변수·DB 작업이라 Rust 포팅 이득이 없다고 판단했다. 실제 느린 구간은 다운로드, ffmpeg, AI 호출, 지오코딩 같은 I/O 대기로 `[추정]`이며 서버 쪽 작업별 소요 시간 조회는 아직 하지 않았다.

## 2026-12-02 추가 검증 결과 (비밀값 없이 확인)

- **AI 제공자·모델(서버 `.env`의 해당 키만 읽음):** `LINKCOLLECT_AI_PROVIDER=openai`, `LINKCOLLECT_AI_MODEL=sonar`, `LINKCOLLECT_AI_BASE_URL=https://api.perplexity.ai`, `LINKCOLLECT_WHISPER_MODEL=medium`. 즉 운영은 `hermes` 기본값이 아니라 Perplexity Sonar(웹 모델)다. 영상 프레임·오디오 추출은 여전히 hermes 컨테이너의 ffmpeg를 쓴다(코드 확인).
- **장소 좌표:** places 166건. `geocode_status`: resolved 152(좌표 있음), `no_result` 14(좌표 없음). 숨김 0건. 컬럼명은 `latitude`/`longitude`. (이전 기록의 "15건·13건"은 시점이 다른 값, "area-only 28건"은 precision 기준이라 이번에 재집계하지 않았다.)
- **분석 실패 10건 원인(`analyses.error` 그룹):** 8건 "사이트가 공개 미디어를 제공하지 않았거나 로그인 필요", 1건 Instagram 빈 미디어 응답(비로그인 접근 불가 추정, 원문 yt-dlp 메시지 포함), 1건 "메타데이터만 받고 이미지·영상 없음". 모두 접근 제한 계열이며 우회하지 않는 정책(요구사항)에 따라 영구 실패로 둔다.
- **서버 테스트:** 51개 통과(11-25 확인), Mac도 하드닝 반영 후 51개 통과.
