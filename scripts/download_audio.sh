#!/usr/bin/env bash
# Download the Real-Voice public audio.
#   scripts/download_audio.sh             the 57 public sessions, exactly as every system receives them, 0.7 GB,
#                                         into data/public/sessions/
#   scripts/download_audio.sh --calls     also the 15 full call recordings they were cut from (audio-v1.1), into data/public/audio/
#   scripts/download_audio.sh --speakers  also the full calls' separate per-speaker recordings
# The full calls use the GitHub CLI if it is installed, otherwise curl. Every file is checked against its SHA-256.
set -euo pipefail
REPO="bear-ai-dev/real-voice"
cd "$(dirname "$0")/.."
command -v sha256sum >/dev/null 2>&1 || sha256sum() { shasum -a 256 "$@"; }  # macOS

fetch() {  # tag, checksum file, target folder, list of files
  local tag=$1 sums=$2 dir=$3; shift 3
  mkdir -p "$dir"
  for f in "$@"; do
    [ -s "$dir/$f" ] && continue
    if command -v gh >/dev/null 2>&1; then gh release download "$tag" --repo "$REPO" --pattern "$f" --dir "$dir"
    else curl -fL --retry 3 -o "$dir/$f" "https://github.com/$REPO/releases/download/$tag/$f"; fi
  done
  (cd "$dir" && for f in "$@"; do grep "  $f\$" "$OLDPWD/$sums"; done | sha256sum --check --status) && echo "$tag: $# files match their checksums"
}

sessions() {  # archives of session clips, checked against data/public/sessions.sha256
  local base=${REAL_VOICE_AUDIO_URL:-https://pub-b760ad84888a45748069580c8e54b808.r2.dev} dir=data/public/sessions a
  mkdir -p "$dir"
  if ! (cd "$dir" && sha256sum --check --status ../sessions.sha256) >/dev/null 2>&1; then
    for a in real-voice-public-sessions real-voice-public-us-english; do
      curl -fL --retry 3 "$base/$a.tar" | tar -xf - -C "$dir"
    done
  fi
  (cd "$dir" && sha256sum --check --status ../sessions.sha256) && echo "$(wc -l < data/public/sessions.sha256) session clips match their checksums"
}

sessions
case "${1:-}" in
  --calls)    fetch audio-v1.1 data/public/audio.sha256 data/public/audio $(awk '/\.mix\.flac$/{print $2}' data/public/audio.sha256) ;;
  --speakers) fetch audio-v1.1 data/public/audio.sha256 data/public/audio $(awk '{print $2}' data/public/audio.sha256) ;;
esac
