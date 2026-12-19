"""Deterministic 384-dim local hash embedder and optional Bedrock Titan v2 embedder."""

from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Protocol

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have",
    "in", "into", "is", "it", "its", "of", "on", "or", "our", "such", "that", "the",
    "their", "this", "to", "under", "was", "were", "with", "within", "all", "must",
    "should", "may", "shall", "banks", "bank", "financial", "institutions", "policy",
    "document", "revised", "updated", "effective", "date", "consultation", "deadline",
}

TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9/\-]*")


def _stem(tok: str) -> str:
    if len(tok) <= 4:
        return tok
    for suffix in ("ation", "ment", "ness", "able", "ible", "ing", "ies", "ied", "ers", "ed", "es", "s"):
        if tok.endswith(suffix) and len(tok) - len(suffix) >= 3:
            base = tok[: -len(suffix)]
            return base + "y" if suffix in ("ies", "ied") else base
    return tok


def tokenize(text: str) -> list[str]:
    raw = TOKEN_RE.findall(text.lower())
    return [_stem(t) for t in raw if t not in STOPWORDS and len(t) >= 2]


class Embedder(Protocol):
    dim: int

    def embed(self, text: str) -> list[float]: ...


class LocalHashEmbedder:
    def __init__(self, dim: int = 384) -> None:
        self.dim = dim

    def _add(self, vec: list[float], feature: str, weight: float) -> None:
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % self.dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign * weight

    def embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        toks = tokenize(text)
        if not toks:
            return vec
        for tok in toks:
            self._add(vec, f"w:{tok}", 2.0)
        for i in range(len(toks) - 1):
            self._add(vec, f"bg:{toks[i]}_{toks[i + 1]}", 1.2)
        norm = math.sqrt(sum(v * v for v in vec))
        return [v / norm for v in vec] if norm > 0.0 else vec


class BedrockTitanEmbedder:
    def __init__(self, region: str = "ap-southeast-1", dim: int = 384) -> None:
        import boto3

        self.dim = dim
        self._client = boto3.client("bedrock-runtime", region_name=region)
        self._model_id = "amazon.titan-embed-text-v2:0"

    def embed(self, text: str) -> list[float]:
        body = json.dumps({"inputText": text, "dimensions": self.dim, "normalize": True})
        resp = self._client.invoke_model(modelId=self._model_id, body=body)
        payload = json.loads(resp["body"].read())
        return [float(x) for x in payload["embedding"]]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return float(dot / (na * nb)) if na > 0.0 and nb > 0.0 else 0.0


def token_overlap_score(query: str, text: str) -> float:
    q = set(tokenize(query))
    t = set(tokenize(text))
    return float(len(q & t) / len(q)) if q and t else 0.0
