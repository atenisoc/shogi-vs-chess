# Guide for AI coding assistants

## What this is
"Shogi vs Chess": a shogi army vs a chess army on a 9×8 board, both sides can drop captured pieces. The rules are a Fairy-Stockfish variant definition (`fsf/chessshogi.ini`); the Python server (`variant_shogi/server.py`) runs one Fairy-Stockfish process per game over UCI and serves `web/play_chess.html`. The rest of `variant_shogi/` is a separate pure-Python lab for 9×9 shogi variants (pieces and variants as YAML in `data/`). Comments are Japanese.

## Commands
```bash
pip install -r requirements.txt          # PyYAML only
bash scripts/get_engine.sh               # build Fairy-Stockfish (GPLv3, not in repo) → fsf/fairy-new
python -m variant_shogi.server --variant standard_plus --port 8000   # http://localhost:8000/chess
python tests/test_basic.py               # engine tests skip if no engine
python scripts/cs_selfplay.py --games 60 --movetime 50 [--ini other.ini] [--out r.csv]
python -m variant_shogi.selfplay --variant trio --games 20 --a search --b material
```

## Where to change what
| Task | Files |
|---|---|
| Change the chess-vs-shogi rules or start position | `fsf/chessshogi.ini` (Fairy-Stockfish variant syntax). Measure with `scripts/cs_selfplay.py --ini` before and after |
| Piece images / names shown in the UI | `variant_shogi/fsf_game.py` (`cell_info`, `_chess_img`), `web/assets/` |
| UI | `web/play_chess.html` (single file; uses relative paths, so it works under any base path) |
| Server limits | env `CS_MAX_ENGINES`, `CS_IDLE_SEC`, `CS_HASH_MB`, `CS_MOVETIME_MAX` |
| New fairy piece / 9×9 variant in the lab | `data/pieces.yaml`, `data/variants/*.yaml` (no code change needed) |
| Lab AI or evaluation | `variant_shogi/ai/`, `evaluation.py`, `learn.py` |

## Rules
1. Never add Fairy-Stockfish source or binaries to the repository (GPLv3; the code here is MIT because it only talks to the engine over UCI). `fsf/` must contain only `chessshogi.ini` in git.
2. Keep the Python server dependency-free (standard library + PyYAML).
3. Clamp anything a client sends that costs CPU (movetime, skill, depth).
4. `python tests/test_basic.py` must pass with and without an engine.
5. When a rule change is proposed, include `cs_selfplay.py` results for both the old and new `.ini` with the same `--seed`.
