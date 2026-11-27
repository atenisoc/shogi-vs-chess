"""将棋 vs チェス を Fairy-Stockfish を正本(ルール・合法手・勝敗)として進めるゲーム。

自作エンジンはチェスのルール(キャスリング/チェスのポーン/成り)を扱えないため、
FSF に一任する。サーバは FSF に対して:
  - `go perft 1`     … 現局面の合法手一覧(ハイライト/検証用)
  - `d` の Fen 行     … 盤面(描画用)
  - `go movetime`    … COM(既定=チェス側)の着手
を問い合わせ、指し手は FSF の座標表記(例 h2c2 / P@e4 / e8q)で受け渡す。
"""
from __future__ import annotations

from .fsf_bridge import UCIEngine

# 将棋駒(大文字=将棋側)の表示グリフ
SHOGI_GLYPH = {
    "P": "歩", "L": "香", "N": "桂", "S": "銀", "G": "金", "K": "玉", "R": "飛", "B": "角",
    "+P": "と", "+L": "杏", "+N": "圭", "+S": "全", "+B": "馬", "+R": "竜",
}
# チェス駒の画像サフィックス(/assets/chess/)。h=ビショップ, u=ルーク は将棋の角/飛とは別駒。
# 色は所有者で切替: チェス軍=シルバー(w*), 将棋が取って打った駒=ゴールド(g*)。
# チェス駒は向きが無いため、色で持ち主を区別する。
CHESS_SUFFIX = {"k": "K", "q": "Q", "e": "N", "c": "P", "h": "B", "u": "R"}


def _chess_img(lower, owner):
    return ("g" if owner == "shogi" else "w") + CHESS_SUFFIX[lower]
# 将棋駒の画像キー(shogi-ghost の駒, /assets/images/)。成り駒の一部(杏圭全)は
# 画像が無いため未収載 → その場合はグリフにフォールバック。
SHOGI_IMG = {
    "P": "b-p", "L": "b-l", "N": "b-n", "S": "b-s", "G": "b-g",
    "K": "b-k", "R": "b-r", "B": "b-b",
    "+P": "b-+p", "+R": "b-+r", "+B": "b-+b",
}


def _parse_sq(tok, height=8):
    """FSF 座標 'e3' → (row, col)。file=英字a..i, rank=1..8(下から)。"""
    c = ord(tok[0]) - ord("a")
    rank = int(tok[1:])
    return height - rank, c


def parse_move(usi, height=8):
    """FSF の指し手文字列を {usi, from, to, drop, promote} に。"""
    if "@" in usi:                                   # 打ち  例 P@e4
        letter, sq = usi.split("@")
        return {"usi": usi, "from": None, "to": list(_parse_sq(sq, height)),
                "drop": letter, "promote": False}
    frm = list(_parse_sq(usi[0:2], height))
    to = list(_parse_sq(usi[2:4], height))
    rest = usi[4:]
    return {"usi": usi, "from": frm, "to": to, "drop": None, "promote": rest != ""}


def cell_info(letter):
    """盤上の1文字(大文字=将棋側/小文字=チェス側, +=成り)を描画情報に。"""
    promoted = letter.startswith("+")
    base = letter[1:] if promoted else letter
    lower = base.lower()
    owner = "shogi" if base.isupper() else "chess"

    if lower in ("q", "e", "c", "h", "u"):           # チェス固有駒 → 色は所有者で切替
        return {"owner": owner, "kind": "chess", "img": _chess_img(lower, owner),
                "glyph": None, "rotate": False, "letter": letter}
    if lower == "k":                                 # 玉/King のみ共有 → 所有者で切替
        if owner == "chess":
            return {"owner": owner, "kind": "chess", "img": _chess_img("k", owner),
                    "glyph": None, "rotate": False, "letter": letter}
        return {"owner": owner, "kind": "shogi", "img": SHOGI_IMG.get("K"),
                "glyph": SHOGI_GLYPH.get("K"), "rotate": False, "letter": letter}
    # 将棋の駒(歩香桂銀金飛角+成り)→ 常に将棋画像。チェス側が持てば反転。
    key = ("+" + base.upper()) if promoted else base.upper()
    return {"owner": owner, "kind": "shogi", "img": SHOGI_IMG.get(key),
            "glyph": SHOGI_GLYPH.get(key, base), "rotate": (owner == "chess"),
            "letter": letter}


