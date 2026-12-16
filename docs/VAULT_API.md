# LinkCollect Vault API (second-brain pipeline)

Interface reference for the vault tools. All tools are pure Python stdlib (3.9+), CLI only,
no network service. Nothing runs automatically; every stage is a manual command.
Server: `oracleserver`, app dir `/home/opc/My_Archive/TELEGRAM_KHSQOWP_LinkCollectbot`,
vault `/home/opc/My_Archive/linkcollect-vault`. Mac working copy: `~/Documents/LinkCollect-vault`
(via `scripts/sync_vault.sh`).

## Principles

- DB and `generated/` are never modified by anything after the export. The DB is opened read-only.
- `generated/` is tool-owned (rewritten by export). `curated/` is user/AI-owned; tools only add
  files in the folders listed below and never overwrite existing user text.
- Every AI step is dry-run by default. Real calls need `--live` and are bounded by per-run and
  per-UTC-day caps (shared ledger `<vault>/.linkcollect/merge_spend.json`).
- Statuses never regress: `pending -> approved|rejected -> applied`. Rejected/applied items are
  not recreated even if the file is deleted (kept in the jsonl index).
- Investment-category notes are excluded from export by default.
- Approval = the user edits `status: "..."` in the frontmatter of the proposal/cluster/draft file.

## Vault layout (`<vault>/LinkCollect/`)

| Path | Owner | Content |
|---|---|---|
| `generated/links/<id>.md` | export | one note per link (frontmatter: id, title, url, category, tags, places, ai_note, content_sha256) |
| `generated/hubs/`, `generated/places/` | export | category/tag hubs, place notes |
| `generated/index.jsonl` | export | machine index of link notes (input of all later stages) |
| `generated/_orphaned/` | export | notes whose DB row vanished (moved, never deleted) |
| `curated/_inbox/proposals/` | link_proposals | pair proposals + `proposals.jsonl` |
| `curated/_inbox/clusters/` | link_clusters | 3-4 note topic groups + `clusters.jsonl` |
| `curated/_inbox/merge_drafts/` | merge_drafts | AI merge drafts (status `pending_review`) |
| `curated/_inbox/split_drafts/<note>/part-N.md` | split_drafts | AI split drafts |
| `curated/_inbox/conflict-*.md` | export | copies when `generated/` was edited by hand |
| `curated/connections/` | link_proposals --apply | connection notes (wikilinks, `ai_augmented: true`) |
| `curated/merged/` | merge/split --accept | final knowledge notes |
| `curated/_archive/` | split --accept | oversize parents moved here |
| `.linkcollect/manifest.json` | export | sha256 manifest |
| `.linkcollect/merge_spend.json` | merge/split | daily spend ledger (vault root-level `.linkcollect`) |

## Commands

All take `--vault <vault-root>` (the folder containing `LinkCollect/`). Run from the app dir.

### obsidian_export.py
`--db DB --vault VAULT [--include-investment] [--dry-run] [--only-job ID]`
Writes `generated/`. Idempotent. Prints
`[EXPORT] jobs=… excluded_investment=… created=… updated=… unchanged=… conflicts=… orphaned=…`.

### link_proposals.py (no AI, cost 0)
`--vault V [--min-score 0.2] [--top-k 3] [--apply] [--dry-run]`
Score = TF-IDF cosine + 0.2 x tag Jaccard. Recommended `--min-score 0.3`.
`--apply` writes `curated/connections/<slug>.md` for `approved` proposals (appends in a marked AI section).

### link_clusters.py (no AI, cost 0)
`--vault V [--min-score 0.2] [--top-k 3] [--max-group 4] [--min-size 3] [--dry-run]`

### merge_drafts.py (AI, `--live` costs money)
`--vault V [--live] [--max-drafts 3] [--max-cost 0.05] [--daily-max-cost 0.10] [--daily-max-drafts 10] [--target-min-chars 800] [--target-max-chars 2500] [--accept ID]`
Without `--live`: prints plan, zero provider calls. Processes `approved` proposals and clusters
that have no draft yet. Draft keeps both originals' wikilinks and source URLs deterministically;
AI text sits between `merge-draft:ai begin/end` markers. `--accept ID` (cannot combine with
`--live`) copies a draft whose status the user set to `approved` into `curated/merged/`,
never overwriting. Summary line:
`live planned=… drafted=… failed=… skipped=… calls=… call_failed=… spent_usd=… stop=…`.
Real measured cost: about $0.004 per pair draft with provider `sonar`.

### knowledge_size.py (read-only)
`--vault V [--target-min-chars 800] [--target-max-chars 2500] [--list]`
Measures `curated/merged/` bodies (frontmatter and source sections excluded): under/within/over.

