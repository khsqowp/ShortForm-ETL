# WORKFLOW — 개발·테스트·검증·배포·운영

확인: 2026-12-02. 서버 접속 세부는 `INFRA.md`.

## 원칙

- 개발은 Mac 저장소에서, 운영 반영은 서버로. 서버가 정본이 되는 경우가 있었으므로(`e0c6b7e`) 작업 전에 양쪽 HEAD를 비교한다.
- 순서: 변경 → 테스트(RED→GREEN) → 서버 스냅샷 → 배포 → 서비스 재시작·확인 → 커밋·푸시. 푸시는 사용자 승인 후.
- 순수 표준 라이브러리 프로젝트다. 새 의존성을 추가하지 않는다.
- 코드 리뷰: 코드를 바꾸면 변경 후 `git diff`를 직접 점검한다. 보안·입력 처리·외부 API 변경은 특히 본다. 하위 에이전트가 필요하면 Codex만 쓴다(`AGENTS.md`).

## 테스트

```bash
cd /Users/user/CODE/LinkCollect
python3 -m unittest discover -s tests          # 2026-12-02 Mac: 35개 통과
```

- 서버에서는 같은 명령으로 51개 통과(서버에만 있는 `tests/test_hardening_20261125.py` 포함).
- 서버 Python은 3.9. 3.10+ 문법(`X | Y` 타입, `match`)을 쓰지 않는다. Mac Python은 더 높으므로 Mac 통과가 서버 통과를 보장하지 않는다.
- 테스트는 외부 API를 부르지 않는다. 새 테스트도 네트워크·실제 DB 없이 쓴다.
- 새 로직(분기, 파서, 검증)에는 테스트를 같이 추가한다.

## Orca worktree 세팅

**확인 2026-12-14 (Codex, `python3 -m unittest discover -s tests` 실행):** `Ran 110 tests in 0.224s / OK`, 설치·시드 작업 없이 `git worktree add`로 체크아웃한 상태 그대로 통과. 순수 표준 라이브러리 프로젝트라 Orca의 자동 setup/archive 스크립트가 할 일이 없다 — 설치할 의존성도, 워크트리에 복사할 로컬 비밀값(`.env`)도 없다(`LINKCOLLECT_ENV_FILE`은 Oracle 서버 전용 경로이지 Mac 워크트리와 무관, 위 "원칙" 참고). Orca 저장소 설정의 setup/archive 스크립트 칸은 비워 둔다.

## 배포 절차 (서버 반영)

1. 서버 HEAD 확인: `git -C <서버경로> log --oneline -3`, `git status --short`. Mac HEAD와 다르면 먼저 맞춘다.
2. 스냅샷: 서버에서 `cp -a` 또는 DB 백업으로 `/home/opc/backups/linkcollect-<날짜>-pre-<작업명>` 생성. DB가 바뀌는 작업이면 SQLite 파일도 포함.
3. 변경 파일 전송: `scp`/`rsync`로 변경된 `.py`만 보낸다. `data/`, `tools/`, `.env`는 덮어쓰지 않는다.
4. 서버에서 테스트: `python3 -m unittest discover -s tests`.
5. 재시작: `systemctl --user restart linkcollect.service`, 이어서 `systemctl --user is-active linkcollect.service`와 `curl -s http://127.0.0.1:18787/health`, 최근 로그 확인.
6. 롤백: 스냅샷에서 파일 복원 후 재시작. `.env`를 바꿨다면 백업본으로 되돌린다.
7. 커밋: 서버 또는 Mac에서. Codex 샌드박스는 `.git`에 쓸 수 없으므로 메인 세션이 커밋한다. 커밋 메시지는 `<type>: <설명>`(feat, fix, refactor, docs, test, chore, perf, ci).
8. 푸시: `git -c credential.helper='!gh auth git-credential' push` (기본 macOS 키체인 헬퍼는 멈춘다). 사용자 승인 후.
9. `STATUS.md`, `TASKS.md`, `HANDOFF.md` 갱신.

## 데이터 변경 작업(백필·마이그레이션)

- 코드 전용 스크립트는 `scripts/`에 둔다. 멱등이어야 하고, 기본은 제안(dry-run)·`--apply`로 반영한다(`backfill_place_keywords.py` 참고).
- 실행 전 스냅샷 필수. 동시에 도는 분석 워커와 충돌하지 않게 카테고리 갱신은 가드를 둔다(`33a7289`).
- 실행 결과(건수)를 `STATUS.md`에 남긴다.

