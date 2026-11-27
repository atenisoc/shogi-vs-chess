"""AI の共通インターフェースと手の並べ替えユーティリティ。"""
from __future__ import annotations

from ..board import Position, Move


class Agent:
    name = "agent"

    def select_move(self, pos: Position):
        """現局面の指し手を1つ返す。合法手が無ければ None。"""
        raise NotImplementedError


def order_moves(pos: Position, moves):
    """αβ枝刈りが効くよう、捕獲・成りを優先して並べる。"""
    spec = pos.spec

    def key(mv: Move):
        s = 0
        if not mv.is_drop:
            o, pid = pos.board[mv.to_r][mv.to_c]
            if pid is not None:
                s += spec.pieces[pid].value    # 価値の高い駒を取る手を優先
            if mv.promote:
                s += 50
        return -s

    return sorted(moves, key=key)
