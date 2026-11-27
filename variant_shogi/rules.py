"""終局判定 (Rule Engine のロジック部).

合法手が無ければ手番側の負け(詰み/ステイルメイトとも将棋では負け)。
最大手数超過は引き分け。反復(千日手)は Game 側で手数キーを数えて判定する。
"""
from __future__ import annotations

from .board import Position, OPP
from .movegen import legal_moves, in_check


def game_result(pos: Position, legal=None) -> dict:
    """局面の勝敗を返す。

    戻り値: {"over": bool, "winner": "b"|"w"|None, "reason": str|None}
    """
    if legal is None:
        legal = legal_moves(pos)
    if not legal:
        reason = "checkmate" if in_check(pos, pos.side) else "stalemate"
        return {"over": True, "winner": OPP[pos.side], "reason": reason}
    max_moves = pos.spec.rule("max_moves", None)
    if max_moves is not None and pos.move_count >= max_moves:
        return {"over": True, "winner": None, "reason": "max_moves"}
    return {"over": False, "winner": None, "reason": None}
