# Shogi vs Chess

**English** | [日本語](README.ja.md)

> A shogi army and a chess army on one board — with drops for both sides. A playable browser game, plus a small Python framework for designing and measuring shogi variants.

![Shogi vs Chess](docs/images/header.jpg)

[![CI](https://github.com/atenisoc/shogi-vs-chess/actions/workflows/ci.yml/badge.svg)](https://github.com/atenisoc/shogi-vs-chess/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/Python-3.9%2B-3776ab)
![Engine](https://img.shields.io/badge/engine-Fairy--Stockfish%20(GPLv3%2C%20not%20bundled)-lightgrey)

**▶ Play in your browser: <https://kayaigoing.org/shogi-chess/>** (Japanese UI, free, no sign-up).

## The game

<img src="docs/images/screenshot.jpg" width="320" align="right" alt="Start position">

- **Board** 9 files × 8 ranks. Shogi (moves first) at the bottom, chess at the top, three empty ranks between them.
- **Shogi side**: the full shogi set — lance, knight, silver, gold, king, bishop, rook, nine pawns — with normal shogi promotion in the far three ranks.
- **Chess side**: rook, knight, bishop, queen, king, bishop, knight, rook on the back rank (one file empty) and **nine** pawns. Castling exists; pawns promote to a queen on the last rank.
- **Both sides drop.** A captured piece goes to your hand *as itself*: if shogi captures a chess bishop, it holds a chess bishop (which never promotes), not a shogi bishop. Two pawns on one file (nifu) is forbidden.
- **Balance**: shogi starts with a bishop and a pawn already in hand. In engine self-play this brought the two sides close to even (see [Benchmark](#benchmark)).
- Win by checkmating the opponent's king.

The variant is defined in a 30-line [Fairy-Stockfish](https://github.com/fairy-stockfish/Fairy-Stockfish) configuration, [`fsf/chessshogi.ini`](fsf/chessshogi.ini). Change that file and you have a different game.

<br clear="right">

## What is in this repository

```mermaid
flowchart LR
  B["Browser<br/>web/play_chess.html"] -- "JSON /api/cs/*" --> S["variant_shogi/server.py<br/>(Python stdlib HTTP)"]
  S --> G["fsf_game.py<br/>one engine process per game"]
  G -- UCI --> E["Fairy-Stockfish<br/>(separate program, GPLv3)<br/>+ fsf/chessshogi.ini"]
  subgraph R["variant_shogi research framework (pure Python)"]
    D["data/pieces.yaml<br/>data/variants/*.yaml"] --> M["board · movegen · rules"]
    M --> A["AIs: random / material / alpha-beta / search / learned"]
    A --> P["selfplay · stats · analyze · learn"]
  end
```

| Part | What it does |
|---|---|
| **The game** (`web/`, `variant_shogi/server.py`, `fsf_game.py`, `fsf_bridge.py`) | Serves the page and runs one Fairy-Stockfish process per game; the engine decides legality, results and the computer's moves. Many games at once, idle games are reaped (`CS_MAX_ENGINES`, `CS_IDLE_SEC`). |
| **Variant lab** (`variant_shogi/` other modules, `data/`) | A self-contained shogi-variant engine in Python. Pieces are data (`data/pieces.yaml`: steps, slides, jumps, promotion, value); variants are data (`data/variants/*.yaml`: board, start position, drops, rules). Includes several AIs, self-play, statistics, piece-value analysis and a logistic-regression evaluation learner. Used to design the variants before moving them to Fairy-Stockfish. |
| **Balance tool** (`scripts/cs_selfplay.py`) | Engine vs engine on the chess-vs-shogi rules, with randomised openings, a 95 % interval on the win rate and CSV output. Point `--ini` at a modified rule file to measure a rule change. |

## Quick start

Requirements: Python 3.9+, `pip install -r requirements.txt` (PyYAML only), and Fairy-Stockfish (below).

```bash
git clone https://github.com/atenisoc/shogi-vs-chess.git
cd shogi-vs-chess
pip install -r requirements.txt
bash scripts/get_engine.sh                    # builds Fairy-Stockfish into fsf/fairy-new (~30 s)
python -m variant_shogi.server --variant standard_plus --port 8000
# open http://localhost:8000/chess
```

Windows: see [`scripts/get_engine.ps1`](scripts/get_engine.ps1) (WSL, MSYS2, or the prebuilt binary attached to a GitHub Release).

### Getting the engine

Fairy-Stockfish is a separate GPLv3 program and is **not included** in this repository. The game talks to it over the UCI text protocol, so the code here is MIT-licensed on its own. `scripts/get_engine.sh` clones Fairy-Stockfish at commit [`fb78cb5`](https://github.com/fairy-stockfish/Fairy-Stockfish/commit/fb78cb561aa01708338e35b3dc3b65a42149a3c4) — the same unmodified source the live site uses — and builds it with `largeboards=yes`. A recent master build is required: the chess-pawn promotion (`promotionPawnTypesBlack`) is not in the last tagged release.

## Benchmark

Engine vs engine, both at full strength, 50 ms per move, first 4 plies random (`python scripts/cs_selfplay.py --games 60 --movetime 50 --seed 7`):

| Games | Shogi (first) wins | Chess wins | Draws | Shogi win rate, 95 % interval | Avg plies | Ending |
|---:|---:|---:|---:|---|---:|---|
| 60 | 27 (45.0 %) | 33 (55.0 %) | 0 | 33.1 – 57.5 % | 106.5 | checkmate 60 |

Linux x64, Python 3.13, Fairy-Stockfish built by `scripts/get_engine.sh`; 384 s for 60 games.

At this sample size the interval is wide; the point is that neither side is clearly favoured. The design notes in `fsf/chessshogi.ini` record the earlier tuning (shogi's starting hand of bishop + pawn) at 60 ms per move.

## Experiment with the rules

```bash
cp fsf/chessshogi.ini /tmp/mine.ini
# e.g. change the shogi starting hand: startFen = ... [BP] → [P]
python scripts/cs_selfplay.py --ini /tmp/mine.ini --games 200 --movetime 50 --out mine.csv
python scripts/cs_selfplay.py --games 200 --movetime 50 --out base.csv
```

Same seed → same random openings, so the two runs differ only in the rules. Ideas worth measuring: starting hand, removing chess castling, allowing chess pawns to promote to any piece, a 9×9 board with a fourth empty rank, restricting drops of captured chess pieces.

For brand-new pieces or board shapes, the Python lab is faster to iterate with:

```bash
python -m variant_shogi.selfplay --variant trio --games 20 --a search --b material
python -m variant_shogi.analyze --help
python -m variant_shogi.learn --help
```

## Tests

```bash
python tests/test_basic.py      # or: python -m pytest -q
```

Pure-Python tests always run; the game-server tests run when an engine is present in `fsf/`.

## Documentation

- [docs/architecture.md](docs/architecture.md) — modules, request flow, engine handling, deployment notes
- [AGENTS.md](AGENTS.md) — one-page map for AI coding assistants
- [CONTRIBUTING.md](CONTRIBUTING.md)

Code comments are in Japanese.

## License

- Code, `fsf/chessshogi.ini`, `data/`: [MIT](LICENSE).
- Piece images and the OGP image under `web/assets/`: made by the author for this project, [CC BY 4.0](LICENSE).
- Fairy-Stockfish: GPLv3, not part of this repository; see its own [license](https://github.com/fairy-stockfish/Fairy-Stockfish/blob/master/Copying.txt).

Sister project: [Werewolf Strategy Engine](https://github.com/atenisoc/werewolf-strategy-engine). More games: <https://kayaigoing.org/>.
