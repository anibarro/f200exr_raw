#!/usr/bin/env python3
"""f200exr_patch.py - patch the official FinePix F200EXR firmware (Ver 1.20).

This tool contains no Fujifilm code. It reads the official update file that
you download from Fujifilm, checks that it is exactly that file, changes a few
instructions, fixes the checksum and writes a new FPUPDATE.DAT.

Options (choose one):

  --raw         Save the sensor data as DSCFnnnn.RAW (and, by default, the
                second EXR pixel set as DSCFnnnn.AM) on every shot.
  --raw-only    Like --raw, but only the .RAW file (no .AM).
  --debug-menu  Holding DOWN in shooting live view opens Fujifilm's hidden
                "RawDebug Mode" menu, where you can change the value of
                factory parameter 0xC4 (the debug-dump switch) at will.
                Not combinable with --raw: the RAW patch makes the camera
                stop reading 0xC4, so the menu would have no effect.
  --restore     No changes: the official firmware with a higher version
                number, to go back to stock after flashing a patched file.

  --version 1.NN   Version written into the file (default 1.30). The camera
                   only installs a file whose version is HIGHER than the one
                   it is running (see Setup > Firmware on the camera).

Examples:
  python f200exr_patch.py FPUPDATE.DAT --raw --version 1.30
  python f200exr_patch.py FPUPDATE.DAT --debug-menu --version 1.40
  python f200exr_patch.py FPUPDATE.DAT --restore --version 1.60
  python f200exr_patch.py              (asks questions, for double-click use)

The result is written to patched/FPUPDATE.DAT next to the input (the camera
needs that exact file name), unless you give --output.

Read README.md before flashing. Flashing modified firmware can brick the
camera; you do it at your own risk.
"""
import argparse
import hashlib
import os
import struct
import sys

TOOL_VERSION = "1.0"

# ----------------------------------------------------------------------------
# The official file this tool accepts
# ----------------------------------------------------------------------------

STOCK_SIZE = 13_304_784
STOCK_SHA256 = "7d1d372c1b9a1d02ffeb737d50f193e3dd84760bdebc49f4b7ab730cbc4d092e"
STOCK_VERSION = (1, 0x20)  # Ver 1.20

# Container layout (all offsets are in FPUPDATE.DAT)
OFF_TYPE = 0x000           # u32, 3
OFF_VERSION_MAJOR = 0x204  # u32
OFF_VERSION_MINOR = 0x208  # u32, shown as hex digits: 0x20 = "1.20"
OFF_PAYLOAD_SUM = 0x20C    # u32, ~sum of the de-inverted payload bytes
OFF_PAYLOAD_LEN = 0x240    # u32
OFF_PAYLOAD_LEN2 = 0x244   # u32, same value
OFF_TRAILER_LEN = 0x248    # u32
OFF_TRAILER_SUM = 0x24C    # u32, ~sum of the trailer bytes (stored plain)
PAYLOAD_START = 0x25C      # payload is stored inverted (every byte XOR 0xFF)

# ----------------------------------------------------------------------------
# Patches: (file offset, original instruction, new instruction, explanation)
# Instructions are 32-bit ARM words as the CPU sees them (after inversion).
# ----------------------------------------------------------------------------

# Debug-dump gate (the only reader of factory parameter 0xC4):
#     mov  r0, #0xC4
#     bl   getParam           <- replaced: r0 = fixed bitmask
#     tst  r4, r0             ; r4 = 1 << file type
# Bit 0x08 = .RAW (sub EXR pixel set), bit 0x04 = .AM (main EXR pixel set).
RAW_GATE = 0x30EF5C
BL_GETPARAM_AT_GATE = 0xEBF6593C
MOV_R0_RAW = 0xE3A00008         # mov r0, #0x08
MOV_R0_RAW_AM = 0xE3A0000C      # mov r0, #0x0C

PATCHES_DEBUG_MENU = [
    (0x0FC69C, 0xEBFEA36C, 0xE3A00001,
     "boot: debug sub-mode byte = 1 instead of getParam(0xD023)"),
    (0x1EDF68, 0xE5D33075, 0xE3A03001,
     "menu enable: sub-mode range check reads 1"),
    (0x1EDF90, 0xE5D33075, 0xE3A03001,
     "menu enable: sub-mode != 0 check reads 1"),
    (0x1EDFC4, 0xE51B301C, 0xEA000024,
     "menu enable: after 'DOWN held', jump past the event/slot/mode checks"),
    (0x1EE0F0, 0xE5D33075, 0xE3A03001,
     "menu dispatch: sub-mode 1 = RawDebug Mode (address 0xC4, value editable)"),
]


class PatchError(Exception):
    pass


def u32(data, off):
    return struct.unpack_from("<I", data, off)[0]


def put_u32(data, off, value):
    struct.pack_into("<I", data, off, value & 0xFFFFFFFF)


