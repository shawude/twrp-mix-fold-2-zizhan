#!/usr/bin/env python3
"""Prepare TWRP inputs from Xiaomi's full OS2.0.10.0.VLRCNXM OTA, entirely offline.

Requires Python 3.9+, OpenSSL and dump.erofs 1.9. Checks the signed payload
metadata and every operation consumed, not unrelated parts of the OTA ZIP.
"""

import argparse
import base64
import bz2
import hashlib
import json
import lzma
import os
import ssl
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

# Pin both the signed CrAU metadata and Xiaomi's independently trusted OTA
# certificate (DER SHA-256). No key or certificate from a device is bundled.
SIGNED_METADATA = "f85523f48573efd19c57de983eaefc3ce41887c5954f36fb8f1577bed739496a"
CERTIFICATE = "d45f076fe23a1a5b7f486e3ff41547a2023dbfe1fe73353b1e48ebdfed72cc6f"
RECOVERY = "1148eef77950168a8aae6ff7e7c9ba53b8703527bb557d156da1ce2096760752"
VENDOR_OPS = {0, 1, 2, 41, 42, 117, 118, 221, 229, 236, 344, 637, *range(778, 784)}
SYSTEM_OPS = {0, 259, 289, 359, 360}
SYSTEM = ("system/lib64/libgatekeeper.so", "system/lib64/libxml2.so")
HAL = (
    "lib64/libdrmfs.so",
    "lib64/android.hardware.gatekeeper@1.0.so",
    "lib64/android.hardware.keymaster@3.0.so",
    "lib64/android.hardware.keymaster@4.0.so",
    "lib64/android.hardware.keymaster@4.1.so",
    "lib64/hw/android.hardware.boot@1.0-impl-1.2-qti.so",
    "lib64/libboot_control_qti.so",
    "lib64/libkeymaster_messages.so",
    "lib64/librecovery_updater.so",
    "lib64/librecovery_updater_msm.so",
    "lib64/hw/android.hardware.gatekeeper@1.0-impl-qti.so",
)
MODULES = ("fts_touch_spi_pri.ko", "fts_touch_spi_sec.ko", "xiaomi_touch.ko")
FIRMWARE = (
    "st_fts_l18.ubin",
    "st_fts_l18_sec.ftb",
    "stm_fts_production_limits_pri.csv",
    "stm_fts_production_limits_sec.csv",
)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def fields(data):
    """Read the protobuf wire types used by this pinned AOSP payload manifest."""
    offset = 0

    def varint():
        nonlocal offset
        value = 0
        for shift in range(0, 70, 7):
            byte = data[offset]
            offset += 1
            value |= (byte & 127) << shift
            if byte < 128:
                return value
        raise ValueError("Invalid protobuf varint")

    while offset < len(data):
        key = varint()
        wire = key & 7
        if wire == 0:
            field = varint()
        else:
            require(wire in (1, 2, 5), "Unsupported wire type")
            n = varint() if wire == 2 else (4 if wire == 5 else 8)
            field = data[offset : offset + n]
            require(len(field) == n, "Truncated protobuf")
            offset += n
            if wire != 2:
                field = int.from_bytes(field, "little")
        yield key >> 3, field


def manifest(stream, temp):
    # The payload is ZIP_STORED. Read ranges directly, never execute or extract
    # arbitrary ZIP entries, and never seek through a decompressor.
    with zipfile.ZipFile(stream) as archive:
        require(len(set(archive.namelist())) == len(archive.namelist()), "Duplicate ZIP entries")
        info = archive.getinfo("payload.bin")
        require(
            info.compress_type == zipfile.ZIP_STORED
            and not info.flag_bits & 1
            and info.file_size == info.compress_size == 6249762475,
            "Wrong full OTA payload",
        )
        entry = archive.getinfo("META-INF/com/android/otacert")
        require(entry.file_size == 1594, "Unexpected signing certificate size")
        cert = archive.read(entry)
        prop = archive.getinfo("payload_properties.txt")
        require(prop.file_size == 156, "Unexpected payload properties")
        props = dict(line.split("=", 1) for line in archive.read(prop).decode("ascii").splitlines())
        stream.seek(info.header_offset)
        header = stream.read(30)
        name_size, extra = struct.unpack_from("<HH", header, 26)
        require(
            header[:4] == b"PK\x03\x04" and stream.read(name_size) == b"payload.bin",
            "Invalid local payload header",
        )
        start = stream.tell() + extra
        require(start + info.file_size <= archive.start_dir, "Truncated OTA")
    stream.seek(start)
    raw = stream.read(246195)
    require(hashlib.sha256(raw).hexdigest() == SIGNED_METADATA, "Wrong or modified signed metadata")
    require(struct.unpack_from(">4sQQI", raw) == (b"CrAU", 2, 245904, 267), "Unexpected payload")
    signed = raw[:245928]
    require(
        int(props["METADATA_SIZE"]) == len(signed)
        and base64.b64decode(props["METADATA_HASH"], validate=True)
        == hashlib.sha256(signed).digest(),
        "Inconsistent payload properties",
    )
    der = ssl.PEM_cert_to_DER_cert(cert.decode("ascii"))
    require(hashlib.sha256(der).hexdigest() == CERTIFICATE, "Untrusted OTA certificate")
    public = temp / "ota-public.pem"
    signature = temp / "metadata.sig"
    record = dict(fields(dict(fields(raw[len(signed) :]))[1]))
    signature.write_bytes(record[2][: record.get(3, len(record[2]))])
    subprocess.run(
        ["openssl", "x509", "-inform", "DER", "-pubkey", "-noout", "-out", public],
        input=der,
        check=True,
    )
    subprocess.run(
        ["openssl", "dgst", "-sha256", "-verify", public, "-signature", signature],
        input=signed,
        check=True,
    )
    parts = {dict(fields(v))[1].decode(): v for k, v in fields(signed[24:]) if k == 13}
    return start + len(raw), parts


