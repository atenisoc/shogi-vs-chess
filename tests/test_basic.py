"""最小限のテスト。エンジン(Fairy-Stockfish)が無い環境ではエンジンを使うテストをスキップする。

    python -m pytest -q        (pytest がある場合)
    python tests/test_basic.py  (標準ライブラリだけで実行)
"""
from __future__ import annotations

import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from variant_shogi import load_variant  # noqa: E402
from variant_shogi.fsf_bridge import _selftest_mock  # noqa: E402
from variant_shogi.server import _clamp_int, find_fsf_engine  # noqa: E402

ENGINE = find_fsf_engine()


class PureTests(unittest.TestCase):
    def test_variants_load(self):
        for v in ("standard", "standard_plus", "trio", "lab"):
            spec = load_variant(v)
            self.assertTrue(spec.width > 0 and spec.height > 0, v)

    def test_uci_protocol_mock(self):
        self.assertTrue(_selftest_mock())

    def test_clamp(self):
        self.assertEqual(_clamp_int(999999, 50, 3000, 800), 3000)
        self.assertEqual(_clamp_int(-5, 0, 20, 20), 0)
        self.assertEqual(_clamp_int("x", 0, 20, 20), 20)

    def test_start_fen_gives_chess_castling_rights(self):
        # 説明文どおりチェス側がキャスリングできるよう、初期配置でチェス側(黒)に左右の権利を付ける。
        ini = os.path.join(ROOT, "fsf", "chessshogi.ini")
        with open(ini, encoding="utf-8") as f:
            start = [ln for ln in f if ln.startswith("startFen")]
        self.assertEqual(len(start), 1)
        self.assertTrue(start[0].rstrip().endswith(" w kq - 0 1"), start[0])

    def test_python_selfplay_runs(self):
        from variant_shogi.ai import make_agent
        from variant_shogi.stats import play_one
        spec = load_variant("standard")
        res = play_one(spec, make_agent("random", seed=1), make_agent("random", seed=2), max_plies=40)
        self.assertIsNotNone(res)


@unittest.skipUnless(ENGINE, "Fairy-Stockfish が見つからないためスキップ")
class EngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from http.server import ThreadingHTTPServer
        from variant_shogi.server import Handler, Session
        Handler.session = Session("standard_plus")
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def post(self, path, body):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            return json.loads(urllib.request.urlopen(req, timeout=30).read())
        except urllib.error.HTTPError as e:
            return {"_code": e.code, **json.loads(e.read())}

    def test_game_flow(self):
        st = self.post("/api/cs/new", {"gid": "t", "human": "shogi", "movetime": 50})
        self.assertEqual(st["variant"], "chessshogi")
        self.assertEqual((st["width"], st["height"]), (9, 8))
        self.assertEqual(st["turn"], "shogi")
        self.assertTrue(st["legal"])
        st = self.post("/api/cs/move", {"gid": "t", "usi": st["legal"][0]["usi"]})
        self.assertEqual(st["turn"], "chess")
        st = self.post("/api/cs/ai", {"gid": "t", "movetime": 50})
        self.assertEqual(st["turn"], "shogi")
        self.assertEqual(st["ply"], 2)

    def test_illegal_move_rejected(self):
        self.post("/api/cs/new", {"gid": "i", "human": "shogi", "movetime": 50})
        r = self.post("/api/cs/move", {"gid": "i", "usi": "z9z9"})
        self.assertEqual(r.get("_code"), 400)

    def test_chess_side_can_castle_kingside(self):
        # 回帰テスト: startFen に castling 権が無く e8g8 が合法手に出なかった不具合。
        self.post("/api/cs/new", {"gid": "castle", "human": "shogi", "movetime": 50})
        st = None
        for mv in ["a3a4", "h8g6", "a4a5", "h7h6", "b3b4", "g8h7", "b4b5"]:
            st = self.post("/api/cs/move", {"gid": "castle", "usi": mv})
            self.assertNotIn("_code", st, mv)
        self.assertEqual(st["turn"], "chess")
        self.assertIn("e8g8", {m["usi"] for m in st["legal"]})
        st = self.post("/api/cs/move", {"gid": "castle", "usi": "e8g8"})
        top = st["board"][0]                       # row0 = 8段目
        self.assertIsNone(top[4])                  # e8 は空
        self.assertEqual(top[6]["letter"], "k")    # キングは g8
        self.assertEqual(top[5]["letter"], "u")    # ルークは f8
        self.assertIsNone(top[8])                  # i8 は空

    def test_com_moves_first_when_human_is_chess(self):
        st = self.post("/api/cs/new", {"gid": "c", "human": "chess", "movetime": 50})
        self.assertEqual(st["turn"], "chess")
        self.assertEqual(st["ply"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
