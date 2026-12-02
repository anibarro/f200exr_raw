# How it works

How the firmware update file is built, how the patches were found, and what
has and has not been proven. Offsets are positions in `FPUPDATE.DAT` unless
stated otherwise.

## The update file

The official `FPUPDATE.DAT` for Ver 1.20 is 13,304,784 bytes:

```
0x000000  u32  3              container type
0x000004  512  ASCII          model block: double-hex-encoded "2541" "2551"
0x000204  u32  1              version, major
0x000208  u32  0x20           version, minor   ("1.20")
0x00020C  u32  0x913A11F6     payload checksum
0x000240  u32  0x00CB0020     payload length
0x000244  u32  0x00CB0020     payload length (again)
0x000248  u32  0x00000154     trailer length
0x00024C  u32  0xFFFFC8F5     trailer checksum
0x00025C  ...                 payload, every byte stored XOR 0xFF
0xCB027C  ...                 trailer, stored as is
0xCB03D0                      end of file (0x25C + 0xCB0020 + 0x154)
```

The payload is the camera's whole program: ARM code, little-endian, 32-bit
ARM mode (no Thumb). Inverting every byte gives the image the CPU runs.
`2541` is the F200EXR's internal model code. The second code, `2551`, is a
model the same update also covers.

### Checksums

The camera's own updater checks the file (functions at file `0x2e39c8` and
`0x2e3a48`). Both checksums are the bitwise NOT of a plain byte sum, not a
CRC:

```python
payload = ~sum(b ^ 0xFF for b in f[0x25C : 0x25C + length]) & 0xFFFFFFFF
trailer = ~sum(f[0xCB027C : 0xCB027C + 0x154])              & 0xFFFFFFFF
```

Both formulas reproduce the stored values of the official file exactly. The
patches change only the payload, so the tool recomputes the payload checksum.
The version field lies outside both checksummed areas.

The updater's complete list of checks: the file can be read; the container
type is 3; the payload fits in flash; and both checksums match. The model
block is copied but never compared.

### Version

The updater code does not compare versions, but the camera does: a file whose
version is not higher than the installed one is refused with **"Latest
firmware is already installed"**, before anything is written. This was found
on the real camera (an early build with the official 1.20 number was
refused) and confirmed by every later flash.

The minor version is shown as hex digits: `0x30` appears as "1.30". The tool
writes `--version 1.NN` as major 1, minor `0xNN`, and accepts 1.21 to 1.99.
Versions with a major number of 2 or more were never tried, so the tool does
not allow them.

## Finding the patches

The firmware was analysed with Ghidra (static analysis), Capstone
(disassembly) and Unicorn (emulation). Useful facts for anyone continuing:

- Code addresses: `RAM = file offset + 0x80000`, the convention used in the
  disassembly below. The data and pointer tables resolve at
  `file offset + 0xdda4`. All branches are PC-relative, so both views agree
  on the code.
- `getParam(id)` (RAM `0x125454`) returns byte `id` of the factory parameter
  array at RAM `0x5194dc`. That array is loaded from flash at boot and only
  saved by service code.
- The firmware still contains its debug trace strings, the service menu
  strings (`RawDebug Mode`, `EEPROMSetting Mode`, ...), a `.RAF` file type
  and `CCD-RAW` EXIF values, but the consumer quality menu only offers
  FINE / NORMAL / BASIC.

### The dump gate (option 1)

Starting from the debug-dump file extensions (`.raw`, `.am`, ...), the writer
(file `0x30efb0`) leads to its only caller with a type argument, the gate at
file `0x30eebc`. The gate tests one bit of `getParam(0xC4)` per type:

```
file 0x30ef58   e3a000c4   mov  r0, #0xc4
file 0x30ef5c   ebf6593c   bl   getParam        ; patched
file 0x30ef60   e1140000   tst  r4, r0          ; r4 = 1 << type
```

