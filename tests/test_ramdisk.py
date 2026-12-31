"""Offline checks with synthetic in-memory ramdisks. No device or firmware needed."""

import stat
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ramdisk
from assemble import properties, PROP


class RamdiskTests(unittest.TestCase):
    def setUp(self):
        self.rd = {}
        ramdisk.add(self.rd, "system/bin/demo", b"test", 0o750)
        ramdisk.add(self.rd, "etc", b"/system/etc")
        self.rd["etc"].attrs[1] = stat.S_IFLNK | 0o777

    def test_newc_roundtrip(self):
        new = ramdisk.decode(ramdisk.encode(self.rd))
        self.assertEqual(set(new), set(self.rd))
        for item in self.rd:
            self.assertEqual(self.rd[item].mode, new[item].mode)
            self.assertEqual(self.rd[item].data, new[item].data)

    def test_rejects_name_collisions_and_traversal(self):
        for path in ["etc/file", "../test", "/bin/demo", "bin//demo", "system/bin/demo/dir"]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                ramdisk.add(self.rd, path, b"test")

    def test_rejects_truncated_archive(self):
        compressed = ramdisk.encode(self.rd)
        with self.assertRaises(ValueError):
            ramdisk.decode(compressed[:-5])
        with self.assertRaises(ValueError):
            ramdisk.decode(ramdisk.unpack(compressed) + b"unaccounted")

    def test_only_ramdisk_length_and_signature_fields_change(self):
        header = bytearray(4096)
        header[:8] = b"ANDROID!"
        struct.pack_into("<IIII", header, 8, 0, 4096, 654321, 1584)
        struct.pack_into("<I", header, 40, 4)
        blob = ramdisk.image(header, self.rd)
        self.assertEqual(len(blob) % 4096, 0)
        self.assertEqual(blob[:12], header[:12])
        self.assertEqual(blob[16:1580], header[16:1580])
        self.assertEqual(struct.unpack_from("<I", blob, 1580)[0], 0)

    def test_properties_are_unique(self):
        data = b"ro.secure=0\nro.debuggable=1\nro.secure=0\npersist.sys.usb.config=adb\n"
        ramdisk.add(self.rd, "prop.default", data)
        properties(self.rd, "14")
        lines = self.rd["prop.default"].data.decode().splitlines()
        for k, v in PROP.items():
            self.assertEqual([s for s in lines if s.startswith(k + "=")], [k + "=" + v])


if __name__ == "__main__":
    unittest.main()
