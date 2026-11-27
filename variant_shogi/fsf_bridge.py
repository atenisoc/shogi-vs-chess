"""Fairy-Stockfish (FSF) 連携ブリッジ.

このクラウド環境は GitHub/PyPI への外向き通信が塞がれており FSF をビルドできない
ため、ここでは「お手元の(ネットの通る)環境でビルドした FSF バイナリ」を
UCI プロトコルで叩くための最小ドライバを提供する。

  - UCIEngine      : FSF(UCI エンジン)を subprocess で起動し bestmove を得る
  - position_to_sfen / move_to_fsf / move_from_fsf : 盤面・指し手の相互変換
  - FSFAgent       : 上記を使い、本フレームワークの Agent として FSF を差し込む
                     (強い対戦相手 兼 高速な自己対局教師)

UCI プロトコル層は末尾の _selftest_mock() で擬似エンジン相手に検証済み。
座標/SFEN の綴りは USI 準拠で書いてあるが、実際の FSF ビルドで最終確認を推奨。
使い方の全手順はリポジトリの README.md「エンジンについて」を参照。
"""
from __future__ import annotations

import subprocess
import threading
import queue

from .board import Position, Move

# 本フレームワークの駒 id → FSF の1文字。standard_plus(coppershogi)/ lab(labshogi)共通。
#   n = 八方桂(chess knight), m = 猛豹, t = 盲虎, c = 銅, q = クイーン
PID_TO_FSF = {
    "K": "k", "R": "r", "B": "b", "G": "g", "S": "s", "L": "l", "P": "p",
    "Cu": "c", "Q": "q", "KN": "n", "ML": "m", "BT": "t",
    "+R": "+r", "+B": "+b", "+S": "+s", "+L": "+l", "+P": "+p",
    "+Cu": "+c", "+KN": "+n", "+ML": "+m", "+BT": "+t",
}
FSF_TO_PID = {v: k for k, v in PID_TO_FSF.items()}


class UCIEngine:
    """UCI エンジン(Fairy-Stockfish)を起動して bestmove を得る最小ドライバ。"""

    def __init__(self, path):
        argv = path if isinstance(path, (list, tuple)) else [path]
        self.proc = subprocess.Popen(
            list(argv), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, bufsize=1)
        self.q: "queue.Queue[str]" = queue.Queue()
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()

    def _read_loop(self):
        for line in self.proc.stdout:
            self.q.put(line.rstrip("\n"))

    def send(self, cmd: str):
        assert self.proc.stdin is not None
        self.proc.stdin.write(cmd + "\n")
        self.proc.stdin.flush()

    def wait_for(self, token: str, timeout: float = 10.0) -> list:
        """token で始まる行が来るまで読み、受け取った全行を返す。"""
        lines = []
        while True:
            line = self.q.get(timeout=timeout)
            lines.append(line)
            if line.split(" ", 1)[0] == token or line.startswith(token):
                return lines

    # --- 初期化 -----------------------------------------------------------
    def uci(self):
        self.send("uci")
        self.wait_for("uciok")

    def isready(self):
        self.send("isready")
        self.wait_for("readyok")

    def setoption(self, name: str, value):
        self.send(f"setoption name {name} value {value}")

    def load_variant(self, variant_path: str, variant_name: str):
        self.setoption("VariantPath", variant_path)
        self.setoption("UCI_Variant", variant_name)
        self.isready()

    # --- 探索 -------------------------------------------------------------
    def bestmove(self, sfen: str = None, moves=None, movetime_ms: int = 1000) -> str:
        if sfen:
            pos = f"position fen {sfen}"
        else:
            pos = "position startpos"
        if moves:
            pos += " moves " + " ".join(moves)
        self.send(pos)
        self.send(f"go movetime {movetime_ms}")
        lines = self.wait_for("bestmove")
        for line in reversed(lines):
            if line.startswith("bestmove"):
                return line.split()[1]
        return None

    def quit(self):
        try:
            self.send("quit")
            self.proc.wait(timeout=3)
        except Exception:
            self.proc.kill()


# --- 盤面・指し手の変換 ----------------------------------------------------
# FSF の座標系は chess 式: ファイル=英字 a..i(左→右)、ランク=数字 1..9(下→上)。
# 例) 盤内部 (r=0=上端, c=0=左端) に対し file=chr('a'+c), rank=height-r。
#     実機の bestmove(h1g2 等)で確認済み。
def _sq(spec, r, c):
    return f"{chr(ord('a') + c)}{spec.height - r}"


def move_to_fsf(mv: Move, spec) -> str:
    if mv.is_drop:
        return f"{PID_TO_FSF.get(mv.drop, mv.drop).upper()}@{_sq(spec, mv.to_r, mv.to_c)}"
    s = f"{_sq(spec, mv.from_r, mv.from_c)}{_sq(spec, mv.to_r, mv.to_c)}"
    return s + ("+" if mv.promote else "")