Nothing in the firmware writes parameter `0xC4`. The capture sequence calls
the gate after each stage, with types 0 to 7 (table in
[OPTION_DEBUG_MENU.md](OPTION_DEBUG_MENU.md#the-dump-bits)). Types 2 and 3
come from the same function (file `0x32a6a0`, `which` = 0 or 1), after the
correction pass, for the main and the sub set. Option 1 replaces the call
with `mov r0, #0x0C` (or `#0x08`).

### The service menu (option 2)

Starting from the `RawDebug Mode` string, its pointer leads to the menu
renderer and controller, and from there to the enable function at file
`0x1edf50`. That function is called on every event by the `ui` task, an RTOS
task registered at boot. The sub-mode byte it checks, at RAM
`0x4ff368 + 0x75`, is filled once at boot from `getParam(0xD023)`:

```
file 0x0fc694   mov  r0, #0xd000
file 0x0fc698   add  r0, r0, #0x23
file 0x0fc69c   bl   getParam        ; patched to: mov r0, #1
file 0x0fc6a0   strb r0, [r6, #0x75]
```

The other four patches are in the enable function. They are listed and
explained in [OPTION_DEBUG_MENU.md](OPTION_DEBUG_MENU.md#what-the-patch-changes).
The menu's write goes through `setParam` (RAM `0x125470`) into the same RAM
array. In sub-mode 1 the BACK handler does not save that array to flash,
which is why the setting resets.

## Every byte the tool changes

| Option | Offset | Official word | New word |
|---|---|---|---|
| `--raw` | `0x30EF5C` | `EBF6593C` | `E3A0000C` |
| `--raw-only` | `0x30EF5C` | `EBF6593C` | `E3A00008` |
| `--debug-menu` | `0x0FC69C` | `EBFEA36C` | `E3A00001` |
| | `0x1EDF68` | `E5D33075` | `E3A03001` |
| | `0x1EDF90` | `E5D33075` | `E3A03001` |
| | `0x1EDFC4` | `E51B301C` | `EA000024` |
| | `0x1EE0F0` | `E5D33075` | `E3A03001` |
| all | `0x208` | `00000020` | `000000NN` (version) |
| all with a patch | `0x20C` | `913A11F6` | recomputed |

The words are the CPU's view. In the file each is stored inverted (XOR
`0xFFFFFFFF`) and little-endian, as the tool handles. With `--restore`, only
the version changes (1 byte).

Before writing, the tool requires the input to be the official file (exact
size and SHA-256), validates its structure and checksums, and checks every
"official word" above. It then validates its own output the same way.

## Emulation

`verify/emulate.py` maps the de-inverted image into Unicorn at
`file offset + 0xdda4` (where the gate's jump tables resolve) and runs real
firmware functions from the files you give it:

1. **Boot**: the four instructions that fill the sub-mode byte, with
   `getParam` returning the retail value 0.
2. **Dump gate**: the gate for each of the 8 types, with parameter `0xC4` = 0
   as on retail cameras. The writer is replaced by a recorder, and lock,
   resource and correction helpers by stubs.
3. **Menu**: the enable function, with the sub-mode from test 1, and
   `isKeyPressed` returning "DOWN held" or "not held". Every call out of the
   function is a stub.

Expected output:

| File | Boot sub-mode | Gate saves | DOWN held | DOWN not held |
|---|---|---|---|---|
| official | 0 | nothing | closed | closed |
| `--raw` | 0 | `.am`, `.raw` | closed | closed |
| `--raw-only` | 0 | `.raw` | closed | closed |
| `--debug-menu` | 1 | nothing (until set in the menu) | **opens** | closed |
| `--restore` | 0 | nothing | closed | closed |

As a check of the method itself, the first menu attempt (sub-mode patch
only), which installed on the camera but never showed the menu, also stays
closed in the emulator. The emulator reproduces the real failure.

**What emulation proves**: the patched instructions do what they are meant
to, inside the real functions, with the real branches and tables.
**What it does not**: that the whole camera boots, or how the hardware
behaves (sensor readout, card writes, timing). It cannot boot the firmware:
it has no model of the camera's chip (a Fujitsu Milbeaut-type SoC), and boot
stops at the first hardware access. Hardware behaviour comes from the tests
on a real camera, summarised in the [README](../README.md#what-has-been-tested).

## Things still unknown

- What the untested dump types (`.cm`, `.cs`, `.cmp`, `.csp`, `.yc`) contain.
- Whether firmware versions other than 1.20 exist for this camera. The tool
  only knows 1.20.
- Whether major version numbers (2.xx) are accepted.
- Behaviour on other units, and in modes not listed in the option documents.
