# LinkCollect

개인용 Telegram 봇 파이프라인입니다. 내가 나 자신에게 보낸 링크·사진·영상(인스타그램/틱톡/유튜브 릴스 등)과 메모를 받아 원본을 보관하고, AI로 내용을 분석·분류한 뒤 "지식 아카이브"와 "장소 아카이브"로 자동 정리해 줍니다.

> 개인 사용을 전제로 만든 사이드 프로젝트입니다. 코드가 공개되어 있지만, 실행에는 소유자 본인의 Telegram 계정·AI API·네이버 지도 API 등 개인 자격 증명이 필요합니다.

## 이게 뭔가요?

평소에 인스타그램/틱톡/유튜브에서 보는 괜찮은 게시물(릴스, 이미지, 글)을 나 자신에게 Telegram으로 전달하면,

1. 원본 링크·캡션·미디어를 안전하게 보관하고
2. AI 비전/텍스트 분류기로 내용을 분석해서
3. 중복을 제거하며 "지식(정보성)" 또는 "장소" 아카이브로 자동 정리합니다.

나중에 "그때 봤던 그 보안 관련 글 뭐였지?" 혹은 "저번에 저장해둔 맛집이 어디였지?" 싶을 때 바로 찾아볼 수 있게 만든 개인 아카이빙 도구입니다.

## 핵심 기능

- **AI 기반 자동 분류**: 캡션·이미지·영상 프레임·음성 전사를 함께 넣어 제목, 요약, 카테고리(`development`/`security`/`investment`/`fashion_beauty`/`other`), 태그를 자동 생성합니다.
- **지식/장소 중복 제거**: 같은 주제의 글을 여러 번 저장해도 정규화된 내용 해시로 묶어 하나의 지식 항목·장소로 합칩니다.
- **재분류 API**: 잘못 분류된 항목(정보성 ↔ 장소)을 다시 분석 대기열로 돌려보내는 `/api/archive/reclassify` 엔드포인트를 제공합니다.
- **영상 분석 지원**: 영상에서 프레임을 추출해 시각적으로 분석하고, 음성은 Whisper로 전사해 텍스트 분석에 함께 사용합니다.
- **이미지 OCR**: 이미지/영상 프레임 속 텍스트를 Tesseract OCR로 추출해 분석 입력에 포함합니다.
- **장소 지오코딩**: 장소로 분류된 항목은 네이버 지도 Geocoding API로 좌표를 구해 지도에 표시합니다.
- **읽기 전용 웹 대시보드**: 최근 접수 현황, 지식 아카이브, 장소 아카이브(네이버 지도 포함)를 하나의 페이지에서 확인합니다.

## 아키텍처 한눈에 보기

프레임워크 없이 순수 Python 표준 라이브러리로 작성된 **두 개의 파일**로 구성됩니다.

| 파일 | 역할 |
|---|---|
| `linkcollect_app.py` | HTTP 서버(API + 대시보드 HTML), Telegram 폴링 워커, 분석 작업 큐 워커, SQLite 연결 관리 |
| `linkcollect_pipeline.py` | 공개 게시물 다운로드(yt-dlp), 영상 프레임/오디오 추출, OCR, Whisper 전사, AI 호출, 분석 결과 저장·중복 제거·지오코딩 |

- **저장소**: SQLite 단일 파일(`data/linkcollect.sqlite3`). 미디어 원본은 `data/media/`에 저장됩니다.
- **실행 방식**: `python3 linkcollect_app.py`로 직접 실행하거나, systemd user service로 상주시킵니다.
- **AI 연동은 두 가지 방식을 모두 지원**합니다 (`LINKCOLLECT_AI_PROVIDER`로 선택):
  - `hermes`(기본값): 로컬 Docker 컨테이너(`LINKCOLLECT_HERMES_CONTAINER`, 기본 `hermes`) 안에서 OpenAI 호환 API를 호출하고, 같은 컨테이너의 `ffmpeg`로 영상 프레임/오디오를 추출합니다. 이 모드는 `docker` CLI가 있어야 동작합니다.
  - `openai`: 외부 OpenAI 호환 API(`LINKCOLLECT_AI_BASE_URL`, 기본 `https://api.openai.com/v1`)를 `LINKCOLLECT_AI_API_KEY`/`LINKCOLLECT_AI_MODEL`로 직접 호출합니다. 이 모드에서는 영상 프레임/오디오 추출을 위한 Docker 컨테이너를 사용하지 않습니다(`extract_video_assets`가 내부적으로 Docker에 의존하기 때문에, `openai` 모드에서는 영상 프레임 추출 자체가 동작하지 않습니다 — 텍스트/이미지/음성 전사는 정상 동작).
