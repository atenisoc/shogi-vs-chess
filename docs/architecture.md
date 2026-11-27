# Architecture

## Request flow (the game)

```mermaid
sequenceDiagram
  participant B as Browser (web/play_chess.html)
  participant S as server.py (ThreadingHTTPServer)
  participant R as CsRegistry
  participant G as FsfGame
  participant E as Fairy-Stockfish (subprocess)
  B->>S: POST /api/cs/new {gid, human, skill, movetime}
  S->>R: create(gid) (max CS_MAX_ENGINES)
  R->>G: FsfGame(engine, chessshogi.ini)
  G->>E: uci / load variant / setoption Hash, Threads, Skill Level
  S-->>B: state (board, hands, legal moves, turn, result)
  B->>S: POST /api/cs/move {gid, usi}
  S->>G: check usi ∈ legal, push
  S-->>B: state (human move only, so captures show immediately)
  B->>S: POST /api/cs/ai {gid}
  G->>E: position startpos moves … / go movetime
  E-->>G: bestmove
  S-->>B: state
```

- **State lives in the engine.** `FsfGame` keeps only the list of moves; the board, the hands, the legal moves and the result are read back from Fairy-Stockfish (`d`, `go perft 1`) each time. The Python side never re-implements the chess-vs-shogi rules.
- **One engine per game, keyed by `gid`** (a random id the page creates). `CsRegistry` caps the number of live engines (`CS_MAX_ENGINES`, default 8; extra games get HTTP 503 "busy") and closes games idle for `CS_IDLE_SEC` (default 900 s) from a background thread. Each engine runs with `Hash=CS_HASH_MB` (default 16 MB) and one thread, sized for a small VPS.
- **Inputs are clamped**: `movetime` 50–3000 ms (`CS_MOVETIME_MAX`), skill 0–20. A move that is not in the engine's legal list is rejected with HTTP 400.
- `GET /health` reports whether an engine was found and how many games are live.
- The page computes its base path from `location.pathname`, so it works at `/chess` locally and under `/shogi-chess/` behind a reverse proxy.

## Engine discovery

`find_fsf_engine()` looks in `fsf/` for `fairy-new*` first (master build with custom pawn promotion), then `fairy-stockfish*`, preferring `.exe` on Windows. Each candidate is started and must answer `uciok` within 3 s, so a binary for the wrong platform is skipped instead of crashing the server.

## The variant lab (`variant_shogi/`)

| Module | Role |
|---|---|
| `defs.py` | Loads `data/pieces.yaml` (piece movement as data: steps, slides, jumps, promotion, value, royal) and `data/variants/*.yaml` (board size, start position, drops, rules such as nifu / no drop-mate / max moves) |
| `board.py` | Position, moves, apply/undo, save/load |
| `movegen.py`, `attack.py`, `rules.py` | Legal moves, checks, game end, drop restrictions |
| `evaluation.py`, `features.py` | Material evaluator and a learned linear evaluator |
| `ai/` | `random`, `material`, `alphabeta`, `search` (iterative deepening, quiescence, transposition table, MVV-LVA), `learned` |
| `game.py`, `record.py` | Game driver and records |
| `selfplay.py`, `stats.py`, `analyze.py`, `learn.py` | Self-play CLI, win-rate statistics, piece-value estimation by handicap games, logistic-regression training of the evaluator |
| `fsf_bridge.py` | UCI driver and an `FSFAgent` that plugs Fairy-Stockfish into the lab as a strong opponent / teacher |

The lab's own variants (`standard`, `standard_plus`, `trio`, `lab`) are 9×9 shogi with fairy pieces; they are not the chess-vs-shogi game, which only exists as the Fairy-Stockfish definition `fsf/chessshogi.ini`. The debug UI routes in `server.py` (`/`, `/debug`, `/api/state`, `/api/new`, …) belong to the lab and expect HTML files that are not shipped in this repository.

## Deployment notes

The live site runs `python3 -m variant_shogi.server --host 127.0.0.1 --port 8010` as a systemd service behind a reverse proxy that maps `/shogi-chess/` to it. Only `/chess`, `/assets/*`, `/api/cs/*` and `/health` need to be exposed publicly. The page sends an anonymous page-view counter to `/ring-api/hit` only when served from `kayaigoing.org`.