def payload_checksum(data):
    length = u32(data, OFF_PAYLOAD_LEN)
    # ~sum(b ^ 0xFF) == ~(255 * n - sum(b))
    raw_sum = sum(data[PAYLOAD_START:PAYLOAD_START + length])
    return ~(255 * length - raw_sum) & 0xFFFFFFFF


def trailer_checksum(data):
    start = PAYLOAD_START + u32(data, OFF_PAYLOAD_LEN)
    return ~sum(data[start:start + u32(data, OFF_TRAILER_LEN)]) & 0xFFFFFFFF


def read_instruction(data, off):
    return u32(data, off) ^ 0xFFFFFFFF


def write_instruction(data, off, word):
    put_u32(data, off, word ^ 0xFFFFFFFF)


def check_container(data, label):
    """Structure and both checksums, as the camera's updater checks them."""
    if len(data) < PAYLOAD_START:
        raise PatchError("%s: file too small to be a firmware update" % label)
    plen, tlen = u32(data, OFF_PAYLOAD_LEN), u32(data, OFF_TRAILER_LEN)
    problems = []
    if u32(data, OFF_TYPE) != 3:
        problems.append("container type is not 3")
    if u32(data, OFF_PAYLOAD_LEN2) != plen:
        problems.append("the two payload length fields differ")
    if PAYLOAD_START + plen + tlen != len(data):
        problems.append("lengths do not add up to the file size")
    elif payload_checksum(data) != u32(data, OFF_PAYLOAD_SUM):
        problems.append("payload checksum is wrong")
    elif trailer_checksum(data) != u32(data, OFF_TRAILER_SUM):
        problems.append("trailer checksum is wrong")
    if problems:
        raise PatchError("%s: %s" % (label, "; ".join(problems)))


def parse_version(text):
    """'1.30' -> (1, 0x30). Two decimal digits after the dot, 1.21 .. 1.99."""
    try:
        major, minor = text.strip().split(".")
        if major != "1" or len(minor) != 2 or not minor.isdigit():
            raise ValueError
    except ValueError:
        raise PatchError("version must look like 1.30 (1.21 to 1.99), got %r" % text)
    value = int(minor, 16)  # shown as hex digits: "1.30" is stored as 0x30
    if value <= STOCK_VERSION[1]:
        raise PatchError("version must be higher than the official 1.20")
    return 1, value


def version_text(major, minor):
    return "%d.%02x" % (major, minor)


def build(stock, raw=None, debug_menu=False, version=(1, 0x30), expected_sha256=STOCK_SHA256):
    """Return (patched bytes, list of change descriptions).

    raw: None, "raw" or "raw+am". raw and debug_menu cannot both be set.
    """
    if raw and debug_menu:
        raise PatchError("--raw and --debug-menu cannot be combined: with the RAW patch the "
                         "camera no longer reads parameter 0xC4, the only value the menu edits")
    data = bytearray(stock)
    if expected_sha256 is not None:
        if len(data) != STOCK_SIZE or hashlib.sha256(data).hexdigest() != expected_sha256:
            raise PatchError(
                "this is not the official F200EXR Ver 1.20 FPUPDATE.DAT "
                "(size %d, SHA-256 %s).\nThe tool only patches that exact file; "
                "a different or already-patched file would put instructions in "
                "the wrong places." % (len(data), hashlib.sha256(data).hexdigest()))
    check_container(data, "input")
    if (u32(data, OFF_VERSION_MAJOR), u32(data, OFF_VERSION_MINOR)) != STOCK_VERSION:
        raise PatchError("input is not version 1.20")

    plan = []
    if raw:
        word = MOV_R0_RAW_AM if raw == "raw+am" else MOV_R0_RAW
        plan.append((RAW_GATE, BL_GETPARAM_AT_GATE, word,
                     "dump gate: save %s on every shot" % (".RAW + .AM" if raw == "raw+am" else ".RAW")))
    if debug_menu:
        plan.extend(PATCHES_DEBUG_MENU)

    # Every original instruction must be exactly what we expect, before
    # anything is changed.
    for off, original, _, what in plan:
        found = read_instruction(data, off)
        if found != original:
            raise PatchError("unexpected instruction 0x%08x at 0x%06x (%s); expected 0x%08x"
                             % (found, off, what, original))

    changes = []
    for off, original, new, what in plan:
        write_instruction(data, off, new)
        changes.append("0x%06x  %08x -> %08x  %s" % (off, original, new, what))

    put_u32(data, OFF_VERSION_MAJOR, version[0])
    put_u32(data, OFF_VERSION_MINOR, version[1])
    changes.append("version 1.20 -> %s" % version_text(*version))

    old_sum = u32(data, OFF_PAYLOAD_SUM)
    put_u32(data, OFF_PAYLOAD_SUM, payload_checksum(data))
    changes.append("payload checksum 0x%08x -> 0x%08x" % (old_sum, u32(data, OFF_PAYLOAD_SUM)))

    # Check the result the way the camera will.
    check_container(data, "output")
    for off, _, new, _ in plan:
        if read_instruction(data, off) != new:
            raise PatchError("internal error: patch at 0x%06x did not apply" % off)
    differing = sum(1 for a, b in zip(stock, data) if a != b)
    changes.append("%d bytes differ from the official file" % differing)
    return bytes(data), changes


