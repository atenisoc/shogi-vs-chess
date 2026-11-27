"""データ定義の読み込み.

駒の「動き」は data/pieces.yaml に、盤サイズ・初期配置は data/variants/*.yaml に
分離されている。ここではそれらを読み、型付きの ``PieceType`` / ``VariantSpec`` を返す。

新しい特殊駒を追加するときに触るのはデータ(YAML)だけであり、
このモジュール以下のコードは一切変更する必要がない、という設計を担保する層。
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Optional

import yaml

# リポジトリ内の data ディレクトリを解決する。
_PKG_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_DIR = os.path.dirname(_PKG_DIR)
DATA_DIR = os.path.join(_REPO_DIR, "data")
VARIANTS_DIR = os.path.join(DATA_DIR, "variants")


@dataclass
class PieceType:
    """1種類の駒の不変な定義(動き・価値・成り)。"""

    id: str
    name: str
    glyph: str
    value: int = 0
    hand: bool = True
    royal: bool = False
    steps: list = field(default_factory=list)   # 1マス移動 [f, r]
    slides: list = field(default_factory=list)  # 走り [f, r]
    jumps: list = field(default_factory=list)   # 跳び越え [f, r]
    promote: Optional[str] = None               # 成り先の駒 id
    unpromote: Optional[str] = None             # (成駒のとき)元の駒 id

    @property
    def can_promote(self) -> bool:
        return self.promote is not None

    @property
    def is_promoted(self) -> bool:
        return self.unpromote is not None


@dataclass
class VariantSpec:
    """1つのゲーム設定(盤サイズ・成りゾーン・初期配置・駒集合)。"""

    name: str
    width: int
    height: int
    promotion_zone: int
    drops: bool
    rules: dict
    first_player: str
    pieces: dict                     # id -> PieceType
    initial_cells: list              # height x width の [owner|None, piece_id|None]

    # --- 便利メソッド -----------------------------------------------------
    def piece(self, pid: str) -> PieceType:
        return self.pieces[pid]

    def base_id(self, pid: str) -> str:
        """成駒なら元の駒 id を返す(持ち駒は必ず元駒で保持)。"""
        pt = self.pieces[pid]
        return pt.unpromote if pt.unpromote else pid

    def in_promotion_zone(self, owner: str, row: int) -> bool:
        """owner から見て row が成りゾーン(相手側 promotion_zone 段)か。"""
        if owner == "b":                       # 先手は上(row 小)が敵陣
            return row < self.promotion_zone
        return row >= self.height - self.promotion_zone

    def rule(self, key: str, default=None):
        return self.rules.get(key, default)


def load_pieces(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    pieces = {}
    for pid, spec in raw["pieces"].items():
        spec = spec or {}
        pieces[pid] = PieceType(
            id=pid,
            name=spec.get("name", pid),
            glyph=spec.get("glyph", spec.get("name", pid)[:1]),
            value=int(spec.get("value", 0)),
            hand=bool(spec.get("hand", True)),
            royal=bool(spec.get("royal", False)),
            steps=[list(v) for v in spec.get("steps", [])],
            slides=[list(v) for v in spec.get("slides", [])],
            jumps=[list(v) for v in spec.get("jumps", [])],
            promote=spec.get("promote"),
            unpromote=spec.get("unpromote"),
        )
    return pieces


def _parse_initial(rows: list, width: int, height: int) -> list:
    cells = []
    if len(rows) != height:
        raise ValueError(f"initial_board の行数 {len(rows)} が height {height} と一致しません")
    for r, row in enumerate(rows):
        tokens = row.split() if isinstance(row, str) else list(row)
        if len(tokens) != width:
            raise ValueError(
                f"{r} 行目のトークン数 {len(tokens)} が width {width} と一致しません: {row!r}")
        line = []
        for tok in tokens:
            if tok == ".":
                line.append([None, None])
            else:
                owner, pid = tok.split(":", 1)
                if owner not in ("b", "w"):
                    raise ValueError(f"不明な owner: {tok!r}")
                line.append([owner, pid])
        cells.append(line)
    return cells


def load_variant(name_or_path: str) -> VariantSpec:
    """variant 名(拡張子なし)またはパスから VariantSpec を構築する。"""
    if os.path.exists(name_or_path):
        path = name_or_path
    else:
        path = os.path.join(VARIANTS_DIR, name_or_path)
        if not path.endswith((".yaml", ".yml")):
            path += ".yaml"
    with open(path, "r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)

    pieces_file = raw.get("pieces_file", "pieces.yaml")
    pieces_path = pieces_file if os.path.isabs(pieces_file) else os.path.join(DATA_DIR, pieces_file)
    pieces = load_pieces(pieces_path)

    size = raw["board_size"]
    width, height = int(size["width"]), int(size["height"])
    cells = _parse_initial(raw["initial_board"], width, height)

    # 参照されている駒 id と、その成り先が全てカタログに存在するか検証。
    used = set()
    for line in cells:
        for owner, pid in line:
            if pid is not None:
                used.add(pid)
    for pid in list(used):
        if pid not in pieces:
            raise ValueError(f"初期配置の駒 {pid!r} が pieces.yaml に定義されていません")
        prom = pieces[pid].promote
        if prom is not None and prom not in pieces:
            raise ValueError(f"駒 {pid!r} の成り先 {prom!r} が pieces.yaml にありません")

    return VariantSpec(
        name=raw.get("name", os.path.basename(path)),
        width=width,
        height=height,
        promotion_zone=int(raw.get("promotion_zone", 0)),
        drops=bool(raw.get("drops", True)),
        rules=raw.get("rules", {}) or {},
        first_player=raw.get("first_player", "b"),
        pieces=pieces,
        initial_cells=cells,
    )


def list_variants() -> list:
    """同梱 variant 名の一覧。"""
    out = []
    if os.path.isdir(VARIANTS_DIR):
        for fn in sorted(os.listdir(VARIANTS_DIR)):
            if fn.endswith((".yaml", ".yml")):
                out.append(os.path.splitext(fn)[0])
    return out
