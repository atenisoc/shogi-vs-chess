"""盤面表現 (Position) と指し手 (Move).

Position は「駒配置・持ち駒・手番・手数」を持ち、指し手の適用/巻き戻し
(make/unmake)と、JSON への保存/ロードを提供する。
探索で大量に手を進める前提なので、コピーではなく make/unmake を基本とする。
"""
from __future__ import annotations

import random as _random
from dataclasses import dataclass
from typing import Optional

from .defs import VariantSpec

OPP = {"b": "w", "w": "b"}


def _zob_tables(spec: VariantSpec) -> dict:
    """置換表用の Zobrist 乱数表を variant 単位で前計算・キャッシュ(決定的)。"""
    t = getattr(spec, "_zob", None)
    if t is not None:
        return t
    rng = _random.Random(0xC0FFEE)
    piece = {}
    for r in range(spec.height):
        for c in range(spec.width):
            for owner in ("b", "w"):
                for pid in spec.pieces:
                    piece[(r, c, owner, pid)] = rng.getrandbits(64)
    hand = {}
    for owner in ("b", "w"):
        for pid in spec.pieces:
            for k in range(1, 41):
                hand[(owner, pid, k)] = rng.getrandbits(64)
    t = {"piece": piece, "hand": hand, "side": rng.getrandbits(64)}
    spec._zob = t
    return t


