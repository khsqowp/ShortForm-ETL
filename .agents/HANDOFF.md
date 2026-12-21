# HANDOFF — 다음 세션 인수인계

갱신: 2026-12-21, Codex(전국 행정구역 기준표 및 장소 태그 대조 추가). 이 파일은 "지금 바로 이어갈 정보"와 세션 기록을 담는다. 세부는 다른 문서로 링크한다.

## 30초 요약

- LinkCollect = Telegram 링크 아카이브 봇. Mac 소스 `/Users/user/CODE/LinkCollect`, 운영은 Oracle 서버 `linkcollect.service`(active, 2026-11-25부터).
- 서버 하드닝(`e0c6b7e`)은 2026-12-02 Mac·GitHub(`1836f3a`)에 반영됐다. 내용 동일, 커밋 해시만 다르다. 서버 git 이력 정리는 승인 대기(T10). → `STATUS.md`, `WORKFLOW.md` 동기화 기준
- `ssh oracleserver`는 2026-12-02에 복구됐다(TS-01). 운영 AI는 `openai`/`sonar`(Perplexity)다. OAB 레지스트리는 `oab status`로 확인.
- 하위 에이전트는 Codex만. 범위 밖에 파일을 만들지 않는다. → `AGENTS.md`
- 문서 체계는 커밋 대상이다(`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.agents/`, `.gitignore`만 지정, `git add -A` 금지). 커밋 여부는 `git log`로 확인.

## 바로 시작하는 순서

1. `git status`, `git log --oneline -3` (Mac) 그리고 서버 HEAD 비교(`INFRA.md` 명령).
2. `STATUS.md` claim 표에 자기 줄 추가.
3. 작업. 서버 반영이면 `WORKFLOW.md` 배포 절차.
4. 끝나면 아래 "세션 기록"에 추가하고 `STATUS.md`·`TASKS.md` 갱신.

## 사용자에게 확인이 필요한 결정 대기 항목

- T10: 서버 git 이력 정리 승인(`WORKFLOW.md` 동기화 기준).
- T8: Mac `.fast/` 삭제 또는 `.gitignore` 추가.
- 공통 컨텍스트 갱신 커밋 `8118109`를 2026-12-02 `origin/main`에 fast-forward push 완료. 미추적 개인·설정 파일은 포함하지 않음.
- (해결됨 2026-12-02: T1 서버 하드닝 반영, T2 SSH 별칭, T3 OAB 연결)

## 사용자만 할 수 있는 일

- 이 디렉터리에서 `claude`를 실행해 프로젝트 `.mcp.json`의 `open-agent-bridge`를 승인(현재 Pending approval).
- NCP 콘솔에서 Search API 구독 추가(장소 이름 검색 복구).
- NCP 콘솔에 서비스 URL `http://localhost:18787` 등록 확인(지도 타일).

## 주의 (실수하기 쉬운 것)

- 서버 `.env`는 공용이다. LinkCollect 변수 외에는 열지 않는다. 값은 어디에도 적지 않는다.
- Python 3.9 호환 유지. Mac 통과 ≠ 서버 통과.
- `data/`, `tools/`, `.env`는 배포로 덮어쓰지 않는다.
- Mac에 거래 관련 파일 금지. 사용자가 시키지 않은 Desktop 쓰기 금지.
- Desktop의 `<LOCAL_ORACLE_DIR>/graphify-out/`은 과거 사고 산출물이다. 사용자 지시 전에는 지우지 않는다. 이 프로젝트의 문서·코드가 아니다.

## 알려진 불확실성 (확인하지 못한 것)

- area-only(precision 기준) 좌표 건수 재집계(resolved/no_result는 확인함).
- 서버 linger 설정.
- 별도 Codex 세션의 "장소 지역검색 요구사항" 자체 조사·편집 내역(T12). 이번 대화에서 사용자가 확정한 제품 요구사항은 CONTEXT/DECISIONS에 반영했지만, OAB 활성 세션이 0명이라 별도 세션 기록은 확인하지 못했다.
- OAB 에이전트가 실제로 서로 메시지를 주고받는지(레지스트리 연결·등록만 확인, 송수신 테스트 미실시).
- 이 문서의 서버 사실은 2026-12-02 시점이다. 오래되면 다시 확인한다.

## 세션 기록 (최신이 위)

### 2026-12-21~22 — Codex: 전국 행정구역 기준표, Naver 재검토 및 운영 DB 보정

- 목표: 공식 행정구역 코드를 기준으로 기존 장소 지역 태그의 오염 원인을 찾고, 주소 근거가 있는 값만 정규화한다.
- 원본: 행정안전부 `jscode20260720.zip` (SHA-256 `18b5c31bf8bbc341828513c35dcbd6265d934f27be41c3fc77984ddf1d377783`); 적용 기준일 2026-07-20. `reference_data/README.md`에 설명과 예외를 기록했다.
- 표: 법정동 20,570행(시도 17 코드/16 이름, 시군구 272, 읍면동 5,067, 리 15,212, 출장소 2), 행정동 3,924행(시도 17, 시군구 268, 읍면동 3,564, 출장소 75), 행정-법정 코드 연결 21,829행. 세종의 중복 시도 코드는 보존하고 parent는 가장 긴 코드 접두사로 결정했다. KIKmix에만 있는 유사 법정코드 출장소 7행은 연결표에서 제외했다.
- 최초 확인: 운영 SQLite 읽기 전용 조회에서 장소 166건 중 128건은 시도 약칭 정규화 후보, 2건은 시군구 세분화 후보, 14건은 시도·시군구가 일치, 22건은 주소로 시도 확인 불가였다. 주소에서 시도 144건, 시군구 143건, 읍면동 23건을 파싱했다. 장소 태그 API가 연결된 모든 job 태그를 장소마다 합쳐 잘못된 태그를 노출할 수 있었다.
- 변경: `linkcollect_app.py`는 job 태그를 장소별 위치 태그로 합치지 않고, 장소의 시도·시군구·읍면동 값만 반환한다. `linkcollect_pipeline.py`는 공식 표에서 주소의 행정구역을 읽고, schema 초기화 때 기존 `places` 값을 정규화한다. `region_dong` 필드를 추가했다. `reference_data/`에 원본 ZIP, 생성기, 전국 CSV 3종 및 안내문을 추가했다. `reports/location_tag_audit_20261221.csv`는 운영 166행의 현재/제안 값을 담은 로컬 상세 보고서다.
- 검증: `python3 -m unittest discover -s tests` — 329개 통과. `python3 scripts/build_region_reference.py` 성공. `git diff --check` 및 Python 3.9 문법 파싱 통과. 생성기·태그 파서·API에서 장소별 태그 비전파, 행정동 표기 정규화, 판정 불가 행의 저장값 보존을 회귀 검증했다. 코드 리뷰에서 발견한 판정불가 값 삭제 위험과 `강원`/`전라북도` 별칭 누락을 수정했다.
- Naver 확인(2026-12-21): Reverse Geocoding 9건은 모두 성공해 시도·시군구를 확인했다. 넓은 이름 좌표 7건에는 동을 적용하지 않았다. 정확한 `길동` 질의와 주소가 명시된 테라로사 잠실한강공원점 2건만 동을 적용했다. Forward Geocoding은 저장 주소/이름 대상 14건과 유효 주소 대조 1건 모두 `totalCount=0`. API HUB Local Search 22건은 HTTP 401이라 검색 결과를 얻지 못했다. Naver 월 무료 할당량 잔여 및 실제 과금은 확인하지 않았다.
- 배포/백업: `41a3046`을 GitHub에 push하고 서버에서 fast-forward했다. 배포 전 백업 경로 `/home/opc/backups/linkcollect-20261221-pre-region-tags-41a3046/`. SQLite 백업 SHA-256 `e1bc9e3591a230df7d3f8679ebeca2b9a4a43c113e9cc6692064d48b022f91a5`; 기존 app/pipeline 백업 해시는 서버 백업 파일에 대해 각각 확인했다.
- 수동 DB 수정(2026-12-21): 공식 행정구역표로 128건 시도 이름 정규화와 2건 시군구 세분화, Naver Reverse Geocoding 근거로 9건 시도·시군구와 2건 동을 적용했다.
- 잔여 행 검토(2026-12-22): 앞서 미확정 13건 중 원본 Instagram 장소 목록과 공개 매장 주소를 대조해 11건의 법정동까지 확정했다. 나머지 2건은 전사된 상호 불일치 또는 장소 설명이 넓어 동을 추정하지 않고 구군까지만 적용했다. 추가로 `인천 검단` 1건에 행정안전부 2026-07-20 공식 기준표의 `검단구`를 적용했다(시행 2026-07-01). 최종 집계: places 166, 시도 166, 시군구 166, 동 36, 공식 코드표 미일치값 0, SQLite integrity `ok`. 상세 14건별 근거와 공개 출처 URL은 로컬 전용 `reports/location_tag_recheck_20261222.csv`에 보관했다.
- 잔여 검토 전 백업: `/home/opc/backups/linkcollect-20261222-pre-location-recheck/linkcollect.sqlite3`, SHA-256 `3e77617490e2ebad876cef69a7722f0099cd75d42145830ecc357bd3d0c77894`.
- 서비스 검증: 테스트 329개 통과. `/api/places`에서 166건과 장소별 지역 tags를 확인했고 지역 컬럼과 tags 불일치 0건. `GET /health`는 `{"status":"ok"}`였고 Python app 프로세스가 실행 중이었다. SSH의 `systemctl`에는 `linkcollect.service` 유닛이 없어 systemd unit active 여부는 확인하지 못했다.
- 비공개 산출물: `reports/location_tag_audit_20261221.csv`와 `reports/location_tag_recheck_20261222.csv`에는 운영 장소 이름/주소와 행별 근거가 있어 로컬에만 보관하며 커밋하지 않았다.

