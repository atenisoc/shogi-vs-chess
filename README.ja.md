# 将棋 vs チェス（Shogi vs Chess）

[English](README.md) | **日本語**

> 将棋軍とチェス軍が1つの盤で戦う。両軍とも取った駒を打てる。遊べるブラウザゲームと、変則将棋を設計・計測するための小さな Python フレームワーク。

![将棋 vs チェス](docs/images/header.jpg)

[![CI](https://github.com/atenisoc/shogi-vs-chess/actions/workflows/ci.yml/badge.svg)](https://github.com/atenisoc/shogi-vs-chess/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/Python-3.9%2B-3776ab)
![Engine](https://img.shields.io/badge/engine-Fairy--Stockfish%20(GPLv3%2C%20not%20bundled)-lightgrey)

**▶ ブラウザで遊ぶ: <https://kayaigoing.org/shogi-chess/>**（無料・登録不要）

## ゲーム

<img src="docs/images/screenshot.jpg" width="320" align="right" alt="初期配置">

- **盤** 9筋×8段。下が将棋（先手）、上がチェス、間に空き3段。
- **将棋軍** 香・桂・銀・金・玉・角・飛・歩9枚の通常の一式。敵陣3段で通常どおり成れる。
- **チェス軍** 最下段にルーク・ナイト・ビショップ・クイーン・キング・ビショップ・ナイト・ルーク（1筋空き）、ポーン**9枚**。キャスリングあり、ポーンは最終段でクイーンに昇格。
- **両軍とも持ち駒あり。** 取った駒は**その駒のまま**持ち駒になる（将棋がチェスのビショップを取ると「ビショップ」を持つ。角にはならず、成れない）。二歩は禁止。
- **バランス調整**: 将棋側は最初から角と歩を持ち駒にしている。エンジン同士の自己対戦でほぼ五分（[ベンチマーク](#ベンチマーク)）。
- 相手の玉・キングを詰ませたら勝ち。

ルールは [Fairy-Stockfish](https://github.com/fairy-stockfish/Fairy-Stockfish) の30行ほどの設定ファイル [`fsf/chessshogi.ini`](fsf/chessshogi.ini) で定義しています。このファイルを書き換えれば別のゲームになります。

<br clear="right">

## このリポジトリの中身

```mermaid
flowchart LR
  B["ブラウザ<br/>web/play_chess.html"] -- "JSON /api/cs/*" --> S["variant_shogi/server.py<br/>(Python標準ライブラリのHTTP)"]
  S --> G["fsf_game.py<br/>1対局につき1エンジン"]
  G -- UCI --> E["Fairy-Stockfish<br/>(別プログラム・GPLv3)<br/>+ fsf/chessshogi.ini"]
  subgraph R["variant_shogi 研究基盤（純Python）"]
    D["data/pieces.yaml<br/>data/variants/*.yaml"] --> M["board・movegen・rules"]
    M --> A["AI: random / material / alpha-beta / search / learned"]
    A --> P["selfplay・stats・analyze・learn"]
  end
```

| 部分 | 役割 |
|---|---|
| **ゲーム本体**（`web/`、`variant_shogi/server.py`、`fsf_game.py`、`fsf_bridge.py`） | ページを配信し、対局ごとに Fairy-Stockfish を1プロセス起動。合法手・勝敗・COMの指し手はエンジンが決める。同時対局可、放置された対局は回収（`CS_MAX_ENGINES`、`CS_IDLE_SEC`）。 |
| **変則将棋ラボ**（`variant_shogi/` のその他、`data/`） | Python だけで動く変則将棋エンジン。駒はデータ（`data/pieces.yaml`: 1歩・走り・跳び・成り・価値）、変種もデータ（`data/variants/*.yaml`: 盤・初期配置・持ち駒・ルール）。複数のAI、自己対局、統計、駒価値の分析、ロジスティック回帰による評価関数の学習つき。Fairy-Stockfish へ移す前の変種設計に使ったもの。 |
| **バランス計測**（`scripts/cs_selfplay.py`） | 将棋vsチェスのルールでエンジン同士を対戦させ、序盤ランダム化・勝率の95%区間・CSV出力。`--ini` に書き換えたルールを渡せば、ルール変更の効果を測れる。 |

## すぐ動かす

必要なもの: Python 3.9以上、`pip install -r requirements.txt`（PyYAMLのみ）、Fairy-Stockfish（下記）。

```bash
git clone https://github.com/atenisoc/shogi-vs-chess.git
cd shogi-vs-chess
pip install -r requirements.txt
bash scripts/get_engine.sh                    # Fairy-Stockfish をビルドして fsf/fairy-new に置く（約30秒）
python -m variant_shogi.server --variant standard_plus --port 8000
# http://localhost:8000/chess を開く
```

Windows は [`scripts/get_engine.ps1`](scripts/get_engine.ps1) を参照（WSL・MSYS2・Releases の配布バイナリのいずれか）。

### エンジンについて

Fairy-Stockfish は GPLv3 の別プログラムで、このリポジトリには**含めていません**。ゲームとはテキストの UCI プロトコルでやり取りするだけなので、このリポジトリのコードは単独で MIT です。`scripts/get_engine.sh` は公開サイトと同じ無改変のソース（commit [`fb78cb5`](https://github.com/fairy-stockfish/Fairy-Stockfish/commit/fb78cb561aa01708338e35b3dc3b65a42149a3c4)）を取得し、`largeboards=yes` でビルドします。チェスのポーン昇格（`promotionPawnTypesBlack`）は最新のタグ版には入っていないため、master 版が必要です。

## ベンチマーク

エンジン同士・最強設定・1手50ms・序盤4手ランダム（`python scripts/cs_selfplay.py --games 60 --movetime 50 --seed 7`）:

| 局数 | 将棋（先手）勝ち | チェス勝ち | 引分 | 将棋勝率の95%区間 | 平均手数 | 終局 |
|---:|---:|---:|---:|---|---:|---|
| 60 | 27（45.0%） | 33（55.0%） | 0 | 33.1〜57.5% | 106.5 | 詰み 60 |

Linux x64、Python 3.13、`scripts/get_engine.sh` でビルドした Fairy-Stockfish。60局で384秒。

この局数では区間が広く、言えるのは「どちらかが明らかに有利ではない」ところまでです。将棋側の初期持ち駒（角＋歩）を決めたときの調整記録は `fsf/chessshogi.ini` の冒頭にあります（1手60msで計測）。

## ルールを変えて試す

```bash
cp fsf/chessshogi.ini /tmp/mine.ini
# 例: 将棋の初期持ち駒を変える  startFen = ... [BP] → [P]
python scripts/cs_selfplay.py --ini /tmp/mine.ini --games 200 --movetime 50 --out mine.csv
python scripts/cs_selfplay.py --games 200 --movetime 50 --out base.csv
```

seed が同じなら序盤のランダム手順も同じなので、2回の結果の違いはルールの違いだけです。測る価値がありそうな案: 初期持ち駒、チェスのキャスリング廃止、ポーンの昇格先を選択制に、9×9盤で空き4段、取ったチェス駒の打ち制限。

新しい駒や盤の形を試すなら、Python のラボのほうが手早く回せます。

```bash
python -m variant_shogi.selfplay --variant trio --games 20 --a search --b material
python -m variant_shogi.analyze --help
python -m variant_shogi.learn --help
```

## テスト

```bash
python tests/test_basic.py      # または python -m pytest -q
```

純Pythonのテストは常に実行。`fsf/` にエンジンがあればゲームサーバのテストも実行します。

## ドキュメント

- [docs/architecture.md](docs/architecture.md) — 構成・リクエストの流れ・エンジンの扱い・運用メモ
- [AGENTS.md](AGENTS.md) — AI コーディング支援向けの1ページ地図
- [CONTRIBUTING.md](CONTRIBUTING.md)

## ライセンス

- コード・`fsf/chessshogi.ini`・`data/`: [MIT](LICENSE)
- `web/assets/` の駒画像とOGP画像: このプロジェクトのために作者が作成、[CC BY 4.0](LICENSE)
- Fairy-Stockfish: GPLv3。このリポジトリには含まない（[ライセンス](https://github.com/fairy-stockfish/Fairy-Stockfish/blob/master/Copying.txt)）

姉妹プロジェクト: [Werewolf Strategy Engine](https://github.com/atenisoc/werewolf-strategy-engine)。ほかのゲーム: <https://kayaigoing.org/>
