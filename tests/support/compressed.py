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

# 1 GiB of zeros, brotli quality 5 with the largest standard window (16 MiB).
BROTLI_GIGABYTE = bytes.fromhex(
    "cfffff7f002400e2b14072effff9ffff0f8004401c1680eefd3fffffff01900088c302d0bdffe7ffff3f001200715800baf7"
    "fffcffff074002200e0b40f7fe9fffffff004800c46101e8defff3ffff1f000980382c00ddfb7ffeffff032001108705a07b"
    "ffcfffff7f002400e2b00074effff9ffff0f8004401c1680eefd3fffffff01900088c302d0bdffe7ffff3f001200715800ba"
    "f7fffcffff074002200e0b40f7fe9fffffff004800c46101e8defff3ffff1f000980382c00ddfb7ffeffff032001108705a0"
    "7bffcfffff7f002400e2b00074effff9ffff0f8004401c1680eefd3fffffff01900088c302d0bdffe7ffff3f001200715800"
    "baf7fffcffff074002200e0b40f7fe9fffffff004800c46101e8defff3ffff1f000980382c00ddfb7ffeffff032001108705"
    "a07bffcfffff7f002400e2b00074effff9ffff0f8004401c1680eefd3fffffff01900088c302d0bdffe7ffff3f0012007158"
    "00baf7fffcffff074002200e0b40f7fe9fffffff004800c46101e8defff3ffff1f000980382c00ddfb7ffeffff0320011087"
    "05a07bffcfffff7f002400e2b00074effff9ffff0f8004401c1680eefd3fffffff01900088c302d0bdffe7ffff3f00120071"
    "5800baf7fffcffff074002200e0b40f7fe9fffffff004800c46101e8defff3ffff1f000980382c00ddfb7ffeffff03200110"
    "8705a07bffcfffff7f002400e2b00074effff9ffff0f8004401c1680eefd3fffffff01900088c302d0bdffe7ffff3f001200"
    "715800baf7fffcffff074002200e0b40f7fe9fffffff004800c46101e8defff3ffff1f000980382c00ddfb7ffeffff032001"
    "108705a07bffcfffff7f002400e2b00074effff9ffff0f8004401c1680eefd3fffffff01900088c302d0bdffe7ffff3f0012"
    "00715800baf7fffcffff074002200e0b40f7fe9fffffff004800c46101e8defff3ffff1f000980382c00ddfb7ffeffff0320"
    "01108705a07bffcfffff7f002400e2b00074effff9ffff0f8004401c1680eefd3fffffff01900088c302d0bdffe7ffff3f00"
    "1200715800baf7fffcffff074002200e0b40f7fe9fffffff004800c46101e8defff3ffff1f000980382c00ddfb7ffeffff03"
    "2001108705a07bff3f"
)


def zstd_zeros(blocks: int) -> bytes:
    """`blocks` x 128 KiB of zeros as one zstd frame declaring an 8 MiB window (RFC 9659's most)."""
    frame = bytes.fromhex("28b52ffd0068")  # magic, no flags, window 1 << 23
    for i in range(blocks):
        header = (i == blocks - 1) | 1 << 1 | (128 * 1024) << 3  # last, run-length, size
        frame += header.to_bytes(3, "little") + b"\0"
    return frame
