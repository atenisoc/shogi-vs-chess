"""自己対局から評価関数を学習する(路線 A の最小構成).

流れ:
  1. 自己対局(teacher に epsilon-greedy でランダムを混ぜて多様化)を回し、
     各局面の特徴 φ(先手視点)と、その対局の最終結果(先手勝ち=1/負け=0/引分=0.5)を集める。
  2. ロジスティック回帰で「φ から先手勝率」を予測する重み w を学習。
  3. w を「歩=100 センチポーン」基準にスケールして保存(= 学習された駒価値)。

この w を LearnedEvaluator が読み、既存の探索(SearchAI)にそのまま載せられる。

例:
    python -m variant_shogi.learn --variant lab --games 150 --teacher material \
        --epsilon 0.2 --iters 400 --out data/eval_lab.json
"""
from __future__ import annotations

import argparse
import json
import os
import random

import numpy as np

from .defs import load_variant, DATA_DIR
from .board import Position, OPP
from .movegen import legal_moves
from .ai import make_agent
from . import features


def collect(spec, games, teacher_name, movetime, epsilon, max_plies, keep_prob, seed,
            drop_draws=True):
    """自己対局で (φ, 先手勝ち) を収集。

    drop_draws=True のとき、勝敗のついた対局の局面だけを採用する。引き分け(0.5)は
    学習信号にならずノイズになるため既定で捨てる。
    """
    rng = random.Random(seed)
    X, y = [], []
    decisive = 0
    for g in range(games):
        teacher = make_agent(teacher_name, depth=2, movetime_ms=movetime, seed=seed + g)
        pos = Position.initial(spec)
        feats = []
        result = 0.5
        for ply in range(max_plies):
            lm = legal_moves(pos)
            if not lm:
                winner = OPP[pos.side]
                result = 1.0 if winner == "b" else 0.0
                decisive += 1
                break
            if ply >= 4 and rng.random() < keep_prob:
                feats.append(features.compact(pos))
            if rng.random() < epsilon:
                mv = rng.choice(lm)
            else:
                mv = teacher.select_move(pos) or rng.choice(lm)
            pos.make_move(mv)
        if drop_draws and result == 0.5:
            continue                       # 引き分け局は学習に使わない
        for phi in feats:
            X.append(phi)
            y.append(result)
    return np.array(X), np.array(y), decisive


def train_logistic(X, y, iters=400, lr=0.5, l2=1e-4):
    """標準化して勾配降下。l2 はスカラー or 特徴ごとのベクトル。

    位置補正(玉の堅さ・前進度)には強めの L2 をかけ、「材料を土台に控えめに
    上乗せする」事前知識を入れる。過学習で守備に固まりすぎる暴走を防ぐ。
    """
    n, d = X.shape
    mu = X.mean(0)
    sd = X.std(0)
    sd[sd < 1e-9] = 1.0
    Xs = (X - mu) / sd
    l2 = np.asarray(l2, dtype=np.float64)
    if l2.ndim == 0:
        l2 = np.full(d, float(l2))
    w = np.zeros(d)
    b = 0.0
    for _ in range(iters):
        p = 1.0 / (1.0 + np.exp(-(Xs @ w + b)))
        gvec = p - y
        w -= lr * (Xs.T @ gvec / n + l2 * w)
        b -= lr * gvec.mean()
    # 標準化を元スケールへ戻す
    w_orig = w / sd
    b_orig = b - float((mu * w_orig).sum())
    # 学習精度(先手勝ち予測)
    p = 1.0 / (1.0 + np.exp(-(X @ w_orig + b_orig)))
    acc = float(((p >= 0.5) == (y >= 0.5)).mean())
    return w_orig, b_orig, acc


def main(argv=None):
    ap = argparse.ArgumentParser(description="自己対局からの評価関数学習")
    ap.add_argument("--variant", default="lab")
    ap.add_argument("--games", type=int, default=150)
    ap.add_argument("--teacher", default="material", help="material/search/random")
    ap.add_argument("--movetime", type=int, default=60, help="teacher=search のとき使用")
    ap.add_argument("--epsilon", type=float, default=0.2, help="ランダム手混入率(多様化)")
    ap.add_argument("--max-plies", type=int, default=200)
    ap.add_argument("--keep-prob", type=float, default=0.5, help="局面を学習に採用する確率")
    ap.add_argument("--iters", type=int, default=400)
    ap.add_argument("--lr", type=float, default=0.5)
    ap.add_argument("--l2pos", type=float, default=0.15,
                    help="位置補正(玉の堅さ・前進度)への正則化強度(大きいほど控えめ)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)

    spec = load_variant(args.variant)
    names = features.COMPACT_NAMES

    print(f"[1/3] 自己対局でデータ収集: variant={args.variant} games={args.games} "
          f"teacher={args.teacher} epsilon={args.epsilon}", flush=True)
    X, y, decisive = collect(spec, args.games, args.teacher, args.movetime,
                             args.epsilon, args.max_plies, args.keep_prob, args.seed)
    print(f"      収集サンプル {len(X)} 件 / 決着局 {decisive}/{args.games} "
          f"/ 先手勝ちラベル率 {y.mean():.2f}", flush=True)
    if len(X) < 50:
        raise SystemExit("サンプルが少なすぎます。games/epsilon/max-plies を増やしてください。")

    print(f"[2/3] ロジスティック回帰で学習 (iters={args.iters}, l2pos={args.l2pos})", flush=True)
    # 材料はほぼ無正則化、位置補正は強め正則化(材料を土台に控えめ上乗せ)
    l2vec = [1e-4, args.l2pos, args.l2pos]      # [material, king_safety, advancement]
    w, b, acc = train_logistic(X, y, iters=args.iters, lr=args.lr, l2=l2vec)
    print(f"      学習精度(先手勝ち予測) {acc:.3f}", flush=True)

    # 材料の重み(=1駒割り分の重要度)を基準に、歩=100 スケールへ。
    im = names.index("material")
    if w[im] <= 0:
        raise SystemExit("材料の重みが非正です。データが不足/偏っています。")
    scale = 100.0 / w[im]              # material 特徴は既に「歩=1」単位
    w_scaled = (w * scale).tolist()

    out = args.out or os.path.join(DATA_DIR, f"eval_{args.variant}.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump({"variant": args.variant, "names": names, "weights": w_scaled,
                   "meta": {"games": args.games, "teacher": args.teacher,
                            "epsilon": args.epsilon, "samples": len(X),
                            "train_acc": round(acc, 3)}},
                  fh, ensure_ascii=False, indent=2)
    print(f"[3/3] 保存: {out}", flush=True)

    print("--- 学習された評価の重み(材料=駒割りを土台に上乗せ) ---")
    print(f"  材料(駒割り)   x{w_scaled[im] / 100:.2f}  … 基準")
    print(f"  玉の堅さ 1枚   = {w_scaled[names.index('king_safety')]:+.0f} 点相当")
    print(f"  前進度(1段×10) = {w_scaled[names.index('advancement')]:+.0f} 点相当")
    print("  ※ 駒価値そのものの自動発見は、より多く・良質な対局データが要ります(今後)。")


if __name__ == "__main__":
    main()
