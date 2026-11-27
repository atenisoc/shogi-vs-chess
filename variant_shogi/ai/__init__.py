"""探索エンジン (Search Engine) — 段階的に強くできる AI 群.

    RandomAI      合法手からランダム(ベースライン)
    MaterialAI    1手読みの貪欲(簡易評価)
    AlphaBetaAI   αβ探索(深さ可変)

いずれも ``select_move(pos) -> Move | None`` を実装する共通インターフェース。
評価関数は Evaluator を差し替え可能(将来 NNUE 等へ発展)。
"""
from __future__ import annotations

import os

from .base import Agent
from .random_ai import RandomAI
from .material_ai import MaterialAI
from .alphabeta import AlphaBetaAI
from .search import SearchAI

__all__ = ["Agent", "RandomAI", "MaterialAI", "AlphaBetaAI", "SearchAI",
           "make_agent", "AGENTS"]

AGENTS = {
    "random": RandomAI,
    "material": MaterialAI,
    "alphabeta": AlphaBetaAI,
    "search": SearchAI,
    "learned": SearchAI,     # 学習評価を載せた SearchAI(make_agent で特別扱い)
}


def make_agent(name: str, **kwargs) -> Agent:
    """名前から Agent を生成するファクトリ(UI/CLI 用)。

    'learned' は学習済み評価関数(LearnedEvaluator)を SearchAI に載せる。
    weights= に重みファイルのパスを渡す。無ければ材料評価にフォールバック。
    """
    if name == "learned":
        from ..evaluation import LearnedEvaluator, MaterialEvaluator
        wpath = kwargs.pop("weights", None)
        if wpath and os.path.exists(wpath):
            kwargs["evaluator"] = LearnedEvaluator.load(wpath)
        else:
            kwargs["evaluator"] = MaterialEvaluator()
        return SearchAI(**kwargs)

    if name not in AGENTS:
        raise ValueError(f"unknown agent: {name!r} (choose from {list(AGENTS)})")
    kwargs.pop("weights", None)      # 他エージェントは weights 不要
    return AGENTS[name](**kwargs)
