"""合法手生成 (Move Generator) と王手判定.

駒の動きは全て pieces.yaml のデータ(steps/slides/jumps)から解釈する。
このモジュールは特定の駒名を一切ハードコードしない(nifu 用の 'P' を除く)。
"""
from __future__ import annotations

from .board import Position, Move, OPP


def _delta(owner: str, f: int, r: int):
    """視点ベクトル [forward, right] を盤上の (drow, dcol) に変換。"""
    if owner == "b":            # 先手は上(row 減少)が前
        return (-f, r)
    return (f, -r)              # 後手は180°回転


def piece_targets(pos: Position, r: int, c: int):
    """(r,c) の駒が利かせるマスを列挙(自駒のマスも走りの停止点として含む)。

    移動生成では自駒のマスを除外し、王手判定ではそのまま利きとして使う。
    """
    owner, pid = pos.board[r][c]
    pt = pos.spec.pieces[pid]
    H, W = pos.height, pos.width
    out = []
    for f, rr in pt.steps:
        dr, dc = _delta(owner, f, rr)
        tr, tc = r + dr, c + dc
        if 0 <= tr < H and 0 <= tc < W:
            out.append((tr, tc))
    for f, rr in pt.jumps:
        dr, dc = _delta(owner, f, rr)
        tr, tc = r + dr, c + dc
        if 0 <= tr < H and 0 <= tc < W:
            out.append((tr, tc))
    for f, rr in pt.slides:
        dr, dc = _delta(owner, f, rr)
        tr, tc = r + dr, c + dc
        while 0 <= tr < H and 0 <= tc < W:
            out.append((tr, tc))
            if pos.board[tr][tc][1] is not None:   # 何かに当たったら止まる
                break
            tr += dr
            tc += dc
    return out


def is_attacked(pos: Position, tr: int, tc: int, by_owner: str) -> bool:
    """(tr,tc) が by_owner の駒に利いているか。"""
    for r in range(pos.height):
        for c in range(pos.width):
            o, pid = pos.board[r][c]
            if o != by_owner or pid is None:
                continue
            if (tr, tc) in piece_targets(pos, r, c):
                return True
    return False


def in_check(pos: Position, owner: str) -> bool:
    """owner の王が王手されているか(高速版 attack.in_check に委譲)。

    is_attacked(素朴版)は正当性の照合用に残してある。
    """
    from .attack import in_check as _fast_in_check
    return _fast_in_check(pos, owner)


def _has_geo_move(pos: Position, pid: str, owner: str, r: int, c: int) -> bool:
    """その駒が (r,c) から幾何的に1マスでも動ける可能性があるか(死に駒判定)。"""
    pt = pos.spec.pieces[pid]
    H, W = pos.height, pos.width
    for f, rr in (pt.steps + pt.jumps + pt.slides):
        dr, dc = _delta(owner, f, rr)
        if 0 <= r + dr < H and 0 <= c + dc < W:
            return True
    return False


def _add_board_move(moves, pos, pid, r, c, tr, tc):
    """成り/不成を考慮して盤上移動を追加。行き所のない駒は強制的に成らせる。"""
    spec = pos.spec
    owner = pos.side
    pt = spec.pieces[pid]
    can_prom = pt.can_promote and (
        spec.in_promotion_zone(owner, r) or spec.in_promotion_zone(owner, tr))
    if can_prom:
        moves.append(Move(tr, tc, r, c, promote=True))
        # 移動先で不成のままだと動けない(行き所がない)なら不成は生成しない
        if _has_geo_move(pos, pid, owner, tr, tc):
            moves.append(Move(tr, tc, r, c, promote=False))
    else:
        moves.append(Move(tr, tc, r, c, promote=False))


def _has_own_pawn_in_col(pos: Position, owner: str, col: int) -> bool:
    for r in range(pos.height):
        o, pid = pos.board[r][col]
        if o == owner and pid == "P":     # 不成の歩のみ二歩の対象
            return True
    return False


def generate_pseudo(pos: Position):
    """自玉の安全を考慮しない疑似合法手(打つ手を含む)。"""
    spec = pos.spec
    side = pos.side
    moves = []
    for r in range(pos.height):
        for c in range(pos.width):
            o, pid = pos.board[r][c]
            if o != side or pid is None:
                continue
            for (tr, tc) in piece_targets(pos, r, c):
                if pos.board[tr][tc][0] == side:   # 自駒には進めない
                    continue
                _add_board_move(moves, pos, pid, r, c, tr, tc)

    if spec.drops:
        nifu = spec.rule("nifu", False)
        for pid, cnt in pos.hands[side].items():
            if cnt <= 0:
                continue
            for r in range(pos.height):
                for c in range(pos.width):
                    if pos.board[r][c][1] is not None:
                        continue
                    if not _has_geo_move(pos, pid, side, r, c):
                        continue                    # 行き所のない駒は打てない
                    if nifu and pid == "P" and _has_own_pawn_in_col(pos, side, c):
                        continue                    # 二歩
                    moves.append(Move(r, c, drop=pid))
    return moves


def has_any_legal(pos: Position) -> bool:
    """(打ち歩詰め判定用)自玉が取られない手が1つでもあるか。"""
    side = pos.side
    for mv in generate_pseudo(pos):
        undo = pos.make_move(mv)
        ok = not in_check(pos, side)
        pos.unmake_move(undo)
        if ok:
            return True
    return False


def _is_drop_pawn_mate(pos: Position, mv: Move) -> bool:
    """歩を打った手が相手を詰ませているか(打ち歩詰め)。"""
    undo = pos.make_move(mv)
    opp = pos.side
    mate = in_check(pos, opp) and not has_any_legal(pos)
    pos.unmake_move(undo)
    return mate


def legal_moves(pos: Position):
    """完全な合法手のリスト。"""
    spec = pos.spec
    side = pos.side
    drop_mate_rule = spec.rule("no_drop_mate", False)
    out = []
    for mv in generate_pseudo(pos):
        undo = pos.make_move(mv)
        illegal = in_check(pos, side)
        pos.unmake_move(undo)
        if illegal:
            continue
        if drop_mate_rule and mv.is_drop and mv.drop == "P":
            if _is_drop_pawn_mate(pos, mv):
                continue
        out.append(mv)
    return out