## 운영 점검 (읽기 전용으로 먼저)

```bash
# 서비스·최근 오류
systemctl --user status linkcollect.service --no-pager
journalctl --user -u linkcollect.service --since "-24h" --no-pager | grep -i -E "error|traceback"
# 백업 타이머
systemctl --user list-timers --no-pager
# DB 건수 (sqlite3 CLI 없음 → python3 사용, 읽기 전용 URI)
python3 -c 'import sqlite3;c=sqlite3.connect("file:data/linkcollect.sqlite3?mode=ro",uri=True);print(c.execute("select status,count(*) from analyses group by 1").fetchall())'
```

## 세션 간 통신 (Open Agent Bridge + Handoff)

기준 기록은 `.agents/HANDOFF.md`·`STATUS.md`다. 아래 도구는 보조 수단이며, 실패해도 문서 기록으로 이어갈 수 있어야 한다.

**Handoff (MCP, `~/.local/share/agent-tools/handoff/handoff.js`)**
- Claude Code·Codex·Gemini·Cursor 세션 기록을 읽어 다른 도구에서 이어받게 해 주는 MCP 서버다.
- 등록 확인(2026-12-02 재확인, 이전 `[추정]` 해소): 세 CLI 모두 `handoff` 연결됨. Claude Code(`claude mcp list`: Connected), Codex(`~/.codex/config.toml` `[mcp_servers.handoff]`), Gemini CLI(`gemini mcp list`: Connected). 세 곳 모두 `~/.local/bin/handoff-project-mcp.js`를 쓴다. 누락 없음, 추가 설정 불필요.
- 미리보기: `node ~/.local/share/agent-tools/handoff/handoff.js --preview` (읽기 전용).
- 새 세션이 바로 이어받는 용도로 쓴다. 단, 세션 기록에는 비밀이 섞여 있을 수 있으므로 내용을 문서에 그대로 옮기지 않는다.

**Open Agent Bridge (`oab`, `~/.local/bin/oab`)**
- 로컬 에이전트 간 메시지·위임용 레지스트리(기본 `http://localhost:4999`).
- 현재 상태(2026-12-02, 사용자 지시로 연결 완료): 레지스트리 `http://localhost:4999` 실행 중(`oab status`), 프로젝트 `.mcp.json` 생성, Codex는 `~/.codex/config.toml`에 `open-agent-bridge` 등록, Antigravity(`agy`)는 플러그인 설치(`~/.gemini/config/plugins/oab`, agy 재시작 필요), Gemini CLI는 `gemini mcp add -s project`로 프로젝트 `.gemini/settings.json`에 등록(`gemini mcp list`: Connected).
- 실행한 연결 명령(재현용): `oab up`, `oab init --client claude,codex,antigravity --project /Users/user/CODE/LinkCollect -y`, `gemini mcp add -s project open-agent-bridge open-agent-bridge mcp start -e AGENT_BRIDGE_PROJECT=/Users/user/CODE/LinkCollect`.
- 부수 파일: `.mcp.json`(절대 경로만 있고 비밀 없음), `.gemini/`, `.open-agent-bridge/`(런타임, `.gitignore`에 추가). 머신별 설정이라 문서 커밋에 포함하지 않았다.
- **Claude Code는 승인 대기(`claude mcp list`: Pending approval).** 프로젝트 `.mcp.json` 서버는 사용자가 이 디렉터리에서 `claude`를 실행해 한 번 승인해야 활성화된다. 승인 전에는 Claude 세션에서 OAB 도구가 없다. 이 승인은 사용자 몫이다.
- 레지스트리는 재부팅 후 꺼질 수 있다. 세션 시작 때 `oab status`로 확인하고 꺼져 있으면 `oab up`. 에이전트 수 0이면 아직 live 세션이 붙지 않은 것이다(`claude`, `codex`를 OAB 채널로 새로 띄워야 함).
- 사용: `oab list`(활성 에이전트), `oab ask <agent-id> "<메시지>"`, `oab find <검색어>`, `oab broadcast "<메시지>"`.
- 다른 에이전트와 같은 파일을 만질 일이 생기면 먼저 `oab list`로 확인하고, 실행 중이 아니면 `STATUS.md` claim 표로 조율한다.
- 이미 연결되었으므로 `oab init`을 다시 실행하지 않는다. 해제는 `oab down`(레지스트리 중지)과 `.mcp.json`·`.gemini/` 삭제.

