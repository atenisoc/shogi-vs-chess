"""公開リポジトリ用に、公開してよいファイルだけを書き出す(allowlist)。

    python scripts/export_public.py ../150_shogi-vs-chess

エンジン(engine/, fsf/ のバイナリ)と内部メモ(docs/PROVENANCE.ja.md 等)は含めない。
既存の書き出し先は .git だけ残して作り直す。
"""
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INCLUDE = [
    "README.md", "README.ja.md", "AGENTS.md", "LICENSE", "CONTRIBUTING.md", "CHANGELOG.md",
    ".gitignore", ".github", "requirements.txt", "data", "fsf/chessshogi.ini", "variant_shogi", "web",
    "tests", "scripts/cs_selfplay.py", "scripts/get_engine.sh", "scripts/get_engine.ps1",
    "scripts/export_public.py", "docs/architecture.md", "docs/images",
]
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc")


def main():
    dst = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "..", "150_shogi-vs-chess"))
    if os.path.isdir(dst):
        for e in os.listdir(dst):
            if e != ".git":
                p = os.path.join(dst, e)
                shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
    os.makedirs(dst, exist_ok=True)
    n = 0
    for rel in INCLUDE:
        src = os.path.join(ROOT, rel)
        out = os.path.join(dst, rel)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        if os.path.isdir(src):
            shutil.copytree(src, out, ignore=SKIP)
            n += sum(len(f) for _, _, f in os.walk(out))
        elif os.path.isfile(src):
            shutil.copy2(src, out)
            n += 1
        else:
            print("skip (missing):", rel)
    print(f"exported {n} files to {dst}")


if __name__ == "__main__":
    main()
