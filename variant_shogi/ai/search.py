"""強化探索 AI (SearchAI).

素朴な深さ固定αβに対し、人間相手に「大崩れしない」ことを狙って以下を追加:

  - 反復深化 (iterative deepening) + 時間制御 (movetime): 常に応答しつつ可能な限り深く。
  - 静止探索 (quiescence): 取り合いを読み切ってから評価。タダ取り/取り返しの
    見落とし(水平線効果)を防ぐ。これが「評価値を大きく下げない」ための要。
  - 置換表 (transposition table, Zobrist): 同一局面の再計算を省き、前反復の
    最善手を手順の先頭に置いて枝刈りを強化。
  - MVV-LVA による捕獲手の並べ替え。

評価関数は Evaluator 差し替え式のまま(将来 NNUE 等へ)。
"""
from __future__ import annotations

import random
import time

from .base import Agent
from ..board import Position, Move
from ..movegen import legal_moves, generate_pseudo, in_check
from ..evaluation import Evaluator, default_evaluator

INF = 10 ** 9
MATE = 10 ** 7
EXACT, LOWER, UPPER = 0, 1, 2
QMAX_PLY = 24                 # 静止探索の暴走防止(連続王手など)


class _TimeUp(Exception):
    pass


def _same(a: Move, b: Move) -> bool:
    return (a.to_r == b.to_r and a.to_c == b.to_c and a.from_r == b.from_r
            and a.from_c == b.from_c and a.drop == b.drop and a.promote == b.promote)


class SearchAI(Agent):
    name = "search"

    def __init__(self, depth: int = 6, movetime_ms: int = 1500, max_depth=None,
                 evaluator: Evaluator | None = None, seed: int | None = None, **_):
        # depth / max_depth はどちらでも可(make_agent は depth を渡す)
        self.max_depth = int(max_depth if max_depth is not None else depth)
        self.movetime = max(1, int(movetime_ms)) / 1000.0
        self.evaluator = evaluator or default_evaluator()
        self.rng = random.Random(seed)
        self.nodes = 0
        self.last_depth = 0
        self.last_score = 0

    # --- 公開 IF ----------------------------------------------------------
    def select_move(self, pos: Position):
        self.nodes = 0
        self._since_check = 0
        self.tt = {}
        self.deadline = time.time() + self.movetime
        root = legal_moves(pos)
        if not root:
            return None
        best = self.rng.choice(root)          # 最低限の手を確保
        for depth in range(1, self.max_depth + 1):
            try:
                score, mv = self._root(pos, depth, root)
            except _TimeUp:
                break
            if mv is not None:
                best = mv
                self.last_depth = depth
                self.last_score = score
            if abs(score) >= MATE - 100:       # 詰みを見つけたら打ち切り
                break
            if time.time() >= self.deadline:
                break
        return best

    # --- 探索 -------------------------------------------------------------
    def _tick(self):
        """ノード計上と時間切れ判定(静止探索も含め確実にデッドラインを見る)。"""
        self.nodes += 1
        self._since_check += 1
        if self._since_check >= 1024:
            self._since_check = 0
            if time.time() >= self.deadline:
                raise _TimeUp

    def _root(self, pos, depth, root_moves):
        alpha, beta = -INF, INF
        best, best_score = None, -INF
        ttmove = self._tt_move(pos)
        for mv in self._order(pos, list(root_moves), ttmove):
            undo = pos.make_move(mv)
            try:
                score = -self._search(pos, depth - 1, -beta, -alpha, 1)
            finally:
                pos.unmake_move(undo)
            if score > best_score:
                best_score, best = score, mv
            if best_score > alpha:
                alpha = best_score
        self.tt[pos.zkey()] = (depth, EXACT, best_score, best)
        return best_score, best

    def _tt_move(self, pos):
        e = self.tt.get(pos.zkey())
        return e[3] if e else None

    def _search(self, pos, depth, alpha, beta, ply):
        self._tick()
        mm = pos.spec.rule("max_moves", None)
        if mm is not None and pos.move_count >= mm:
            return 0

        key = pos.zkey()
        e = self.tt.get(key)
        if e and e[0] >= depth:
            d, flag, score, _ = e
            if flag == EXACT:
                return score
            if flag == LOWER and score > alpha:
                alpha = score
            elif flag == UPPER and score < beta:
                beta = score
            if alpha >= beta:
                return score

        if depth <= 0:
            return self._qsearch(pos, alpha, beta, ply)

        moves = legal_moves(pos)
        if not moves:
            return -(MATE - ply)                # 詰み(手番側に手なし)

        ttmove = e[3] if e else None
        a0 = alpha
        best, best_move = -INF, None
        for mv in self._order(pos, moves, ttmove):
            undo = pos.make_move(mv)
            try:
                score = -self._search(pos, depth - 1, -beta, -alpha, ply + 1)
            finally:
                pos.unmake_move(undo)
            if score > best:
                best, best_move = score, mv
            if best > alpha:
                alpha = best
            if alpha >= beta:
                break

        flag = UPPER if best <= a0 else (LOWER if best >= beta else EXACT)
        self.tt[key] = (depth, flag, best, best_move)
        return best

    def _qsearch(self, pos, alpha, beta, ply):
        self._tick()
        checked = in_check(pos, pos.side)
        if not checked:
            stand = self.evaluator.evaluate(pos)
            if stand >= beta:
                return beta
            if stand > alpha:
                alpha = stand
            if ply >= QMAX_PLY:
                return alpha
            moves = self._tactical(pos)
        else:
            if ply >= QMAX_PLY:
                return self.evaluator.evaluate(pos)
            moves = legal_moves(pos)            # 王手は全回避手を読む
            if not moves:
                return -(MATE - ply)

        for mv in self._order(pos, moves, None):
            undo = pos.make_move(mv)
            try:
                score = -self._qsearch(pos, -beta, -alpha, ply + 1)
            finally:
                pos.unmake_move(undo)
            if score >= beta:
                return beta
            if score > alpha:
                alpha = score
        return alpha

    def _tactical(self, pos):
        """静止探索用: 捕獲・成りの合法手のみ。"""
        side = pos.side
        out = []
        for mv in generate_pseudo(pos):
            if mv.is_drop:
                continue
            capture = pos.board[mv.to_r][mv.to_c][1] is not None
            if not (capture or mv.promote):
                continue
            undo = pos.make_move(mv)
            ok = not in_check(pos, side)
            pos.unmake_move(undo)
            if ok:
                out.append(mv)
        return out

    def _order(self, pos, moves, ttmove):
        spec = pos.spec
        board = pos.board

        def score(mv: Move):
            if ttmove is not None and _same(mv, ttmove):
                return INF
            s = 0
            if not mv.is_drop:
                victim = board[mv.to_r][mv.to_c][1]
                if victim is not None:                     # MVV-LVA
                    att = board[mv.from_r][mv.from_c][1]
                    s += spec.pieces[victim].value * 16 - spec.pieces[att].value
                if mv.promote:
                    s += 600
            return s

        return sorted(moves, key=score, reverse=True)