### split_drafts.py (AI, `--live` costs money)
`--vault V [--live] [--max-drafts 3] [--max-cost 0.05] [--daily-max-cost 0.10] [--daily-max-drafts 10] [--target-min-chars] [--target-max-chars] [--accept NOTE]`
Splits merged notes over the max into 2-4 parts. Output rejected (nothing written) if any source
URL is dropped. `--accept` needs every part approved; parent moves to `_archive/`.

### vault_pipeline.py (read-only)
`status|plan --vault V`: counts per stage (generated, proposals, clusters, drafts, merged,
split drafts) and the next recommended action.

### scripts/sync_vault.sh (run on the Mac)
`scripts/sync_vault.sh [--dry-run] <local-vault-dir>`: `generated/` and `.linkcollect/` pulled from
the server with `--delete` (server is source of truth); `curated/` two-way, newer wins, no delete.
Refuses paths inside this repo or under `/Users/user/CODE`.

## Typical flow

1. `obsidian_export.py` -> 2. `link_proposals.py --min-score 0.3` and `link_clusters.py` ->
3. user approves in Obsidian (`status: "approved"`), `sync_vault.sh` -> 4. `merge_drafts.py --live`
-> 5. user reviews, sets draft `approved`, `merge_drafts.py --accept ID` -> 6. `knowledge_size.py`;
over-window notes -> `split_drafts.py --live` -> review -> `--accept`.

## Cost and safety limits

- Per run: `--max-cost` (default $0.05), `--max-drafts` (3). Per UTC day: $0.10 and 10 drafts,
  shared by merge and split. A failed call keeps its reservation; a corrupt ledger refuses to spend.
- Optional daily timer (not installed): `scripts/systemd/linkcollect-vault.{service,timer}` runs
  export + link_proposals only; it can never call the AI.

## HTTP read endpoints (linkcollect_app.py, read-only)

Served by the existing web server on the same port and with the same auth as `/api/*`
(`Authorization: Bearer <LINKCOLLECT_API_TOKEN>` or the local host/origin check; otherwise `403`).
Logic lives in `vault_api.py` (pure functions). Only `GET` is served. Any other method on
`/api/vault/*` returns `405`. Nothing is written.

Vault root: env `LINKCOLLECT_VAULT_DIR` (or the same key in the `.env` file), default
`/home/opc/My_Archive/linkcollect-vault`. Files are read from `<root>/LinkCollect/` only.
Resolved paths must stay inside that folder, so symlinks that escape it are not followed.

| Endpoint | Returns |
|---|---|
| `GET /api/vault/notes` | Array of `generated/index.jsonl` rows as-is (malformed lines skipped, investment rows dropped). |
| `GET /api/vault/notes/{id}` | `{frontmatter, body}` of `generated/links/{id}.md`. `{id}` must match `^[0-9a-f]{6,64}$`. |
| `GET /api/vault/clusters` | `curated/_inbox/clusters/clusters.jsonl` rows, with `titles` taken from the index title of each member. |
| `GET /api/vault/proposals` | `curated/_inbox/proposals/proposals.jsonl` rows as-is. |
| `GET /api/vault/merged` | `[{name, frontmatter, body}]` for regular `curated/merged/*.md` files. `name` is the file name with `.md`. Capped at 500. `[]` when empty or missing. |
| `GET /api/vault/graph` | `{nodes: [{id, title, kind}], edges: [{source, target}]}` from `[[wikilinks]]`. |

Status codes: `400` bad note id, `404` missing note or unknown route, `405` other method,
`413` a vault file over 2MB (the index and the note itself), `500` read failure (JSON error, no
stack trace), `503` vault root missing or not a directory (JSON error).

Rules:

- **Investment:** a row or note whose category is investment (`investment` or `투자` in the category, same check as export) is never served.
  Clusters and proposals are served only when every member id is in the index and is not investment.
  Unknown ids are refused, so there is no id-only fallback for hidden notes.
- **Titles:** cluster `titles` come from the index title. If that is empty, the stored cluster title is used.
  The id is used only when both are empty.
- **Graph:** node ids are `<id>` for `generated/links`, `merged/<stem>` for `curated/merged`, and
  `connections/<stem>` for `curated/connections`. `[[links/<id>|alias]]` resolves to `<id>`.
  Unknown targets (for example `[[hubs/...]]`) and self-links are skipped. Nodes sort by id, edges by (source, target).
- **Limits:** each file read is capped at 2MB. An oversized `index.jsonl` returns `413`. An oversized
  merged note is skipped in lists and graph.

## Not verified

Obsidian rendering of wikilinks/graph; split `--accept` hard-link behaviour off macOS; split
AI quality (only mock-tested); clustering time on very large vaults (27s for 3000 notes on the server).
