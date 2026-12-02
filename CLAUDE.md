# CLAUDE.md

공통 지침은 `AGENTS.md`에 있다. 작업 전에 반드시 읽는다: @AGENTS.md

Claude Code 전용 메모:

- 세션 시작 시 `@.agents/HANDOFF.md`와 `@.agents/STATUS.md`를 확인한다.
- 하위 에이전트는 Codex(`subagent_type: "codex"`, 내부적으로 `codex exec ... </dev/null`)만 쓴다. Claude 모델 하위 에이전트 금지. 자세한 내용은 `AGENTS.md`의 "에이전트 위임 규칙".
- 이 저장소 밖(Desktop 등)에 사용자가 시키지 않은 파일을 만들지 않는다.
