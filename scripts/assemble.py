#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Assemble an experimental, device-specific recovery from the CI intermediate."""

import argparse
import hashlib
import json
import re
import stat
import subprocess
import tempfile
from pathlib import Path

from prepare import RECOVERY
from ramdisk import add, file, image, load, require

HERE = Path(__file__).resolve().parent
DEVICE = HERE.parent / "device/xiaomi/zizhan"
ROM = "OS2.0.10.0.VLRCNXM"
TRUST = "system/etc/security/otacerts.zip"
TRUST_HASH = "1e706ea135c3428d20753a0c2a24916b7a3bb14eefdfb63d804b690a3703c32e"
TOOLS = "system/bin/"
LED = b"/sys/class/backlight/panel1-backlight/brightness"
MODULES = "system/lib/modules/"
FIRMWARE = "system/etc/firmware/"
SHA = lambda b: hashlib.sha256(b).hexdigest()
PROP = {
    "ro.adb.secure": "1",
    "ro.secure": "1",
    "ro.debuggable": "0",
    "persist.sys.usb.config": "none",
    "ro.product.device": "zizhan",
    "ro.product.model": "22061218C",
    "ro.product.manufacturer": "Xiaomi",
    "ro.product.brand": "Xiaomi",
    "ro.product.board": "taro",
    "ro.board.platform": "taro",
    "ro.build.product": "zizhan",
    "ro.twrp.target": "zizhan",
    "ro.twrp.stock": ROM,
    "ro.build.version.incremental": ROM,
    "ro.build.version.security_patch": "2025-04-01",
    "ro.vendor.build.security_patch": "2025-04-01",
    "ro.virtual_ab.enabled": "true",
    "ro.build.ab_update": "true",
    "ro.boot.dynamic_partitions": "true",
    "ro.build.user": "builder",
    "ro.build.host": "zizhan",
}
ADB_START = re.compile(
    rb"^[ \t]*(?:(?:start|restart)\s+adbd\b|setprop\s+(?:service\.adb\.root|sys\.usb\.config)\s+(?:1\b|[^\n]*adb))[^\n]*$",
    re.M,
)


def properties(rd, version):
    out = []
    for line in file(rd, "prop.default").decode().splitlines():
        k, _, v = line.partition("=")
        if k.strip() in PROP or k.startswith("#") or not k.strip():
            continue
        if k.endswith(".security_patch"):
            v = "2025-04-01"
        v = v.replace("99.87.36", version).replace("2099-12-31", "2025-04-01")
        out.append(k + "=" + v)
    out.extend(f"{k}={v}" for k, v in PROP.items())
    add(rd, "prop.default", ("\n".join(out) + "\n").encode())


def prepare_inputs(work, legacy=False):
    raw, stock = load(work / "stock/recovery.img")
    require(SHA(raw) == RECOVERY, "incorrect stock image")
    files = {
        TRUST: file(stock, TRUST),
        "system/etc/charger_fstab.qti": file(stock, "vendor/etc/charger_fstab.qti"),
        "system/etc/recovery.fstab": (DEVICE / "recovery.fstab").read_bytes(),
    }
    require(SHA(files[TRUST]) == TRUST_HASH, "wrong OTA certificate store")
    for name in stock:
        if name.startswith("vendor/lib/modules/") and name.endswith(".ko"):
            files[MODULES + Path(name).name] = file(stock, name)
    for name, expected in json.loads((HERE / "inputs.json").read_text()).items():
        content = (work / "resources" / name).read_bytes()
        require(SHA(content) == expected, "input digest mismatch " + name)
        if name.startswith("system/lib64/") or name == "lib64/libdrmfs.so":
            if legacy:
                files[name if name.startswith("system/") else "vendor/" + name] = content
            continue
        if name.startswith("lib64/"):
            if name.startswith("lib64/hw/") and (legacy or "hardware.boot@" in name):
                files["vendor/" + name] = content
            elif legacy or name.startswith(("lib64/libboot_control_", "lib64/librecovery_updater")):
                files["system/" + name] = content
            continue
        dest = MODULES if name.startswith("modules/") else FIRMWARE
        files[dest + Path(name).name] = content
    root = DEVICE / "recovery/root"
    for source in root.rglob("*"):
        if source.is_file():
            files[source.relative_to(root).as_posix()] = source.read_bytes()
    drivers = re.findall(rb"^\s*insmod (\S+)", files["init.recovery.qcom.rc"], re.M)
    require(
        len(drivers) == 9
        and set(p for p in files if p.endswith(".ko")) == {p.decode().lstrip("/") for p in drivers},
        "driver set mismatch",
    )
    require(sum(k.startswith(FIRMWARE) for k in files) == 4, "missing firmware")
    return raw[:4096], files


