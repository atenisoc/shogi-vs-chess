"""評価関数の特徴量抽出.

学習(learn.py)と推論(LearnedEvaluator)で同じ特徴量 φ(pos) を使う。
すべて先手(黒)視点の「対称特徴」で、盤の先後を入れ替えると符号が反転する
= negamax と整合する。計算は O(マス数) で軽く、探索の速度を落としにくい。

特徴の内訳:
  - 駒種ごとの枚数差(盤上+持ち駒, 黒-白)  … 学習すると各駒の「価値」になる
  - 玉の堅さ差(自玉の8近傍にいる自駒の数, 黒-白)
  - 前進度差(非王駒が敵陣へ進んだ段の総和, 黒-白)/10
"""
from __future__ import annotations

import numpy as np

_ADJ = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]

# 学習(評価器)が使うコンパクト特徴。駒割りは確定値(pieces.yaml)を土台にし、
# 材料評価に無い「位置の知識」だけを学習で上乗せする堅実な構成。
COMPACT_NAMES = ["material", "king_safety", "advancement"]


def material_ids(spec) -> list:
    """駒割り特徴に使う駒 id(王=royal は常に 0 差なので除く)。"""
    return [pid for pid in spec.pieces if not spec.pieces[pid].royal]


def feature_names(spec) -> list:
    return material_ids(spec) + ["king_safety", "advancement"]


def _scan(pos):
    """1パスで材料・前進度・玉位置・玉の堅さを求める(compact 用)。"""
    spec = pos.spec
    H, W = pos.height, pos.width
    material = 0.0     # 先手視点のセンチポーン
    advance = 0.0
    king = {"b": None, "w": None}
    for r in range(H):
        for c in range(W):
            owner, pid = pos.board[r][c]
            if pid is None:
                continue
            pt = spec.pieces[pid]
            sign = 1.0 if owner == "b" else -1.0
            if pt.royal:
                king[owner] = (r, c)
                continue
            material += sign * pt.value
            advance += sign * ((H - 1 - r) if owner == "b" else r)
    for owner in ("b", "w"):
        sign = 1.0 if owner == "b" else -1.0
        for pid, cnt in pos.hands[owner].items():
            material += sign * spec.pieces[pid].value * cnt
    safety = 0.0
    for owner, sign in (("b", 1.0), ("w", -1.0)):
        k = king[owner]
        if k is None:
            continue
        kr, kc = k
        for dr, dc in _ADJ:
            r, c = kr + dr, kc + dc
            if 0 <= r < H and 0 <= c < W and pos.board[r][c][0] == owner:
                safety += sign
    return material, safety, advance


def compact(pos) -> np.ndarray:
    """評価器用の3特徴 [材料(歩=100換算), 玉の堅さ差, 前進度差/10](先手視点)。"""
    material, safety, advance = _scan(pos)
    return np.array([material / 100.0, safety, advance / 10.0], dtype=np.float64)


def extract(pos) -> np.ndarray:
    """先手視点の特徴ベクトル(float)。"""
    spec = pos.spec
    ids = material_ids(spec)
    idx = {pid: i for i, pid in enumerate(ids)}
    n = len(ids)
    vec = np.zeros(n + 2, dtype=np.float64)

    H, W = pos.height, pos.width
    king = {"b": None, "w": None}
    advance = 0.0

    for r in range(H):
        for c in range(W):
            owner, pid = pos.board[r][c]
            if pid is None:
                continue
            pt = spec.pieces[pid]
            sign = 1.0 if owner == "b" else -1.0
            if pt.royal:
                king[owner] = (r, c)
                continue
            vec[idx[pid]] += sign
            # 前進度: 敵陣へ進んだ段(黒は上=row小へ, 白は下=row大へ)
            adv = (H - 1 - r) if owner == "b" else r
            advance += sign * adv

    # 持ち駒(元駒 id で保持)
    for owner in ("b", "w"):
        sign = 1.0 if owner == "b" else -1.0
        for pid, cnt in pos.hands[owner].items():
            if pid in idx:
                vec[idx[pid]] += sign * cnt

    # 玉の堅さ: 自玉8近傍の自駒数
    safety = 0.0
    for owner, sign in (("b", 1.0), ("w", -1.0)):
        k = king[owner]
        if k is None:
            continue
        kr, kc = k
        cnt = 0
        for dr, dc in _ADJ:
            r, c = kr + dr, kc + dc
            if 0 <= r < H and 0 <= c < W and pos.board[r][c][0] == owner:
                cnt += 1
        safety += sign * cnt

    vec[n] = safety
    vec[n + 1] = advance / 10.0
    return vec
