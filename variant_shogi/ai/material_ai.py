"""簡易評価 AI — 1手だけ読んで評価が最大の手を選ぶ(貪欲)。"""
from __future__ import annotations

import random

from .base import Agent
from ..board import Position
from ..movegen import legal_moves
from ..evaluation import Evaluator, default_evaluator


class MaterialAI(Agent):
    name = "material"

    def __init__(self, evaluator: Evaluator | None = None, seed: int | None = None, **_):
        self.evaluator = evaluator or default_evaluator()
        self.rng = random.Random(seed)

    def select_move(self, pos: Position):
        moves = legal_moves(pos)
        if not moves:
            return None
        best_score = None
        best = []
        for mv in moves:
            undo = pos.make_move(mv)
            # 手を指した後は相手番なので、相手視点の評価を反転して自分視点に
            score = -self.evaluator.evaluate(pos)
            pos.unmake_move(undo)
            if best_score is None or score > best_score:
                best_score = score
                best = [mv]
            elif score == best_score:
                best.append(mv)
        return self.rng.choice(best)
