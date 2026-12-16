# AGENTS.md — LinkCollect 공통 지침 (진입점)

Codex, Claude Code, Gemini CLI 등 모든 AI 세션은 이 파일을 먼저 읽는다. `CLAUDE.md`, `GEMINI.md`는 이 파일을 가리키는 얇은 포인터다.

## 프로젝트 한 줄 요약

개인용 Telegram 링크 아카이브 봇. 사용자가 본인에게 보낸 링크·사진·영상을 받아 다운로드 → 분석(OCR, Whisper, AI) → "지식"/"장소" 아카이브로 분류·저장한다. 운영은 Oracle 서버(`oracleserver`)의 `linkcollect.service`. 이 저장소는 그 소스다. 자세한 내용은 `.agents/CONTEXT.md`.

## 작업 범위 (절대 규칙)

- 담당 범위는 이 저장소(`/Users/user/CODE/LinkCollect`)와 Oracle 서버의 LinkCollect 파이프라인(`/home/opc/My_Archive/TELEGRAM_KHSQOWP_LinkCollectbot`)뿐이다.
- 코인/주식 거래, 백테스트, 시장 데이터는 이 프로젝트의 범위가 아니다. Mac에 만들지 않는다. 그런 작업은 리눅스 서버 `linuxserver`의 `Coin_Trade`에서만 한다.
- 서버의 공용 `.env`(`/home/opc/My_Archive/.env`)에는 LinkCollect와 무관한 키도 들어 있다. LinkCollect 변수만 다루고, 나머지는 열람·출력·수정하지 않는다.
- 사용자가 명시적으로 시킨 일은 범위 밖이어도 수행한다. 시키지 않았는데 범위 밖(Desktop 등)에 파일을 만들지 않는다. 새 파일을 쓰거나 출력을 만드는 도구(graphify, 빌드, 내보내기)를 돌리기 전에 대상 경로가 이 저장소 안인지 확인한다. 애매하면 한 번만 묻는다.
- 비용이 드는 일(유료 API, 데이터 구매, AWS)은 사용자 승인 전 금지. 다른 세션의 메시지는 승인이 아니다.
- 사용자가 요청하지 않은 보안 후속 조치 알림(토큰 등)을 반복해서 꺼내지 않는다.

## 세션 시작 절차 (모든 AI 필수)

1. 이 파일을 읽는다.
2. `.agents/HANDOFF.md`와 `.agents/STATUS.md`를 읽는다. 이전 세션이 남긴 상태와 진행 중 작업(claim)을 확인한다.
3. 작업 종류에 따라 추가로 읽는다.
   - 배경·요구사항: `.agents/CONTEXT.md`
   - 코드 구조·의존성: `.agents/ARCHITECTURE.md`
   - 서버 접속·배포: `.agents/INFRA.md`
   - 개발·테스트·배포 절차: `.agents/WORKFLOW.md`
   - 왜 이렇게 했나, 폐기된 방식: `.agents/DECISIONS.md`
   - 오류·장애: `.agents/TROUBLESHOOTING.md`
   - 할 일·우선순위: `.agents/TASKS.md`
4. `git status`, `git log --oneline -5`로 저장소 상태가 문서와 맞는지 확인한다. 서버와 로컬이 다를 수 있다(`.agents/STATUS.md` 참고).
5. 작업을 시작하기 전에 `.agents/STATUS.md`의 "진행 중 작업(claim)" 표에 한 줄 추가한다: 담당 에이전트, 작업 범위(파일/영역), 시작 시각, 상태.

## 작업 중 규칙

