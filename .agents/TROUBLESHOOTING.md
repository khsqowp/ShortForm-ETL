# TROUBLESHOOTING — 오류·원인·해결

형식: 증상 → 원인 → 해결/주의. 새 항목은 아래에 추가한다. 확인된 것과 추정을 구분한다.

## TS-01 [해결 2026-12-02] `ssh oracleserver`가 `no such identity … Permission denied (publickey…)`로 실패

- 원인(확인): `~/.ssh/config`의 `oracleserver` `IdentityFile`이 `/Users/user/Desktop/oracle_server/ssh-key-2026-10-24.key`인데 그 경로가 없다. 키는 `/Users/user/Desktop/데스크탑 - Macintosh/oracle_server/` 아래에 있다.
- 해결(적용됨): `~/.ssh/config`의 `IdentityFile`을 실제 경로로 수정, 백업 `~/.ssh/config.bak-20261202`. 같은 문제가 재발하면 `INFRA.md`의 `-i` 우회. 경로에 공백·한글이 있어 `IdentityFile`에 따옴표가 필요하다.
- 주의: 키 내용을 읽거나 문서·저장소에 복사하지 않는다.

## TS-02 서버에서 `sqlite3: command not found`

- 원인: 서버에 sqlite3 CLI가 없다.
- 해결: Python으로 읽기 전용 조회. `python3 -c 'import sqlite3;c=sqlite3.connect("file:data/linkcollect.sqlite3?mode=ro",uri=True);…'`

## TS-03 Mac 테스트는 통과하는데 서버에서 실패

- 원인(추정): 서버 Python은 3.9. Mac은 더 높은 버전이라 3.10+ 문법이 Mac에서만 통과한다.
- 해결: 서버에서 `python3 -m unittest discover -s tests`로 최종 확인. 3.9 호환 문법만 쓴다.

## TS-04 `git push`가 멈춤

- 원인: 기본 macOS 키체인 자격 증명 헬퍼가 응답하지 않는다.
- 해결: `git -c credential.helper='!gh auth git-credential' push origin main`.

## TS-05 Codex 하위 에이전트가 멈추거나 직접 작업함

- 멈춤: `codex exec`가 표준입력을 기다린다 → 명령 끝에 `</dev/null`.
- 직접 작업: `codex` 래퍼가 Codex를 호출하지 않고 스스로 편집할 수 있다(서버 SSH가 필요한 작업에서 관찰) → 프롬프트에 "`codex exec`로만 수행, 못 하면 중단·보고"를 넣고 보고서에서 어느 모델이 했는지 확인.
- Codex 샌드박스는 `.git`에 쓰지 못한다 → 커밋은 메인 세션.
- 한 세션에서 Codex가 지시한 scratchpad 대신 실제 scratchpad 경로에 파일을 쓴 사례가 있다. 산출물 경로를 보고에서 확인한다.

## TS-06 Telegram 폴링 실패 로그 (`Telegram API request failed`) (관찰 2026-12-02 10:14)

- 원인(추정): 일시적 네트워크·API 오류. 로그에 "retrying"이 남고 서비스는 계속 active였다.
- 조치: 반복되면 `journalctl`로 빈도 확인. 단발이면 무시.

## TS-07 지도에 네이버 타일이 안 보임

- 원인(추정): NCP 콘솔의 해당 키에 서비스 URL `http://localhost:18787`이 등록되지 않았다. 실제 타일은 사용자가 확인한 적 없다.
- 해결: 사용자가 NCP 콘솔에서 등록. 앱은 `LINKCOLLECT_NCP_MAP_CLIENT_ID`를 먼저, 없으면 `LINKCOLLECT_NCP_MAP_API_KEY_ID`를 쓴다.

## TS-08 장소 이름 검색 401 `A subscription to the API is required`

- 원인(확인 2026-11-13): MAP 키로 Naver Local Search를 부르는데 해당 NCP 앱에 Search API 구독이 없다.
- 해결: 사용자가 구독 추가, 또는 `LINKCOLLECT_NCP_SEARCH_API_KEY_ID`/`_KEY`를 `.env`에 설정. 코드 변경 불필요. 그 전까지 `no_result`와 지역 중심 좌표가 남는다.

## TS-09 장소 키워드에 설명문이 섞임

- 사례: `이색적인 분위기`, `어둡고 조용해요`, `총 3층 규모`, `야키토리 전문점`.
- 원인: 원문에는 있지만 메뉴·특징 키워드가 아닌 서술형. 현재 검증은 "원문 근거 + 유형어·일반어 목록"만 본다.
- 해결 방향: `place_keywords.py` 필터 보강(`TASKS.md` T6). 테스트 먼저.

## TS-10 STT가 영어 영상을 한국어로 번역해 냄

- 원인: 언어를 `ko`로 강제했을 때. 해결: 강제하지 않는다(D5). 되돌리지 말 것.

## TS-11 분석이 계속 "대기"로 남음

- 원인(가능): Hermes 컨테이너 중지, AI 제공자 오류, 다운로드 실패.
- 확인: `docker ps`로 `hermes` 상태, `journalctl` 오류, `analyses.error` 값.
- 주의: 이 프로젝트는 Hermes의 챗봇 동작은 건드리지 않는다. LinkCollect가 의존하는 ffmpeg·AI API만 본다.

## TS-12 다운로드 실패가 반복됨

- 원인: 비공개·접근 제한·로그인 필요 게시물(Instagram 3, 대상 제한 4 등), TikTok 사진 게시물 미지원(2026-11-13).
- 해결: 우회하지 않는다(요구사항). 사용자가 캡션을 붙여 다시 보내면 캡션만으로 분석한다.

## TS-13 Mac에서 서버로 배포했더니 서버 변경이 사라짐 (예방; 2026-12-02 Mac·GitHub 동기화 완료, 서버 git 이력 정리만 남음)

- 원인: 서버가 `e0c6b7e`로 Mac보다 앞서 있다. 파일 단위로 덮어쓰면 하드닝이 사라진다.
- 예방: 배포 전 서버 HEAD와 `git diff`를 확인하고 먼저 맞춘다(`TASKS.md` T1, `WORKFLOW.md`).

## TS-14 `.fast/` 폴더가 Mac 저장소에 생김

- 원인: fast-anything `fast_scan` 산출물. 소스가 아니다. `git status`에 미추적으로 보인다.
- 조치: 사용자 지시 전까지 그대로 둔다. 커밋하지 않는다(`git add -A` 금지, 파일 지정으로 커밋).

## TS-15 서버 `git pull`이 합쳐지지 않음 (예상, 확인 2026-12-02)

- 원인: 서버 `e0c6b7e`와 GitHub `1836f3a`는 내용이 같지만 커밋 해시가 달라 이력이 갈라졌다(Mac에서 패치를 `git am`으로 적용해 새 해시가 생김).
- 해결: `WORKFLOW.md` "동기화 기준"의 서버 git 정리(`reset --soft`). 서버 파일이 GitHub와 SHA-256으로 동일한지 먼저 확인. 사용자 승인 후.

## TS-16 Gemini CLI·Antigravity에 OAB가 안 보임

- `gemini`는 `oab init` 대상이 아니다. `gemini mcp add -s project …`로 따로 등록한다(`WORKFLOW.md`). `agy`는 `oab init --client antigravity` 후 재시작해야 로드된다.
