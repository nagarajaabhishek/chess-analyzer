#!/usr/bin/env bash
# Pack the full source of one release: this repository, the website version it was
# built from, and the source of the Stockfish engine inside the app. GPL-3.0 asks for
# all three, and GitHub's automatic source download leaves out the last two.
# Usage: scripts/source-archive.sh <tag or commit>
set -euo pipefail
cd "$(dirname "$0")/.."
version="$1"
commit="$(git rev-parse --verify "$version^{commit}")"
web="$(git rev-parse "$commit:web")"
name="@@SELF_NAME@@-${version//\//-}-source"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/$name/web" "$tmp/$name/stockfish.js" release

git archive "$commit" | tar -x -C "$tmp/$name"
git -C web archive "$web" | tar -x -C "$tmp/$name/web"

engine="$(node -p 'JSON.parse(require("fs").readFileSync(0)).packages["node_modules/stockfish"].version' < "$tmp/$name/web/client/package-lock.json")"
engine_url="https://github.com/nmrugg/stockfish.js/archive/refs/tags/v$engine.tar.gz"
curl -sSfL --retry 3 -o "$tmp/engine.tar.gz" "$engine_url"
tar -xzf "$tmp/engine.tar.gz" -C "$tmp/$name/stockfish.js" --strip-components=1

cat > "$tmp/$name/SOURCE.txt" <<TXT
Source of ChessNow, @@SELF_NAME@@ $version
This repository: https://github.com/@@OWNER@@/@@SELF_NAME@@ commit $commit
web/:            @@WEBSITE_URL@@ commit $web
stockfish.js/:   $engine_url
Other packages are listed with exact versions in package-lock.json.
TXT
tar -czf "release/$name.tar.gz" -C "$tmp" "$name"
echo "release/$name.tar.gz"
