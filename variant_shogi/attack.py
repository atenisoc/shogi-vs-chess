"""高速な被利き判定(王手判定の高速化).

素朴版 (movegen.is_attacked) は全駒について piece_targets を計算するため、
走り駒のレイ計算が毎回走って遅い。ここでは「玉のマスから外側へ走査する」
玉中心の判定にし、variant ごとに攻撃テーブルを前計算してキャッシュする。

駒の動きは全て pieces.yaml のデータ由来で、特定の駒名に依存しない。
正当性は tests で素朴版と全一致することを確認している。
"""
from __future__ import annotations

from .movegen import _delta


def _tables(spec):
    """(step 攻撃, slide 攻撃) テーブルを variant 単位で前計算・キャッシュ。"""
    t = getattr(spec, "_attack_tables", None)
    if t is not None:
        return t
    step = {"b": [], "w": []}
    slide = {"b": {}, "w": {}}
    for by in ("b", "w"):
        for pid, pt in spec.pieces.items():
            for v in (pt.steps + pt.jumps):
                dr, dc = _delta(by, v[0], v[1])
                # 攻撃側は (kr-dr, kc-dc) に居るとき玉(kr,kc)を攻撃する
                step[by].append((dr, dc, pid))
            for v in pt.slides:
                mr, mc = _delta(by, v[0], v[1])       # 走りの進行方向
                d = (-mr, -mc)                          # 玉から見た走査方向
                slide[by].setdefault(d, set()).add(pid)
    t = {"step": step, "slide": slide}
    spec._attack_tables = t
    return t


def is_attacked(pos, kr: int, kc: int, by: str) -> bool:
    """(kr,kc) が by の駒に利いているか(高速版)。"""
    board = pos.board
    H, W = pos.height, pos.width
    t = _tables(pos.spec)

    for dr, dc, pid in t["step"][by]:
        sr, sc = kr - dr, kc - dc
        if 0 <= sr < H and 0 <= sc < W:
            o, p = board[sr][sc]
            if o == by and p == pid:
                return True

    for (dr, dc), pids in t["slide"][by].items():
        r, c = kr + dr, kc + dc
        while 0 <= r < H and 0 <= c < W:
            p = board[r][c][1]
            if p is not None:
                if board[r][c][0] == by and p in pids:
                    return True
                break                                   # 手前の駒で遮られる
            r += dr
            c += dc
    return False


def in_check(pos, owner: str) -> bool:
    """owner の玉が王手されているか(高速版)。玉が無ければ True(負け側)。"""
    royals = pos.find_royals(owner)
    if not royals:
        return True
    by = "w" if owner == "b" else "b"
    return any(is_attacked(pos, r, c, by) for (r, c) in royals)
