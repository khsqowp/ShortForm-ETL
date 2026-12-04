# INFRA — 서버·접속·경로·명령

확인: 2026-12-02 (서버 읽기 전용 조회). 비밀 값은 적지 않는다. 변수 이름과 경로만 기록.

## 서버

| 항목 | 값 |
|---|---|
| 종류 | Oracle Cloud VPS, 호스트명 `instance-20261024-2043` |
| 주소·사용자 | `152.67.206.89`, 사용자 `opc` |
| OS·자원 | Linux, 2 vCPU, RAM 10Gi, 루트 디스크 173G(24% 사용) |
| Python | 3.9.25. `sqlite3` CLI 없음(Python으로 조회) |
| 공유 서버 | 같은 VPS에 Hermes 컨테이너, `spiderfoot` 컨테이너, 거래 연구 자원이 있다. LinkCollect 범위 밖은 건드리지 않는다 |

## SSH

- 별칭 `oracleserver`(`~/.ssh/config`: `HostName 152.67.206.89`, `User opc`, `IdentitiesOnly yes`).
- **(2026-12-02 복구됨)** 아래는 복구 전 상태 기록이다. `~/.ssh/config` `oracleserver`의 `IdentityFile`을 실제 키 경로(`"…/데스크탑 - Macintosh/oracle_server/ssh-key-2026-10-24.key"`, 따옴표 필수)로 고쳤고 `ssh oracleserver`가 정상 동작한다(`ssh -o BatchMode=yes oracleserver hostname`으로 확인). 백업: `~/.ssh/config.bak-20261202`. 키 파일은 복사·이동하지 않았다. 이전 상태: 설정의 `IdentityFile`이 `/Users/user/Desktop/oracle_server/ssh-key-2026-10-24.key`를 가리키는데 그 경로가 없다. 실제 키 파일은 `/Users/user/Desktop/데스크탑 - Macintosh/oracle_server/ssh-key-2026-10-24.key`에 있다(2026-12-02 확인). 키 내용은 읽거나 복사하지 않는다.
- 별칭이 다시 깨지면 임시 우회(설정 변경 없이):
  ```bash
  K="/Users/user/Desktop/데스크탑 - Macintosh/oracle_server/ssh-key-2026-10-24.key"
  ssh -i "$K" -o IdentitiesOnly=yes opc@152.67.206.89 '<명령>'
  ```
- 이 프로젝트 저장소에는 키를 복사하지 않는다(`.gitignore`가 `*.key`를 막고 있지만 두지 않는 것이 원칙).
- 접속 시 포스트퀀텀 키교환 경고가 나오지만 무시해도 된다.

## 경로

| 용도 | 경로 |
|---|---|
| 서비스 코드(서버 git 저장소) | `/home/opc/My_Archive/TELEGRAM_KHSQOWP_LinkCollectbot` |
| 데이터 | `…/TELEGRAM_KHSQOWP_LinkCollectbot/data` (`linkcollect.sqlite3`, `media/`, `thumbnails/`, `models/`, `logs/`) |
| 외부 도구 venv | `…/tools/yt-dlp-venv`, `…/tools/gallery-dl-venv` |
| 비밀 설정(.env) | `/home/opc/My_Archive/.env` — LinkCollect 외 키도 들어 있는 공용 파일. LinkCollect 변수만 다룬다 |
| 백업 | `/home/opc/backups/` (`linkcollect-daily/`, 작업별 스냅샷 `linkcollect-<날짜>-pre-<작업>`, `monitor-scripts-20261125`, `docker-watchdog-20261114`) |
| 이전 백업 | `/home/opc/My_Archive/TELEGRAM_KHSQOWP_LinkCollectbot_old_backups` |
| 백필 임시 | `/home/opc/My_Archive/backfill_scratch` |
| STT 실험 | `/home/opc/stt_lab/stt_bench` (벤치 기준이 기준선 설정이라 CER로 개선을 증명할 수 없음. 클립별 판독 사용) |
| 서버 git 원격 | `origin` = `https://github.com/khsqowp/ShortForm-ETL.git` |
| Mac 저장소 | `/Users/user/CODE/LinkCollect` (같은 원격) |

## 서비스

- `linkcollect.service` (systemd **user** 유닛). 실행: `/usr/bin/python3 …/linkcollect_app.py`, WorkingDirectory 위 경로.
- 환경: `LINKCOLLECT_ENV_FILE=/home/opc/My_Archive/.env`, `LINKCOLLECT_DATA_DIR=…/data`, `LINKCOLLECT_PORT=18787`.
- HTTP는 `127.0.0.1:18787`만. 외부 접근은 SSH 터널: `ssh -i "$K" -N -L 18787:127.0.0.1:18787 opc@152.67.206.89` 후 `http://localhost:18787`. (네이버 지도 키에 `http://localhost:18787`이 서비스 URL로 등록되어야 지도가 보인다.)
- `linkcollect-backup.timer` → `linkcollect-backup.service` → `/home/opc/bin/linkcollect-backup.sh`. 매일 약 04:12 KST, 결과 `backups/linkcollect-daily/linkcollect-YYYYMMDD-HHMMSS.sqlite3`.
- 서버 방화벽·80/443은 서버 전반 문서(`/Users/user/CODE/oracle_server/CLAUDE.md`) 소관이며 이 프로젝트에서 바꾸지 않는다.
- 사용자 서비스가 로그아웃 후에도 유지되도록 linger가 켜져 있는지는 확인하지 않았다 `[추정: 켜져 있음, 서비스가 9일 이상 유지됨]`.

## 자주 쓰는 명령 (모두 `ssh … '<명령>'` 안에서)

```bash
# 상태
systemctl --user status linkcollect.service --no-pager
systemctl --user restart linkcollect.service
journalctl --user -u linkcollect.service --since "-1h" --no-pager | tail -50
curl -s http://127.0.0.1:18787/health
# 저장소
cd /home/opc/My_Archive/TELEGRAM_KHSQOWP_LinkCollectbot && git log --oneline -5 && git status --short
python3 -m unittest discover -s tests
# 컨테이너
docker ps --format '{{.Names}} {{.Status}}'
# 스냅샷
cp -a /home/opc/My_Archive/TELEGRAM_KHSQOWP_LinkCollectbot /home/opc/backups/linkcollect-$(date +%Y%m%d)-pre-<작업>
```

## 푸시

서버 또는 Mac에서: `git -c credential.helper='!gh auth git-credential' push origin main`. 기본 macOS 키체인 헬퍼는 멈춘다. 사용자 승인 후에만 푸시.

## 로컬(Mac) 도구

- `codex` (`/opt/homebrew/bin/codex`), `gemini` (`/opt/homebrew/bin/gemini`), `agy`(Antigravity), `oab`·`open-agent-bridge`·`handoff` (`~/.local/bin`).
- Mac에는 거래 관련 폴더·데이터를 만들지 않는다.