- **지오코딩**: 네이버 클라우드 플랫폼 Maps API(Geocoding + 클라이언트 지도 스크립트)를 선택적으로 사용합니다.

## 요구 사항 / 환경 변수

코드에서 실제로 참조하는 환경 변수만 정리했습니다. `LINKCOLLECT_ENV_FILE`(기본 `/home/opc/My_Archive/.env`)에 `KEY=value` 형식으로 적어두면 서버가 직접 읽어옵니다(일반 OS 환경 변수가 아님). `LINKCOLLECT_DATA_DIR`, `LINKCOLLECT_ENV_FILE`, `LINKCOLLECT_PORT`만 예외로 프로세스 실행 시의 OS 환경 변수로 읽습니다.

### 서버 기본 설정 (`linkcollect_app.py`, OS 환경 변수)

| 변수 | 용도 | 필수 여부 |
|---|---|---|
| `LINKCOLLECT_DATA_DIR` | DB·미디어·썸네일 저장 경로 | 선택 (기본: 스크립트 폴더의 `data/`) |
| `LINKCOLLECT_ENV_FILE` | 비밀 설정(.env) 파일 경로 | 선택 (기본: `/home/opc/My_Archive/.env`) |
| `LINKCOLLECT_PORT` | HTTP 서버 포트 | 선택 (기본: `18787`) |

### `.env` 파일 설정 (`LINKCOLLECT_ENV_FILE`에 기록)

| 변수 | 용도 | 필수 여부 |
|---|---|---|
| `TELEGRAM_KHSQOWP_LinkCollectbot` | Telegram 봇 토큰 | Telegram 수신 기능에 필수 (없으면 60초마다 재시도만 하며 대기) |
| `TELEGRAM_USER_INFO_ID` | 수신을 허용할 Telegram 사용자 ID (본인 1:1 채팅만 허용) | Telegram 수신 기능에 필수 |
| `LINKCOLLECT_API_TOKEN` | API 호출용 Bearer 토큰(설정 시 Authorization 헤더로 인증 가능) | 선택 |
| `LINKCOLLECT_NCP_MAP_CLIENT_ID` | 네이버 지도 JavaScript SDK 클라이언트 ID(대시보드 지도 렌더링용) | 선택 |
| `LINKCOLLECT_AI_PROVIDER` | `hermes`(기본) 또는 `openai` | 선택 |
| `LINKCOLLECT_HERMES_CONTAINER` | `hermes` 제공자일 때 사용할 Docker 컨테이너 이름 | 선택 (기본: `hermes`, provider가 `hermes`일 때만 사용) |
| `LINKCOLLECT_AI_MODEL` | 사용할 모델명 | `hermes`: 선택(기본 `hermes-agent`) / `openai`: 필수 |
| `LINKCOLLECT_AI_API_KEY` | OpenAI 호환 API 키 | `openai` 제공자일 때 필수 |
| `LINKCOLLECT_AI_BASE_URL` | OpenAI 호환 API Base URL | 선택 (기본: `https://api.openai.com/v1`, `openai` 제공자일 때만 사용) |
| `LINKCOLLECT_YTDLP_BIN` | 공개 게시물 다운로드용 `yt-dlp` 실행 파일 경로 | 선택 (기본 경로에 없으면 `PATH`의 `yt-dlp` 사용) |
| `LINKCOLLECT_GALLERYDL_BIN` | `yt-dlp`가 파일을 반환하지 않은 X/Twitter 이미지 전용 게시물의 대체 수집용 `gallery-dl` 실행 파일 경로 | 선택 (기본 경로: `tools/gallery-dl-venv/bin/gallery-dl`, 없으면 `PATH`의 `gallery-dl` 사용) |
| `LINKCOLLECT_WHISPER_PYTHON` | `faster-whisper`가 설치된 Python 인터프리터 경로 | 선택 (기본값 있음) |
| `LINKCOLLECT_WHISPER_MODEL` | `faster-whisper` 모델명 | 선택 (기본: `small`) |
| `LINKCOLLECT_NCP_MAP_API_KEY_ID` | 네이버 클라우드 플랫폼 Geocoding API Key ID | 선택 (없으면 장소 좌표 변환 생략) |
| `LINKCOLLECT_NCP_MAP_API_KEY` | 네이버 클라우드 플랫폼 Geocoding API Key | 선택 (없으면 장소 좌표 변환 생략) |
| `LINKCOLLECT_TRANSCRIPTION_MODEL` | 분석 워커가 설정 변경을 감지하는 내부 서명(signature)에만 포함되는 값 | 선택, 현재 실제 Whisper 모델 선택에는 사용되지 않음(`LINKCOLLECT_WHISPER_MODEL`이 실제 모델을 결정) |