class FsfGame:
    def __init__(self, engine_path, variant_path, variant_name="chessshogi",
                 human_side="shogi", com_movetime=800, com_skill=20, height=8, width=9,
                 hash_mb=None, threads=1):
        self.eng = UCIEngine(engine_path)
        self.eng.uci()
        self.eng.load_variant(variant_path, variant_name)
        self.height, self.width = height, width
        self.human = human_side                      # "shogi" or "chess"
        self.movetime = com_movetime
        self.skill = com_skill
        # 低メモリVPS向けにエンジンのHash/Threadsを抑える(同時対局時のメモリ暴発を防ぐ)。
        import os as _os
        if hash_mb is None:
            hash_mb = int(_os.environ.get("CS_HASH_MB", "16"))
        try:
            self.eng.setoption("Hash", int(hash_mb))
            self.eng.setoption("Threads", int(threads))
            self.eng.isready()
        except Exception:
            pass
        if com_skill is not None:
            self.eng.setoption("Skill Level", int(com_skill))
            self.eng.isready()
        self.moves = []                              # FSF 指し手文字列の履歴

    # --- FSF 問い合わせ ---------------------------------------------------
    def _position_cmd(self):
        cmd = "position startpos"
        if self.moves:
            cmd += " moves " + " ".join(self.moves)
        return cmd

    def _fen(self):
        # `d` は Fen の後に Sfen/Key/Checkers... を出す。これらが次コマンドの
        # 読み取りに混入すると "Key" 等が偽の指し手として拾われるため、
        # isready/readyok まで読み切って完全に排出する。
        self.eng.send(self._position_cmd())
        self.eng.send("d")
        self.eng.send("isready")
        fen = None
        for ln in self.eng.wait_for("readyok"):
            if ln.strip().startswith("Fen:"):
                fen = ln.split("Fen:", 1)[1].strip()
        return fen

    def legal(self):
        self.eng.send(self._position_cmd())
        self.eng.send("go perft 1")
        lines = self.eng.wait_for("Nodes searched")
        out = []
        for ln in lines:
            ln = ln.strip()
            if ":" in ln and not ln.startswith(("info", "Nodes")):
                mv = ln.split(":", 1)[0].strip()
                if mv and mv[0].isalpha() or (mv and mv[0].isupper()):
                    try:
                        out.append(parse_move(mv, self.height))
                    except Exception:
                        pass
        return out

    # --- 状態 -------------------------------------------------------------
    def _side_to_move(self, fen):
        # FSF Fen: 将棋側(大文字)手番='w'。人間/COM は human_side で判定。
        parts = fen.split(" ")
        side_char = parts[1] if len(parts) > 1 else "w"
        return "shogi" if side_char == "w" else "chess"

    def board_and_pocket(self, fen):
        bp = fen.split(" ")[0]
        if "[" in bp:
            bstr, pocket = bp.split("[", 1)
            pocket = pocket.rstrip("]")
        else:
            bstr, pocket = bp, ""
        board = []
        for row in bstr.split("/"):
            cells, i = [], 0
            while i < len(row):
                ch = row[i]
                if ch.isdigit():
                    cells += [None] * int(ch); i += 1
                elif ch == "+":
                    cells.append("+" + row[i + 1]); i += 2
                else:
                    cells.append(ch); i += 1
            while len(cells) < self.width:
                cells.append(None)
            board.append(cells)
        return board, pocket

    def state(self):
        fen = self._fen()
        raw, pocket = self.board_and_pocket(fen)
        board = [[cell_info(x) if x else None for x in row] for row in raw]
        turn = self._side_to_move(fen)
        legal = self.legal()
        over = (len(legal) == 0)
        winner = None
        if over:
            winner = "chess" if turn == "shogi" else "shogi"   # 手番側に手なし=負け
        # 持ち駒
        hands = {"shogi": {}, "chess": {}}
        for ch in pocket:
            if ch in ("-", ""):
                continue
            side = "shogi" if ch.isupper() else "chess"
            hands[side][ch] = hands[side].get(ch, 0) + 1
        # 持ち駒も cell_info で描画情報化(クロス軍=取った相手駒も正しい画像に)
        def _hand_entry(k, v):
            info = cell_info(k)
            return {"letter": k, "count": v, "kind": info["kind"],
                    "img": info["img"], "glyph": info["glyph"]}
        hand_list = {s: [_hand_entry(k, v) for k, v in hands[s].items()]
                     for s in ("shogi", "chess")}
        last = parse_move(self.moves[-1], self.height) if self.moves else None
        return {
            "variant": "chessshogi", "width": self.width, "height": self.height,
            "board": board, "hands": hand_list, "turn": turn, "human": self.human,
            "legal": legal, "ply": len(self.moves),
            "result": {"over": over, "winner": winner,
                       "reason": ("checkmate" if over else None)},
            "last": ({"from": last["from"], "to": last["to"]} if last else None),
        }

    # --- 進行 -------------------------------------------------------------
    def push(self, usi):
        self.moves.append(usi)

    def com_move(self):
        self.eng.send(self._position_cmd())
        best = self.eng.bestmove(sfen=None, moves=self.moves, movetime_ms=self.movetime)
        if not best or best in ("(none)", "0000"):
            return None
        self.moves.append(best)
        return best

    def undo(self, n=1):
        self.moves = self.moves[:-n] if n <= len(self.moves) else []

    def close(self):
        self.eng.quit()
