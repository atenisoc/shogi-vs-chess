"""棋譜の保存・読み込み (Game Record).

棋譜は JSON。開始局面(任意 variant / 途中局面)と指し手列を持つので、
標準将棋でも特殊駒 variant でも同じ形式で保存・再生できる。
"""
from __future__ import annotations

import json
from typing import List

from .board import Position, Move, move_to_str
from .defs import VariantSpec


def build_record(game, result: dict, meta: dict | None = None) -> dict:
    return {
        "variant": game.spec.name,
        "start": game.start,
        "moves": [m.to_dict() for m in game.moves],
        "moves_str": [move_to_str(m, game.spec) for m in game.moves],
        "result": result,
        "meta": meta or {},
    }


def save_record(record: dict, path: str):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(record, fh, ensure_ascii=False, indent=2)


def load_record(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def replay(spec: VariantSpec, record: dict) -> List[Position]:
    """棋譜から各手番後の局面列を復元する(先頭は開始局面)。"""
    pos = Position.from_dict(spec, record["start"])
    positions = [pos.copy()]
    for md in record["moves"]:
        pos.make_move(Move.from_dict(md))
        positions.append(pos.copy())
    return positions
