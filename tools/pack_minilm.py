"""Pack a legacy llama2.c model and tokenizer into a THLM1 guest file."""

import argparse
from dataclasses import astuple
from pathlib import Path
import struct
import sys
from urllib.request import urlopen

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from templeharness.minilm import Config, HEADER, MAGIC, TOKEN, Model


BASE_URL = "https://huggingface.co/karpathy/tinyllamas/resolve/main/stories260K/"


def download(directory):
    directory.mkdir(parents=True, exist_ok=True)
    for filename in ("stories260K.bin", "tok512.bin"):
        path = directory / filename
        if not path.exists():
            with urlopen(BASE_URL + filename, timeout=45) as response:
                raw = response.read(20 * 1024**2 + 1)
            if len(raw) > 20 * 1024**2:
                raise ValueError("Unexpected model download size")
            path.write_bytes(raw)


def pack(checkpoint, tokenizer, output):
    raw = checkpoint.read_bytes()
    d, h, layers, heads, kv_heads, vocab, seq = struct.unpack_from("<7i", raw)
    config = Config(d, h, layers, heads, kv_heads, abs(vocab), seq, int(vocab > 0))
    values = np.frombuffer(raw, "<f4", offset=28)
    if not np.isfinite(values).all():
        raise ValueError("Checkpoint contains nonfinite weights")
    offset = 0
    encoded = bytearray(HEADER.pack(MAGIC, *astuple(config)))

    def append(shape, quantized):
        nonlocal offset
        count = int(np.prod(shape))
        weights = values[offset:offset + count].astype("<f8").reshape(shape)
        offset += count
        if not quantized:
            encoded.extend(weights.tobytes())
            return
        rows = weights.reshape(-1, shape[-1])
        scales = np.max(np.abs(rows), axis=1) / 127
        scales[scales == 0] = 1
        encoded.extend(scales.astype("<f8").tobytes())
        encoded.extend(np.rint(rows / scales[:, None]).clip(-127, 127).astype("i1").tobytes())

    for _, shape, quantized in config.tensors():
        append(shape, quantized)
    offset += seq * config.head_size
    if not config.tied:
        append((abs(vocab), d), True)
    if offset != len(values):
        raise ValueError("Unexpected legacy llama2.c tensor count")

    raw = tokenizer.read_bytes()
    offset = 4
    for _ in range(config.vocab_size):
        score, length = struct.unpack_from("<fI", raw, offset)
        offset += 8
        if length > 128 or offset + length > len(raw) or not np.isfinite(score):
            raise ValueError("Invalid tokenizer record")
        encoded.extend(TOKEN.pack(score, length))
        encoded.extend(raw[offset:offset + length])
        offset += length
    if offset != len(raw):
        raise ValueError("Unexpected tokenizer size")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(encoded)
    return Model(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, required=True)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.download:
        download(args.source_dir)
    model = pack(args.source_dir / "stories260K.bin", args.source_dir / "tok512.bin", args.output)
    print(model.config, args.output.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