## 실행 방법

### 직접 실행

```bash
export LINKCOLLECT_DATA_DIR=/path/to/data      # 선택
export LINKCOLLECT_ENV_FILE=/path/to/.env      # 선택
export LINKCOLLECT_PORT=18787                  # 선택
python3 linkcollect_app.py
```

서버는 `127.0.0.1`에만 바인딩됩니다. 외부에서 접근하려면 SSH 터널 등을 통해야 합니다.

### systemd user service (상주 실행)

실제 운영 중인 유닛 파일 내용을 그대로 옮긴 것은 아니며, 코드에서 쓰는 값들을 기준으로 구성한 예시입니다.

```ini
# ~/.config/systemd/user/linkcollect.service
[Unit]
Description=LinkCollect archive bot
After=network.target

[Service]
WorkingDirectory=/home/opc/My_Archive/TELEGRAM_KHSQOWP_LinkCollectbot
ExecStart=/usr/bin/python3 linkcollect_app.py
Environment=LINKCOLLECT_DATA_DIR=/home/opc/My_Archive/TELEGRAM_KHSQOWP_LinkCollectbot/data
Environment=LINKCOLLECT_ENV_FILE=/home/opc/My_Archive/.env
Restart=on-failure

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now linkcollect.service
```

### 외부 의존성

두 `.py` 파일 자체는 **Python 표준 라이브러리만** 사용합니다(`sqlite3`, `http.server`, `subprocess`, `urllib` 등). 다만 기능별로 아래 외부 도구를 `subprocess`/`docker exec`로 호출합니다. 해당 기능이 필요 없다면 설치하지 않아도 나머지는 그대로 동작합니다.

| 도구 | 쓰이는 곳 | 없을 때 동작 |
|---|---|---|
| `docker` + Hermes 컨테이너 | `LINKCOLLECT_AI_PROVIDER=hermes`일 때 AI 호출 및 영상 프레임/오디오 추출(컨테이너 내부 `ffmpeg`) | AI 분석 불가(대기 상태로 남음), 영상 분석 불가 |
| `yt-dlp` | 공개 게시물(인스타그램/틱톡/유튜브/X/threads) 원본 다운로드 | 링크만 접수되고 다운로드 실패 사유가 기록됨 |
| `faster-whisper` (별도 Python venv) | 영상 음성 전사 | 전사 없이 자막(있는 경우)만 사용 |
| `tesseract` (한국어+영어) | 이미지/영상 프레임 OCR | OCR 텍스트 없이 분석 진행 |
| 네이버 클라우드 플랫폼 Maps API | 장소 지오코딩 + 대시보드 지도 렌더링 | 장소 좌표 없이 이름/주소만 저장 |
| Telegram Bot API | 메시지 수신/응답 | 봇 수신 기능 비활성 |

## Obsidian 연결 제안 (`link_proposals.py`)

`obsidian_export.py`로 만든 볼트의 링크 노트끼리 관련 있을 만한 쌍을 제안합니다. 네트워크·AI 호출 없이 표준 라이브러리만 사용합니다(TF-IDF 코사인 + 태그 자카드 보너스, 한글은 글자 bigram 포함).

