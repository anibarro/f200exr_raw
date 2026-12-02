"""Tests for f200exr_patch.py.

The real firmware cannot be shipped, so these tests build a small synthetic
update file with the same container layout and the expected instructions at
the patch sites. Run:  python -m unittest discover tests
"""
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import f200exr_patch as P  # noqa: E402

PATCH_SITES = [(P.RAW_GATE, P.BL_GETPARAM_AT_GATE)] + [(o, w) for o, w, _, _ in P.PATCHES_DEBUG_MENU]


def synthetic_firmware():
    payload_len = 0x320000  # covers every patch site
    trailer = bytes(range(256)) + bytes(0x54)
    data = bytearray(P.PAYLOAD_START + payload_len + len(trailer))
    data[P.PAYLOAD_START:P.PAYLOAD_START + payload_len] = b"\xFF" * payload_len  # inverted zeros
    for off, word in PATCH_SITES:
        struct.pack_into("<I", data, off, word ^ 0xFFFFFFFF)
    data[P.PAYLOAD_START + payload_len:] = trailer
    struct.pack_into("<I", data, P.OFF_TYPE, 3)
    struct.pack_into("<II", data, P.OFF_VERSION_MAJOR, 1, 0x20)
    struct.pack_into("<I", data, P.OFF_PAYLOAD_LEN, payload_len)
    struct.pack_into("<I", data, P.OFF_PAYLOAD_LEN2, payload_len)
    struct.pack_into("<I", data, P.OFF_TRAILER_LEN, len(trailer))
    struct.pack_into("<I", data, P.OFF_PAYLOAD_SUM, P.payload_checksum(data))
    struct.pack_into("<I", data, P.OFF_TRAILER_SUM, P.trailer_checksum(data))
    return bytes(data)


def build(stock, **kw):
    return P.build(stock, expected_sha256=None, **kw)


class PatchTest(unittest.TestCase):
    def setUp(self):
        self.stock = synthetic_firmware()
        P.check_container(self.stock, "synthetic")

    def changed(self, out):
        return [i for i in range(len(out)) if out[i] != self.stock[i]]

    def test_raw_and_am(self):
        out, _ = build(self.stock, raw="raw+am", version=(1, 0x30))
        self.assertEqual(P.read_instruction(out, P.RAW_GATE), P.MOV_R0_RAW_AM)
        P.check_container(out, "output")

    def test_raw_only(self):
        out, _ = build(self.stock, raw="raw", version=(1, 0x30))
        self.assertEqual(P.read_instruction(out, P.RAW_GATE), P.MOV_R0_RAW)

    def test_debug_menu_changes_only_its_sites(self):
        out, _ = build(self.stock, debug_menu=True, version=(1, 0x30))
        for off, _, new, _ in P.PATCHES_DEBUG_MENU:
            self.assertEqual(P.read_instruction(out, off), new)
        self.assertEqual(P.read_instruction(out, P.RAW_GATE), P.BL_GETPARAM_AT_GATE)
        allowed = set(range(P.OFF_VERSION_MAJOR, P.OFF_PAYLOAD_SUM + 4))
        for off, _, _, _ in P.PATCHES_DEBUG_MENU:
            allowed |= set(range(off, off + 4))
        self.assertTrue(set(self.changed(out)) <= allowed)

    def test_restore_only_changes_version(self):
        out, _ = build(self.stock, version=(1, 0x60))
        self.assertEqual(self.changed(out), [P.OFF_VERSION_MINOR])
        self.assertEqual(struct.unpack_from("<I", out, P.OFF_VERSION_MINOR)[0], 0x60)

    def test_raw_and_debug_menu_are_exclusive(self):
        with self.assertRaises(P.PatchError):
            build(self.stock, raw="raw+am", debug_menu=True, version=(1, 0x30))

    def test_checksum_is_the_updaters(self):
        out, _ = build(self.stock, raw="raw+am", version=(1, 0x30))
        n = struct.unpack_from("<I", out, P.OFF_PAYLOAD_LEN)[0]
        expected = ~sum(b ^ 0xFF for b in out[P.PAYLOAD_START:P.PAYLOAD_START + n]) & 0xFFFFFFFF
        self.assertEqual(struct.unpack_from("<I", out, P.OFF_PAYLOAD_SUM)[0], expected)

    def test_refuses_unexpected_instruction(self):
        bad = bytearray(self.stock)
        struct.pack_into("<I", bad, P.RAW_GATE, 0x12345678)
        struct.pack_into("<I", bad, P.OFF_PAYLOAD_SUM, P.payload_checksum(bad))
        with self.assertRaises(P.PatchError):
            build(bytes(bad), raw="raw")

    def test_refuses_bad_checksum(self):
        bad = bytearray(self.stock)
        bad[P.PAYLOAD_START + 10] ^= 1
        with self.assertRaises(P.PatchError):
            build(bytes(bad), raw="raw")

    def test_refuses_anything_but_the_official_file(self):
        with self.assertRaises(P.PatchError):
            P.build(self.stock, raw="raw")  # real SHA-256 check

    def test_versions(self):
        self.assertEqual(P.parse_version("1.30"), (1, 0x30))
        self.assertEqual(P.parse_version("1.99"), (1, 0x99))
        for bad in ("1.20", "1.10", "1.3", "2.00", "1.3a", "130"):
            with self.assertRaises(P.PatchError):
                P.parse_version(bad)

    def test_command_line(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "FPUPDATE.DAT")
            with open(src, "wb") as f:
                f.write(self.stock)
            # The command line insists on the official file.
            self.assertEqual(P.main([src, "--raw"]), 1)
            self.assertEqual(P.main([src, "--version", "1.30"]), 1)  # no option chosen
            self.assertEqual(P.main([src, "--raw", "--restore"]), 1)
            self.assertEqual(P.main([src, "--raw", "--debug-menu"]), 1)
            self.assertFalse(os.path.exists(os.path.join(tmp, "patched")))


if __name__ == "__main__":
    unittest.main()