@dataclass(frozen=True)
class Move:
    """1手を表す不変オブジェクト。

    盤上移動:  from_(r,c) -> to_(r,c) 、promote で成る。
    打つ手:    from_* が None、drop に打つ駒 id(元駒 id)。
    """

    to_r: int
    to_c: int
    from_r: Optional[int] = None
    from_c: Optional[int] = None
    drop: Optional[str] = None
    promote: bool = False

    @property
    def is_drop(self) -> bool:
        return self.drop is not None

    def to_dict(self) -> dict:
        return {
            "to": [self.to_r, self.to_c],
            "from": None if self.from_r is None else [self.from_r, self.from_c],
            "drop": self.drop,
            "promote": self.promote,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Move":
        frm = d.get("from")
        return cls(
            to_r=d["to"][0],
            to_c=d["to"][1],
            from_r=None if frm is None else frm[0],
            from_c=None if frm is None else frm[1],
            drop=d.get("drop"),
            promote=bool(d.get("promote", False)),
        )


class Position:
    def __init__(self, spec: VariantSpec, board, hands, side: str, move_count: int = 0):
        self.spec = spec
        self.board = board                 # height x width の [owner|None, pid|None]
        self.hands = hands                 # {'b': {pid:count}, 'w': {...}}
        self.side = side
        self.move_count = move_count

    # --- 生成 -------------------------------------------------------------
    @classmethod
    def initial(cls, spec: VariantSpec) -> "Position":
        board = [[list(cell) for cell in row] for row in spec.initial_cells]
        hands = {"b": {}, "w": {}}
        return cls(spec, board, hands, spec.first_player, 0)

    def copy(self) -> "Position":
        board = [[list(cell) for cell in row] for row in self.board]
        hands = {"b": dict(self.hands["b"]), "w": dict(self.hands["w"])}
        return Position(self.spec, board, hands, self.side, self.move_count)

    # --- 基本アクセサ -----------------------------------------------------
    @property
    def width(self) -> int:
        return self.spec.width

    @property
    def height(self) -> int:
        return self.spec.height

    def on_board(self, r: int, c: int) -> bool:
        return 0 <= r < self.height and 0 <= c < self.width

    def cell(self, r: int, c: int):
        return self.board[r][c]

    def find_royals(self, owner: str):
        out = []
        for r in range(self.height):
            for c in range(self.width):
                o, pid = self.board[r][c]
                if o == owner and pid is not None and self.spec.pieces[pid].royal:
                    out.append((r, c))
        return out

    def add_hand(self, owner: str, pid: str, n: int = 1):
        self.hands[owner][pid] = self.hands[owner].get(pid, 0) + n
        if self.hands[owner][pid] <= 0:
            self.hands[owner].pop(pid, None)

    # --- 指し手適用 / 巻き戻し --------------------------------------------
    def make_move(self, mv: Move) -> dict:
        undo = {"mv": mv, "side": self.side, "captured": None, "src_pid": None}
        side = self.side
        if mv.is_drop:
            self.board[mv.to_r][mv.to_c] = [side, mv.drop]
            self.add_hand(side, mv.drop, -1)
        else:
            owner, pid = self.board[mv.from_r][mv.from_c]
            undo["src_pid"] = pid
            dst_owner, dst_pid = self.board[mv.to_r][mv.to_c]
            if dst_pid is not None:
                undo["captured"] = (dst_owner, dst_pid)
                self.add_hand(side, self.spec.base_id(dst_pid), 1)
            new_pid = self.spec.pieces[pid].promote if mv.promote else pid
            self.board[mv.to_r][mv.to_c] = [side, new_pid]
            self.board[mv.from_r][mv.from_c] = [None, None]
        self.side = OPP[side]
        self.move_count += 1
        return undo

    def unmake_move(self, undo: dict):
        mv = undo["mv"]
        side = undo["side"]
        self.side = side
        self.move_count -= 1
        if mv.is_drop:
            self.board[mv.to_r][mv.to_c] = [None, None]
            self.add_hand(side, mv.drop, 1)
        else:
            self.board[mv.from_r][mv.from_c] = [side, undo["src_pid"]]
            cap = undo["captured"]
            if cap is not None:
                self.board[mv.to_r][mv.to_c] = [cap[0], cap[1]]
                self.add_hand(side, self.spec.base_id(cap[1]), -1)
            else:
                self.board[mv.to_r][mv.to_c] = [None, None]

    # --- 反復判定用のキー -------------------------------------------------
    def key(self) -> str:
        parts = []
        for row in self.board:
            for owner, pid in row:
                parts.append("." if pid is None else f"{owner}{pid}")
        for owner in ("b", "w"):
            hs = ",".join(f"{k}{v}" for k, v in sorted(self.hands[owner].items()))
            parts.append(f"|{owner}:{hs}")
        parts.append(self.side)
        return " ".join(parts)

    def zkey(self) -> int:
        """置換表用の Zobrist ハッシュ(盤・持ち駒・手番から算出)。"""
        t = _zob_tables(self.spec)
        P = t["piece"]
        h = 0
        for r, row in enumerate(self.board):
            for c, (o, pid) in enumerate(row):
                if pid is not None:
                    h ^= P[(r, c, o, pid)]
        Hd = t["hand"]
        for owner in ("b", "w"):
            for pid, cnt in self.hands[owner].items():
                for k in range(1, cnt + 1):
                    h ^= Hd[(owner, pid, k)]
        if self.side == "w":
            h ^= t["side"]
        return h

    # --- 保存 / ロード ----------------------------------------------------
    def to_dict(self) -> dict:
        return {
            "variant": self.spec.name,
            "width": self.width,
            "height": self.height,
            "board": [[None if pid is None else [o, pid] for (o, pid) in row]
                      for row in self.board],
            "hands": {o: dict(self.hands[o]) for o in ("b", "w")},
            "side": self.side,
            "move_count": self.move_count,
        }

    @classmethod
    def from_dict(cls, spec: VariantSpec, d: dict) -> "Position":
        board = []
        for row in d["board"]:
            line = []
            for cell in row:
                if cell is None:
                    line.append([None, None])
                else:
                    line.append([cell[0], cell[1]])
            board.append(line)
        hands = {"b": dict(d.get("hands", {}).get("b", {})),
                 "w": dict(d.get("hands", {}).get("w", {}))}
        return cls(spec, board, hands, d.get("side", spec.first_player),
                   int(d.get("move_count", 0)))

    # --- 表示 -------------------------------------------------------------
    def ascii(self) -> str:
        cols = "  " + " ".join(f"{self.width - c:>2}" for c in range(self.width))
        lines = [cols]
        for r in range(self.height):
            rank = chr(ord("a") + r)
            cells = []
            for c in range(self.width):
                o, pid = self.board[r][c]
                if pid is None:
                    cells.append(" ・")
                else:
                    g = self.spec.pieces[pid].glyph
                    cells.append(("v" if o == "w" else " ") + g)
            lines.append(f"{rank} " + " ".join(cells))
        for owner in ("b", "w"):
            hs = " ".join(f"{self.spec.pieces[k].glyph}{v}"
                          for k, v in self.hands[owner].items())
            lines.append(f"{owner} hand: {hs}")
        lines.append(f"side: {self.side}  move: {self.move_count}")
        return "\n".join(lines)


def move_to_str(mv: Move, spec: VariantSpec) -> str:
    """人間向けの簡易表記(座標式)。棋譜の構造化保存とは別に表示用。"""
    def sq(r, c):
        return f"{spec.width - c}{chr(ord('a') + r)}"
    if mv.is_drop:
        return f"{spec.pieces[mv.drop].glyph}*{sq(mv.to_r, mv.to_c)}"
    s = f"{sq(mv.from_r, mv.from_c)}{sq(mv.to_r, mv.to_c)}"
    return s + ("+" if mv.promote else "")
