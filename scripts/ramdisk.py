"""Lossless in-memory newc processing for stock and TWRP ramdisks."""

import dataclasses
import re
import stat
import struct
import subprocess
from pathlib import Path

import lz4.block


def require(x, why):
    if not x:
        raise ValueError(why)


def align(n, block=4):
    return (n + block - 1) // block * block


def unpack(blob):
    if blob.startswith(b"070701"):
        return blob
    require(blob.startswith(b"\x02\x21\x4c\x18"), "expected legacy LZ4")
    result = bytearray()
    pos = 4
    while pos < len(blob):
        size = struct.unpack_from("<I", blob, pos)[0]
        pos += 4
        if not size and pos == len(blob):
            break
        require(0 < size <= 9 * 1024**2 and pos + size <= len(blob), "bad LZ4 block")
        result += lz4.block.decompress(blob[pos : pos + size], uncompressed_size=8 << 20)
        pos += size
        require(len(result) < 512 * 1024**2, "ramdisk too large")
    return result


@dataclasses.dataclass
class Entry:
    attrs: list
    data: bytes

    @property
    def mode(self):
        return self.attrs[1]


def decode(blob):
    raw = unpack(blob)
    entries = {}
    pos = 0
    while pos + 110 <= len(raw):
        h = raw[pos : pos + 110]
        pos += 110
        require(h[:6] == b"070701" and re.fullmatch(rb"[0-9a-fA-F]{104}", h[6:]), "bad newc")
        a = [int(h[6 + 8 * j : 14 + 8 * j], 16) for j in range(13)]
        n = a[11]
        size = a[6]
        require(1 < n <= 4096 and pos + n <= len(raw) and raw[pos + n - 1] == 0, "bad name")
        name = raw[pos : pos + n - 1].decode()
        pos = align(pos + n)
        if name == "TRAILER!!!":
            require(not any(raw[pos:]), "unexpected second archive")
            return entries
        require(
            name not in entries
            and not set(name.split("/")).intersection({"", ".", ".."})
            and "\x00" not in name,
            "unsafe cpio name",
        )
        require(pos + size <= len(raw) and len(entries) < 20000, "newc bounds")
        entries[name] = Entry(a, bytes(raw[pos : pos + size]))
        pos = align(pos + size)
    raise ValueError("newc missing trailer")


def load(p):
    raw = Path(p).read_bytes()
    require(raw[:8] == b"ANDROID!" and struct.unpack_from("<I", raw, 40)[0] == 4, "expected v4")
    kernel, size, os_id, header = struct.unpack_from("<4I", raw, 8)
    require(
        kernel == 0 and header == 1584 and 0 < size <= len(raw) - 4096, "not a standalone recovery"
    )
    return raw, decode(raw[4096 : 4096 + size])


def file(rd, name):
    e = rd.get(name)
    require(e and stat.S_ISREG(e.mode) and len(e.data) > 0, "missing regular file " + name)
    return e.data


def add(rd, path, data, mode=0o644):
    def new(p, kind, d):
        rd[p] = Entry(
            [0, kind, 0, 0, 2 if stat.S_ISDIR(kind) else 1, 0, len(d), 0, 0, 0, 0, 0, 0], d
        )

    require(not set(path.split("/")).intersection({"", ".", ".."}), "invalid path")
    parts = path.split("/")
    for i in range(1, len(parts)):
        k = "/".join(parts[:i])
        if k not in rd:
            new(k, stat.S_IFDIR | 0o755, b"")
        require(stat.S_ISDIR(rd[k].mode), k + " is not a directory")
    if path in rd:
        require(stat.S_ISREG(rd[path].mode), "not a file " + path)
        rd[path].data = data
        rd[path].attrs[1] = stat.S_IFREG | mode
    else:
        new(path, stat.S_IFREG | mode, data)


def encode(rd):
    out = bytearray()
    nxt = max(e.attrs[0] for e in rd.values()) + 1

    def record(name, e):
        nonlocal nxt
        a = e.attrs.copy()
        if a[0] == 0:
            a[0] = nxt
            nxt += 1
        b = name.encode() + b"\0"
        a[6] = len(e.data)
        a[11] = len(b)
        out.extend(b"070701" + "".join(f"{v:08x}" for v in a).encode() + b)
        out.extend(b"\0" * (-len(out) % 4))
        out.extend(e.data)
        out.extend(b"\0" * (-len(out) % 4))

    for k, e in rd.items():
        record(k, e)
    record("TRAILER!!!", Entry([0] * 13, b""))
    out.extend(b"\0" * (-len(out) % 512))
    return subprocess.run(
        ["lz4", "-l", "-12", "--favor-decSpeed", "-c"], input=out, capture_output=True, check=True
    ).stdout


def image(header, rd):
    compressed = encode(rd)
    h = bytearray(header[:4096])
    struct.pack_into("<I", h, 12, len(compressed))
    # A stock boot signature is specific to the old ramdisk. The new image
    # receives its own signed recovery hash descriptor and AVB footer.
    struct.pack_into("<I", h, 1580, 0)
    return bytes(h) + compressed + b"\0" * (-len(compressed) % 4096)
