#!/usr/bin/env bash
# Sync the LinkCollect Obsidian vault between this Mac and the Oracle server. Run by hand on the Mac;
# nothing here runs automatically (no launchd, cron or hook).
#   LinkCollect/generated/ and LinkCollect/.linkcollect/: the server is the source of truth; pulled
#     with --delete, so local edits there are overwritten.
#   LinkCollect/curated/: two-way without --delete, rsync -u (newer file wins). Mac edits (status
#     changes, approvals, accepted merges) go up; server-made proposals and drafts come down.
# Usage: scripts/sync_vault.sh [--dry-run] <local-vault-dir>
set -euo pipefail

REMOTE_HOST="oracleserver"
REMOTE_VAULT="/home/opc/My_Archive/linkcollect-vault"
CODE_ROOT="/Users/user/CODE"

die() {
    echo "sync_vault: $*" >&2
    exit 1
}

usage() {
    echo "usage: sync_vault.sh [--dry-run] <local-vault-dir>" >&2
    exit 2
}

refuse_code_tree() {
    case "$1" in
        "$CODE_ROOT"|"$CODE_ROOT"/*) die "refusing a vault under $CODE_ROOT; keep the vault outside the code tree" ;;
    esac
}

DRY_RUN=""
VAULT_ARG=""
while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) DRY_RUN=1 ;;
        -h|--help) usage ;;
        -*) die "unknown option: $1" ;;
        *)
            [ -z "$VAULT_ARG" ] || die "only one vault directory is allowed"
            VAULT_ARG="$1"
            ;;
    esac
    shift
done
[ -n "$VAULT_ARG" ] || usage

refuse_code_tree "$VAULT_ARG"
[ -d "$VAULT_ARG" ] || die "not a directory: $VAULT_ARG"
VAULT="$(cd "$VAULT_ARG" && pwd -P)"
refuse_code_tree "$VAULT"

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd -P)"
REPO_ROOT="$(git -C "$SCRIPT_DIR" rev-parse --show-toplevel 2>/dev/null || true)"
VAULT_TOP="$(git -C "$VAULT" rev-parse --show-toplevel 2>/dev/null || true)"
if [ -n "$REPO_ROOT" ] && [ "$VAULT_TOP" = "$REPO_ROOT" ]; then
    die "refusing a vault inside this repository"
fi

[ -d "$VAULT/LinkCollect" ] || die "no LinkCollect/ folder in the vault (run obsidian_export.py first)"
command -v rsync >/dev/null || die "rsync not found"
command -v ssh >/dev/null || die "ssh not found"

# rsync --stats prints counts only; file names appear only in rsync error text.
run_rsync() {
    local label="$1"
    shift
    local out
    if ! out="$(rsync -rlt --stats ${DRY_RUN:+--dry-run} -e 'ssh -o BatchMode=yes' "$@" 2>&1)"; then
        printf '%s\n' "$out" >&2
        die "rsync failed: $label"
    fi
    echo "$label"
    printf '%s\n' "$out" | grep -E 'Number of (regular )?files transferred|Number of deleted files' | sed 's/^/  /' || true
}

REMOTE_LC="$REMOTE_HOST:$REMOTE_VAULT/LinkCollect"
LOCAL_LC="$VAULT/LinkCollect"

mkdir -p "$LOCAL_LC/curated"
run_rsync "pull generated/ (server is source of truth, --delete)" --delete \
    "$REMOTE_LC/generated/" "$LOCAL_LC/generated/"
run_rsync "pull .linkcollect/ (server is source of truth, --delete)" --delete \
    "$REMOTE_LC/.linkcollect/" "$LOCAL_LC/.linkcollect/"
run_rsync "push curated/ (newer wins, no --delete)" -u \
    "$LOCAL_LC/curated/" "$REMOTE_LC/curated/"
run_rsync "pull curated/ (newer wins, no --delete)" -u \
    "$REMOTE_LC/curated/" "$LOCAL_LC/curated/"

if [ -n "$DRY_RUN" ]; then
    echo "dry-run: nothing was written"
else
    echo "sync complete"
fi
