#!/usr/bin/env bash
# Fairy-Stockfish を本番と同じ commit から取得・ビルドし、fsf/fairy-new に置く (Linux / macOS / WSL)。
# 必要なもの: git, make, C++ コンパイラ (g++ または clang++)
#   bash scripts/get_engine.sh
# Fairy-Stockfish は GPLv3 のソフトウェアです(このリポジトリには同梱していません)。
set -euo pipefail
COMMIT=fb78cb561aa01708338e35b3dc3b65a42149a3c4   # 本番と同じ。チェスのポーン昇格(promotionPawnTypes)に master 版が必要
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="${TMPDIR:-/tmp}/fairy-stockfish-build"
ARCH="${ARCH:-x86-64}"            # Apple Silicon は ARCH=apple-silicon
rm -rf "$WORK"
git clone --filter=blob:none https://github.com/fairy-stockfish/Fairy-Stockfish.git "$WORK"
git -C "$WORK" checkout -q "$COMMIT"
make -C "$WORK/src" -j"$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 2)" build ARCH="$ARCH" largeboards=yes
cp "$WORK/src/stockfish" "$ROOT/fsf/fairy-new"
chmod +x "$ROOT/fsf/fairy-new"
BANNER="$(printf 'uci\nquit\n' | "$ROOT/fsf/fairy-new" | sed -n 1p)"
echo "$BANNER"
echo "OK: $ROOT/fsf/fairy-new"
