# -*- coding: utf-8 -*-
"""文本向量嵌入：本地 BGE ONNX 模型 + 可复现的字符 n-gram 回退。

默认 auto：
  1. models/bge-small-zh-v1.5/onnx/model_quantized.onnx 存在且 onnxruntime 可用 -> BGE
  2. 否则使用内置 HashingEmbedder（字符 1/2/3-gram 哈希，768 维，blake2b 确定性）

可用环境变量 HUNAN_EMBED_BACKEND=auto|bge|hash 强制选择。
不需要 sentence-transformers / PyTorch；tokenizer 采用纯 Python 的 BERT WordPiece 实现。
"""
from __future__ import annotations

import hashlib
import math
import os
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np

from .config import MODEL_DIR

BGE_QUERY_INSTRUCTION = "为这个句子生成表示以用于检索相关文章："


# ---------------------------------------------------------------------------
# BERT WordPiece 分词（纯 Python）
# ---------------------------------------------------------------------------
def _is_whitespace(ch: str) -> bool:
    if ch in {" ", "\t", "\n", "\r"}:
        return True
    return unicodedata.category(ch) == "Zs"


def _is_control(ch: str) -> bool:
    if ch in {"\t", "\n", "\r"}:
        return False
    return unicodedata.category(ch).startswith("C")


def _is_punctuation(ch: str) -> bool:
    cp = ord(ch)
    if (33 <= cp <= 47) or (58 <= cp <= 64) or (91 <= cp <= 96) or (123 <= cp <= 126):
        return True
    return unicodedata.category(ch).startswith("P")


def _is_chinese_char(ch: str) -> bool:
    cp = ord(ch)
    return (
        (0x4E00 <= cp <= 0x9FFF)
        or (0x3400 <= cp <= 0x4DBF)
        or (0x20000 <= cp <= 0x2A6DF)
        or (0x2A700 <= cp <= 0x2B73F)
        or (0x2B740 <= cp <= 0x2B81F)
        or (0x2B820 <= cp <= 0x2CEAF)
        or (0xF900 <= cp <= 0xFAFF)
    )


def _clean_text(text: str) -> str:
    out = []
    for ch in text:
        cp = ord(ch)
        if cp == 0 or cp == 0xFFFD or _is_control(ch):
            continue
        if _is_whitespace(ch):
            out.append(" ")
        elif _is_chinese_char(ch):
            out.append(" " + ch + " ")
        else:
            out.append(ch)
    return "".join(out)


def _basic_tokenize(text: str) -> list[str]:
    text = _clean_text(text).lower()
    orig_tokens = text.split()
    split_tokens: list[str] = []
    for token in orig_tokens:
        if any(_is_whitespace(c) for c in token):
            split_tokens.extend(token.split())
            continue
        buf: list[str] = []
        for ch in token:
            if _is_punctuation(ch):
                if buf:
                    split_tokens.append("".join(buf))
                    buf = []
                split_tokens.append(ch)
            else:
                buf.append(ch)
        if buf:
            split_tokens.append("".join(buf))
    return split_tokens


class WordPieceTokenizer:
    """与 HuggingFace BertTokenizer 对齐的最小实现。"""

    def __init__(self, vocab_file: Path | str, max_input_chars_per_word: int = 100):
        self.vocab: dict[str, int] = {}
        with open(vocab_file, "r", encoding="utf-8") as f:
            for idx, line in enumerate(f):
                self.vocab[line.rstrip("\n")] = idx
        self.max_input_chars_per_word = max_input_chars_per_word
        self.cls_id = self.vocab.get("[CLS]", 101)
        self.sep_id = self.vocab.get("[SEP]", 102)
        self.unk_id = self.vocab.get("[UNK]", 100)
        self.pad_id = self.vocab.get("[PAD]", 0)

    def _wordpiece(self, token: str) -> list[int]:
        if len(token) > self.max_input_chars_per_word:
            return [self.unk_id]
        sub_ids: list[int] = []
        start = 0
        n = len(token)
        while start < n:
            end = n
            matched: int | None = None
            while start < end:
                piece = token[start:end]
                if start > 0:
                    piece = "##" + piece
                if piece in self.vocab:
                    matched = self.vocab[piece]
                    break
                end -= 1
            if matched is None:
                return [self.unk_id]
            sub_ids.append(matched)
            start = end
        return sub_ids

    def encode(self, text: str, max_length: int = 256) -> tuple[list[int], list[int]]:
        ids: list[int] = [self.cls_id]
        for token in _basic_tokenize(text):
            ids.extend(self._wordpiece(token))
            if len(ids) >= max_length - 1:
                break
        ids = ids[: max_length - 1] + [self.sep_id]
        attention = [1] * len(ids)
        return ids, attention


