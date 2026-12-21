# STATUS — 현재 상태

최종 갱신: 2026-12-21 (T14 코드 배포, Naver 재검토, 운영 DB 보정 및 사후 검증 완료). 확인 방법을 각 항목에 적었다. `[추정]`은 확인하지 못한 내용.

## 진행 중 작업 (claim 표)

작업 시작 전 한 줄 추가, 끝나면 상태를 "완료"로 바꾼다. 다른 에이전트의 "진행 중" 행에 걸린 영역은 건드리지 않는다.

| 에이전트 | 범위 | 시작 | 상태 | 비고 |
|---|---|---|---|---|
| Codex | 현재 저장소 내 Claude/Codex 기록·문서·Git 이력 추적 | 2026-12-21 15:26 KST | 완료 | `.agents/HANDOFF.md` 2026-12-21 항목 참조. 저장소 밖 worktree와 서버는 내용 미열람 |
| Codex | Claude Code·Codex CLI 터미널 세션 저장소에서 LinkCollect 로그 위치와 기록 대조 | 2026-12-21 15:31 KST | 완료 | 사용자 요청으로 `~/.claude/projects/`, `~/.codex/sessions/`의 프로젝트 관련 메타데이터·세션 기록을 확인; 요약은 HANDOFF 참조 |
| Codex | 전국 행정구역 태그 검토 코드 커밋·운영 반영·근거 있는 DB 갱신 | 2026-12-21 16:27 KST | 완료 | `41a3046` 배포, DB 백업 후 공식표·Naver·공개 매장 주소 근거로 14건 추가 보정. 모든 166건 시도·시군구 확정, 36건 동까지 확정. API tags 불일치 0건 |
| Claude Code (Sonnet 5.5) | OAB/Handoff 연결, 서버 `e0c6b7e` 병합(non-force), SSH 별칭 복구, 문서 커밋, 정합성 검증 | 2026-12-02 | 완료 | 다른 Codex 세션은 읽기 전용 검증만 수행 |
| Claude Code (Sonnet 5.5) | `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.agents/*` 신설 | 2026-12-02 | 완료 | 소스코드·설정은 변경하지 않음 |
| Codex | LinkCollect 공통 문서 대조 및 장소 지역검색 요구사항 인수인계 | 2026-12-02 | 완료 | 요구사항은 CONTEXT/DECISIONS에 병합. 다른 Codex 세션의 고유 기록은 OAB 활성 에이전트 0명으로 확인 불가(T12 유지) |
| Codex | `ai_notes.py`, `scripts/ai_notes_pilot.py`, `scripts/backfill_ai_notes.py`, `tests/test_ai_notes.py`, `linkcollect_pipeline.py`, `linkcollect_app.py` | 2026-12-04 | 병합 완료, 파일럿 대기 | AI 추가분석 노트 1단계 |
| Codex | `ai_notes.py`, `scripts/ai_notes_pilot.py`, `scripts/backfill_ai_notes.py`, `tests/test_ai_notes.py`, `linkcollect_pipeline.py` 호출부, `.agents/HANDOFF.md` | 2026-12-04 | 완료 | 개선 프롬프트 및 truncated 실패 처리; 커밋 기록은 HANDOFF 참조 |
| Codex | Orca worktree setup/archive 스크립트 필요 여부 확인 | 2026-12-14 | 완료 | 테스트 실행은 Codex가 수행, 문서 3건(`WORKFLOW.md`/`STATUS.md`/`HANDOFF.md`)은 Codex 샌드박스가 `.agents/` 쓰기를 거부해 메인 세션(Claude Code)이 직접 기록 |
| Antigravity | `obsidian_export.py`, `tests/test_obsidian_export.py`, `.agents/STATUS.md`, `.agents/HANDOFF.md` | 2026-12-15 | 완료 | SQLite → Obsidian 단방향 내보내기 구현 (`70dfaac`, 미배포) |
| Claude Code (Haiku 5.5) | `link_proposals.py`, `tests/test_link_proposals.py`, README 사용법 절 (Obsidian 볼트 → 링크 제안, 네트워크·AI 호출 없음) | 2026-12-16 | 완료 | 브랜치 `khsqowp/link-proposals` (`0f07582`, `a2bd11a`, `d61fc58`). 푸시·서버 반영 안 함 |
| Claude Code (Haiku 5.5) | `merge_drafts.py`, `tests/test_merge_drafts.py`, `ai_notes.py`(`chat_completion` 추가만), `scripts/sync_vault.sh`, `tests/test_sync_vault.py`, README 워크플로 절 | 2026-12-16 | 완료 | 브랜치 `khsqowp/merge-drafts` (`0cdf8de`, `0e65cdf`, `fb4f947`, `a29dbcb`, `274f436`). 테스트 177개 통과(python3·3.9 공통). 실 AI 호출·서버 접속·실 rsync 없음, 푸시·서버 반영 안 함 |
| Claude Code (Haiku 5.5) | `merge_drafts.py`(일일 비용·초안 상한, `.linkcollect/merge_spend.json`), `ai_notes.py`(비용 상수 참조만), `link_proposals.py`(후보 생성·상태 보존), `scripts/sync_vault.sh`, `scripts/systemd/linkcollect-vault.*`, 관련 테스트, README, `.agents/STATUS.md`, `.agents/HANDOFF.md` | 2026-12-16 | 완료 | 브랜치 `khsqowp/vault-hardening`(origin/main `8279cf6` 기준), 커밋 `e69e1b3`~`b1f5a99`. 테스트 214개 통과(python3 3.15, /usr/bin/python3 3.9). 푸시·서버 접속·실 AI 호출·timer 설치 없음 |
| Claude Code (Haiku 5.5) | 지식 균형(knowledge balancing): `link_clusters.py`(주제 묶음), `merge_drafts.py`(묶음 병합 초안, 목표 길이 안내), `knowledge_size.py`(길이 정책 800~2500자), `split_drafts.py`(과대 노트 분할 초안), `vault_pipeline.py`(단계별 집계·다음 작업 안내), 관련 테스트, README, `.agents/STATUS.md`, `.agents/HANDOFF.md` | 2026-12-16 | 완료 | 브랜치 `khsqowp/knowledge-balance`(origin/main `c7a52af` 기준). 테스트 302개 통과(python3 3.15, /usr/bin/python3 3.9). 푸시·서버 접속·실 AI 호출 없음 |
| Claude Code (Haiku 5.5) | 볼트 읽기 전용 HTTP 엔드포인트: `vault_api.py`(신규), `linkcollect_app.py`(GET 라우팅·405만), `tests/test_vault_api.py`(신규), `docs/VAULT_API.md` 엔드포인트 절, `.agents/STATUS.md`, `.agents/HANDOFF.md` | 2026-12-16 | 완료 | 브랜치 `khsqowp/vault-endpoints`(origin/main `b664797` 기준), 커밋 `8fb4895`(claim), `1e192b9`, `dee988d`, `6a2a203`, 이 문서 커밋. 테스트 323개 통과(python3 3.15, /usr/bin/python3 3.9). 푸시·서버 접속·AI 호출 없음 |