```bash
# 1) 제안 생성 (또는 --dry-run 으로 변경 예정만 확인)
python3 link_proposals.py --vault /path/to/vault [--min-score 0.2] [--top-k 3] [--dry-run]
# 2) 제안 노트(curated/_inbox/proposals/*.md)의 status 를 approved 로 바꾼 뒤
python3 link_proposals.py --vault /path/to/vault --apply [--dry-run]
```

- 쓰기는 `LinkCollect/curated/_inbox/proposals/`와 `LinkCollect/curated/connections/`에만 합니다. `generated/`와 다른 `curated/` 파일은 건드리지 않습니다.
- status 는 `pending` → `approved`(적용 대상) / `rejected`(다시 제안하지 않음) → `applied`(자동 변경). 재실행해도 기존 제안의 status 는 유지되며, 승인·거절·적용된 제안은 md 를 지워도 `pending`으로 다시 만들어지지 않습니다(인덱스 `proposals.jsonl`에 상태가 남습니다).
- `--apply`는 기존 연결 노트의 본문을 덮어쓰지 않고, AI 제안 섹션(`<!-- link-proposals:begin ... -->`)만 덧붙입니다.
- `generated/index.jsonl`이 없으면 실행을 거부합니다. 투자 카테고리 노트는 제외합니다.

## Obsidian 볼트 워크플로 (수동 단계만, 자동 실행 없음)

아래 단계는 모두 사람이 직접 실행합니다. cron, launchd, 훅 등으로 자동 실행되는 것은 없습니다.

1. **내보내기** (서버 DB → 볼트 `generated/`): `python3 obsidian_export.py --db <sqlite> --vault <vault>`
2. **제안** (링크 쌍 제안): `python3 link_proposals.py --vault <vault>`
2b. **묶음** (주제별 3~4개 묶음, AI·비용 없음): `python3 link_clusters.py --vault <vault>` (아래 "지식 균형" 절)
3. **승인** (Obsidian에서 제안 노트 status 를 `approved` 로 변경)
4. **병합 초안** (AI 호출, 기본은 dry-run): `python3 merge_drafts.py --vault <vault>` 로 대상을 확인한 뒤, `--live` 를 붙여 실행합니다. 상한은 실행 단위 `--max-drafts`(기본 3)·`--max-cost`(기본 0.05 USD)와, 하루(UTC) 단위 `--daily-max-cost`(기본 0.10 USD)·`--daily-max-drafts`(기본 10)입니다. 하루 누적은 `<vault>/.linkcollect/merge_spend.json`에 기록되며 실행이 여러 번이어도 합산됩니다(이 파일은 `LinkCollect/` 밖에 있어 동기화로 덮어쓰이지 않습니다). 호출 전에 최악의 비용을 예약하고, 응답이 오면 실제 비용으로 바꿉니다. 실패한 호출의 예약은 그대로 남습니다. `max_tokens`는 남은 예산을 넘지 않도록 줄어듭니다. 재시도는 호출당 1회입니다. 결과는 `curated/_inbox/merge_drafts/<id>.md`(status `pending_review`)에만 생깁니다. 원장 파일이 손상되면 실행을 거부하고 0원으로 되돌리지 않습니다.
5. **채택**: 초안을 검토한 뒤 status 를 `approved` 로 바꾸고 `python3 merge_drafts.py --vault <vault> --accept <id>` 를 실행하면 `curated/merged/<slug>.md`로 복사되고 초안은 `applied` 가 됩니다. 같은 이름의 파일은 덮어쓰지 않고 거부합니다.
6. **동기화** (Mac ↔ 서버): `scripts/sync_vault.sh [--dry-run] <vault>`. `generated/`와 `.linkcollect/`는 서버가 정본이라 `--delete`로 내려받고, `curated/`는 양방향(`rsync -u`, 새 파일 우선, `--delete` 없음)입니다. ssh 별칭 `oracleserver`를 씁니다. rsync는 Homebrew 3.x와 macOS 기본 openrsync 둘 다 동작하며, 실행 시 어느 쪽인지 출력합니다. 건수는 `-i` 출력(전송 `>f`/`<f`, 삭제 `*deleting`)에서 세므로 두 빌드의 출력 차이에 영향을 받지 않습니다. 다른 바이너리를 쓰려면 `SYNC_RSYNC_BIN=/opt/homebrew/bin/rsync`처럼 지정합니다. 볼트는 개발 코드 디렉터리(`~/CODE` 등) 아래나 이 저장소 안에는 둘 수 없습니다.

