"""自己対局と集計 (Statistics) — バランス評価と学習データ生成の下地.

run_match() は2種類の Agent を多数対局させ、勝率・平均手数・終局理由・
捕獲された駒の頻度を集計する。同時に、各局面に最終結果ラベルを付けた
学習サンプル(position, label)を生成できる。これが NNUE / 強化学習の入口。
"""
from __future__ import annotations

from collections import Counter
from typing import Callable, Optional

from .board import OPP
from .game import Game
from .record import build_record


def play_one(spec, agent_b, agent_w, max_plies: Optional[int] = None,
             collect_positions: bool = False):
    """1局を進め、(game, result, positions, captures) を返す。

    positions: [(position_dict, side_to_move)] — 各手を指す直前の局面。
    captures:  Counter(piece_id -> 回数) — 盤上で取られた駒の集計。
    """
    game = Game(spec)
    positions = []
    captures = Counter()
    result = None
    while True:
        r = game.result()
        if r["over"]:
            result = r
            break
        if max_plies is not None and len(game.moves) >= max_plies:
            result = {"over": True, "winner": None, "reason": "max_plies"}
            break
        side = game.pos.side
        mv = (agent_b if side == "b" else agent_w).select_move(game.pos)
        if mv is None:
            result = {"over": True, "winner": OPP[side], "reason": "no_move"}
            break
        if collect_positions:
            positions.append((game.pos.to_dict(), side))
        if not mv.is_drop:                      # 捕獲集計
            _, pid = game.pos.board[mv.to_r][mv.to_c]
            if pid is not None:
                captures[pid] += 1
        game.push(mv)
    return game, result, positions, captures


def run_match(spec, make_a: Callable, make_b: Callable, games: int = 10,
              max_plies: Optional[int] = None, alternate: bool = True,
              seed: int = 0, collect_positions: bool = False,
              record_sink: Optional[Callable] = None):
    """Agent A と B を games 局対局させて集計する。

    make_a / make_b は seed を受け取り新しい Agent を返すファクトリ。
    alternate=True で1局ごとに先後を入れ替え、先手番の偏りを打ち消す。
    戻り値: (summary, samples, records)
    """
    res = Counter()
    reasons = Counter()
    plies = []
    captures = Counter()
    samples = []
    records = []

    for i in range(games):
        a_is_black = (i % 2 == 0) or (not alternate)
        if a_is_black:
            black_label, white_label = "A", "B"
            ab, aw = make_a(seed + i), make_b(seed + i)
        else:
            black_label, white_label = "B", "A"
            ab, aw = make_b(seed + i), make_a(seed + i)

        game, r, positions, caps = play_one(spec, ab, aw, max_plies, collect_positions)

        captures += caps
        plies.append(len(game.moves))
        reasons[r["reason"] or "none"] += 1
        if r["winner"] == "b":
            res[black_label] += 1
        elif r["winner"] == "w":
            res[white_label] += 1
        else:
            res["draw"] += 1

        for pd, side in positions:
            label = 0 if r["winner"] is None else (1 if r["winner"] == side else -1)
            samples.append({"position": pd, "label": label})

        rec = build_record(game, r, meta={"black": black_label, "white": white_label,
                                          "game_index": i})
        records.append(rec)
        if record_sink is not None:
            record_sink(i, rec)

    summary = {
        "games": games,
        "A_wins": res["A"],
        "B_wins": res["B"],
        "draws": res["draw"],
        "A_winrate": round(res["A"] / games, 3) if games else 0.0,
        "avg_plies": round(sum(plies) / len(plies), 1) if plies else 0.0,
        "reasons": dict(reasons),
        "captures": dict(captures.most_common()),
    }
    return summary, samples, records
