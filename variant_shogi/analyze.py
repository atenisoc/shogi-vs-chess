"""バランス自動集計 (Balance analysis).

自己対局から、変則将棋の「バランス」を測るための指標を集計する。

  1. 対局統計   : 先手/後手勝率・引分率・平均手数・終局理由
  2. 駒別の活動 : 捕獲された回数・成った回数(どの駒がよく働くか)
  3. 駒価値の目安: オッズ法 — 初期配置から特定の駒を1枚だけ抜いて対局し、
                  「駒得側の勝率」がどれだけ上がるかで、その駒の価値を相対評価する。

数万局回して初めて安定する種類の指標なので、少数実行では目安。純 Python では
規模に限界があるため、より大規模化するには探索の高速化(路線 B)が要る。
"""
from __future__ import annotations

import argparse
import random
from collections import Counter

from .defs import load_variant
from .board import Position, OPP
from .movegen import legal_moves
from .ai import make_agent


def _play(spec, start, agent_b, agent_w, max_plies, epsilon=0.0, rng=None):
    """1局進め、(winner, reason, plies, captures, promotions) を返す。

    epsilon>0 のとき、その確率でランダムな合法手を混ぜる。決着(詰み)が出やすくなり、
    高速な材料 AI でも勝敗のつくデータを大量に得られる(バランス集計向け)。
    """
    pos = start.copy()
    captures = Counter()
    promotions = Counter()
    for ply in range(max_plies):
        lm = legal_moves(pos)
        if not lm:
            return OPP[pos.side], "checkmate_or_stalemate", ply, captures, promotions
        if rng is not None and epsilon > 0 and rng.random() < epsilon:
            mv = rng.choice(lm)
        else:
            mv = (agent_b if pos.side == "b" else agent_w).select_move(pos)
        if mv is None:
            return OPP[pos.side], "no_move", ply, captures, promotions
        if not mv.is_drop:
            vic = pos.board[mv.to_r][mv.to_c][1]
            if vic is not None:
                captures[spec.base_id(vic)] += 1
            if mv.promote:
                promotions[pos.board[mv.from_r][mv.from_c][1]] += 1
        pos.make_move(mv)
    return None, "max_plies", max_plies, captures, promotions


def game_stats(spec, make_agent_fn, games, max_plies, seed, epsilon=0.0):
    res = Counter()
    reasons = Counter()
    plies = []
    caps = Counter()
    proms = Counter()
    start = Position.initial(spec)
    for i in range(games):
        ab = make_agent_fn(seed + i)
        aw = make_agent_fn(seed + 1000 + i)
        rng = random.Random(seed * 131 + i)
        winner, reason, p, c, pr = _play(spec, start, ab, aw, max_plies, epsilon, rng)
        res["b" if winner == "b" else ("w" if winner == "w" else "draw")] += 1
        reasons[reason] += 1
        plies.append(p)
        caps += c
        proms += pr
    return {
        "games": games,
        "black_wins": res["b"], "white_wins": res["w"], "draws": res["draw"],
        "black_winrate": round(res["b"] / games, 3) if games else 0,
        "white_winrate": round(res["w"] / games, 3) if games else 0,
        "avg_plies": round(sum(plies) / len(plies), 1) if plies else 0,
        "reasons": dict(reasons),
        "captures": dict(caps.most_common()),
        "promotions": dict(proms.most_common()),
    }


def _remove_one(pos, owner, pid):
    """初期局面から owner の pid を1枚だけ取り除く(見つからなければ False)。"""
    for r in range(pos.height):
        for c in range(pos.width):
            if pos.board[r][c] == [owner, pid]:
                pos.board[r][c] = [None, None]
                return True
    return False


def piece_value_odds(spec, make_agent_fn, pids, games, max_plies, seed, epsilon=0.0):
    """オッズ法で駒価値の目安を推定。

    各 pid について、片側から1枚抜いた局面で対局し、「フル軍側の勝率」を測る。
    先後の偏りを消すため、抜く側を1局ごとに入れ替える。
    """
    out = {}
    for pid in pids:
        full_side_wins = 0.0
        decided = 0
        for g in range(games):
            handicapped = "b" if g % 2 == 0 else "w"   # 抜かれる側
            full = OPP[handicapped]
            start = Position.initial(spec)
            if not _remove_one(start, handicapped, pid):
                break
            ab = make_agent_fn(seed + g)
            aw = make_agent_fn(seed + 7000 + g)
            rng = random.Random(seed * 977 + g + hash(pid) % 1000)
            winner, _, _, _, _ = _play(spec, start, ab, aw, max_plies, epsilon, rng)
            if winner is not None:
                decided += 1
                if winner == full:
                    full_side_wins += 1
        out[pid] = {
            "games": games,
            "decided": decided,
            "full_army_winrate": round(full_side_wins / decided, 3) if decided else None,
        }
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="変則将棋バランス自動集計")
    ap.add_argument("--variant", default="lab")
    ap.add_argument("--agent", default="search")
    ap.add_argument("--movetime", type=int, default=60)
    ap.add_argument("--depth", type=int, default=8)
    ap.add_argument("--games", type=int, default=40)
    ap.add_argument("--max-plies", type=int, default=180)
    ap.add_argument("--odds-pieces", default="", help="価値を測る駒 id をカンマ区切りで")
    ap.add_argument("--odds-games", type=int, default=12)
    ap.add_argument("--epsilon", type=float, default=0.0,
                    help="ランダム手混入率(決着を出しやすくする。材料AI集計向け)")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args(argv)

    spec = load_variant(args.variant)

    def mk(seed):
        return make_agent(args.agent, depth=args.depth, movetime_ms=args.movetime, seed=seed)

    print(f"# バランスレポート: {spec.name}")
    print(f"agent={args.agent} movetime={args.movetime}ms games={args.games}\n")

    gs = game_stats(spec, mk, args.games, args.max_plies, args.seed, args.epsilon)
    print("## 対局統計")
    print(f"  先手勝ち {gs['black_wins']} / 後手勝ち {gs['white_wins']} / 引分 {gs['draws']}")
    print(f"  先手勝率 {gs['black_winrate']}  後手勝率 {gs['white_winrate']}  平均手数 {gs['avg_plies']}")
    print(f"  終局理由 {gs['reasons']}")
    print("## 駒別の捕獲回数(よく取り合われる=盤上で活発)")
    for pid, n in gs["captures"].items():
        print(f"  {spec.pieces[pid].glyph} {spec.pieces[pid].name:<6} {n}")
    print("## 成り回数")
    for pid, n in gs["promotions"].items():
        print(f"  {spec.pieces[pid].glyph} {spec.pieces[pid].name:<6} {n}")

    if args.odds_pieces:
        pids = [p for p in args.odds_pieces.split(",") if p]
        print(f"\n## 駒価値の目安(オッズ法: 1枚抜いた側の相手勝率, {args.odds_games}局/駒)")
        print("   勝率が高いほど、その駒が居ないと苦しい=価値が高い")
        pv = piece_value_odds(spec, mk, pids, args.odds_games, args.max_plies,
                              args.seed, args.epsilon)
        rows = sorted(pv.items(),
                      key=lambda kv: (kv[1]["full_army_winrate"] or 0), reverse=True)
        for pid, d in rows:
            wr = d["full_army_winrate"]
            print(f"  {spec.pieces[pid].glyph} {spec.pieces[pid].name:<6} "
                  f"相手勝率 {wr}  (決着 {d['decided']}/{d['games']})")


if __name__ == "__main__":
    main()