`merge_drafts.py`의 AI 호출은 `ai_notes.py`의 `chat_completion`(OpenAI 호환, `LINKCOLLECT_AI_*` 설정)을 씁니다. 테스트는 모두 가짜 제공자로 실행되며 네트워크를 쓰지 않습니다.

### 지식 균형: 묶음 · 병합 · 분할 (크기 정책 포함)

목표는 `curated/merged/`의 노트 크기를 고르게 맞추는 것입니다. 같은 주제 노트는 묶고, 묶은 노트가 너무 길면 주제별로 나눕니다. 모든 결과는 사본이며 `generated/`, DB, 원본 노트, 기존 `curated/` 노트는 쓰지 않습니다. 사람이 검토하고, AI 호출은 `--live`일 때만 일어납니다.

- **크기 정책** (`knowledge_size.py`): 본문 글자 수(frontmatter와 `## 원본 노트`, `## 원본 출처 URL`, `## 관련 파트`, `### 출처` 블록 제외)를 잽니다. 기본 창은 `TARGET_MIN_CHARS=800` ~ `TARGET_MAX_CHARS=2500`이며, 800 미만은 under, 2500 초과는 over입니다. 읽기 전용으로 집계합니다: `python3 knowledge_size.py --vault <vault> [--target-min-chars N --target-max-chars N] [--list]`. 병합 초안 프롬프트에도 같은 창을 넣어 초안이 창 안을 목표로 쓰게 합니다(`merge_drafts.py --target-min-chars/--target-max-chars`).
- **묶음** (`link_clusters.py`): 링크 쌍 제안과 같은 TF-IDF 후보를 쓰고, 점수 높은 순으로 합치되 묶음 크기는 `--max-group`(기본 4)을 넘지 않습니다. 3개 이상(`--min-size`, 기본 3)인 묶음만 `curated/_inbox/clusters/<cluster_id>.md`와 `clusters.jsonl`에 씁니다. 상태는 `pending` → `approved` / `rejected` → 채택 후 `applied`이며, 정해진 상태는 다시 `pending`으로 돌아가지 않습니다. 같은 입력이면 같은 결과입니다.
- **묶음 병합**: `approved` 묶음도 `merge_drafts.py --live`로 초안을 만들고(`curated/_inbox/merge_drafts/<cluster_id>.md`), `--accept <cluster_id>`로 채택합니다. 채택되면 묶음은 `applied`가 됩니다. 출처 URL과 원본 위키링크는 결정적으로 모두 들어가고, AI 본문은 표시 블록 안에 들어갑니다.
- **분할** (`split_drafts.py`): `curated/merged/`에서 창의 상한(2500자)을 넘는 노트를 찾아 2~4개 파트로 나누는 초안을 만듭니다(`curated/_inbox/split_drafts/<노트 이름>/part-N.md`, status `pending_review`). 각 파트는 형제 파트와 원본 노트로 연결되고, 원본의 모든 출처 URL을 담습니다. 응답이 출처 URL을 하나라도 빠뜨리거나 파트 구조가 잘못되면 거부하고 아무것도 쓰지 않습니다. 실행은 `python3 split_drafts.py --vault <vault>`(dry-run)이고, `--live`를 붙여야 호출합니다. 상한과 원장은 `merge_drafts.py`와 같습니다(같은 `merge_spend.json`, 같은 하루 상한). 채택은 모든 파트가 `approved`여야 하며 `python3 split_drafts.py --vault <vault> --accept <노트 이름>`로 합니다. 파트는 `curated/merged/<이름>-part-N.md`로 복사되고(기존 파일은 덮어쓰지 않습니다), 원본은 `curated/_archive/<이름>.md`로 옮겨집니다. 삭제는 하지 않습니다.
- **현황**: `python3 vault_pipeline.py status --vault <vault>`는 단계별 개수를, `plan`은 거기에 다음 할 일(명령 또는 검토할 폴더)을 더해 보여 줍니다. 아무것도 쓰지 않습니다.

