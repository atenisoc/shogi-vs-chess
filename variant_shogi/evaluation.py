"""評価関数 (Evaluation).

Evaluator を差し替えるだけで AI の判断基準を変えられる設計。
将来 NNUE や学習済み評価関数を実装するときも、この Evaluator インターフェース
(``evaluate(pos) -> int``)を実装すれば探索側は無改造で使える。

スコアは「手番側から見た点数」(正=手番側有利)を返す(negamax 前提)。
"""
from __future__ import annotations

from .board import Position


class Evaluator:
    """評価関数の基底クラス。"""

    name = "base"

    def evaluate(self, pos: Position) -> int:
        raise NotImplementedError


class MaterialEvaluator(Evaluator):
    """駒割り + 軽い前進ボーナス。駒価値は pieces.yaml 由来なので特殊駒も評価可能。"""

    name = "material"

    def __init__(self, advance_weight: int = 3):
        self.advance_weight = advance_weight

    def _abs_score(self, pos: Position) -> int:
        """先手視点の絶対スコア(正=先手有利)。"""
        spec = pos.spec
        H = pos.height
        score = 0
        for r in range(H):
            for c in range(pos.width):
                owner, pid = pos.board[r][c]
                if pid is None:
                    continue
                pt = spec.pieces[pid]
                v = pt.value
                if not pt.royal:
                    # 敵陣へ前進しているほど僅かに加点
                    adv = (H - 1 - r) if owner == "b" else r
                    v += adv * self.advance_weight
                score += v if owner == "b" else -v
        # 持ち駒(打てる駒は盤上よりやや価値を高く扱う実装もあるが等価で単純化)
        for owner in ("b", "w"):
            sign = 1 if owner == "b" else -1
            for pid, cnt in pos.hands[owner].items():
                score += sign * spec.pieces[pid].value * cnt
        return score

    def evaluate(self, pos: Position) -> int:
        s = self._abs_score(pos)
        return s if pos.side == "b" else -s


class LearnedEvaluator(Evaluator):
    """自己対局の勝敗から学習した重みによる評価関数.

    特徴量 φ(features.extract) と学習済み重み w の内積が先手視点スコア(センチポーン)。
    w·φ は色反転で符号が反転する対称量なので、手番側視点に直すのは符号反転だけでよい。
    バイアスは着手選択に不要(かつ手番で非対称になる)ため使わない。
    """

    name = "learned"

    def __init__(self, names, weights):
        import numpy as np
        self.names = list(names)
        self.w = np.asarray(weights, dtype=np.float64)

    @classmethod
    def load(cls, path: str) -> "LearnedEvaluator":
        import json
        with open(path, "r", encoding="utf-8") as fh:
            d = json.load(fh)
        return cls(d["names"], d["weights"])

    def evaluate(self, pos: Position) -> int:
        from . import features
        phi = features.compact(pos)
        score_black = float(self.w @ phi)
        s = score_black if pos.side == "b" else -score_black
        return int(s)


def default_evaluator() -> Evaluator:
    return MaterialEvaluator()
