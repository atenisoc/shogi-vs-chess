# Fairy-Stockfish を Windows で用意する (PowerShell)。
# 方法1(推奨): WSL があれば  wsl bash scripts/get_engine.sh  で Linux 版をビルド
#              → サーバも WSL 内で起動する。
# 方法2: MSYS2 (https://www.msys2.org/) の "MSYS2 MINGW64" シェルで
#              pacman -S --needed git make mingw-w64-x86_64-gcc
#              bash scripts/get_engine.sh  (できた fsf/fairy-new を fsf/fairy-new.exe に改名)
# 方法3: GitHub の Releases に置いた fairy-new.exe (本番と同じ commit から無改変でビルドしたもの) を
#              fsf/ に保存する。
# Fairy-Stockfish は GPLv3 のソフトウェアです(このリポジトリには同梱していません)。
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$exe = Join-Path $root "fsf\fairy-new.exe"
if (Test-Path $exe) {
  "uci`nquit`n" | & $exe | Select-Object -First 1
  Write-Host "OK: $exe"
} else {
  Write-Host "fsf\fairy-new.exe がありません。上のコメントの方法1〜3のどれかで用意してください。"
  exit 1
}