권장 순서: `obsidian_export.py` → `link_proposals.py` → `link_clusters.py` → (검토) → `merge_drafts.py` (dry-run, `--live`, 채택) → `knowledge_size.py` → `split_drafts.py` (dry-run, `--live`, 채택) → `vault_pipeline.py plan`으로 확인.

비용 주의: 비용 추정은 `ai_notes`의 추정 상수이며 실제 요율로 검증하지 않았습니다. 2500자 노트를 나누는 호출은 기본 `--max-cost` 0.05로 부족할 수 있습니다. 그때는 상한을 올리고 dry-run 결과를 먼저 보세요.

## Obsidian 볼트 자동 실행 (systemd user timer, 준비만 · 설치하지 않음)

`scripts/systemd/linkcollect-vault.service`와 `.timer`는 매일 한 번 **`obsidian_export.py`(읽기 전용 DB) → `link_proposals.py --min-score 0.3`** 만 실행합니다. AI 호출, `merge_drafts.py`, `--apply`는 포함하지 않으며, 유닛 파일에 `--live`가 없다는 것을 `tests/test_systemd_units.py`가 확인합니다. 이 저장소는 파일만 준비해 둔 상태이며, 아래 설치는 서버에서 사람이 직접 해야 합니다.

```bash
# 서버(Oracle, 사용자 계정)에서. 저장소 위치와 볼트 위치는 예시이니 실제 경로로 바꾼다.
mkdir -p ~/.config/systemd/user ~/.config/linkcollect
cp ~/CODE/LinkCollect/scripts/systemd/linkcollect-vault.{service,timer} ~/.config/systemd/user/
cat > ~/.config/linkcollect/vault.env <<'EOF'
LINKCOLLECT_PYTHON=/usr/bin/python3
LINKCOLLECT_REPO_DIR=/home/opc/CODE/LinkCollect
LINKCOLLECT_DB_PATH=/home/opc/My_Archive/TELEGRAM_KHSQOWP_LinkCollectbot/data/linkcollect.sqlite3
LINKCOLLECT_VAULT_DIR=/home/opc/My_Archive/linkcollect-vault
EOF
chmod 600 ~/.config/linkcollect/vault.env
systemctl --user daemon-reload
systemctl --user start linkcollect-vault.service      # 먼저 한 번 수동 실행해 결과 확인
systemctl --user status linkcollect-vault.service
systemctl --user enable --now linkcollect-vault.timer # 매일 05:30 (서버 로컬 시간)
loginctl enable-linger "$USER"                        # 로그아웃 상태에서도 타이머가 돌도록
```

- `vault.env`에는 경로만 둡니다. 다른 서비스의 비밀값을 여기에 복사하지 않습니다.
- 확인: `systemctl --user list-timers linkcollect-vault.timer`, 로그는 `journalctl --user -u linkcollect-vault.service`.
- 해제: `systemctl --user disable --now linkcollect-vault.timer`.
- 볼트 쓰기 범위: `generated/`와 `curated/_inbox/proposals/`만 씁니다. `curated/connections/`(`--apply`)와 `merge_drafts`는 사람이 직접 실행할 때만 바뀝니다.

## 주의 (disclaimer)

이 도구는 **소유자 개인의 지식 아카이빙 전용**으로 만들어졌습니다. 보안/침투테스트 관련 콘텐츠를 분류할 수 있는 것은 소유자가 보안 진단 업무를 하면서 접하는 전문 자료를 개인적으로 정리하기 위함이며, 저작권이 있는 콘텐츠를 스크래핑하거나 재배포하는 용도로 사용하지 않습니다. 이 저장소를 가져가 사용하는 경우, 전송·보관·분석하는 콘텐츠의 저작권 및 각 플랫폼 이용약관 준수에 대한 책임은 전적으로 사용자 본인에게 있습니다. `yt-dlp`를 사용하는 다운로드 기능 역시 **공개된 콘텐츠만** 대상으로 하며, 로그인이나 비공개 접근 제한을 우회하지 않습니다.

## 라이선스

라이선스: 아직 지정되지 않음 (개인 프로젝트)