def _parse_sq(spec, tok):
    c = ord(tok[0]) - ord("a")           # a..i → 0..8
    rank = int(tok[1:])                  # 1..9
    return spec.height - rank, c


def move_from_fsf(s: str, spec, pos: Position) -> Move:
    if "@" in s:                      # 打つ手  例: P@5e
        letter, sq = s.split("@")
        r, c = _parse_sq(spec, sq)
        return Move(r, c, drop=FSF_TO_PID.get(letter.lower(), letter))
    promote = s.endswith("+")
    s = s.rstrip("+")
    fr, fc = _parse_sq(spec, s[0:2])
    tr, tc = _parse_sq(spec, s[2:4])
    return Move(tr, tc, fr, fc, promote=promote)


def position_to_sfen(pos: Position) -> str:
    """本フレームワークの Position を FSF(SFEN 風)文字列へ。standard_plus 用。"""
    rows = []
    for r in range(pos.height):
        run = 0
        cells = []
        for c in range(pos.width):
            owner, pid = pos.board[r][c]
            if pid is None:
                run += 1
                continue
            if run:
                cells.append(str(run))
                run = 0
            ch = PID_TO_FSF.get(pid, pid)
            cells.append(ch.upper() if owner == "b" else ch.lower())
        if run:
            cells.append(str(run))
        rows.append("".join(cells))
    board = "/".join(rows)
    # 持ち駒
    hand = ""
    for owner in ("b", "w"):
        for pid, cnt in pos.hands[owner].items():
            ch = PID_TO_FSF.get(pid, pid)
            ch = ch.upper() if owner == "b" else ch.lower()
            hand += (str(cnt) if cnt > 1 else "") + ch
    hand = hand or "-"
    # FSF(shogi テンプレート)は先手側の手番を 'w' で表す(標準 SFEN の 'b' とは逆)。
    # 実機の info string(startpos ... w 0 1)で確認済み。
    fsf_side = "w" if pos.side == "b" else "b"
    return f"{board}[{hand}] {fsf_side} 0 1"


class FSFAgent:
    """FSF を本フレームワークの Agent として使う(select_move 互換)。

    毎手 SFEN を渡して go movetime で bestmove を得る。座標/SFEN の綴りは
    お手元の FSF ビルドで一度確認してください(下記 README 参照)。
    """

    name = "fsf"

    def __init__(self, engine_path: str, variant_path: str,
                 variant_name: str = "coppershogi", movetime_ms: int = 1000,
                 skill_level=None, **_):
        self.eng = UCIEngine(engine_path)
        self.eng.uci()
        self.eng.load_variant(variant_path, variant_name)
        self.variant_name = variant_name
        self.movetime = int(movetime_ms)
        self.skill = None
        if skill_level is not None:
            self.set_skill(skill_level)

    def set_skill(self, level):
        """FSF の Skill Level(-20〜20、小さいほど弱い)を設定。"""
        level = int(level)
        if level != self.skill:
            self.eng.setoption("Skill Level", level)
            self.eng.isready()
            self.skill = level

    def set_movetime(self, ms):
        self.movetime = int(ms)

    def select_move(self, pos: Position):
        sfen = position_to_sfen(pos)
        best = self.eng.bestmove(sfen=sfen, movetime_ms=self.movetime)
        if not best or best in ("(none)", "0000"):
            return None
        return move_from_fsf(best, pos.spec, pos)

    def close(self):
        self.eng.quit()


# --- プロトコル層の自己検証(擬似 UCI エンジン相手) ------------------------
def _selftest_mock():
    """FSF が無くても UCI ドライバの往復が正しいか確認する(擬似エンジン)。"""
    import sys
    import os
    import tempfile
    import textwrap
    mock = textwrap.dedent('''
        import sys
        for line in sys.stdin:
            line = line.strip()
            if line == "uci":
                print("id name mockfsf"); print("uciok")
            elif line == "isready":
                print("readyok")
            elif line.startswith("go"):
                print("info depth 1 score cp 0"); print("bestmove 7g7f")
            elif line == "quit":
                break
            sys.stdout.flush()
    ''')
    fd, path = tempfile.mkstemp(suffix=".py")
    os.write(fd, mock.encode())
    os.close(fd)
    eng = UCIEngine([sys.executable, path])
    try:
        eng.uci()
        eng.isready()
        eng.setoption("VariantPath", "dummy.ini")   # 受理して落ちないこと
        bm = eng.bestmove(sfen=None, movetime_ms=10)
    finally:
        eng.quit()
        os.unlink(path)
    assert bm == "7g7f", bm
    return True


if __name__ == "__main__":
    print("UCI protocol self-test:", "OK" if _selftest_mock() else "FAIL")