def unpack(stream, start, name, part, dest):
    # PartitionUpdate.new_partition_info (7), operations (8), dst_extents (6).
    info = dict(fields(dict(fields(part))[7]))
    size = info[1]
    with dest.open("xb") as image:
        image.truncate(size)
        for index, op in enumerate(v for k, v in fields(part) if k == 8):
            if name == "vendor" and index not in VENDOR_OPS:
                continue
            if name == "system" and index not in SYSTEM_OPS:
                continue
            row = dict(fields(op))
            stream.seek(start + row.get(2, 0))
            chunk = stream.read(row[3])
            require(hashlib.sha256(chunk).digest() == row[8], f"Corrupt {name} operation {index}")
            data = {0: bytes, 1: bz2.decompress, 8: lzma.decompress}[row[1]](chunk)
            pos = 0
            for extent in (v for k, v in fields(op) if k == 6):
                entry = dict(fields(extent))
                addr, length = entry.get(1, 0) * 4096, entry[2] * 4096
                require(addr + length <= size and pos + length <= len(data), "Invalid extent")
                image.seek(addr)
                image.write(data[pos : pos + length])
                pos += length
            require(pos == len(data), "Unexpected extent length")
    if name not in ("vendor", "system"):
        require(digest(dest) == info[2].hex(), f"Invalid {name} partition digest")


def prepare(archive, out):
    hashes = json.loads(Path(__file__).with_name("inputs.json").read_text(encoding="utf-8"))
    require(
        set(hashes) == set(SYSTEM) | set(HAL) | set(FIRMWARE) | {"modules/" + f for f in MODULES},
        "Wrong inputs.json",
    )
    targets = {"stock/recovery.img": RECOVERY}
    targets.update({"resources/" + k: v for k, v in hashes.items()})
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as scratch, archive.open("rb") as stream:
        temp = Path(scratch)
        start, parts = manifest(stream, temp)
        for name in ("recovery", "vendor_dlkm", "vendor", "system"):
            image = temp / (name + ".img")
            unpack(stream, start, name, parts[name], image)
            if name == "recovery":
                (temp / "stock").mkdir()
                image.rename(temp / "stock/recovery.img")
                continue
            modules = name == "vendor_dlkm"
            folder = temp / ("resources/modules" if modules else "resources")
            folder.mkdir(parents=True, exist_ok=True)
            for filename in MODULES if modules else SYSTEM if name == "system" else FIRMWARE + HAL:
                path = ("/lib/modules/" if modules else "/firmware/") + filename
                if filename in HAL or filename in SYSTEM:
                    path = "/" + filename
                (folder / filename).parent.mkdir(parents=True, exist_ok=True)
                with (folder / filename).open("xb") as dest:
                    subprocess.run(
                        ["dump.erofs", "--cat", "--path=" + path, image], stdout=dest, check=True
                    )
        # Check the entire set, including any existing local files, before publishing.
        for relative, expected in targets.items():
            dest = out / relative
            require(digest(temp / relative) == expected, f"Wrong content for {relative}")
            require(dest.resolve() == dest and not dest.is_symlink(), f"Linked path: {dest}")
            require(
                not dest.exists() or (dest.is_file() and digest(dest) == expected),
                f"Refusing to replace {dest}",
            )
        for relative, expected in targets.items():
            dest = out / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                os.link(temp / relative, dest)
            print(f"{expected}  {relative}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ota", type=Path, help="Local full zizhan OS2.0.10.0.VLRCNXM recovery ZIP")
    parser.add_argument("--out", type=Path, default=Path.cwd(), help="Output root (default: cwd)")
    args = parser.parse_args()
    try:
        prepare(args.ota, args.out)
    except (
        OSError,
        ValueError,
        KeyError,
        IndexError,
        struct.error,
        zipfile.BadZipFile,
        subprocess.CalledProcessError,
        lzma.LZMAError,
    ) as error:
        sys.exit(f"Preparation failed: {error}")