# ---------------------------------------------------------------------------
# BGE ONNX 嵌入
# ---------------------------------------------------------------------------
class BgeOnnxEmbedder:
    name = "bge-small-zh-v1.5"
    label = "BAAI/bge-small-zh-v1.5（本地 ONNX int8）"
    dim = 512

    def __init__(self, model_dir: Path | str = MODEL_DIR, max_length: int = 256, threads: int = 2):
        import onnxruntime as ort  # 延迟导入，缺失时方便回退

        self.model_dir = Path(model_dir)
        self.model_path = self.model_dir / "onnx" / "model_quantized.onnx"
        self.vocab_path = self.model_dir / "vocab.txt"
        if not self.model_path.exists() or not self.vocab_path.exists():
            raise FileNotFoundError(f"未找到 BGE ONNX 模型文件: {self.model_path}")
        so = ort.SessionOptions()
        so.intra_op_num_threads = max(1, int(threads))
        so.inter_op_num_threads = 1
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.session = ort.InferenceSession(str(self.model_path), sess_options=so, providers=["CPUExecutionProvider"])
        self.input_names = {i.name for i in self.session.get_inputs()}
        self.tokenizer = WordPieceTokenizer(self.vocab_path)
        self.max_length = max_length

    def _run(self, texts: Sequence[str], max_length: int) -> np.ndarray:
        encoded = [self.tokenizer.encode(t, max_length=max_length) for t in texts]
        max_len = max(len(e[0]) for e in encoded)
        batch = len(encoded)
        input_ids = np.zeros((batch, max_len), dtype=np.int64)
        attention = np.zeros((batch, max_len), dtype=np.int64)
        token_types = np.zeros((batch, max_len), dtype=np.int64)
        for i, (ids, mask) in enumerate(encoded):
            input_ids[i, : len(ids)] = ids
            attention[i, : len(mask)] = mask
        feeds = {"input_ids": input_ids, "attention_mask": attention}
        if "token_type_ids" in self.input_names:
            feeds["token_type_ids"] = token_types
        outputs = self.session.run(None, feeds)
        last_hidden = outputs[0]
        # BGE 使用 [CLS] 向量做句向量
        cls = last_hidden[:, 0, :].astype(np.float32)
        norms = np.linalg.norm(cls, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return cls / norms

    def embed_documents(self, texts: Sequence[str], batch_size: int = 16) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        chunks = []
        for start in range(0, len(texts), batch_size):
            chunks.append(self._run(texts[start : start + batch_size], self.max_length))
        return np.vstack(chunks)

    def embed_query(self, text: str) -> np.ndarray:
        # 检索任务查询侧加入 BGE 官方推荐指令
        return self._run([BGE_QUERY_INSTRUCTION + text], 128)[0]


# ---------------------------------------------------------------------------
# 字符 n-gram 哈希回退（完全离线、确定性、零模型）
# ---------------------------------------------------------------------------
def _normalize_for_hash(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"\s+", "", text)
    return text


class HashingEmbedder:
    name = "hash-char-ngram"
    label = "内置字符 n-gram 哈希（768 维，无模型回退）"
    dim = 768

    def __init__(self, dim: int = 768):
        self.dim = dim

    def _embed_one(self, text: str) -> np.ndarray:
        s = _normalize_for_hash(text)
        vec = np.zeros(self.dim, dtype=np.float32)
        if not s:
            return vec
        features: list[str] = []
        for n in (1, 2, 3):
            for i in range(0, len(s) - n + 1):
                features.append(s[i : i + n])
        # 使用 log 词频，降低高频 n-gram 的支配
        counts: dict[str, int] = {}
        for f in features:
            counts[f] = counts.get(f, 0) + 1
        for feat, count in counts.items():
            h = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(h[:4], "little") % self.dim
            sign = 1.0 if (h[4] & 1) == 0 else -1.0
            vec[idx] += sign * (1.0 + math.log(count))
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec /= norm
        return vec

    def embed_documents(self, texts: Sequence[str], batch_size: int = 16) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        return np.vstack([self._embed_one(t) for t in texts]).astype(np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        return self._embed_one(text)


# ---------------------------------------------------------------------------
# 工厂
# ---------------------------------------------------------------------------
def _auto_backend() -> str:
    env = os.environ.get("HUNAN_EMBED_BACKEND", "auto").strip().lower()
    if env in {"hash", "hashing", "fallback"}:
        return "hash"
    if env in {"bge", "onnx", "model"}:
        return "bge"
    return "auto"


def create_embedder(prefer: str | None = None):
    """Create the embedder according to prefer/env with graceful fallback."""
    choice = (prefer or _auto_backend()).lower()
    if choice in {"bge", "onnx", "model", "auto"}:
        try:
            embedder = BgeOnnxEmbedder(MODEL_DIR)
            embedder.backend = "bge"
            return embedder
        except Exception as exc:  # noqa: BLE001
            if choice in {"bge", "onnx", "model"}:
                print(f"[embedder] 无法加载 BGE 模型（{exc}），改用哈希回退。")
            else:
                print(f"[embedder] 本地 BGE 不可用（{exc}），使用内置哈希嵌入回退。")
    embedder = HashingEmbedder()
    embedder.backend = "hash"
    return embedder


@lru_cache(maxsize=1)
def get_embedder() -> "BgeOnnxEmbedder | HashingEmbedder":
    return create_embedder()


def cosine_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """a: (n,d), b: (m,d) -> (n,m) cosine similarity."""
    return a @ b.T


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(a, b))
