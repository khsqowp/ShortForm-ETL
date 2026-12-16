# CLAUDE.md

공통 지침은 `AGENTS.md`에 있다. 작업 전에 반드시 읽는다: @AGENTS.md

Claude Code 전용 메모:

- 세션 시작 시 `@.agents/HANDOFF.md`와 `@.agents/STATUS.md`를 확인한다.
- 하위 에이전트는 Codex(`codex exec ... </dev/null`)와 agy(`agy -p`)를 최우선으로 쓴다. 둘 다 세션/사용량 한도로 불가할 때에만 사용자에게 Claude 에이전트 사용을 요청하고, 허락받은 작업 한정으로 쓴다. 자세한 내용은 `AGENTS.md`의 "에이전트 위임 규칙".
- 이 저장소 밖(Desktop 등)에 사용자가 시키지 않은 파일을 만들지 않는다.
