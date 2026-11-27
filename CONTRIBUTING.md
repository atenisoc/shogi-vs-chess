# Contributing

Issues and pull requests in Japanese or English are welcome.

- **Rule ideas** (starting hand, promotion, board size, drop limits): open an issue with the changed `.ini` and the output of `python scripts/cs_selfplay.py` for both the current and your rules, same `--seed`, at least 100 games each.
- **Lab variants and pieces**: add YAML under `data/`; no code change is usually needed.
- **UI**: `web/play_chess.html` is a single file; keep it working on a phone in portrait.
- **Server**: keep it standard-library only; clamp any client input that costs CPU.

Before a PR: `python tests/test_basic.py` (with an engine built by `bash scripts/get_engine.sh`).

Do not commit Fairy-Stockfish source or binaries (see LICENSE).
