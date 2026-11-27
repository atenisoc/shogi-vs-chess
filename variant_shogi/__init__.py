"""variant_shogi — 特殊駒将棋 AI 研究基盤.

責務を明確に分離したモジュール構成:

    defs      駒・variant のデータ定義の読み込み (Rule Engine のデータ部)
    board     盤面 (Position) の表現・指し手適用・保存/ロード
    movegen   合法手生成・王手判定 (Move Generator)
    rules     終局判定・打ち歩詰めなどのルール (Rule Engine のロジック部)
    evaluation 評価関数 (差し替え可能な Evaluator)
    ai/*      探索エンジン (Random / Material / AlphaBeta)
    record    棋譜の保存・読み込み (Game Record)
    game      1局を進めるドライバ
    stats     自己対局・勝率/駒価値の集計 (Statistics, 学習下地)
    server    Web テスト UI 用の JSON API サーバ
"""

from .defs import load_variant, PieceType, VariantSpec
from .board import Position, Move

__all__ = ["load_variant", "PieceType", "VariantSpec", "Position", "Move"]
