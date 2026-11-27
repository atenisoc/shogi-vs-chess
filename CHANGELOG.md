# Changelog

## 0.4.1 — 2026-11 (first open-source release)
- Published the code of the live game at kayaigoing.org/shogi-chess/ (rules Ver 0.4).
- Server: client-supplied `movetime` (50–3000 ms, `CS_MOVETIME_MAX`), `skill` (0–20) and `depth` (1–8) are now clamped.
- Page: the anonymous page-view counter only runs on kayaigoing.org.
- Added `scripts/cs_selfplay.py` (engine self-play balance measurement), `scripts/get_engine.sh` / `.ps1`, tests, English/Japanese README, architecture notes.
- Fairy-Stockfish is no longer shipped in the folder; build it with `scripts/get_engine.sh`.

## 0.4 — 2026-07
- Chess bishop/rook separated from shogi bishop/rook: captured pieces keep their identity in hand and never promote.
- Castling with the chess rook. Chess pawns promote to a queen (master build of Fairy-Stockfish).
- Shogi starts with bishop + pawn in hand (balance).
