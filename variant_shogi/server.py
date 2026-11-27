"""Web テスト UI 用の軽量 JSON API サーバ(標準ライブラリのみ)。

依存を増やさないため http.server を使う。単一の対局状態をメモリに持つ
デバッグ用サーバ。責務は「エンジンを HTTP 越しに叩けるようにする」ことだけで、
盤・合法手・AI・棋譜のロジックは全て他モジュールに委譲する。

起動:
    python -m variant_shogi.server --variant standard_plus --port 8000
ブラウザで http://localhost:8000 を開く。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .defs import load_variant, list_variants, DATA_DIR
from .board import Position, Move, move_to_str
from .game import Game
from .movegen import in_check, legal_moves
from .ai import make_agent

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB_DIR = os.path.join(REPO_DIR, "web")
FSF_DIR = os.path.join(REPO_DIR, "fsf")

# 本FW の variant → FSF(variants.ini)の variant 名
FSF_VARIANT = {"trio": "trioshogi", "standard_plus": "coppershogi", "lab": "labshogi"}


def _engine_responds(path, timeout=3.0):
    """UCI で 'uciok' を返すか軽く起動確認(壊れたバイナリを弾く)。"""
    import subprocess
    import time
    try:
        p = subprocess.Popen([path], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, universal_newlines=True, bufsize=1)
    except Exception:
        return False
    ok = False
    try:
        p.stdin.write("uci\n"); p.stdin.flush()
        deadline = time.time() + timeout
        while time.time() < deadline:
            line = p.stdout.readline()
            if line == "":
                break
            if "uciok" in line:
                ok = True
                break
    except Exception:
        ok = False
    finally:
        try:
            p.stdin.write("quit\n"); p.stdin.flush()
            p.wait(timeout=2)
        except Exception:
            p.kill()
    return ok


def _pick_engine(patterns):
    cands = []
    for pat in patterns:
        cands += glob.glob(os.path.join(FSF_DIR, pat))
    cands = sorted(set(cands))
    exes = [c for c in cands if c.lower().endswith(".exe")]
    plain = [c for c in cands
             if not c.lower().endswith((".exe", ".ini", ".md", ".txt", ".log", ".diff"))]
    order = (exes + plain) if os.name == "nt" else (plain + exes)
    for c in order:
        if os.path.isfile(c) and _engine_responds(c):
            return c
    return None


_ENGINE_CACHE = None


def find_fsf_engine():
    """fsf/ の Fairy-Stockfish を探す。昇格対応の master ビルド(fairy-new)を優先し、
    起動しなければ従来版(fairy-stockfish*)へフォールバック。Windows は .exe 優先。
    結果はキャッシュ(毎回テスト起動しない)。"""
    global _ENGINE_CACHE
    if _ENGINE_CACHE is None:
        _ENGINE_CACHE = _pick_engine(["fairy-new*"]) or _pick_engine(["fairy-stockfish*"]) or ""
    return _ENGINE_CACHE or None


# 環境変数で上限/アイドル秒を調整可(本番の低メモリVPS向け)
CS_MAX_ENGINES = int(os.environ.get("CS_MAX_ENGINES", "8"))
CS_IDLE_SEC = int(os.environ.get("CS_IDLE_SEC", "900"))
# クライアントから来る思考時間・強さは範囲を制限する(公開サーバで極端な値を送られても負荷が跳ねないように)
CS_MOVETIME_MIN, CS_MOVETIME_MAX = 50, int(os.environ.get("CS_MOVETIME_MAX", "3000"))


def _clamp_int(v, lo, hi, default):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


class CsRegistry:
    """gid ごとに 将棋vsチェスの FsfGame を分離管理。アイドル解放＋同時エンジン上限。"""

    def __init__(self, max_engines=CS_MAX_ENGINES, idle_sec=CS_IDLE_SEC):
        self.lock = threading.Lock()
        self.games = {}          # gid -> {"cs": FsfGame, "last": ts, "lock": Lock}
        self.pending = set()     # エンジン生成中のgid（同時生成時も上限を守る）
        self.max = max_engines
        self.idle = idle_sec
        self._stop = threading.Event()
        self._reaper = threading.Thread(target=self._reap_loop, daemon=True,
                                        name="cs-idle-reaper")
        self._reaper.start()

    def _close(self, gid):
        e = self.games.pop(gid, None)
        if e:
            try:
                with e["lock"]:
                    e["cs"].close()
            except Exception:
                pass

    def _evict_idle(self, now):
        for gid in [g for g, e in self.games.items() if now - e["last"] > self.idle]:
            self._close(gid)

    def _reap_loop(self):
        """アクセスが途絶えてもアイドル対局と子エンジンを定期解放する。"""
        interval = max(5, min(60, self.idle / 2))
        while not self._stop.wait(interval):
            with self.lock:
                self._evict_idle(time.time())

    def get(self, gid):
        with self.lock:
            e = self.games.get(gid)
            if e:
                e["last"] = time.time()
            return e

    def create(self, gid, factory):
        """factory()=FsfGame を生成して gid に登録。上限超過で作れなければ None。"""
        now = time.time()
        with self.lock:
            self._evict_idle(now)
            if gid in self.pending:
                return None
            replacing = gid in self.games
            if not replacing and len(self.games) + len(self.pending) >= self.max:
                return None                           # 利用中対局は追い出さない
            self.pending.add(gid)
        try:
            cs = factory()                            # エンジン起動はロック外
        except Exception:
            with self.lock:
                self.pending.discard(gid)
            raise
        with self.lock:
            self.pending.discard(gid)
            self._close(gid)                          # 同 gid の旧対局を閉じる
            self.games[gid] = {"cs": cs, "last": time.time(), "lock": threading.Lock()}
            return self.games[gid]

    def count(self):
        with self.lock:
            return len(self.games)


CS = CsRegistry()


class Session:
    """1つの対局状態を保持(デバッグ用の単一セッション)。"""

    def __init__(self, variant: str = "trio"):
        self.lock = threading.Lock()
        self.fsf = None            # 永続 FSFAgent(1手ごとに起動し直さない)
        self.fsf_variant = None
        self.cs = None             # 将棋vsチェス(FSF駆動 FsfGame)
        self.load_variant(variant)

    def load_variant(self, variant: str):
        self.variant = variant
        self.spec = load_variant(variant)
        self.game = Game(self.spec)

    def new_game(self, variant: str | None = None):
        if variant and variant != self.variant:
            self.load_variant(variant)
        else:
            self.game = Game(self.spec)

    def get_fsf(self, engine_path, movetime, skill):
        """現 variant 用の FSFAgent を取得(なければ生成、変種変更時は作り直し)。"""
        from .fsf_bridge import FSFAgent
        if self.fsf is None or self.fsf_variant != self.variant:
            if self.fsf is not None:
                try:
                    self.fsf.close()
                except Exception:
                    pass
            vpath = os.path.join(FSF_DIR, "variants.ini")
            self.fsf = FSFAgent(engine_path, vpath, FSF_VARIANT[self.variant],
                                movetime_ms=movetime, skill_level=skill)
            self.fsf_variant = self.variant
        else:
            self.fsf.set_movetime(movetime)
            self.fsf.set_skill(skill)
        return self.fsf


def piece_catalog(spec) -> list:
    out = []
    for pid, pt in spec.pieces.items():
        out.append({
            "pid": pid, "name": pt.name, "glyph": pt.glyph, "value": pt.value,
            "royal": pt.royal, "hand": pt.hand,
            "steps": pt.steps, "slides": pt.slides, "jumps": pt.jumps,
            "promote": pt.promote, "unpromote": pt.unpromote,
        })
    return out


def state_dict(sess: Session) -> dict:
    spec = sess.spec
    game = sess.game
    board = []
    for r in range(spec.height):
        row = []
        for c in range(spec.width):
            o, pid = game.pos.board[r][c]
            if pid is None:
                row.append(None)
            else:
                pt = spec.pieces[pid]
                row.append({"owner": o, "pid": pid, "glyph": pt.glyph,
                            "promoted": pt.is_promoted, "royal": pt.royal})
        board.append(row)
    hands = {o: [{"pid": pid, "glyph": spec.pieces[pid].glyph, "count": cnt}
                 for pid, cnt in game.pos.hands[o].items()]
             for o in ("b", "w")}
    legal = [dict(m.to_dict(), str=move_to_str(m, spec)) for m in game.legal_moves()]
    res = game.result()
    return {
        "variant": spec.name,
        "variant_id": sess.variant,
        "width": spec.width,
        "height": spec.height,
        "promotion_zone": spec.promotion_zone,
        "board": board,
        "hands": hands,
        "side": game.pos.side,
        "move_count": game.pos.move_count,
        "ply": len(game.moves),
        "in_check": in_check(game.pos, game.pos.side),
        "legal": legal,
        "result": res,
        "last_move": game.moves[-1].to_dict() if game.moves else None,
        "moves_str": [move_to_str(m, spec) for m in game.moves],
    }


class Handler(BaseHTTPRequestHandler):
    session: Session = None       # set on server

    def log_message(self, *a):     # 静かに
        pass

    # --- helpers ----------------------------------------------------------
    def _send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path, ctype):
        with open(path, "rb") as fh:
            body = fh.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        # 開発中は常に最新を配信(駒画像の差し替えが即反映される)
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        n = int(self.headers.get("Content-Length", 0))
        if n == 0:
            return {}
        return json.loads(self.rfile.read(n).decode("utf-8"))

    # --- routing ----------------------------------------------------------
    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/" or path == "/play" or path == "/play.html":
            return self._send_file(os.path.join(WEB_DIR, "play.html"), "text/html; charset=utf-8")
        if path == "/play_png" or path == "/play_png.html":
            return self._send_file(os.path.join(WEB_DIR, "play_png.html"), "text/html; charset=utf-8")
        if path == "/chess" or path == "/play_chess.html":
            return self._send_file(os.path.join(WEB_DIR, "play_chess.html"), "text/html; charset=utf-8")
        if path == "/api/cs/state":
            gid = self.path.split("gid=", 1)[1].split("&")[0] if "gid=" in self.path else ""
            e = CS.get(gid) if gid else None
            return self._send_json(e["cs"].state() if e else {"error": "no game", "need_new": True})
        if path == "/health":
            return self._send_json({"status": "ok", "engine": bool(find_fsf_engine()),
                                    "cs_games": CS.count()})
        if path == "/debug" or path == "/index.html":
            return self._send_file(os.path.join(WEB_DIR, "index.html"), "text/html; charset=utf-8")
        if path.startswith("/assets/"):
            fp = os.path.normpath(os.path.join(WEB_DIR, path.lstrip("/")))
            if fp.startswith(WEB_DIR) and os.path.isfile(fp):
                ctype = "image/png" if fp.lower().endswith(".png") else "application/octet-stream"
                return self._send_file(fp, ctype)
            return self._send_json({"error": "not found"}, 404)
        if path == "/app.js":
            return self._send_file(os.path.join(WEB_DIR, "app.js"), "application/javascript; charset=utf-8")
        if path == "/style.css":
            return self._send_file(os.path.join(WEB_DIR, "style.css"), "text/css; charset=utf-8")
        if path == "/api/state":
            with self.session.lock:
                return self._send_json(state_dict(self.session))
        if path == "/api/variants":
            return self._send_json({"variants": list_variants()})
        if path == "/api/pieces":
            with self.session.lock:
                return self._send_json({"pieces": piece_catalog(self.session.spec)})
        return self._send_json({"error": "not found"}, 404)

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        data = self._read_json()
        if path.startswith("/api/cs/"):        # 公開: 将棋vsチェス(gidで分離)
            return self._handle_cs(path, data)
        sess = self.session
        try:
            with sess.lock:
                if path == "/api/new":
                    sess.new_game(data.get("variant"))
                    return self._send_json(state_dict(sess))

                if path == "/api/move":
                    return self._handle_move(sess, data)

                if path == "/api/ai":
                    return self._handle_ai(sess, data)

                if path == "/api/undo":
                    if sess.game.moves:
                        # 棋譜を1手戻す(開始局面から再構築が安全)
                        moves = sess.game.moves[:-1]
                        sess.game = Game(sess.spec)
                        for m in moves:
                            sess.game.push(m)
                    return self._send_json(state_dict(sess))

                if path == "/api/save":
                    from .record import build_record
                    rec = build_record(sess.game, sess.game.result())
                    return self._send_json(rec)

                if path == "/api/load":
                    return self._handle_load(sess, data)

        except Exception as e:  # noqa
            return self._send_json({"error": str(e)}, 400)
        return self._send_json({"error": "not found"}, 404)

    # --- 将棋 vs チェス(FSF駆動, gid でセッション分離) --------------------
    def _handle_cs(self, path, data):
        gid = (data.get("gid") or "").strip()
        if not gid:
            return self._send_json({"error": "no gid"}, 400)
        if path == "/api/cs/new":
            return self._handle_cs_new(gid, data)
        entry = CS.get(gid)
        if entry is None:                       # セッション無し/期限切れ→新規作成を促す
            return self._send_json({"error": "no game", "need_new": True})
        with entry["lock"]:
            cs = entry["cs"]
            if path == "/api/cs/move":
                return self._cs_move(cs, data)
            if path == "/api/cs/ai":
                return self._cs_ai(cs, data)
            if path == "/api/cs/undo":
                cs.undo(2)
                return self._send_json(cs.state())
            if path == "/api/cs/state":
                return self._send_json(cs.state())
        return self._send_json({"error": "not found"}, 404)

    def _handle_cs_new(self, gid, data):
        from .fsf_game import FsfGame
        fsf = find_fsf_engine()
        if not fsf:
            return self._send_json({"error": "エンジンが見つかりません"}, 500)
        human = data.get("human", "shogi")
        skill = _clamp_int(data.get("skill", 20), 0, 20, 20)
        movetime = _clamp_int(data.get("movetime", 800), CS_MOVETIME_MIN, CS_MOVETIME_MAX, 800)
        vpath = os.path.join(FSF_DIR, "chessshogi.ini")
        entry = CS.create(gid, lambda: FsfGame(
            fsf, vpath, "chessshogi", human_side=human,
            com_movetime=movetime, com_skill=skill))
        if entry is None:
            return self._send_json(
                {"error": "混雑しています。少し待って再度お試しください。", "busy": True}, 503)
        with entry["lock"]:
            cs = entry["cs"]
            st = cs.state()
            if not st["result"]["over"] and st["turn"] != human:
                cs.com_move()
                st = cs.state()
        return self._send_json(st)

    def _cs_move(self, cs, data):
        usi = data.get("usi")
        if "skill" in data:
            cs.eng.setoption("Skill Level", _clamp_int(data["skill"], 0, 20, 20)); cs.eng.isready()
        if "movetime" in data:
            cs.movetime = _clamp_int(data["movetime"], CS_MOVETIME_MIN, CS_MOVETIME_MAX, 800)
        st = cs.state()
        if st["result"]["over"]:
            return self._send_json(st)
        if usi not in {m["usi"] for m in st["legal"]}:
            return self._send_json({"error": "illegal move", **st}, 400)
        cs.push(usi)
        return self._send_json(cs.state())      # 人間手のみ即返す(取った駒を持ち駒へ即反映)

    def _cs_ai(self, cs, data):
        if "skill" in data:
            cs.eng.setoption("Skill Level", _clamp_int(data["skill"], 0, 20, 20)); cs.eng.isready()
        if "movetime" in data:
            cs.movetime = _clamp_int(data["movetime"], CS_MOVETIME_MIN, CS_MOVETIME_MAX, 800)
        st = cs.state()
        if not st["result"]["over"] and st["turn"] != cs.human:
            cs.com_move()
            st = cs.state()
        return self._send_json(st)

    # --- handlers ---------------------------------------------------------
    def _handle_move(self, sess, data):
        mv = Move.from_dict(data["move"])
        legal = sess.game.legal_moves()
        # 合法手集合との一致確認
        match = next((m for m in legal
                      if m.to_r == mv.to_r and m.to_c == mv.to_c
                      and m.from_r == mv.from_r and m.from_c == mv.from_c
                      and m.drop == mv.drop and m.promote == mv.promote), None)
        if match is None:
            return self._send_json({"error": "illegal move", **state_dict(sess)}, 400)
        sess.game.push(match)
        return self._send_json(state_dict(sess))

    def _handle_ai(self, sess, data):
        name = data.get("agent", "search")
        depth = _clamp_int(data.get("depth", 6), 1, 8, 6)
        movetime = _clamp_int(data.get("movetime", 1500), CS_MOVETIME_MIN, CS_MOVETIME_MAX, 1500)
        skill = data.get("skill")
        engine = None
        mv = None

        # FSF を相手にする(バイナリがあれば)。無ければ自作エンジンへ自動退避。
        if name == "fsf":
            fsf_path = find_fsf_engine()
            if fsf_path and sess.variant in FSF_VARIANT:
                try:
                    agent = sess.get_fsf(fsf_path, movetime,
                                         20 if skill is None else int(skill))
                    mv = agent.select_move(sess.game.pos)
                    engine = "fsf"
                except Exception as e:  # noqa
                    engine = f"search (fsf error)"
            if engine != "fsf":
                name = "search"

        if engine != "fsf":
            weights = os.path.join(DATA_DIR, f"eval_{sess.variant}.json")
            agent = make_agent("search" if name == "fsf" else name,
                               depth=depth, movetime_ms=movetime,
                               seed=data.get("seed"), weights=weights)
            mv = agent.select_move(sess.game.pos)
            engine = engine or ("fallback:" + ("search" if name == "fsf" else name))

        if mv is None:
            return self._send_json(state_dict(sess))
        sess.game.push(mv)
        st = state_dict(sess)
        st["ai_move"] = mv.to_dict()
        st["ai_move_str"] = move_to_str(mv, sess.spec)
        st["engine"] = engine
        return self._send_json(st)

    def _handle_load(self, sess, data):
        rec = data["record"]
        # variant を名前から復元(見つからなければ現行を使用)
        vid = data.get("variant") or sess.variant
        try:
            sess.load_variant(vid)
        except Exception:
            pass
        game = Game(sess.spec, Position.from_dict(sess.spec, rec["start"]))
        for md in rec.get("moves", []):
            game.push(Move.from_dict(md))
        sess.game = game
        return self._send_json(state_dict(sess))


def _lan_ip():
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return None


def serve(variant="standard_plus", port=8000, host="127.0.0.1"):
    Handler.session = Session(variant)
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"variant_shogi UI: http://127.0.0.1:{port}/chess  (将棋vsチェス)")
    if host in ("0.0.0.0", "::"):
        ip = _lan_ip()
        if ip:
            print(f"スマホ(同じWi-Fi): http://{ip}:{port}/chess")
        print("※ 初回はWindowsファイアウォールの許可(プライベート)が必要な場合あり")
    else:
        print(f"スマホ表示は  --host 0.0.0.0  を付けて起動してください")
    print("Ctrl-C で停止")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")


def main(argv=None):
    ap = argparse.ArgumentParser(description="特殊駒将棋 Web UI サーバ")
    ap.add_argument("--variant", default="trio")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args(argv)
    serve(args.variant, args.port, args.host)


if __name__ == "__main__":
    main()
