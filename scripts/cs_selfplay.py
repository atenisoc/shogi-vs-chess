"""将棋 vs チェス: エンジン同士の自己対戦でルールのバランスを測る。

例:
    python scripts/cs_selfplay.py --games 40 --movetime 100
    python scripts/cs_selfplay.py --games 100 --ini my_rules.ini --out results.csv

--ini に別の変種定義(chessshogi.ini を書き換えたもの)を渡せば、初期持ち駒・昇格・盤の
違いで勝率がどう動くかを同じ条件で比べられる。先手(将棋)/後手(チェス)の勝率と、
終局理由・平均手数を表示する。
"""
from __future__ import annotations

import argparse
import csv
import random
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from variant_shogi.fsf_game import FsfGame  # noqa: E402
from variant_shogi.server import find_fsf_engine  # noqa: E402


def play(engine, ini, movetime, skill_shogi, skill_chess, max_plies, rng, random_plies):
    g = FsfGame(engine, ini, "chessshogi", human_side="none", com_movetime=movetime, com_skill=None)
    cur = None
    try:
        while True:
            st = g.state()
            if st["result"]["over"]:
                return st["result"].get("winner"), st["result"].get("reason"), len(g.moves)
            if len(g.moves) >= max_plies:
                return None, "max_plies", len(g.moves)
            if len(g.moves) < random_plies:          # 序盤をランダムにして同じ棋譜の繰り返しを避ける
                g.push(rng.choice(st["legal"])["usi"])
                continue
            side = st["turn"]
            want = skill_shogi if side == "shogi" else skill_chess
            if want != cur:
                g.eng.setoption("Skill Level", want)
                g.eng.isready()
                cur = want
            if g.com_move() is None:
                st = g.state()
                return st["result"].get("winner"), st["result"].get("reason") or "no_move", len(g.moves)
    finally:
        g.close()


def _wilson(k, n, z=1.96):
    if n == 0:
        return 0.0, 0.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return max(0.0, c - h), min(1.0, c + h)


def main(argv=None):
    ap = argparse.ArgumentParser(description="将棋 vs チェス 自己対戦")
    ap.add_argument("--games", type=int, default=20)
    ap.add_argument("--movetime", type=int, default=100, help="1手あたりの思考時間(ms)")
    ap.add_argument("--skill-shogi", type=int, default=20)
    ap.add_argument("--skill-chess", type=int, default=20)
    ap.add_argument("--max-plies", type=int, default=300)
    ap.add_argument("--random-plies", type=int, default=4, help="序盤この手数だけ合法手からランダムに指す(対局を散らす)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--ini", default=os.path.join(ROOT, "fsf", "chessshogi.ini"))
    ap.add_argument("--engine", default=None, help="Fairy-Stockfish の実行ファイル(省略時は fsf/ から自動検出)")
    ap.add_argument("--out", default=None, help="1局ごとの結果を CSV に保存")
    a = ap.parse_args(argv)

    engine = a.engine or find_fsf_engine()
    if not engine:
        sys.exit("Fairy-Stockfish が見つかりません。README の「エンジンの用意」を参照してください。")
    rng = random.Random(a.seed)
    rows, wins, reasons, plies = [], {"shogi": 0, "chess": 0, None: 0}, {}, 0
    t0 = time.time()
    for i in range(a.games):
        w, r, n = play(engine, a.ini, a.movetime, a.skill_shogi, a.skill_chess, a.max_plies, rng, a.random_plies)
        wins[w] = wins.get(w, 0) + 1
        reasons[r] = reasons.get(r, 0) + 1
        plies += n
        rows.append({"game": i + 1, "winner": w or "draw", "reason": r, "plies": n})
        print(f"  {i + 1:>4}: {w or 'draw':<5} {r} ({n}手)", flush=True)
    g = a.games
    lo, hi = _wilson(wins["shogi"], g)
    print(f"\n{g}局  movetime={a.movetime}ms  skill 将棋={a.skill_shogi} チェス={a.skill_chess}  ini={os.path.basename(a.ini)}")
    print(f"将棋(先手) 勝率 {wins['shogi'] / g:.1%}   チェス(後手) 勝率 {wins['chess'] / g:.1%}   引分 {wins[None] / g:.1%}")
    print(f"将棋勝率の95%区間 {lo:.1%}〜{hi:.1%}（序盤ランダム {a.random_plies}手, seed {a.seed}）")
    print(f"平均手数 {plies / g:.1f}   終局理由 {reasons}   {time.time() - t0:.1f}秒")
    if a.out:
        with open(a.out, "w", newline="", encoding="utf-8") as f:
            wr = csv.DictWriter(f, fieldnames=["game", "winner", "reason", "plies"])
            wr.writeheader()
            wr.writerows(rows)
        print("保存:", a.out)


if __name__ == "__main__":
    main()