### 2026-12-21 — Codex: 저장소 내 Claude/Codex 작업 기록 추적
- 확인 범위: 저장소 내 Markdown 문서(`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `README.md`, `docs/`, `.agents/`)의 세션·날짜·커밋·worktree 관련 기록, 현재 checkout의 Git refs·로그·worktree 등록 정보, `.claude/`·`.gemini/`·`.fast/`의 파일/디렉터리 목록.
- Git 확인: 현재 `main`과 `origin/main`은 `88465a5`에서 일치하며 작업 트리는 코드 변경 없이 미추적 로컬 항목(`.DS_Store`, `.claude/`, `.fast/`, `.gemini/`, `.mcp.json`)을 가진다. 전체 refs 기준 109개 커밋, 2026-10-26~2026-12-16 기록을 확인했다. 등록된 로컬 브랜치 HEAD는 모두 `main`에 병합된 상태다.
- 추적된 주요 작업: 10~11월 파이프라인·장소 검색/키워드 안정화 → 11-25 서버 하드닝(`1836f3a`) → 12-02 공통 컨텍스트/OAB 및 문서 체계 → 12-04~08 AI 노트·비용/동시성 가드 → 12-14 worktree 절차 검토 → 12-15 다운로드 재시도 및 Obsidian 내보내기 → 12-16 링크 제안, 병합 초안·볼트 동기화, 볼트 비용/상태/스케일 하드닝, 지식 묶음·분할·크기 정책, 읽기 전용 Vault API → 12-16 에이전트 위임 규칙 갱신.
- Claude 로컬 worktree 다섯 개(`.claude/worktrees/agent-*`)는 12-16 기능 브랜치의 과거 HEAD에 남아 있고, Git에는 별도로 `/Users/user/orca/workspaces/LinkCollect/` 아래 worktree 세 개도 등록돼 있다. 후자 경로의 파일 내용은 이 작업에서 열지 않았다. 등록 자체는 현재 worktree가 유지 중임을 뜻하며, 세션 프로세스가 실행 중이라는 증거는 아니다.
- `.claude/` 안에서 확인된 것은 worktree 체크아웃이며 대화 transcript나 세션 JSONL은 찾지 못했다. `.gemini/`에는 `settings.json`만, `.fast/`에는 도구 상태/실행 관련 파일만 목록에서 확인됐다. 파일 내용은 조사 범위에 포함하지 않았다. 따라서 세션별 대화 원문이나 Codex/Claude 앱의 전역 로그까지 복원한 것은 아니다.
- 후속 확인(2026-12-21, 사용자 요청): 터미널 기록 저장소를 메타데이터 기준으로 검색했다. `~/.claude/projects/-Users-user-CODE-LinkCollect/`에는 메모리 파일만 있고 본 세션 JSONL은 없지만, Claude 저장소에는 LinkCollect 관련 부모/하위 세션 JSONL이 다른 프로젝트-경로 키 아래 저장돼 있다. 확인된 로그에는 2026-12-02 Codex read-only 감사, 12-15 다운로드 수정, 12-16 링크 제안·병합 초안·볼트 하드닝·지식 균형·Vault API 작업 등이 있어 Git/HANDOFF 기록과 대조했다. `~/.codex/sessions/`에서는 현재 checkout(`/Users/user/CODE/LinkCollect`)의 2026-12-21 세션과 `.../LinkCollect/obsidian`의 2026-12-15 세션을 확인했다. 대화 원문은 보고에 복사하지 않았다.
- 교차 확인: HANDOFF의 12-16 작업 기록과 Git 커밋 제목/날짜/브랜치가 큰 흐름에서 일치한다. STATUS의 마지막 서버 HEAD 정보는 과거 기준이고, 이번에는 서버에 접속하지 않아 현재 서버 상태를 확인하지 않았다. 미추적 worktree/config 항목은 삭제·정리하지 않았다.
- 검증: `git status`, `git log --all`, branch merge 상태, `git worktree list`, 저장소 내부 설정/기록 파일 목록을 확인했다. 테스트, 서버 접속, push는 실행하지 않았다.

### 2026-12-16 — Claude Code (Haiku 5.5): 볼트 읽기 전용 HTTP 엔드포인트
- 브랜치 `khsqowp/vault-endpoints`(origin/main `b664797` 기준). 푸시·서버 접속·AI 호출·투자 파일 없음.
- 변경: `vault_api.py`(신규, 순수 함수), `linkcollect_app.py`(GET 라우팅 6줄 수준, POST·기타 메서드 405, 기존 경로 불변), `tests/test_vault_api.py`(신규, 21개), `docs/VAULT_API.md`(HTTP 엔드포인트 절), 이 두 문서.
- 엔드포인트: `GET /api/vault/notes`, `notes/{id}`, `clusters`(제목은 인덱스 우선, 저장값, 빈 값일 때만 id), `proposals`, `merged`(최대 500, 정규 `.md`만), `graph`. 인증은 기존 `/api/*`와 같다(Bearer 토큰 또는 로컬 호스트·오리진, 실패 시 403).
- 설정: `LINKCOLLECT_VAULT_DIR`(환경 변수 또는 `.env`), 미설정 시 `/home/opc/My_Archive/linkcollect-vault`. 폴더가 없으면 503 JSON.
- 안전장치: 경로는 `<root>/LinkCollect` 안으로 제한(심볼릭 링크 탈출 차단). 파일 읽기 2MB 상한(넘는 `index.jsonl`·노트는 413). 투자 카테고리는 모든 엔드포인트에서 제외(내보내기 `--include-investment`로 만든 볼트에서도 확인). 클러스터·제안은 모든 구성원이 인덱스에 있고 투자가 아닐 때만 나온다.
- 검증: `python3 -m unittest discover -s tests` — python3 3.15 323개, `/usr/bin/python3` 3.9 323개 통과. 변경 Python 3개 `ast.parse(feature_version=(3, 9))` 통과, `git diff --check` 통과.
- 미실행: 서버 배포·실제 볼트 대상 호출, 실 HTTP 소켓 테스트는 샌드박스에서 막히면 건너뛰도록 되어 있으나 이번 실행에서는 통과(건너뜀 0).
- 후속·알려진 한계: (1) 인덱스가 2MB를 넘으면 `notes`·`clusters`·`graph`가 413 — 노트 수가 커지면 상한 조정 필요, (2) 그래프는 매 요청마다 모든 노트를 읽는다(약 3000건 규모에서 시간 미측정), (3) 인덱스에 없는 구성원이 있는 클러스터·제안은 숨긴다(동기화 어긋남 시 안 보임), (4) `merged` 2MB 초과 노트는 조용히 건너뛴다.

### 2026-12-16 — Claude Code (Haiku 5.5): 지식 균형 (묶음 · 병합 · 분할 · 크기 정책)
- 브랜치 `khsqowp/knowledge-balance`(origin/main `c7a52af` 기준). 푸시·서버 접속·실 AI 호출 없음. 테스트는 모두 가짜 제공자.
- 변경 파일: `knowledge_size.py`(크기 정책: 본문 800~2500자, 원본 출처 섹션 제외, under/within/over 집계, 읽기 전용), `link_clusters.py`(TF-IDF 후보를 크기 상한 4로 greedy 묶음, 3개 이상만 `curated/_inbox/clusters/`에 기록, 상태 비퇴행), `merge_drafts.py`(승인된 묶음도 병합 초안, `--target-min-chars/--target-max-chars` 프롬프트 안내, 묶음 채택 시 `applied`, 호출·원장 함수는 `attempt_call`로 공개), `split_drafts.py`(창 상한 초과 노트를 2~4 파트로 분할 초안, 원본 출처 URL 누락 응답 거부, 채택은 전 파트 `approved` 필요, 덮어쓰기 금지, 원본은 `curated/_archive/`로 이동), `vault_pipeline.py`(status/plan, 읽기 전용), README 워크플로 절, 테스트 6개 파일.
- 설계 결정: 분할 호출은 `merge_drafts`의 `SpendLedger`·`attempt_call`·`_live_provider`를 그대로 쓴다. 일일 초안 상한과 비용 상한이 병합과 분할에서 합산된다. 묶음 식별자는 `sha256(['cluster'] + 정렬된 멤버)`라 제안 ID와 섞이지 않는다.
- 검증: `python3 -m unittest discover -s tests` 302개 통과(python3 3.15.3), `/usr/bin/python3` 3.9.6 동일 302개 통과. 변경 Python 전부 `ast.parse(feature_version=(3,9))` 통과, `bash -n scripts/sync_vault.sh` 통과, `git diff --check` 결과는 커밋 직전 확인. 3000 노트 묶음 성능 테스트 포함(약 9초 이내).
- 미확인·주의: 비용 추정(`ai_notes` 상수)은 실제 요율로 검증하지 않음. 2500자 노트 분할은 기본 `--max-cost` 0.05로 부족할 수 있다(README에 기록). 실제 제공자 응답 길이·파트 크기는 mock으로만 확인. 파트 크기가 창을 벗어나도 쓰기는 하며(경고 없음), 다음 `knowledge_size.py` 실행에서 보인다. `split_drafts.py --accept`의 하드 링크 방식은 하드 링크를 지원하지 않는 파일시스템에서 실패한다(macOS·Linux 확인 전). 묶음 병합 초안의 `status: approved`가 `merged/`로 그대로 복사되는 점은 기존 병합과 같다.
- 후속: 서버 반영·실데이터 검토는 사용자 승인 후. T13(아래 TASKS) 참고.

### 2026-12-16 — Claude Code (Haiku 5.5): 볼트 하드닝 (일일 상한·상태 보존·스케일·타이머·rsync)
- 브랜치 `khsqowp/vault-hardening`(origin/main `8279cf6` 기준). 커밋: claim `e69e1b3`, `8ee3471`(perf: 쌍 점수 인덱스화 + 상태 보존), `d2a6bd3`(fix: accept가 제안 인덱스에 승인 기록), `25d53a1`(feat: 일일 비용·초안 상한, 호출 전 예약, max_tokens 클램프), `89e161f`(feat: systemd 타이머 준비), `b1f5a99`(fix: sync_vault rsync 건수 통일). 푸시·서버 반영·타이머 설치 안 함.
- 변경: `merge_drafts.py`(SpendLedger, plan_call, `--daily-max-cost` 0.10, `--daily-max-drafts` 10), `link_proposals.py`(`score_pairs` 역색인 + 동일 부동소수 합산 순서, `refresh_index`, `NON_PENDING_STATUSES`), `scripts/sync_vault.sh`(`-rlti` 기반 건수, `SYNC_RSYNC_BIN`), `scripts/systemd/linkcollect-vault.{service,timer}`, 테스트 `tests/test_merge_spend.py`·`test_status_interplay.py`·`test_link_scale.py`·`test_systemd_units.py`, 기존 `test_merge_drafts.py`·`test_sync_vault.py` 갱신, `README.md`.
- 설계 결정:
  - 원장은 `<vault>/.linkcollect/merge_spend.json`(볼트 루트, `LinkCollect/` 밖). `sync_vault.sh`는 `LinkCollect/.linkcollect/`만 `--delete`하므로 원장은 동기화로 지워지지 않는다. 잠금은 `fcntl.flock`(`.merge_spend.lock`). 원장이 손상되면 0으로 되돌리지 않고 실행을 거부한다.
  - 호출 전 예약 = 최악 비용: 프롬프트는 UTF-8 바이트 수만큼 입력 단가, 출력은 `max_tokens` 상한 × 출력 단가, 요청 수수료 포함. 단가는 `ai_notes`의 추정 상수(`INPUT/OUTPUT_COST_PER_MILLION_ESTIMATE`, `SEARCH_REQUEST_FEE_ESTIMATE`)다. 실측 단가가 아니므로 `[추정]`. 남은 예산에 맞게 `max_tokens`를 줄이며, 300 토큰 미만이면 호출하지 않는다.
  - 실패한 호출은 예약을 그대로 둔다(과금 여부를 모르므로). 실제 비용이 예약을 넘으면 그 실행을 `stop=overshoot`로 멈추고 기록한다(유효한 초안은 보존).
  - 제안 상태: `approved`/`applied`/`rejected` 제안은 md를 지워도 `pending`으로 되살아나지 않는다. `merge_drafts --accept`는 `proposals.jsonl`을 갱신해 승인을 기록한다. accept 후에도 제안은 `approved`로 남아 `--apply`로 연결 노트가 생길 수 있다(의도된 동작: 사용자가 둘 다 승인한 것).
  - 스케일: 쌍 점수는 역색인 후보 + 같은 순서의 부동소수 누적이라 결과가 전수 비교와 비트 단위로 같다(무작위 말뭉치 3시드 × 임계값 3 × top-k 3 = 27조합으로 검증). 3000노트 합성 벤치 약 5초(Mac). 공유 용어가 모든 노트에 있으면(예: 카테고리 하나) 후보가 n²에 가까워진다. `shortcut` 주석에 상한과 업그레이드 조건(접두사 필터 또는 상위 k 가지치기)을 적었다.
  - rsync: openrsync(`/usr/bin/rsync`)는 `--stats`에 삭제 건수가 없다. 로컬 실측(Homebrew 3.5.2 vs openrsync, 같은 디렉터리)에서 `-i` 출력의 `^[<>]f`·`^\*deleting` 건수가 동일함을 확인하고 그 방식으로 셌다.
- 검증: `python3 -m unittest discover -s tests` 214개 통과, `/usr/bin/python3`(3.9.6) 214개 통과. 변경 Python `ast.parse(feature_version=(3, 9))` 통과, `bash -n scripts/sync_vault.sh` 통과, `git diff --check origin/main...HEAD` 통과. 로컬 rsync 실측은 `/private/tmp` 스크래치 디렉터리에서만 했다(네트워크·ssh 없음).
- 건너뛴 것·미확인: 실 AI 호출, 실제 `oracleserver` rsync, 서버 타이머 설치(`systemctl --user`), `systemd-analyze verify`(Mac에 없음, 파싱 테스트로 대신함), 실제 provider 단가 확인, 유닛의 `Nice`·`NoNewPrivileges`가 서버 systemd 버전에서 문제 없는지.
- 위험: 1회 예약이 실행 상한(기본 0.05)의 대부분을 차지하므로 실행 1회에 호출 1~2건이 한계다. 일일 0.10 상한에서는 실제 비용이 예약보다 훨씬 작으면 그날 여러 건이 가능하다. 상한 값 조정은 사용자 결정 사항이다.
- 후속: 실측 단가로 `ai_notes` 상수 교체(또는 응답 `usage.cost` 축적), 서버 배포 후 타이머 설치 승인, 밀집 말뭉치 대비 접두사 필터 검토.

### 2026-12-16 — Claude Code (Haiku 5.5): 병합 초안 `merge_drafts.py` + 볼트 동기화 `scripts/sync_vault.sh`
- 브랜치 `khsqowp/merge-drafts`(origin/main `338c385` 기준). 커밋: claim `861b2bf`, `0cdf8de`(ai_notes `chat_completion` 추가만), `0e65cdf`(merge_drafts), `fb4f947`(sync 스크립트·테스트), `a29dbcb`(README 워크플로 절), `274f436`(비용 예약 수정), 이 기록 커밋.
- 변경: `merge_drafts.py`, `tests/test_merge_drafts.py`, `ai_notes.py`(함수 추가만, `run_note` 변경 없음), `scripts/sync_vault.sh`, `tests/test_sync_vault.py`, `README.md`(워크플로 절), `.agents/STATUS.md`, `.agents/HANDOFF.md`.
- 병합 초안: 기본 dry-run(호출 0). `--live`에서만 `pipeline.api_json`을 `ai_notes.chat_completion`으로 호출. 상한 `--max-drafts`(3), `--max-cost`(0.05 USD). 호출당 최대 2회 시도(재시도 1회). 실패·잘림·빈 응답은 파일 미작성. 승인된 제안 중 초안이 없는 것만 처리. 출력은 `curated/_inbox/merge_drafts/`만. `--accept <id>`는 status가 `approved`인 초안만 `curated/merged/<slug>.md`로 복사(`x` 모드라 덮어쓰기 없음)하고 초안을 `applied`로 바꾼다. 원본 URL·위키링크는 결정적으로 복사하고 AI 본문은 마커 사이에 둔다.
- 볼트 동기화: 대상 `oracleserver:/home/opc/My_Archive/linkcollect-vault/LinkCollect/{generated,.linkcollect,curated}`. `generated/`·`.linkcollect/`는 `--delete`로 pull, `curated/`는 `rsync -u` 양방향(삭제 없음). 가드: 로컬 인자 필수, `/Users/user/CODE` 아래 거부, 이 저장소 안 거부, `LinkCollect/` 없으면 거부. `--dry-run` 전달. 자동 실행 없음.
- 검증: `python3 -m unittest discover -s tests` 177개 통과(python3 3.15.3, `/usr/bin/python3` 3.9.6 각각). `ast.parse(feature_version=(3,9))` 변경 파일 4개 통과, `bash -n` 통과, `git diff --check origin/main` 통과. 동기화 테스트는 가짜 `rsync`를 PATH에 두고 호출 인자만 기록. macOS `/bin/bash` 3.2에서 실행됨.
- 실행하지 않은 것: 실제 AI 호출(0회), 서버·SSH 접속(0회), 실제 rsync(0회, dry-run도 ssh를 열므로 제외), push, 서버 배포. 실제 볼트로 `--live`나 동기화를 돌린 적 없음.
- 미해결·후속: (1) 사용자 승인 후 `scripts/sync_vault.sh --dry-run <볼트>`로 rsync 옵션과 `openrsync`(macOS 기본) 호환 확인. 현재 Mac의 rsync는 Homebrew 3.5.2라 `--stats` 출력이 다를 수 있다. (2) 비용 예약은 고정 추정치(`RESERVED_COST_ESTIMATE`)에서 시작하고 이후 관측 최대치로 올라간다. 첫 호출이 예약보다 비싸면 상한을 넘을 수 있다(코드에 `shortcut:` 주석). (3) 일일 상한(`ai_notes` DB 기반 `daily_usage`)은 볼트 도구에 적용하지 않았다. 볼트 도구는 DB를 쓰지 않는다. (4) `--accept` 후 `link_proposals.py --apply`와의 순서는 테스트하지 않았다. 두 도구는 제안 md의 status를 각각 건드리므로, 같은 제안을 둘 다 처리하면 어느 쪽이 이기는지 확인이 필요하다. (5) 실제 Obsidian에서 `curated/merged/`와 `merge_drafts/` 노트 렌더링 확인은 안 했다.

### 2026-12-16 — Claude Code (Haiku 5.5): 링크 제안 도구 `link_proposals.py`
- 범위: `link_proposals.py`, `tests/test_link_proposals.py`, README 사용법 절(신규). 브랜치 `khsqowp/link-proposals`, origin/main `d611faf` 기준. 푸시·서버·실제 볼트 실행 안 함.
- 커밋: `59a36ba` STATUS claim → `0f07582` feat → `a2bd11a` test → `d61fc58` README.
- 동작: `generated/index.jsonl` + `generated/links/*.md`를 읽어 TF-IDF 코사인(제목·태그·장소·카테고리·AI 노트 본문, 한글 bigram) + 태그 자카드 보너스(0.2). 기본 `--min-score 0.2`, `--top-k 3`. 쓰기는 `curated/_inbox/proposals/`(제안 md + `proposals.jsonl`)와 `--apply` 시 `curated/connections/`만. 거절·적용 상태는 `proposals.jsonl`에 남겨 md를 지워도 재생성하지 않는다. `--apply`는 기존 노트 본문을 덮어쓰지 않고 `link-proposals` 마커 섹션만 덧붙인다.
- 검증: `python3 -m unittest discover -s tests`: python3(3.15.3) 148개 통과, `/usr/bin/python3`(3.9.6) 148개 통과. 신규 테스트 10개 포함. 변경 Python 2개 `ast.parse(feature_version=(3, 9))`와 `git diff --check` 통과.
- 미실행: 실제 볼트 실행, 서버, push.
- 한계: 스펙대로 `summary`는 임베딩 입력에서 뺐다. AI 노트가 없는 노트끼리는 유사도가 약하다. 쌍 탐색은 O(N²)라 수천 노트 규모에서는 느려질 수 있다. 기존 노트에 `ai_augmented` 키가 이미 있으면 값을 바꾸지 않는다.
- 후속: 임계값과 `summary` 포함 여부는 실제 볼트로 확인 후 조정.

### 2026-12-15 — Antigravity: `70dfaac` SQLite → Obsidian 단방향 내보내기 도구(`obsidian_export.py`) 구현
- 범위: `obsidian_export.py`(신규), `tests/test_obsidian_export.py`(신규), `.agents/STATUS.md`(claim 추가 및 완료), `.agents/HANDOFF.md`(이 기록). 그 외 파일 미수정.
- 커밋: `3f39fba` (`docs: claim obsidian export in STATUS`), `70dfaac` (`feat: add one-way Obsidian export`), 이 문서 갱신 커밋 별도.
- 사용법:
  - `python3 obsidian_export.py --db PATH --vault DIR [--include-investment] [--dry-run] [--only-job ID]`
  - DB는 SQLite URI `?mode=ro` + `PRAGMA query_only = ON` 읽기 전용으로만 열며, 운영 DB를 수정하거나 생성하지 않는다.
  - 기본 실행은 실제 쓰기이며 `--dry-run`은 변경 계획만 출력하고 vault에 어떠한 파일·디렉터리도 만들지 않는다.
  - `--only-job ID`는 해당 job의 링크 노트만 갱신하며 다른 노트·허브·장소·orphan에는 손대지 않는다.
- Vault 구조(`<vault>/LinkCollect/`):
  - `generated/links/<stable_id>.md`: 링크(job) 1건당 노트. 파일명은 `jobs.id` 기반 안전 ID로 고정(제목 변경 시 불변, 제목은 frontmatter `title`/`aliases`). frontmatter(`id`, `title`, `aliases`, `url`, `source`, `category`, `tags`, `places`, `created`, `exported`, `content_sha256`, `ai_note`, `ai_note_kind`, `type: link`, `status`), 본문(요약, 정제 본문, 장소, 키워드, `[[hubs/...]]` 위키링크, `## AI 보강 노트 (자동 생성, 원문 아님)` + 면책 + `[n] URL` / 죽은 출처 `(접속 불가)`).
  - `generated/hubs/category-<slug>.md`, `generated/hubs/tag-<slug>.md`, `generated/places/<slug-or-id>.md`: 허브·장소 집계 노트(장소는 주소·좌표·안전 지도 URL 포함, 동명 충돌 시 `-<id>` 접미사).
  - `generated/index.jsonl`: 링크당 1줄 JSON(`id`, `title`, `url`, `category`, `tags`, `places`, `created_at`, `summary`, `ai_note_status`, `ai_note_excerpt`, `content_sha256`).
  - `generated/_orphaned/`: DB에서 사라진 기존 내보내기 파일의 비파괴 이동 폴더.
  - `curated/`: 사람·AI 편집 영역. 최초 1회 `README.md`, `_inbox/`, `merges/`만 생성하고 이후 어떤 파일도 수정·삭제하지 않음.
  - `.linkcollect/manifest.json`: 생성 파일별 sha256, job별 source hash/`exported_at`, `curated_initialized`, `last_run_at`.
- 정책:
  - 덮어쓰기 보호: 쓰기 전 `manifest.json`의 sha256과 디스크 sha256을 대조해 외부 편집이 감지되면 원본을 유지하고 새 내용을 `curated/_inbox/conflict-<id>-<timestamp>.md`로 기록. 내용이 같으면 쓰지 않아 mtime 보존(idempotent).
  - 투자 카테고리 제외: `analyses.category`/`knowledge_items.category`/`places.category_group`에 `investment` 또는 `투자`가 포함되면 기본 제외(`--include-investment`로만 포함)하고 제외 건수를 보고서에 출력.
  - AI 노트 필터: `ai_notes.ENABLED_NOTE_KINDS`(`development`, `security`)이면서 `status='done'`인 경우만 내보내고, 없거나 `failed`/비허용 kind(`restaurant` 등)는 `ai_note: none` 처리.
  - 안전·보안: 경로 탈출(`..`/제어문자/장문) 차단 및 vault 내부 경로 검증, YAML 단일행 이중따옴표 직렬화 및 제목·태그의 개행/`---`/`[[`/`]]` 무력화, URL은 `http(s)`만 링크, CLI 출력은 건수·상대경로만 출력(본문·비밀값 미출력).
- 검증: `python3 -m unittest discover -s tests` — 124개 전부 통과(기존 112 + 신규 12). `obsidian_export.py`, `tests/test_obsidian_export.py`에 대해 `ast.parse(feature_version=(3, 9))` 및 `git diff --check` 통과.
- 서버 반영: 미배포(로컬 브랜치 `khsqowp/obsidian-export` 커밋만 완료; SSH·push·운영 DB 조회 미실행).
- 미해결/위험: 실제 서버 운영 DB에 대한 통합 실행은 미실시(합성 fixture 테스트만 수행). `--only-job` 단독 실행 시 해당 링크 노트만 갱신하고 `hubs/`·`places/`·`index.jsonl` 전체 재집계는 전체 실행 시 반영된다.

### 2026-12-14 — Codex(테스트) + Claude Code(문서): Orca worktree setup/archive 스크립트 필요 여부 확인
- 범위: 소스 변경 없음. `.agents/STATUS.md`, `.agents/WORKFLOW.md`, 이 기록만 변경.
- 배경: Orca(워크트리/에이전트 오케스트레이션 앱)에 이 레포를 등록하면서, 새 워크트리 생성 시 자동 실행할 setup/archive 스크립트가 필요한지 확인.
- 검증: Codex가 `python3 -m unittest discover -s tests` 실행 — `Ran 110 tests in 0.224s / OK`, 설치·시드 없이 `git worktree add` 체크아웃 상태 그대로 통과.
- 결론: 순수 표준 라이브러리 프로젝트라 설치할 의존성이 없고, 로컬 워크트리에 복사할 비밀값(`.env`)도 없다(`LINKCOLLECT_ENV_FILE`은 Oracle 서버 전용). Orca setup/archive 스크립트 칸은 비워 둔다. `WORKFLOW.md`에 날짜 박아 기록.
- 위임 메모: Codex 샌드박스가 `.agents/` 디렉터리 쓰기를 전부 거부(`operation not permitted`, 같은 레포의 다른 경로는 정상 — Codex CLI 자체 정책으로 보임, 레포·샌드박스 설정 문제 아님). `AGENTS.md`의 "Codex로만 수행하고 못 하면 중단·보고" 규칙에 따라 Codex는 테스트 실행까지만 하고 문서 3건은 중단·보고했고, 메인 세션(Claude Code)이 그 보고를 받아 직접 기록했다.
- 서버 반영: 해당 없음(문서·확인 작업, 배포 없음). 커밋/푸시는 메인 세션이 수행.
- 미해결: 없음.

### 2026-12-08 — Codex: `5b0dfa7` AI 노트 잔여 결함 수정
- 범위: `ai_notes.py`, `tests/test_ai_notes.py`, 이 기록만 변경. `linkcollect_pipeline.py`와 `scripts/backfill_ai_notes.py` 호출 계약은 기존 경로 그대로 유지.
- 변경: AI 노트 이관은 읽기 전용 선검사 후 `BEGIN IMMEDIATE` 안에서 상태를 재검사하고, caller transaction이면 SAVEPOINT로 보호한다. 이관 실패는 전체 롤백한다. 토큰 상한, 비용 응답 상한/폴백, 업데이트 예외 시 자체 트랜잭션 정리, 잘못된 daily max 경고, caller transaction 보존 테스트를 추가했다.
- 검증: `python3 -m unittest discover -s tests` — 109개 통과. 변경 Python 4개 `ast.parse(feature_version=(3, 9))` 및 `git diff --check` 통과.
- 운영 메모: 기존 서버 DB의 옛 과대 비용은 UTC 자정 이후 자연 해소.
- 서버·외부 API·SSH·배포·push 미실행. 로컬 커밋 예정.
- 위험: caller가 이미 트랜잭션을 열었으면 `generate_detail`은 결과 변경을 그 트랜잭션에 남기며 호출자가 커밋·롤백한다. 실제 서버 DB는 확인하지 않았다.

### 2026-12-07 — Antigravity: `e91707d` 독립 리뷰 결함 6건 수정
- 범위: `ai_notes.py`, `linkcollect_pipeline.py`(`run_ai_note`), `scripts/backfill_ai_notes.py`, `tests/test_ai_notes.py`, 이 기록만 추가.
- 변경:
  1. `_usage()`/`run_note()`에서 `usage.cost`의 숫자 및 dict(`total_cost` 우선, 없으면 구성요소 합) 파싱을 방어하고, `None`/문자열/`bool`/음수/`NaN`/`inf`/비정상 값은 보정 추정(`_estimate_cost`, 0 기록 금지)으로 폴백, 토큰 필드도 비정수 시 0 처리. `run_note()` 예외 블록에서도 이중 예외가 새지 않으며 성공 본문은 비용 파싱 실패와 무관하게 저장.
  2. `ensure_schema()`의 기존 DB 이관이 `last_attempt_at`이 비어 있는 기존 행도 `updated_at`(없으면 `created_at`)과 `cost_estimate`를 `ai_note_attempts`로 멱등 이관하도록 수정(과거 날짜는 오늘 집계 제외, 오늘 날짜만 포함).
  3. `ensure_schema()`가 스키마/인덱스/미이관 행을 읽기 전용으로 먼저 확인해 실제 변경이 필요할 때만 쓰기 및 커밋(호출자 트랜잭션 유지)하도록 수정해 읽기 경로의 쓰기 락 제거.
  4. `generate_detail()`/`generate()` 시작 시 `BEGIN IMMEDIATE` 단일 트랜잭션에서 `daily_usage()` 상한 확인 + 조건부 `pending` 전이(`rowcount==1`) + `ai_note_attempts` 예약 비용(`RESERVED_COST_ESTIMATE`) 기록을 원자화하고, 완료 후 실제 비용으로 갱신. `run_ai_note()`와 `backfill_ai_notes.py`도 일관 연동.
  5. `daily_limits()`에서 `LINKCOLLECT_AI_NOTES_DAILY_MAX`·`LINKCOLLECT_AI_NOTES_DAILY_MAX_USD`를 `config`·`os.environ` 양쪽에서 읽고 빈 값·비숫자·음수는 기본값으로 폴백하도록 통일(`backfill`도 동일 함수 사용).
  6. `ai_note_attempts`의 `UNIQUE(job_id, attempted_at)` 제약을 제거(기존 DB 자동 무손실 전환)하고 `attempted_at`·`job_id` 인덱스를 추가. `backfill`의 `spent`가 스킵된 기존 행 비용을 더하지 않도록 수정하고 `>=` 상한 조건을 일관화.
- 검증: `python3 -m unittest discover -s tests` — 102개 전부 통과(기존 90 + 신규 12). 변경 Python 4개 `ast.parse(feature_version=(3, 9))`, `git diff --check` 통과. 실 외부 API·SSH·서버 배포·push 미실행(로컬 커밋만).
- 위험: `ensure_schema()`에서 기존 `e91707d` `UNIQUE` 제약을 제거하기 위한 테이블 재생성은 마이그레이션 최초 1회 쓰기 락이 필요하며, 예약 비용(`RESERVED_COST_ESTIMATE=0.0155`)은 진행 중 호출 완료 전 크래시 시 당일 비용 집계에 보수적으로 남는다.

### 2026-12-07 — Codex: AI 노트 호출 예산·재시도 결함 수정
- 범위: `ai_notes.py`, `linkcollect_pipeline.py`의 `run_ai_note`, `scripts/backfill_ai_notes.py`, `tests/test_ai_notes.py`, 이 기록. `scripts/ai_notes_pilot.py`는 참조만 확인했으며 변경하지 않았다.
- 변경: UTC `last_attempt_at` 및 호출별 `ai_note_attempts` 기록으로 실호출 건수·당일 비용을 추적하고, 기존 노트 행의 최근 시도 기록은 멱등 마이그레이션으로 이관한다. 공통 실패 시도 상한은 2회이며 백필 `--max-attempts`도 같은 상수를 기본값으로 사용한다. backfill에 `--daily-max`와 당일 건수/USD 상한을 적용하고 오래된 pending(900초 초과)을 재대상화했다. 응답 `usage.cost` 우선 저장, 미지원 provider/model은 warning 처리한다.
- 검증: `python3 -m unittest discover -s tests` — 90개 통과. 변경 Python 5개 `ast.parse(feature_version=(3, 9))`, `git diff --check` 통과. 실 외부 API·SSH·서버 배포·push는 실행하지 않았다.
- 위험: API 호출 성공 후 비용 응답을 DB에 저장하기 전에 프로세스가 종료되면 호출 건수는 반영되지만 해당 호출 비용은 0으로 남는다. 비용 이력은 응답이 반환되어 저장된 경우 정확하다.

### 2026-12-07 — Codex: AI 노트 출처 상태와 프롬프트 보정
- 변경: `ai_notes.py`에 SSRF 방어 HTTPS 출처 확인(4개 병렬, 전체 20초, 개별 15초, 본문 200KB)을 공용 노트 경로에 추가하고 `sources_dead` JSON 정수 배열을 idempotent 스키마 변경으로 저장했다. 출처 배열은 유지한다. `linkcollect_app.py`는 오래된 DB 스키마도 읽고 죽은 출처 번호를 `[n] (접속 불가)`로 표시한다. 파일럿 JSON/MD에도 `sources_dead`를 기록한다. 다섯 템플릿의 미확인 표기·불완전성 메모 규칙을 구체화했다.
- 검증: `python3 -m unittest discover -s tests` — 82개 통과. 네트워크 검사는 전부 mock. 변경 Python 4개 `ast.parse(feature_version=(3, 9))`, `git diff --check` 통과.
- 미실행: 외부 API, SSH, 서버 배포, push. 로컬 커밋만 생성.
- 위험: HTTP 200 응답의 soft-404 탐지는 지정된 제목/본문 앞부분 문자열에 한정되며 사이트가 다른 문구를 쓰면 검출하지 못할 수 있다. 출처 확인의 최대 대기 20초와 기존 음식점 신호 스캐너의 20초 상한은 순차 합계 40초다.

### 2026-12-06 — Codex: 파일럿 v3 교차감사 후 개발·보안 노트만 허용
- 변경: `ai_notes.py`에 허용 kind(`development`, `security`)를 두고 음식점·카페·목록·일반 노트 생성을 차단했다. 백필·파일럿·파이프라인은 공통 `note_kind()` 판정을 사용하며, 화면 조회도 비허용 kind의 기존 노트를 숨긴다. 노트 제목 아래 AI 웹 보강 안내를 이스케이프해 표시한다. 스캐너는 페이지 URL·HTML 속성·URL 문자열에서 호스트를 추출해 `revu.net`·`weble.net` 및 서브도메인만 도메인 신호로 인정한다. 개발·보안 템플릿에 공식 도메인·홍보 페이지·숫자 보존·미확인 문구 규칙을 추가했다.
- 검증: `python3 -m unittest discover -s tests` — 77개 통과. 변경 Python 6개 `ast.parse(feature_version=(3, 9))`, `git diff --check` 통과. 백필 dry-run에서 개발 job 1건 포함, 음식점 job 제외 확인.
- 미실행: 외부 API, 파일럿 실행, SSH, 서버 배포, push.
- 위험: 도메인 신호는 `revu.net`과 `weble.net`만 호스트 기준으로 판정한다. 기타 과거 문자열 신호를 도메인으로 사용할 실제 호스트는 확인하지 않아 포함하지 않았다.

### 2026-12-05 — Codex: 체험단 스캐너와 음식점 프롬프트 결함 수정
- 변경: `ai_notes.py` 도메인 신호를 HTML 태그 제거 전 검사하고, 음식점 홍보 신호 섹션을 정해진 한 문장으로 고정했다. 스캔 결과 제목에 전체 출처 기준을 표시하고 각 결과 줄에 출처 호스트를 덧붙였다. `tests/test_ai_notes.py`에 HTML 속성 도메인·태그 내 문구 제외·전체 출처 기준/호스트 회귀 테스트를 추가했다.
- 검증: `python3 -m unittest discover -s tests` — 74개 통과. `ai_notes.py`, `tests/test_ai_notes.py`의 `ast.parse(feature_version=(3, 9))` 및 `git diff --check` 통과.
- 미실행: 외부 API, SSH, 서버 배포, push.
- 미해결/위험: 출처 페이지의 크기·접근 제한 때문에 코드 스캔 신호를 놓칠 수 있으며, 신호 자체는 협찬 사실 확정이 아니다.

### 2026-12-05 — Codex: 음식점 체험단 신호 코드 검사
- 변경: `ai_notes.py` 공용 노트 생성 경로에 restaurant 한정 HTTPS 출처 스캐너 추가. 출처 최대 10개, 본문 최대 1.5 MiB, 요청 15초·전체 20초·병렬 4개, URL/리다이렉트 공인 IP 검사, 네이버 블로그 모바일 주소 재시도. 5개 템플릿에 직접 근거 인용·모델 지식 표시·시점 의존 정보 규칙을 반영하고 restaurant의 협찬/바이럴 판정을 코드 검사로 제한.
- 검증: `python3 -m unittest discover -s tests` — 72개 통과(기존 67개 + 추가 5개). `ai_notes.py`, `tests/test_ai_notes.py` Python 3.9 AST 검사 통과, `git diff --check` 통과. 스캐너 테스트 네트워크는 mock 처리.
- 커밋: `3131ff7 feat: add restaurant sponsorship signal scan`. 이 HANDOFF 기록은 별도 로컬 커밋으로 추가. 외부 API·SSH·배포·push는 하지 않음.
- 미해결/위험: 사이트 응답 제한·차단으로 페이지 신호를 놓칠 수 있음. 자동 분류 결과는 정황 신호이며 협찬 사실 확정이 아님.

### 2026-12-04 — Codex: AI 노트 개선 프롬프트 및 잘림 처리
- 범위: `ai_notes.py`, `scripts/ai_notes_pilot.py`, `tests/test_ai_notes.py`, `.agents/STATUS.md`, 이 기록. `linkcollect_pipeline.py` 호출부와 `scripts/backfill_ai_notes.py`는 공통 `generate()` 경로를 확인했으며 수정 불필요.
- 변경: 지정 scratchpad의 5개 `TEMPLATES` 문구를 값 기준 그대로 반영, 공통 머리말 제거, 제목·불완전성 메모·참고용 원문(20,000자)만 프롬프트에 추가. 최대 토큰 2,000. `finish_reason='length'`는 `failed/truncated`, 본문 미저장으로 처리. 파일럿 JSON에도 동일 실패 상태 기록.
- 검증: `python3 -m unittest discover -s tests` — 64개 통과. 변경 Python 5개 `ast.parse(feature_version=(3, 9))` 통과. 템플릿 5개를 지정 원본과 AST 값 비교해 일치 확인. `git diff --check` 통과.
- 미실행: 외부 API, 파일럿 실행, 서버·SSH, 배포, push. 로컬 커밋은 아래 작업 완료 후 기록.


### 2026-12-04 — Codex: AI 추가분석 노트 파일럿 결함 수정
- 범위: 지정 파일 7개(`ai_notes.py`, 파일럿·백필 스크립트, 관련 테스트, 파이프라인 호출, 노트 화면, 이 기록)만 수정. 템플릿 문구는 유지하고 `TEMPLATES` 상수로 이동.
- 변경: 숫자 보존·영문 고유명 후보·저장 장소명 충실도 검사, 출처 없는 응답 실패 처리, idempotent usage 컬럼과 토큰·추정 비용 저장, `NOTE_MAX_TOKENS=1200`, 다중 장소 음식점 우선 헬퍼, 화면 인용 번호/HTTPS URL 검증 및 이스케이프.
- 검증: `python3 -m unittest discover -s tests` — 62개 통과. 변경 Python 6개 `ast.parse(feature_version=(3, 9))` 통과.
- 미실행: 외부 API, 파일럿, SSH, 서버 반영, push.

### 2026-12-04 — Codex: AI 추가분석 노트 1단계 병합
- 변경: `ai_notes.py`, `scripts/ai_notes_pilot.py`, `scripts/backfill_ai_notes.py`, `tests/test_ai_notes.py`, `linkcollect_pipeline.py`, `linkcollect_app.py`; `main` 병합으로 하드닝·문서·`tests/test_hardening_20261125.py`도 반영.
- 커밋: 기능 `ea4ba96`, `main` 병합 `5509ea9`, STATUS claim `29e2800`.
- 검증: `python3 -m unittest discover -s tests` — 57개 통과. 병합 기준점 이후 변경 Python 7개를 `ast.parse(feature_version=(3, 9))`로 검사해 통과.
- 미반영: 푸시·SSH·서버 배포 및 파일럿 실행은 하지 않았다. STATUS의 AI 노트 상태는 “병합 완료, 파일럿 대기”.

### 2026-12-02 — Codex: 공통 컨텍스트 대조 및 사용자 요구사항 기록
- 범위: 공통 문서와 로컬 소스 대조. 코드·서버·DB·설정 변경 없음.
- 기록: `CONTEXT.md`에 STT 원문+충실한 정리본 병존, 기존 콘텐츠 보존, OCR 구역·썸네일 미노출, 목록 간결화, 장소 지역 검색/하위지역 확장/지도·목록 동기화 요구사항을 추가. `DECISIONS.md`에 근거를 남기고 `WORKFLOW.md`에 최신 사용자 개발·커밋·배포 규칙을 우선순위와 함께 기록.
- 확인: 로컬 소스 `1836f3a`의 `/api/places`에는 지역 검색이 없고 `/map`은 카테고리 그룹 필터만 제공. OAB registry up, 활성 에이전트 0명.
- 미실행: 테스트·배포·Oracle SSH. 서버 수치와 상태는 선행 세션 기록이며 이번에 재확인하지 않음.
- 후속: T12는 사용자 대화 요구사항을 병합했지만 별도 Codex 세션의 자체 조사·수정 내역은 확인하지 못해 열린 상태. 재접속 때 읽고 보완. 이번 문서 변경은 `8118109`로 커밋·push 완료.

### 2026-12-02 (2차) — Claude Code (Sonnet 5.5): 동기화·연결·검증
- 범위: 사용자 지시 8항목. 서버 재시작·재배포·강제 푸시 없음, 서버 DB·`.env` 쓰기 없음(읽기만).
- 변경: 서버 하드닝 `format-patch`→`git am`으로 Mac 반영 후 GitHub fast-forward 푸시(`17df34f..1836f3a`), `~/.ssh/config` 키 경로 수정(백업 있음), `oab up/init`으로 Claude·Codex·agy 연결, `gemini mcp add -s project`, `.gitignore`에 `.open-agent-bridge/`, 문서 갱신·커밋.
- 검증: Mac 테스트 51개 통과. 서버 파일 3개 SHA-256이 Mac과 일치. `ssh oracleserver` 접속·서비스 active. `claude mcp list`·`gemini mcp list`에서 handoff·OAB Connected.
- 발견: 운영 AI는 `openai`/`sonar`(Perplexity). places 166 = resolved 152 + no_result 14. 실패 10건은 모두 접근 제한 계열. README의 "openai 모드 프레임 추출 불가"는 낡은 설명.
- 다른 세션: Codex가 STATUS에 claim(LinkCollect 문서 대조, 장소 지역검색 요구사항 인수인계)만 남김. 그 내용은 건드리지 않음.
- 검증: 별도 Codex 세션(read-only)이 문서·코드·로컬 Git을 대조했고, 샌드박스 제한으로 막힌 항목(테스트 51개, 서버 해시·서비스, origin/main, OAB)은 메인 세션이 직접 재확인해 모두 일치했다(origin/main `1836f3a`, 서버 파일 SHA-256 일치, 서비스 active).
- 후속: T10, T11, T12, T8. OAB 설정은 완료 보고됐지만 이번 확인 때 등록 에이전트가 0명이었다.

### 2026-12-02 — Claude Code (Sonnet 5.5): 공통 컨텍스트 체계 신설
- 범위: 문서 신설만. 소스코드·설정 변경 없음.
- 변경 파일: `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.agents/CONTEXT.md`, `STATUS.md`, `TASKS.md`, `WORKFLOW.md`, `ARCHITECTURE.md`, `INFRA.md`, `DECISIONS.md`, `HANDOFF.md`, `TROUBLESHOOTING.md`.
- 조사: Mac 테스트 35개 통과. 서버 읽기 전용 조회(서비스 상태, DB 건수, git, 타이머, 백업, 로그). 서버 테스트 51개 통과. Open Agent Bridge `oab doctor`·Handoff 등록 상태 확인. 서버·DB·`.env`에 쓰기 없음.
- 발견: 서버가 `e0c6b7e`로 앞서 있음, SSH 별칭 키 경로 깨짐, OAB 레지스트리 꺼짐.
- 미해결·후속: `TASKS.md` T1–T3, T8. 커밋 안 함.

### 2026-12-01 — Claude Code: 도구 점검
- graphify, ponytail, Floorplan, fast-anything 설치(계정 정보 외부 전송 없음). OmniRoute 거부.
- fast-anything 스캔: 이득 없음 판단(D19). `.fast/` 생성됨.
- graphify를 잘못된 디렉터리에서 실행해 Desktop에 산출물 생성(사고, `AGENTS.md` 규칙 추가 원인).

### 2026-12-04 — Codex: AI 노트 검토 결함 수정
- 범위: `ai_notes.py`, `scripts/ai_notes_pilot.py`, `scripts/backfill_ai_notes.py`, `tests/test_ai_notes.py`, `linkcollect_pipeline.py` AI 노트 호출부, `linkcollect_app.py` AI 노트 표시·보관, 이 항목만 추가.
- 변경: `_faithful_note`에서 원문 숫자·영문 재현 검사를 제거하고 빈값/`None`/길이만 검사한다. 보강 노트는 원문을 되풀이하지 않으므로 정확성은 `[n]` 인용과 `(불일치)` 표기에 맡긴다. 노트 호출·판정은 `run_note`로 통합하고 system/user 프롬프트를 분리했다. 실시간 경로는 기본 off, Sonar/OpenAI 및 일일 상한을 적용하며, 성공 노트 보존·pending 시간 제한 재시도·실패 비용·usage 기록을 추가했다. 백필은 필터 후 limit, 최대 시도, 누적 비용 중단, 파일 락을 적용했다. 출처 배열 원본 인덱스, `place_list`, relation 허용 목록도 반영했다.
- 검증: `python3 -m unittest discover -s tests` — 67개 통과. 변경 Python 6개 `ast.parse(feature_version=(3, 9))` 및 `git diff --check` 통과. 외부 API·파일럿 live·서버·SSH·배포·push는 실행하지 않았다.
- 설계: 보강 노트는 원문 재현을 목표로 하지 않으므로 원문 대비 숫자·영문 토큰 일치 검사는 정확성 기준으로 부적절하다. 출력 유효성만 검사하고, 사실 정확성은 출처 인용 및 불일치 표기로 표현한다.
