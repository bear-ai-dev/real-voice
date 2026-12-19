#!/usr/bin/env bash
# Download the Real-Voice public audio from the GitHub releases.
#   scripts/download_audio.sh             the 49 scored sessions, exactly as every system received them (sessions-v1), 0.6 GB,
#                                         into data/public/sessions/
#   scripts/download_audio.sh --calls     also the 15 full call recordings they were cut from (audio-v1.1), into data/public/audio/
#   scripts/download_audio.sh --speakers  also the full calls' separate per-speaker recordings
# Uses the GitHub CLI if it is installed, otherwise curl. Every file is checked against its SHA-256.
set -euo pipefail
REPO="bear-ai-dev/real-voice"
cd "$(dirname "$0")/.."

fetch() {  # tag, checksum file, target folder, list of files
  local tag=$1 sums=$2 dir=$3; shift 3
  mkdir -p "$dir"
  for f in "$@"; do
    [ -s "$dir/$f" ] && continue
    if command -v gh >/dev/null 2>&1; then gh release download "$tag" --repo "$REPO" --pattern "$f" --dir "$dir"
    else curl -fL --retry 3 -o "$dir/$f" "https://github.com/$REPO/releases/download/$tag/$f"; fi
  done
  (cd "$dir" && for f in "$@"; do grep "  $f\$" "$OLDPWD/$sums"; done | sha256sum --check --quiet) && echo "$tag: $# files match their checksums"
}

fetch sessions-v1 data/public/sessions.sha256 data/public/sessions $(awk '{print $2}' data/public/sessions.sha256)
case "${1:-}" in
  --calls)    fetch audio-v1.1 data/public/audio.sha256 data/public/audio $(awk '/\.mix\.flac$/{print $2}' data/public/audio.sha256) ;;
  --speakers) fetch audio-v1.1 data/public/audio.sha256 data/public/audio $(awk '{print $2}' data/public/audio.sha256) ;;
esac