## 저장소 상태 (이전 세션 확인: 2026-12-02; 현재 Git 요약은 아래 최신 세션 기록)

| 위치 | HEAD | 비고 |
|---|---|---|
| Mac `/Users/user/CODE/LinkCollect` | `8118109` | 공통 문서 체계 `2928fe2`에 이번 인수인계 변경을 추가 커밋 |
| GitHub `origin/main` | `8118109` | 2026-12-02 이번 세션에서 `1836f3a..8118109` fast-forward push 및 성공 출력 확인 |
| 서버 `/home/opc/My_Archive/TELEGRAM_KHSQOWP_LinkCollectbot` | `e0c6b7e` | 작업 트리 깨끗. 서비스 재시작·재배포 안 함 |

**2026-12-02 해소:** 서버 `e0c6b7e`를 `git format-patch` → Mac `git am --3way`로 가져와 `1836f3a`로 반영했다. 파일 3개(`linkcollect_app.py`, `linkcollect_pipeline.py`, `tests/test_hardening_20261125.py`)의 SHA-256이 서버와 일치함을 확인했다(내용 동일, 커밋 해시만 다름). **남은 문제:** 서버 git 이력(`e0c6b7e`)과 GitHub(`1836f3a`)가 같은 내용으로 갈라져 있다. 서버에서 `git pull`이 합쳐지지 않는다. 정리 방법은 `WORKFLOW.md` "동기화 기준"에 있고 사용자 승인 전에는 서버 git을 건드리지 않는다.

