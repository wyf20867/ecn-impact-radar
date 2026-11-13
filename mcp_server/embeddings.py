# -*- coding: utf-8 -*-
"""离线确定性向量：字符 bigram 哈希 + L2 归一化，不联网、不下载任何模型。

设计取舍（README 有展开）：目标环境是工厂内网且要求可复现，因此不使用
Chroma 内置 embedding function，也不依赖 sentence-transformers / ONNX / 任何
预训练模型。中文按字符切 bigram（相邻汉字两两组合）作为主力匹配特征，
ASCII 连续词（零件号 / 版本号 / 工序号，允许内嵌 - . _ /）整体保留为
unigram，并与相邻 token 再组 bigram，保证中文查询与中文语料按字面重叠匹配。
哈希用 hashlib.sha256，确定性、跨进程与跨平台一致；向量固定 256 维并做 L2
归一化，Chroma 侧直接以 add(embeddings=...) / query(query_embeddings=...) 传入。
"""
from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence

# 固定维度：不随语料变化，便于复现与持久化
DIM: int = 256

# token 切分：ASCII 字母数字词整体保留；其余非空白字符（含汉字、标点）按单字
_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/\-]*|[^\s]", re.UNICODE)


def tokenize(text: str) -> list[str]:
    """把文本切成 token 序列：ASCII 词整体保留，中文逐字。"""
    if not text:
        return []
    return _TOKEN_RE.findall(text)


def _features(text: str) -> list[str]:
    """生成特征：unigram（完整 ASCII 词 / 单汉字）+ 相邻 token 组合的 bigram。"""
    tokens = tokenize(text)
    feats: list[str] = []
    # unigram：让零件号、版本号等完整 ASCII 词可被精确命中
    for t in tokens:
        feats.append("u:" + t)
    # bigram：中文双字与中英混排组合，是中文查询匹配中文语料的主力特征
    for a, b in zip(tokens, tokens[1:]):
        feats.append("b:" + a + "\x1f" + b)
    return feats


def _bucket(feature: str) -> tuple[int, float]:
    """确定性哈希：sha256 前 4 字节定桶、第 5 字节定符号，避免内置 hash 的随机化。"""
    digest = hashlib.sha256(feature.encode("utf-8")).digest()
    idx = int.from_bytes(digest[0:4], "big") % DIM
    sign = 1.0 if digest[4] & 1 else -1.0
    return idx, sign


def embed(text: str) -> list[float]:
    """单条文本 → 固定维度、L2 归一化的确定性向量。"""
    vec: list[float] = [0.0] * DIM
    for feat in _features(text or ""):
        idx, sign = _bucket(feat)
        vec[idx] += sign  # 特征以累加方式进入；重复出现的 bigram 自然获得更高权重
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0.0:
        vec = [v / norm for v in vec]
    return vec


def embed_batch(texts: Sequence[str]) -> list[list[float]]:
    """批量入口：供 Chroma 的 add / query 显式传入，自身不调用任何模型。"""
    return [embed(t) for t in texts]
