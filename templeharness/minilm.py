"""THLM1 layout and a NumPy reference for token-level acceptance."""

from dataclasses import dataclass
from pathlib import Path
import struct

import numpy as np


HEADER = struct.Struct("<8s8I")
MAGIC = b"THLM1\0\0\0"
TOKEN = struct.Struct("<dI")


@dataclass(frozen=True)
class Config:
    dim: int
    hidden_dim: int
    n_layers: int
    n_heads: int
    n_kv_heads: int
    vocab_size: int
    seq_len: int
    tied: int

    def __post_init__(self):
        if not (0 < self.dim <= 256 and 0 < self.hidden_dim <= 1024 and
                0 < self.n_layers <= 16 and 0 < self.n_kv_heads <= self.n_heads <= 32 and
                259 <= self.vocab_size <= 4096 and 2 <= self.seq_len <= 1024 and
                self.tied in (0, 1)):
            raise ValueError("Unsupported THLM1 dimensions")
        if self.dim % self.n_heads or self.head_size % 2 or self.n_heads % self.n_kv_heads:
            raise ValueError("Inconsistent attention dimensions")

    @property
    def head_size(self):
        return self.dim // self.n_heads

    @property
    def kv_dim(self):
        return self.head_size * self.n_kv_heads

    def tensors(self):
        d, h, l, k = self.dim, self.hidden_dim, self.n_layers, self.kv_dim
        return (
            ("embedding", (self.vocab_size, d), True), ("att_norm", (l, d), False),
            ("q", (l, d, d), True), ("k", (l, k, d), True), ("v", (l, k, d), True),
            ("o", (l, d, d), True), ("ff_norm", (l, d), False),
            ("w1", (l, h, d), True), ("w2", (l, d, h), True), ("w3", (l, h, d), True),
            ("final_norm", (d,), False),
        )


class Model:
    def __init__(self, source):
        data = memoryview(Path(source).read_bytes())
        magic, *params = HEADER.unpack_from(data)
        if magic != MAGIC:
            raise ValueError("Expected THLM1")
        config = self.config = Config(*params)
        at = HEADER.size
        self.weights = {}
        layout = list(config.tensors())
        if not config.tied:
            layout.append(("classifier", (config.vocab_size, config.dim), True))
        for name, shape, quantized in layout:
            count = int(np.prod(shape))
            if quantized:
                rows = count // shape[-1]
                scale = np.frombuffer(data, "<f8", rows, at).reshape((*shape[:-1], 1))
                at += rows * 8
                self.weights[name] = np.frombuffer(data, "i1", count, at).reshape(shape) * scale
                at += count
            else:
                self.weights[name] = np.frombuffer(data, "<f8", count, at).reshape(shape)
                at += count * 8
        if config.tied:
            self.weights["classifier"] = self.weights["embedding"]
        self.pieces, self.scores = [], []
        for _ in range(config.vocab_size):
            score, length = TOKEN.unpack_from(data, at)
            at += TOKEN.size
            if length > 128 or at + length > len(data):
                raise ValueError("Invalid THLM1 token")
            self.pieces.append(bytes(data[at:at + length]))
            self.scores.append(score)
            at += length
        if at != len(data):
            raise ValueError("Invalid THLM1 package size")
        self.ids = {piece: token for token, piece in reversed(list(enumerate(self.pieces)))}

    def encode(self, prompt):
        ids = [1]
        if prompt:
            ids.append(self.ids[b" "])
        for char in prompt:
            piece = char.encode()
            if piece in self.ids:
                ids.append(self.ids[piece])
            else:
                ids.extend(byte + 3 for byte in piece)
        while True:
            best = (-float("inf"), -1, -1)
            for index, (left, right) in enumerate(zip(ids, ids[1:])):
                merged = self.ids.get(self.pieces[left] + self.pieces[right])
                if merged is not None and self.scores[merged] > best[0]:
                    best = (self.scores[merged], index, merged)
            if best[1] < 0:
                return ids
            ids[best[1]:best[1] + 2] = [best[2]]

    def generate(self, prompt, count):
        c = self.config
        prompt_ids = self.encode(prompt)
        if len(prompt_ids) + count - 1 > c.seq_len or count < 1:
            raise ValueError("Prompt and output exceed context")
        keys = np.zeros((c.n_layers, c.seq_len, c.n_kv_heads, c.head_size))
        values = np.zeros_like(keys)
        positions = np.arange(0, c.head_size, 2) / c.head_size
        frequencies = 10000 ** -positions
        mapping = np.arange(c.n_heads) // (c.n_heads // c.n_kv_heads)
        weights = self.weights
        token = prompt_ids[0]
        output = []

        def norm(vector, scale):
            return scale * vector / np.sqrt(np.mean(vector ** 2) + 1e-5)

        for pos in range(len(prompt_ids) + count - 1):
            x = weights["embedding"][token].copy()
            sine, cosine = np.sin(pos * frequencies), np.cos(pos * frequencies)
            for layer in range(c.n_layers):
                hidden = norm(x, weights["att_norm"][layer])
                q = (weights["q"][layer] @ hidden).reshape(c.n_heads, c.head_size)
                k = (weights["k"][layer] @ hidden).reshape(c.n_kv_heads, c.head_size)
                v = (weights["v"][layer] @ hidden).reshape(c.n_kv_heads, c.head_size)
                for vector in (q, k):
                    even, odd = vector[:, ::2].copy(), vector[:, 1::2].copy()
                    vector[:, ::2] = even * cosine - odd * sine
                    vector[:, 1::2] = even * sine + odd * cosine
                keys[layer, pos], values[layer, pos] = k, v
                scores = np.einsum("hd,thd->ht", q, keys[layer, :pos + 1][:, mapping, :])
                scores /= np.sqrt(c.head_size)
                probability = np.exp(scores - scores.max(axis=1, keepdims=True))
                probability /= probability.sum(axis=1, keepdims=True)
                heads = np.einsum("ht,thd->hd", probability, values[layer, :pos + 1][:, mapping, :])
                x += weights["o"][layer] @ heads.reshape(-1)
                hidden = norm(x, weights["ff_norm"][layer])
                gate = weights["w1"][layer] @ hidden
                activation = gate / (1 + np.exp(-gate)) * (weights["w3"][layer] @ hidden)
                x += weights["w2"][layer] @ activation
            if pos + 1 < len(prompt_ids):
                token = prompt_ids[pos + 1]
            else:
                token = int(np.argmax(weights["classifier"] @ norm(x, weights["final_norm"])))
                output.append(token)
                if token in (1, 2):
                    break
        return output

    def decode(self, tokens):
        pieces = (bytes([token - 3]) if 3 <= token < 259 else self.pieces[token]
                  for token in tokens if token > 2)
        return b"".join(pieces).decode("utf-8", errors="replace")
