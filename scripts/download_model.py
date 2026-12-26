#!/usr/bin/env python3
"""下载本地开源嵌入模型 BAAI/bge-small-zh-v1.5 的 ONNX 量化版本。

用法:
    python scripts/download_model.py            # 使用 hf-mirror.com 镜像
    python scripts/download_model.py --official # 使用 huggingface.co（需可访问）

模型从 Xenova/bge-small-zh-v1.5（BAAI/bge-small-zh-v1.5 的 ONNX 转换版）下载，
包含 onnx/model_quantized.onnx 与 vocab.txt。模型许可证：MIT。
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "models" / "bge-small-zh-v1.5"
REPO = "Xenova/bge-small-zh-v1.5"
FILES = [
    "onnx/model_quantized.onnx",
    "vocab.txt",
    "tokenizer_config.json",
    "config.json",
]
MIRRORS = {
    "mirror": "https://hf-mirror.com",
    "official": "https://huggingface.co",
}


def download(url: str, target: Path, retries: int = 3) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.stat().st_size > 0:
        print(f"[skip] {target.name} ({target.stat().st_size / 1e6:.1f} MB)")
        return
    tmp = target.with_suffix(target.suffix + ".part")
    for attempt in range(1, retries + 1):
        try:
            with requests.get(url, stream=True, timeout=(20, 120)) as r:
                r.raise_for_status()
                total = int(r.headers.get("content-length") or 0)
                done = 0
                with open(tmp, "wb") as f:
                    for chunk in r.iter_content(chunk_size=1 << 20):
                        if chunk:
                            f.write(chunk)
                            done += len(chunk)
                tmp.replace(target)
                print(f"[ok] {target.name}  {done / 1e6:.1f} MB" + (f" / {total / 1e6:.1f} MB" if total else ""))
                return
        except Exception as exc:  # noqa: BLE001
            print(f"[retry {attempt}/{retries}] {url}: {exc}")
            time.sleep(2 * attempt)
    raise SystemExit(f"下载失败：{url}\n请检查网络，或手动从 {MIRRORS['mirror']}/{REPO} 下载到 {DEST}")


def main() -> None:
    parser = argparse.ArgumentParser(description="下载 BGE 中文嵌入模型（ONNX 量化版）")
    parser.add_argument("--official", action="store_true", help="使用 huggingface.co 官方源")
    args = parser.parse_args()
    base = MIRRORS["official" if args.official else "mirror"]
    print(f"模型仓库: {REPO}  源: {base}")
    for rel in FILES:
        download(f"{base}/{REPO}/resolve/main/{rel}", DEST / rel)
    print(f"\n完成，模型目录: {DEST}")
    print("提示：模型文件受 .gitignore 忽略；开源仓库提交时请在 Release 中提供下载或运行本脚本。")


if __name__ == "__main__":
    sys.exit(main())
