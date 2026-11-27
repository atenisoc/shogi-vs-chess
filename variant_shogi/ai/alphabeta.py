"""αβ探索 AI(negamax + alpha-beta 枝刈り)。

深さ固定の素朴な実装。将来は反復深化・置換表・静止探索・NNUE 評価などへ
拡張できるが、まずは「そこそこ読む」ベースラインとして分離しておく。
"""
from __future__ import annotations

import random

from .base import Agent, order_moves
from ..board import Position
from ..movegen import legal_moves, in_check
from ..evaluation import Evaluator, default_evaluator

INF = 10 ** 9
MATE = 10 ** 7        # 詰みスコア(手数で微調整し早い詰みを優先)


class AlphaBetaAI(Agent):
    name = "alphabeta"

    def __init__(self, depth: int = 3, evaluator: Evaluator | None = None,
                 seed: int | None = None, **_):
        self.depth = int(depth)
        self.evaluator = evaluator or default_evaluator()
        self.rng = random.Random(seed)
        self.nodes = 0

    # --- 探索本体 ---------------------------------------------------------
    def _negamax(self, pos: Position, depth: int, alpha: int, beta: int, ply: int) -> int:
        self.nodes += 1
        max_moves = pos.spec.rule("max_moves", None)
        if max_moves is not None and pos.move_count >= max_moves:
            return 0                                   # 手数上限=引き分け

        moves = legal_moves(pos)
        if not moves:
            # 手番側に合法手なし → 詰み(将棋ではステイルメイトも負け)
            return -(MATE - ply)
        if depth <= 0:
            return self.evaluator.evaluate(pos)

        best = -INF
        for mv in order_moves(pos, moves):
            undo = pos.make_move(mv)
            score = -self._negamax(pos, depth - 1, -beta, -alpha, ply + 1)
            pos.unmake_move(undo)
            if score > best:
                best = score
            if best > alpha:
                alpha = best
            if alpha >= beta:
                break
        return best

    def select_move(self, pos: Position):
        self.nodes = 0
        moves = legal_moves(pos)
        if not moves:
            return None
        alpha, beta = -INF, INF
        best_score = -INF
        best = []
        for mv in order_moves(pos, moves):
            undo = pos.make_move(mv)
            score = -self._negamax(pos, self.depth - 1, -beta, -alpha, 1)
            pos.unmake_move(undo)
            if score > best_score:
                best_score = score
                best = [mv]
            elif score == best_score:
                best.append(mv)
            if best_score > alpha:
                alpha = best_score
        return self.rng.choice(best)