**(해소 전 기록, 보존)** 이 문단의 “Mac에는 이 변경이 없다”는 2026-12-02 `1836f3a` 동기화 전 상태다. 하드닝은 이미 Mac/GitHub에 반영됐다. 커밋 이력 정리만 T10에 남아 있다.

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

## 미해결 문제 (상태 확인일이 붙은 항목은 최신 섹션과 대조)

### 2026-12-22 T14 잔여 행 후속 검증 (Oracle SSH, SQLite, HTTP)

- 운영 코드 HEAD `41a3046`; 코드·공식 CSV SHA-256은 로컬과 서버가 일치한다. 2026-12-21 사전 DB 백업은 `/home/opc/backups/linkcollect-20261221-pre-region-tags-41a3046/`, 잔여 검토 전 백업은 `/home/opc/backups/linkcollect-20261222-pre-location-recheck/`에 있다. 두 번째 백업 SHA-256 `3e77617490e2ebad876cef69a7722f0099cd75d42145830ecc357bd3d0c77894`.
- 사후 DB 집계: places 166, `region_sido` 166, `region_sigungu` 166, `region_dong` 36, `PRAGMA integrity_check=ok`. `/api/places` 166건 응답의 tags와 지역 컬럼 간 불일치 0건.
- 2026-12-21 Naver Reverse Geocoding 9건은 시도·시군구를 확인했다. 넓은 지역명 좌표 7건은 동을 비워 두고, 정확한 길동 질의와 도로명 주소가 있는 테라로사 2건만 동을 기록했다. Forward Geocoding은 대상 14건과 유효 주소 대조 1건 모두 `totalCount=0`. Naver API HUB Local Search 22건은 HTTP 401.
- 2026-12-22 최초 미확정 13건을 원본 Instagram 장소 목록과 공개 매장 주소로 다시 대조했다. 11건은 매장명·주소를 맞춰 법정동까지 적용했다. 나머지 2건은 이름 불일치 또는 부정확한 전사 때문에 동을 추정하지 않았고, 원본의 건대/잠실 문맥으로 구군까지만 적용했다. 별도 `인천 검단` 1건도 행정안전부 표의 2026-07-01 시행 `검단구`로 보완했다. 결과적으로 166곳 모두 시도·시군구가 채워졌다.
- 지역 필드 전체가 2026-07-20 공식 법정/행정 코드표의 이름 및 상위 구군과 일치했다(시도·시군구·동 값 불일치 각 0건).
- 서버에서 `systemctl` 조회 시 `linkcollect.service` 유닛을 찾지 못했으나, 당시 실행 프로세스 `/usr/bin/python3 .../linkcollect_app.py`와 `GET /health`의 `{"status":"ok"}`를 확인했다. 따라서 프로세스와 HTTP health는 확인했고 systemd unit 상태는 미확인이다.
- 전체 테스트 `python3 -m unittest discover -s tests`: 329개 통과(서버).

1. 서버 git 이력 `e0c6b7e`와 Mac/GitHub의 하드닝 커밋 이력이 다르다. 코드 내용이 같다는 선행 확인은 있으나 이력 정리는 T10이며 사용자 승인 전 서버 변경 금지.
2. 장소 좌표 `no_result` 14건은 Naver Forward Geocoding에서도 결과가 없었다(2026-12-21). Naver API HUB Local Search는 401이었다. 2026-12-22 기준 위치 태그 시도·시군구는 모두 채웠으나, 모호한 두 장소의 동은 정확한 주소 확인 전까지 비워 두었다. 지역 내 하위 행정동 검색 기능은 별도 신규 요구사항이며 미구현.
3. 다운로드 실패 10건과 키워드 검증 누출 사례는 2026-12-02 선행 점검의 기록이며 현재 상태는 재확인하지 않았다.
4. 로컬 `.fast/` 정리 여부는 미결(T8). `.DS_Store`, `.gemini/`, `.mcp.json`도 현재 미추적 항목으로 남아 있으나 이번 요청에서 변경하지 않았다.
5. OAB 레지스트리는 이번 세션에서 실행 확인, 활성 에이전트 0명. 다른 Codex 세션의 자체 작업 이력은 조회하지 못했다(T12).

