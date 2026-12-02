#!/usr/bin/env python3
"""emulate.py - run the patched firmware code in an ARM emulator.

Optional check, for people who want to see the patches work before flashing.
It runs the REAL code from your FPUPDATE.DAT files (official and patched) in
Unicorn, an ARM CPU emulator, and prints what each one does:

  test 1  boot      the instruction that loads the debug sub-mode at start-up
  test 2  dump gate which file types a shot would save (.RAW, .AM, ...)
  test 3  menu      whether holding DOWN (or not) opens RawDebug Mode

Only the few functions involved are run, with everything around them
replaced by small stand-ins ("stubs"), so this proves the patched logic, not
that the whole camera boots. See docs/HOW_IT_WORKS.md.

Usage:
  pip install unicorn
  python verify/emulate.py FPUPDATE.DAT patched/FPUPDATE.DAT
"""
import struct
import sys

try:
    from unicorn import Uc, UcError, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_MEM_UNMAPPED
    from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1,
                                   UC_ARM_REG_R2, UC_ARM_REG_R6, UC_ARM_REG_SP)
except ImportError:
    sys.exit("This check needs Unicorn: pip install unicorn")

# The code is position-independent (PC-relative branches), but its jump and
# data tables only resolve when the image sits at RAM = file offset + 0xdda4.
BASE = 0xDDA4


def E(file_offset):
    """Emulator address of a file offset."""
    return file_offset + BASE


def C(code_ram):
    """Emulator address of a code address written as file + 0x80000."""
    return code_ram - 0x80000 + BASE


EXT = [".cm", ".cs", ".am", ".raw", ".cmp", ".csp", ".yc", ".pst"]
RET = 0x00F00000                       # sentinel return address
STACK = 0x03000000
GETPARAM = C(0x125454)                 # getParam(id): factory parameter byte

# Dump gate, file 0x30eebc(ctx, type, descriptor); writer file 0x30efb0.
GATE, WRITER = E(0x30EEBC), E(0x30EFB0)
GATE_STUBS = {C(0x3AD378): 0, C(0x3AD3DC): 0, C(0x3AE634): 0, C(0x3AE824): 0,
              C(0x3B34A0): 0, C(0x3B34B4): 0, C(0x178E70): 0, C(0x380BF4): 0,
              C(0x383478): 1}
CTX, DESC = 0x02000000, 0x02200000

# RawDebug enable function, file 0x1edf50, and its data.
MENU_FN = E(0x1EDF50)
MENU_END = E(0x1EE170)
IS_KEY_PRESSED = C(0x0F1DF8)
SETTINGS = 0x004FF368                  # +0x75 = debug sub-mode byte
UI_STATE = 0x004FF528                  # +0x2d74 = "debug menu active" flag
MENU_ACTIVE = UI_STATE + 0x2D74


def load(path):
    with open(path, "rb") as f:
        return bytes(b ^ 0xFF for b in f.read())  # undo the XOR 0xFF storage


class Emu:
    def __init__(self, image):
        u = self.u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        size = (len(image) + BASE + 0xFFFFF) & ~0xFFFFF
        u.mem_map(0, size)
        u.mem_write(BASE, image)
        u.mem_map(RET & ~0xFFF, 0x1000)
        for a in (CTX, DESC):
            u.mem_map(a, 0x100000)
        u.mem_map(STACK - 0x100000, 0x100000)
        self.stubs = {}          # address -> return value
        self.calls = []          # stubbed addresses, in order
        self.writes = []         # dump writer calls (type, address, size)
        self.hook = None
        u.hook_add(UC_HOOK_CODE, self._code)
        u.hook_add(UC_HOOK_MEM_UNMAPPED, self._bad)

    def _bad(self, u, access, addr, size, value, _):
        print("      !! unmapped access 0x%08x at pc 0x%08x" % (addr, u.reg_read(UC_ARM_REG_PC)))
        return False

    def _return(self, value):
        self.u.reg_write(UC_ARM_REG_R0, value)
        self.u.reg_write(UC_ARM_REG_PC, self.u.reg_read(UC_ARM_REG_LR))

    def _code(self, u, addr, size, _):
        if addr == RET:
            u.emu_stop()
            return
        if self.hook and self.hook(addr):
            return
        if addr == WRITER:
            self.writes.append(tuple(u.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2)))
            self._return(0)
        elif addr in self.stubs:
            self.calls.append(addr)
            self._return(self.stubs[addr])

    def w32(self, addr, value):
        self.u.mem_write(addr, struct.pack("<I", value))

    def r8(self, addr):
        return self.u.mem_read(addr, 1)[0]

    def r32(self, addr):
        return struct.unpack("<I", self.u.mem_read(addr, 4))[0]

    def call(self, fn, *args, until=RET, count=200000):
        for i, a in enumerate(args):
            self.u.reg_write(UC_ARM_REG_R0 + i, a)
        self.u.reg_write(UC_ARM_REG_SP, STACK - 0x100)
        self.u.reg_write(UC_ARM_REG_LR, RET)
        self.u.emu_start(fn, until, count=count)


