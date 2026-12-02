# ARCHITECTURE — 시스템 구조

확인: 2026-12-02, 코드 읽기와 함수 목록 기준. 환경 변수 표 원본은 `README.md`.

## 구성

프레임워크 없는 순수 Python 3 표준 라이브러리 앱. 서버 Python 3.9.25.

| 파일 | 역할 |
|---|---|
| `linkcollect_app.py` (678줄) | HTTP 서버(`Handler`, 127.0.0.1:18787), 대시보드 HTML, `/map` 페이지, Telegram 폴링 워커(`telegram_worker`), 분석 큐 워커(`analysis_worker`), SQLite 연결(`db_conn`), 목록 API(`jobs_list`, `knowledge_list`, `places_list`) |
| `linkcollect_pipeline.py` (1282줄) | 공개 게시물 다운로드(`download_public_post`), 영상 프레임·오디오 추출(`extract_video_assets`), OCR(`ocr_text`), Whisper 전사(`transcribe_audio`), AI 호출(`request_analysis`, `api_json`), 결과 저장·중복 병합(`persist_result`), 지오코딩(`naver_geocode`, `resolve_pending_places`), 작업 처리(`analyze_job`, `process_one`) |
| `faithfulness_guard.py` | STT 결과 충실도 판정(`assess_faithfulness`, `is_faithful`, 숫자 토큰 비교) |
| `place_keywords.py` | 장소 키워드 정규화·검증(`normalize_keyword`, `validate_keywords`) |
| `place_groups.py` | 카테고리 → 그룹(음식점/카페/놀거리/기타) 분류(`classify_group`) |
| `address_precision.py` | 주소 정밀도 판정(`address_precision`, `has_venue_precision`) |
| `error_classifier.py` | 다운로드·STT 오류 분류(`classify_error`) |
| `scripts/` | 일회성·백필 도구(카테고리, 그룹, 키워드, 비전 입력 8건) |
| `tests/` | `unittest` 테스트 6개 파일 |

## 데이터 흐름

```
Telegram(사용자 1:1) ──폴링──> telegram_worker ─┐
웹 대시보드 POST /api/jobs, /api/upload ────────┴─> jobs (SQLite, 상태 대기)
                                                     │
                                  analysis_worker ───┘
                                       │
  download_public_post (yt-dlp, 실패 시 gallery-dl; X 이미지)
       │  미디어 + 캡션 + 네이티브 자막
  extract_video_assets (hermes 컨테이너 ffmpeg: 프레임, 오디오)
       │
  ocr_text (tesseract kor+eng) + transcribe_audio (faster-whisper, 별도 venv)
       │        └─ 충실도 가드, 퇴화/오프토픽 판정, 오타 보정(correct_transcript_typos)
  request_analysis (AI: hermes 컨테이너 OpenAI 호환 API 또는 외부 OpenAI 호환)
       │
  persist_result: 지식/장소 분기, 정규화 해시로 중복 병합, 태그, 지역 태그
       │
  naver_geocode / resolve_pending_places ──> places 좌표
       ▼
  대시보드(/), 지도(/map), JSON API
```

## HTTP 엔드포인트 (코드 확인)

| 메서드 | 경로 | 용도 |
|---|---|---|
| GET | `/` | 대시보드 |
| GET | `/map` | 개인 장소 지도(Naver Maps v3) |
| GET | `/health` | 상태 확인 |
| GET | `/api/jobs`, `/api/knowledge`, `/api/places` | 목록 |
| POST | `/api/jobs`, `/api/upload` | 링크·메모·파일 접수 |
| POST | `/api/archive/visibility` | 항목 숨김/표시 |
| POST | `/api/archive/reclassify` | 지식 ↔ 장소 재분류(재분석 대기열로) |

인증: 서버는 로컬 바인딩이며 외부는 SSH 터널로만 접근. `LINKCOLLECT_API_TOKEN` 설정 시 Bearer 인증 가능. Telegram은 허용 사용자 ID 1개만 처리.

## DB (SQLite `data/linkcollect.sqlite3`)

테이블: `jobs`, `telegram_updates`, `analyses`, `knowledge_items`, `knowledge_sources`, `places`, `place_sources`, `tags`, `job_tags`, `sqlite_sequence`. 스키마는 `db_conn`/`ensure_schema`가 `CREATE TABLE IF NOT EXISTS`로 만들고, 컬럼 추가는 같은 함수에서 `ALTER`로 처리한다(별도 마이그레이션 도구 없음). `analyses.status`: `complete`, `download_failed` 등. `places`에는 `category`, `category_group`, `keywords`, 좌표, 지역 태그가 있다.

미디어는 `data/media/`, 썸네일 `data/thumbnails/`, STT 디버그(메타데이터만) `data/logs/stt_debug.log`, Whisper 모델 `data/models/`.

## 기술 스택·의존성

| 영역 | 사용 | 위치 |
|---|---|---|
| 런타임 | Python 3.9(서버), 표준 라이브러리만 | 서버 `/usr/bin/python3` |
| 다운로드 | `yt-dlp`(venv), `gallery-dl`(venv, X 이미지 폴백) | `tools/yt-dlp-venv`, `tools/gallery-dl-venv` |
| 영상 처리 | `ffmpeg`는 hermes 컨테이너 안 것을 `docker exec`로 사용 | Docker 컨테이너 `hermes` |
| STT | `faster-whisper` 별도 Python venv, 모델 `medium`, 언어 자동 감지 | `LINKCOLLECT_WHISPER_PYTHON` |
| OCR | `tesseract` kor+eng | 서버 |
| AI | `LINKCOLLECT_AI_PROVIDER`: `hermes`(코드 기본, 컨테이너 내부 API) 또는 `openai`(외부 OpenAI 호환). **운영 값(2026-12-02 확인): `openai` + 모델 `sonar` + `https://api.perplexity.ai`** (키 값은 기록하지 않음) | 서버 `.env` |
| 지오코딩·지도 | 네이버 클라우드 Maps(Geocoding, JS SDK). 이름 검색은 Naver Local Search | NCP |
| 메시징 | Telegram Bot API(폴링) | |
| 테스트 | `unittest` | `tests/` |

- **정정(2026-12-02, 코드 확인):** README의 "openai 모드에서는 영상 프레임 추출 불가"는 낡은 설명이다. 현재 `extract_video_assets`는 제공자와 무관하게 `docker` CLI와 hermes 컨테이너의 ffmpeg만 있으면 동작한다(`linkcollect_pipeline.py:458`). 운영(`openai`/sonar)에서도 프레임·오디오 추출은 hermes 컨테이너에 의존하므로 컨테이너를 내리면 영상 분석이 멈춘다. README 문구는 아직 고치지 않았다(`TASKS.md` T9).
- AI 호출은 Hermes 컨테이너가 죽으면 대기 상태로 남는다. 2026-11-25 하드닝으로 장애 시 처리와 JSON 파싱 실패 처리를 보강했다(서버 `e0c6b7e`).