## 성능 참고

fast-anything 스캔(2026-12-01) 결과 상위 후보는 `load_env`, `naver_map_client_id`, `ensure_schema`로 환경 변수·DB 작업이라 Rust 포팅 이득이 없다고 판단했다. 실제 느린 구간은 다운로드, ffmpeg, AI 호출, 지오코딩 같은 I/O 대기로 `[추정]`이며 서버 쪽 작업별 소요 시간 조회는 아직 하지 않았다.

## 2026-12-02 추가 검증 결과 (비밀값 없이 확인)

- **AI 제공자·모델(서버 `.env`의 해당 키만 읽음):** `LINKCOLLECT_AI_PROVIDER=openai`, `LINKCOLLECT_AI_MODEL=sonar`, `LINKCOLLECT_AI_BASE_URL=https://api.perplexity.ai`, `LINKCOLLECT_WHISPER_MODEL=medium`. 즉 운영은 `hermes` 기본값이 아니라 Perplexity Sonar(웹 모델)다. 영상 프레임·오디오 추출은 여전히 hermes 컨테이너의 ffmpeg를 쓴다(코드 확인).
- **장소 좌표:** places 166건. `geocode_status`: resolved 152(좌표 있음), `no_result` 14(좌표 없음). 숨김 0건. 컬럼명은 `latitude`/`longitude`. (이전 기록의 "15건·13건"은 시점이 다른 값, "area-only 28건"은 precision 기준이라 이번에 재집계하지 않았다.)
- **분석 실패 10건 원인(`analyses.error` 그룹):** 8건 "사이트가 공개 미디어를 제공하지 않았거나 로그인 필요", 1건 Instagram 빈 미디어 응답(비로그인 접근 불가 추정, 원문 yt-dlp 메시지 포함), 1건 "메타데이터만 받고 이미지·영상 없음". 모두 접근 제한 계열이며 우회하지 않는 정책(요구사항)에 따라 영구 실패로 둔다.
- **서버 테스트:** 51개 통과(11-25 확인), Mac도 하드닝 반영 후 51개 통과.

## 2026-12-02 현재 세션 기록 및 최신 상태 정정

- 현재 세션은 요구사항 인수인계를 보완했다. 화면·STT·장소 지역검색 요구사항은 `CONTEXT.md`, 결정 배경은 `DECISIONS.md`에 기록했다.
- OAB 레지스트리는 실행 상태였지만 활성 에이전트는 0명이었다. 다른 Codex 세션의 고유 조사·편집 내용은 브리지로 확인하지 못했다. `TASKS.md` T12에 이 한계를 남겼다.
- 로컬 브랜치 `main`의 이번 세션 커밋은 `8118109`이며 GitHub `origin/main` push 성공을 확인했다. `.DS_Store`, `.fast/`, `.gemini/`, `.mcp.json`은 기존 미추적 항목으로 그대로 남겨 뒀다.
- 서버·서비스·DB·운영 설정은 이번 세션에서 재확인하지 않았다. 이 문서의 서버 정보와 코드 해시 일치 주장은 선행 세션의 2026-12-02 기록으로만 취급한다.
- 로컬 소스 대조 기준 `1836f3a`: `/api/places`는 `include_hidden` 외 지역 검색을 지원하지 않고 `/map`은 카테고리 그룹만 필터링한다. 행정구역 계층 검색 및 검색 결과와 지도·목록 연동은 미구현이다. 이번 세션은 문서만 변경했으며 테스트·배포는 실행하지 않았다.
- 이 문서의 “장소 검색 API 구독 미비”, “SSH 별칭 손상”, “OAB down”은 이전 시점 기록이다. SSH/OAB 연결 설정은 선행 세션에서 복구됐다고 보고했지만, 이번 세션은 SSH 접속 및 NCP 구독 상태를 확인하지 않았다. 현재 OAB 확인에서는 레지스트리 up, 에이전트 0명이었다.