# ----------------------------------------------------------------------------
# Command line
# ----------------------------------------------------------------------------

def ask(prompt, choices):
    while True:
        answer = input(prompt).strip().lower()
        if answer in choices:
            return answer
        print("  please type one of: %s" % ", ".join(choices))


def interactive(path=None):
    print("F200EXR firmware patcher %s\n" % TOOL_VERSION)
    if path:
        print("Official firmware file: %s" % path)
    else:
        # Double-clicked: look next to the program (the .exe, or this script).
        here = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
        default = os.path.join(here, "FPUPDATE.DAT")
        print("Tip: you can also drag FPUPDATE.DAT onto this program.")
        path = input("Official firmware file [%s]: " % default).strip().strip('"') or default
    print("\nWhat should the new firmware do?")
    print("  1  Save RAW on every shot (.RAW + .AM)")
    print("  2  Save RAW on every shot (.RAW only)")
    print("  3  Open the RawDebug menu by holding DOWN")
    print("  4  Nothing: official firmware with a higher version (go back to stock)")
    choice = ask("Choice [1-4]: ", ["1", "2", "3", "4"])
    print("\nThe camera only installs a version higher than the one it runs")
    print("(Setup menu > firmware version). Official = 1.20.")
    version = input("Version to write [1.30]: ").strip() or "1.30"
    args = [path, "--version", version]
    args += {"1": ["--raw"], "2": ["--raw-only"], "3": ["--debug-menu"],
             "4": ["--restore"]}[choice]
    return args


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    # No arguments (double-click) or only a file (dropped onto the program):
    # ask the remaining questions.
    interactive_run = not argv or (len(argv) == 1 and not argv[0].startswith("-"))
    if interactive_run:
        argv = interactive(argv[0] if argv else None)

    parser = argparse.ArgumentParser(
        description="Patch the official FinePix F200EXR firmware (Ver 1.20).",
        epilog="See README.md before flashing.")
    parser.add_argument("input", help="official FPUPDATE.DAT (Ver 1.20)")
    parser.add_argument("--raw", action="store_true", help="save .RAW + .AM on every shot")
    parser.add_argument("--raw-only", action="store_true", help="save .RAW only on every shot")
    parser.add_argument("--debug-menu", action="store_true", help="hold DOWN to open RawDebug Mode")
    parser.add_argument("--restore", action="store_true", help="no patches, only a higher version")
    parser.add_argument("--version", default="1.30", help="version to write, 1.21..1.99 (default 1.30)")
    parser.add_argument("--output", help="output file (default: patched/FPUPDATE.DAT next to the input)")
    args = parser.parse_args(argv)

    try:
        chosen = [n for n, on in (("--raw", args.raw), ("--raw-only", args.raw_only),
                                  ("--debug-menu", args.debug_menu), ("--restore", args.restore)) if on]
        if len(chosen) != 1:
            raise PatchError("choose exactly one of --raw, --raw-only, --debug-menu, --restore"
                             + (" (got %s)" % " ".join(chosen) if chosen else ""))
        version = parse_version(args.version)
        with open(args.input, "rb") as f:
            stock = f.read()
        raw = "raw+am" if args.raw else ("raw" if args.raw_only else None)
        patched, changes = build(stock, raw=raw, debug_menu=args.debug_menu, version=version)

        output = args.output or os.path.join(os.path.dirname(os.path.abspath(args.input)),
                                             "patched", "FPUPDATE.DAT")
        if os.path.abspath(output) == os.path.abspath(args.input):
            raise PatchError("output would overwrite the official file; choose another --output")
        os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
        with open(output, "wb") as f:
            f.write(patched)
        with open(output, "rb") as f:
            if f.read() != patched:
                raise PatchError("the written file does not read back correctly")
        check_container(patched, "written file")
    except (PatchError, OSError) as e:
        print("ERROR: %s" % e)
        if interactive_run:
            input("\nPress Enter to close.")
        return 1

    print("Input : official F200EXR Ver 1.20 (SHA-256 verified)")
    for line in changes:
        print("  " + line)
    print("Output: %s" % output)
    print("SHA-256 %s" % hashlib.sha256(patched).hexdigest())
    print("\nCopy it to the root of a formatted SD card, keep the name FPUPDATE.DAT,")
    print("use a fully charged battery, and do not turn the camera off while it updates.")
    if interactive_run:
        input("\nPress Enter to close.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
