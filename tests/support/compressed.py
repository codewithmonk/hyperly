"""Small fixed compressed samples, so tests need no compression library on 3.13.

Generated once with: `uv run --no-project --python 3.14 --with brotli python`, using
gzip.compress(mtime=0), zlib.compress, brotli.compress and compression.zstd.compress.
"""

PLAIN = b'{"message": "hello hello hello hello hello"}' * 20

SAMPLES: dict[str, bytes] = {
    "gzip": bytes.fromhex(
        "1f8b08000000000002ffab56ca4d2d2e4e4c4f55b25250ca48cdc9c957c0412ad5568faa1d553baa9622b500cd64f59270030000"
    ),
    "deflate": bytes.fromhex(
        "789cab56ca4d2d2e4e4c4f55b25250ca48cdc9c957c0412ad5568faa1d553baa9622b500cfd338cc"
    ),
    "br": bytes.fromhex(
        "1b6f03f81d0976ecc40a6647e4b50808dbded62943eb536c6f59095195e5011aece08a2039b33f0f"
    ),
    "zstd": bytes.fromhex(
        "28b52ffd607002fd0000a87b226d657373616765223a202268656c6c6f20227d0200419faaf0d4250c"
    ),
}