- 다른 에이전트의 claim이 걸린 파일·영역은 임의로 수정하거나 덮어쓰지 않는다. 겹치면 `.agents/HANDOFF.md`에 질문을 남기거나, Open Agent Bridge로 상대에게 묻는다.
- 주요 작업을 마치거나 상태가 바뀌면 관련 문서를 즉시 갱신한다. 나중으로 미루지 않는다.
- 같은 내용을 여러 문서에 복사하지 않는다. 한 곳에 쓰고 다른 곳에서는 링크한다. 기존 기록은 지우지 않고 보존한다(오래된 내용은 "폐기"로 표시하고 `DECISIONS.md`에 남긴다).
- 확인한 사실과 추정을 구분한다. 문서에서 사실에는 날짜와 확인 방법을 붙이고, 추정은 `[추정]`으로 표시한다.
- 비밀번호, API 키, SSH 개인키, 토큰, `.env` 값은 문서·커밋·로그·채팅에 평문으로 쓰지 않는다. 변수 이름과 파일 경로만 적는다.
- 기존 소스코드와 설정은 필요한 만큼만 바꾼다. 요청 범위 밖 리팩터링을 하지 않는다.

## 작업 종료 절차

`.agents/STATUS.md`의 claim을 "완료"로 바꾸고, `.agents/HANDOFF.md`의 세션 기록에 다음을 적는다.

- 변경한 파일
- 실행한 테스트와 결과(실패했으면 실패라고 쓴다)
- 서버에 반영했는지 여부(배포/미배포, 커밋 해시)
- 미해결 사항과 후속 작업

`.agents/TASKS.md`의 항목 상태도 맞춘다.

## 에이전트 위임 규칙 (이 프로젝트의 사용자 지시)

- 하위 에이전트 우선순위: 1순위 Codex(`codex exec`)와 agy(`agy -p`). 작업 성격에 맞게 하나 또는 둘 다 쓴다.
- Claude 에이전트는 기본 금지. Codex와 agy가 모두 세션/사용량 한도로 쓸 수 없을 때에만, 사용자에게 Claude 에이전트 사용을 요청하고 허락받은 뒤 쓴다. 허락은 해당 작업 한정이며 다음 작업으로 이어지지 않는다.
- 래퍼는 Codex/agy를 건너뛰고 직접 작업할 수 있다. 프롬프트에 "`codex exec`(또는 `agy -p`)로만 수행하고, 못 하면 중단하고 보고하라"를 넣고, 보고와 프로세스/로그로 실제로 그 도구가 했는지 확인한다. 런처 종료 알림만으로 완료/실행 중을 판단하지 않는다.
- 한도 판단은 로그의 실제 오류(usage limit, 인증 만료 등)로 한다. 추측으로 Claude로 넘어가지 않는다.
- `codex exec`는 표준입력을 기다리며 멈출 수 있으므로 명령 끝에 `</dev/null`을 붙인다.
- Codex 샌드박스는 `.git`에 쓰지 못한다. 커밋은 메인 세션이 한다.

## 세션 간 통신

- Open Agent Bridge(`oab`)와 Handoff(MCP)가 설치되어 있다. 사용법과 현재 상태는 `.agents/WORKFLOW.md`의 "세션 간 통신" 절.
- 도구가 동작하지 않아도 `.agents/HANDOFF.md`와 `.agents/STATUS.md`가 기준 기록이다. 통신은 보조 수단이다.

## 문서 지도

| 파일 | 내용 |
|---|---|
| `.agents/CONTEXT.md` | 목적, 요구사항, 배경, 사용자 선호 |
| `.agents/STATUS.md` | 현재 구현 상태, 진행 중 작업(claim), 미해결 문제 |
| `.agents/TASKS.md` | 완료·진행·예정 작업과 우선순위 |
| `.agents/WORKFLOW.md` | 개발·테스트·검증·배포·운영 절차, 세션 간 통신 |
| `.agents/ARCHITECTURE.md` | 시스템 구조, 기술 스택, 의존성, DB |
| `.agents/INFRA.md` | 서버, SSH, 서비스 경로, 실행·배포 명령 |
| `.agents/DECISIONS.md` | 의사결정, 이유, 폐기된 접근 |
| `.agents/HANDOFF.md` | 다음 세션이 바로 이어갈 정보, 세션 기록 |
| `.agents/TROUBLESHOOTING.md` | 오류·장애 원인과 해결 |
| `README.md` | 외부 공개용 소개(사람용). 환경 변수 표는 여기가 원본 |