## 검증 시 샌드박스 주의

Codex를 `-s read-only`로 돌려 정합성을 검증하면 네트워크·ssh·localhost·임시 디렉터리가 막혀 테스트 실패, 레지스트리 down, 서버 UNVERIFIABLE로 보인다(2026-12-02 실제 발생: 샌드박스 안 36개 테스트 중 16 오류 / 샌드박스 밖 51개 통과). 그런 항목은 메인 세션이 샌드박스 밖에서 직접 재확인한다.

## 동기화 기준 (Mac ↔ GitHub ↔ 서버)

### 최신 사용자 운영 규칙 (2026-12-02)

- 먼저 Mac에서 개발하고 로컬 검증을 마친 뒤, 변경 범위만 commit하고 fast-forward로 GitHub에 push해 백업한다. push는 사용자의 상시 지시로 승인된 작업 방식이며 force push는 금지한다.
- Oracle 배포는 사용자가 명시적으로 요청한 경우에만 한다. 전송 후 서버에서 정확한 파일 도착과 출처를 확인하기 전에는 빌드·재시작하지 않는다. 배포 때는 사전 스냅샷, 서버 테스트, health 확인이 필요하다.
- 클라우드 에이전트와 오프라인 모드는 사용하지 않는다. Oracle에는 기존 SSH 별칭/직접 SSH 방식으로 접근한다.
- Oracle을 다루기 전, 과거 로그 노출 우려가 있던 Telegram 토큰의 재발급 여부를 비밀값을 출력하지 않는 방식으로 먼저 확인한다. 확인되지 않으면 Oracle 작업을 시작하지 않는다.
- 이 문서의 2026-11-13 “배포 후 커밋·푸시” 순서와 “푸시는 사용자 승인 후” 문구는 위 최신 사용자 지시로 대체한다. 현재 요청이 점검·문서 작업이면 서버 배포를 하지 않는다.

**기준(source of truth):** 코드의 정본은 GitHub `origin/main`이다. Mac은 개발 작업 사본, 서버는 배포 사본이다. 서버에서 직접 고친 코드는 반드시 같은 날 Mac·GitHub로 역반영한다(2026-11-25 하드닝이 푸시되지 않아 한 번 어긋난 사례).

**배포 전 점검(필수, 3개 비교):**
```bash
git -C /Users/user/CODE/LinkCollect log --oneline -1                     # Mac
git -C /Users/user/CODE/LinkCollect ls-remote origin main                 # GitHub
ssh oracleserver 'cd /home/opc/My_Archive/TELEGRAM_KHSQOWP_LinkCollectbot && git log --oneline -1 && git status --short'   # 서버
# 코드 동일성은 해시가 아니라 파일 SHA-256으로 비교
for f in linkcollect_app.py linkcollect_pipeline.py; do shasum -a 256 $f; ssh oracleserver "sha256sum /home/opc/My_Archive/TELEGRAM_KHSQOWP_LinkCollectbot/$f"; done
```
- 커밋 해시가 달라도 파일 SHA-256이 같으면 코드는 같다(현재 상태: Mac/GitHub `1836f3a` = 서버 `e0c6b7e`, 내용 동일).
- 서버에 미반영 커밋·미커밋 변경이 있으면 Mac 코드를 서버에 보내지 않는다. 먼저 서버 → Mac으로 가져온다: `ssh oracleserver 'cd … && git format-patch -1 <hash> --stdout' > x.patch; git apply --check x.patch && git am --3way x.patch`. 충돌하면 중단하고 보고한다. 강제 병합·덮어쓰기 금지.
- 푸시는 항상 fast-forward만. `--force` 금지. 인증은 `git -c credential.helper='!gh auth git-credential' push origin main`.
- 서버 git 이력 정리(승인 후): 서버 파일이 GitHub와 동일할 때만 `git fetch origin && git tag server-pre-sync-<날짜> HEAD && git reset --soft origin/main`. 작업 트리 파일과 서비스에는 영향이 없다. 파일이 다르면 하지 않는다.
- 배포는 "변경된 `.py`만 전송 → 서버 테스트 → 재시작" 순서이며 사용자가 재배포를 지시했을 때만 한다(2026-12-02 지시: 운영 서버 재배포 금지).
