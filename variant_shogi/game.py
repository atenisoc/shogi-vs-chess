"""1局を進めるドライバ (Game).

盤面・棋譜・反復回数を保持し、2つの Agent に交互に指させる。
UI からは push() で1手ずつ、自己対局からは play() で最後まで進める。
"""
from __future__ import annotations

from typing import Callable, Optional

from .board import Position, Move, OPP
from .defs import VariantSpec
from .movegen import legal_moves
from .rules import game_result


class Game:
    def __init__(self, spec: VariantSpec, pos: Optional[Position] = None):
        self.spec = spec
        self.pos = pos or Position.initial(spec)
        self.moves = []                       # list[Move]
        self.start = self.pos.to_dict()       # 開始局面(棋譜復元用)
        self.rep = {}
        self._bump()

    def _bump(self) -> int:
        k = self.pos.key()
        self.rep[k] = self.rep.get(k, 0) + 1
        return self.rep[k]

    def legal_moves(self):
        return legal_moves(self.pos)

    def result(self) -> dict:
        r = game_result(self.pos)
        if r["over"]:
            return r
        # 四回同一局面で千日手(引き分け扱い。将棋の連続王手の千日手は未対応)
        if self.rep.get(self.pos.key(), 0) >= 4:
            return {"over": True, "winner": None, "reason": "repetition"}
        return r

    def push(self, mv: Move):
        self.pos.make_move(mv)
        self.moves.append(mv)
        self._bump()

    def play(self, agent_b, agent_w, max_plies: Optional[int] = None,
             on_move: Optional[Callable] = None) -> dict:
        agents = {"b": agent_b, "w": agent_w}
        while True:
            r = self.result()
            if r["over"]:
                return r
            if max_plies is not None and len(self.moves) >= max_plies:
                return {"over": True, "winner": None, "reason": "max_plies"}
            mv = agents[self.pos.side].select_move(self.pos)
            if mv is None:
                return {"over": True, "winner": OPP[self.pos.side], "reason": "no_move"}
            self.push(mv)
            if on_move is not None:
                on_move(self, mv)