def test_boot(image):
    """Run the start-up lines that fill the debug sub-mode byte."""
    e = Emu(image)
    e.stubs = {GETPARAM: 0}             # factory value of 0xD023: 0
    e.u.mem_write(SETTINGS, bytes(0x100))
    e.u.reg_write(UC_ARM_REG_R6, SETTINGS)
    # file 0x0fc694: mov r0,#0xd000 / add r0,#0x23 / bl getParam / strb r0,[r6,#0x75]
    e.u.reg_write(UC_ARM_REG_LR, RET)
    e.u.reg_write(UC_ARM_REG_SP, STACK - 0x100)
    e.u.emu_start(E(0x0FC694), E(0x0FC6A4))
    return e.r8(SETTINGS + 0x75), bool(e.calls)


def test_gate(image, param):
    result = []
    for t in range(8):
        e = Emu(image)
        e.stubs = dict(GATE_STUBS)
        e.stubs[GETPARAM] = param
        for off, v in ((0, 0), (4, 0x10000000), (8, 5760 * 2172), (0xC, 5760),
                       (0x10, 5760), (0x14, 2172), (0x18, 0)):
            e.w32(DESC + off, v)
        e.call(GATE, CTX, t, DESC)
        result.append((t, e.writes, e.calls.count(GETPARAM)))
    return result


def test_menu(image, submode, down_held):
    """Run the RawDebug enable function once, as the UI task does per event."""
    e = Emu(image)
    e.u.mem_write(SETTINGS, bytes(0x100))
    e.u.mem_write(UI_STATE, bytes(0x3000))
    e.u.mem_write(SETTINGS + 0x75, bytes([submode]))
    seen = []

    def outside(addr):
        # Any call that leaves the function is replaced by a stub.
        if MENU_FN <= addr < MENU_END:
            return False
        seen.append(addr)
        e._return(1 if (addr == IS_KEY_PRESSED and down_held) else 0)
        return True

    e.hook = outside
    try:
        e.call(MENU_FN)
    except UcError as err:
        return "fault: %s" % err, seen
    return e.r32(MENU_ACTIVE), seen


def main(paths):
    if not paths:
        print(__doc__)
        return 1
    for path in paths:
        image = load(path)
        major, minor = struct.unpack("<II", bytes(b ^ 0xFF for b in image[0x204:0x20C]))
        print("=" * 72)
        print("%s  (version %d.%02x)" % (path, major, minor))

        submode, called = test_boot(image)
        print("  test 1, boot: debug sub-mode byte = %d (%s)" %
              (submode, "read from factory parameter 0xD023" if called else "fixed by the patch"))

        print("  test 2, dump gate with factory parameter 0xC4 = 0x00 (as shipped):")
        saved = []
        for t, writes, reads in test_gate(image, 0x00):
            if writes:
                saved.append(EXT[t])
        reads = test_gate(image, 0x00)[3][2]
        print("      saves: %s   (parameter 0xC4 read: %s)" %
              (", ".join(saved) or "nothing", "yes" if reads else "no, replaced by the patch"))

        print("  test 3, RawDebug menu (sub-mode byte as set at boot = %d):" % submode)
        for down in (False, True):
            active, seen = test_menu(image, submode, down)
            asked_key = IS_KEY_PRESSED in seen
            state = ("OPENS" if active == 1 else "stays closed") if not isinstance(active, str) else active
            print("      DOWN %-8s -> menu %s%s" % ("held" if down else "not held", state,
                                                   "" if asked_key else "  (key never checked)"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
