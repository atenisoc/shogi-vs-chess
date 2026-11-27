"""自己対局 CLI と学習データ生成.

例:
    # material vs random を 20 局、棋譜を records/ に保存
    python -m variant_shogi.selfplay --variant standard --games 20 \
        --a material --b random --out records

    # 特殊駒 variant で alphabeta 同士、学習サンプルを JSONL 出力
    python -m variant_shogi.selfplay --variant standard_plus --games 10 \
        --a alphabeta --b alphabeta --depth 2 --samples data_samples.jsonl
"""
from __future__ import annotations

import argparse
import json
import os

from .defs import load_variant, DATA_DIR
from .ai import make_agent
from .record import save_record
from .stats import run_match


def _factory(name: str, depth: int, movetime: int, weights: str):
    def make(seed):
        return make_agent(name, depth=depth, movetime_ms=movetime, seed=seed,
                          weights=weights)
    return make


def main(argv=None):
    ap = argparse.ArgumentParser(description="特殊駒将棋 自己対局ランナー")
    ap.add_argument("--variant", default="standard")
    ap.add_argument("--games", type=int, default=10)
    ap.add_argument("--a", default="material", help="Agent A の種類")
    ap.add_argument("--b", default="random", help="Agent B の種類")
    ap.add_argument("--depth", type=int, default=3, help="探索の(最大)深さ")
    ap.add_argument("--movetime", type=int, default=800, help="search の1手あたり思考時間(ms)")
    ap.add_argument("--weights", default=None, help="learned 用の重みファイル(既定 data/eval_<variant>.json)")
    ap.add_argument("--max-plies", type=int, default=400)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default=None, help="棋譜(JSON)を保存するディレクトリ")
    ap.add_argument("--samples", default=None, help="学習サンプルの JSONL 出力先")
    ap.add_argument("--no-alternate", action="store_true", help="先後入れ替えをしない")
    args = ap.parse_args(argv)

    spec = load_variant(args.variant)
    weights = args.weights or os.path.join(DATA_DIR, f"eval_{args.variant}.json")

    sink = None
    if args.out:
        os.makedirs(args.out, exist_ok=True)

        def sink(i, rec, _dir=args.out):
            save_record(rec, os.path.join(_dir, f"game_{i:04d}.json"))

    summary, samples, _ = run_match(
        spec,
        _factory(args.a, args.depth, args.movetime, weights),
        _factory(args.b, args.depth, args.movetime, weights),
        games=args.games,
        max_plies=args.max_plies,
        alternate=not args.no_alternate,
        seed=args.seed,
        collect_positions=bool(args.samples),
        record_sink=sink,
    )

    if args.samples:
        with open(args.samples, "w", encoding="utf-8") as fh:
            for s in samples:
                fh.write(json.dumps(s, ensure_ascii=False) + "\n")

    print(f"variant : {spec.name}")
    print(f"A={args.a}  B={args.b}  depth={args.depth}  games={args.games}")
    print("-" * 40)
    print(f"A 勝ち  : {summary['A_wins']}")
    print(f"B 勝ち  : {summary['B_wins']}")
    print(f"引分け  : {summary['draws']}")
    print(f"A 勝率  : {summary['A_winrate']}")
    print(f"平均手数: {summary['avg_plies']}")
    print(f"終局理由: {summary['reasons']}")
    print(f"捕獲駒  : {summary['captures']}")
    if args.samples:
        print(f"学習サンプル {len(samples)} 件を {args.samples} に出力")


if __name__ == "__main__":
    main()
