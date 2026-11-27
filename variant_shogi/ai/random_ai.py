"""ランダム AI(ベースライン)。"""
from __future__ import annotations

import random

from .base import Agent
from ..board import Position
from ..movegen import legal_moves


class RandomAI(Agent):
    name = "random"

    def __init__(self, seed: int | None = None, **_):
        self.rng = random.Random(seed)

    def select_move(self, pos: Position):
        moves = legal_moves(pos)
        if not moves:
            return None
        return self.rng.choice(moves)