def configure(rd, files, version):
    for name in list(rd):
        if name.endswith("-timestamp") or name in {
            "ramdisk-files.txt",
            "ramdisk-files.sha256sum",
            "system/bin/overrideprops.sh",
            "system/bin/adbd",
        }:
            del rd[name]
    for name, data in files.items():
        if name.startswith("system/lib64/") and name.endswith(".so"):
            rd.pop("vendor/" + name[len("system/") :], None)
        add(rd, name, data, 0o750 if name.endswith(".rc") else 0o644)
    properties(rd, version)
    prep = "system/bin/prepdecrypt.sh"
    if prep in rd:
        rd[prep].data = (
            file(rd, prep)
            .replace(b"99.87.36", version.encode())
            .replace(b"2099-12-31", b"2025-04-01")
        )
    usb = b"\n".join(e.data for k, e in rd.items() if k.endswith(".rc"))
    if b"setprop sys.usb.controller " not in usb:
        rd["init.recovery.qcom.rc"].data += (
            b"\non init\n    setprop sys.usb.configfs 1\n"
            b"\non property:ro.boot.usbcontroller=*\n"
            b"    setprop sys.usb.controller ${ro.boot.usbcontroller}\n"
        )
        files["init.recovery.qcom.rc"] = rd["init.recovery.qcom.rc"].data
    for name, e in rd.items():
        if name.endswith(".rc") and stat.S_ISREG(e.mode):
            e.data = ADB_START.sub(b"    # No automatic recovery debug shell.", e.data)
    # An installed adbd service, even if disabled, could still be started by ctl.start.
    for name, e in rd.items():
        if name.endswith(".rc") and stat.S_ISREG(e.mode):
            e.data = re.sub(rb"(?m)^service adbd [^\n]*\n(?:[ \t]+[^\n]*\n)*", b"", e.data)
    return rd


def validate(rd, files):
    for name, original in files.items():
        require(file(rd, name) == original, "input changed: " + name)
    for path in ["init", "etc"]:
        require(
            rd[path].data == {"init": b"/system/bin/init", "etc": b"/system/etc"}[path],
            "unexpected path for " + path,
        )
    for name in [
        "system/bin/init",
        "system/bin/recovery",
        "system/bin/update_engine_sideload",
        "system/lib64/libminuitwrp.so",
    ]:
        elf = file(rd, name)
        require(elf[:5] == b"\x7fELF\x02" and elf[18:20] == b"\xb7\0", "not ARM64 " + name)
    require(
        b"DSI-2" in file(rd, "system/lib64/libminuitwrp.so")
        and b"fts-sec" in file(rd, "system/lib64/libminuitwrp.so"),
        "missing cover implementation",
    )
    require(LED in file(rd, "system/bin/recovery"), "missing cover backlight")
    require(SHA(file(rd, TRUST)) == TRUST_HASH, "OTA trust changed")
    require(
        {n for n in rd if n.endswith(".ko")} == {p for p in files if p.endswith(".ko")},
        "unexpected kernel module",
    )
    require(TOOLS + "adbd" not in rd, "debug daemon present")
    prop = file(rd, "prop.default").decode().splitlines()
    for k, v in PROP.items():
        require(
            [line for line in prop if line.startswith(k + "=")] == [k + "=" + v], "properties: " + k
        )
    for k, e in rd.items():
        if k.endswith(".rc") and stat.S_ISREG(e.mode):
            require(not ADB_START.search(e.data) and b"service adbd " not in e.data, "adbd: " + k)
    require(b"/etc/firmware/" in file(rd, "system/etc/ueventd.rc"), "firmware search path missing")
    rc = file(rd, "system/etc/init/hw/init.rc")
    require(b"import /init.recovery.${ro.hardware}.rc" in rc, "missing device init import")
    require(0 <= rc.find(b"trigger early-boot") < rc.find(b"trigger boot"), "startup order")
    require(
        any(
            b"service recovery /system/bin/recovery" in v.data
            for k, v in rd.items()
            if k.endswith(".rc")
        ),
        "recovery service missing",
    )
    require("system/etc/twrp.fstab" not in rd, "unexpected alternate mount table")
    require("twres/languages/zh_CN.xml" in rd, "missing Simplified Chinese translation")


def seal(header, rd, files, dest, key, version):
    require(not dest.exists(), "choose a fresh output directory")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        target = Path(tmp) / "recovery.img"
        pub = Path(tmp) / "avb.pub.pem"
        validate(rd, files)
        target.write_bytes(image(header, rd))
        subprocess.run(["openssl", "pkey", "-in", key, "-pubout", "-out", pub], check=True)
        fingerprint = f"Xiaomi/twrp_zizhan/zizhan:{version}/cover/{ROM}:user/test-keys"
        subprocess.run(
            [
                "avbtool",
                "add_hash_footer",
                "--image",
                target,
                "--partition_name",
                "recovery",
                "--partition_size",
                "104857600",
                "--algorithm",
                "SHA256_RSA4096",
                "--key",
                key,
                "--hash_algorithm",
                "sha256",
                "--rollback_index",
                "1",
                "--rollback_index_location",
                "0",
                "--prop",
                "com.android.build.recovery.fingerprint:" + fingerprint,
                "--prop",
                "com.android.build.recovery.os_version:" + version,
                "--prop",
                "com.android.build.recovery.security_patch:2025-04-01",
            ],
            check=True,
        )
        subprocess.run(["avbtool", "verify_image", "--image", target, "--key", pub], check=True)
        data, rebuilt = load(target)
        require(len(data) == 104857600 and data[-64:-60] == b"AVBf", "bad partition footer")
        require(data[:12] == header[:12] and data[16:1580] == header[16:1580], "header mismatch")
        require(rebuilt.keys() == rd.keys(), "ramdisk file list changed")
        for path, original in rd.items():
            entry = rebuilt[path]
            require(entry.data == original.data and entry.attrs[1:6] == original.attrs[1:6], path)
        validate(rebuilt, files)
        print(f"PASS: {len(rebuilt)} ramdisk entries verified. SHA256 {SHA(data)}")
        dest.mkdir()
        pub.rename(dest / pub.name)
        target.rename(dest / target.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("intermediate", type=Path)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    _, rd = load(args.intermediate)
    require(b"zizhan" in file(rd, "prop.default"), "not a zizhan CI image")
    header, files = prepare_inputs(args.work)
    configure(rd, files, "14")
    seal(header, rd, files, args.out, args.key, "14")


if __name__ == "__main__":
    main()
