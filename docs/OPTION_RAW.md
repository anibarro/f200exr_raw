# Option 1: RAW always on (`--raw`, `--raw-only`)

```
python f200exr_patch.py FPUPDATE.DAT --raw --version 1.30        # .RAW + .AM
python f200exr_patch.py FPUPDATE.DAT --raw-only --version 1.30   # .RAW only
```

## What changes

One instruction. The firmware has a factory switch, parameter `0xC4`, that
tells the capture pipeline which engineering "dump" files to write. It is a
bit mask, one bit per file type (full table in
[OPTION_DEBUG_MENU.md](OPTION_DEBUG_MENU.md#the-dump-bits)). On every camera
it is 0, so nothing is dumped.

Exactly one function reads that parameter: the dump gate at file offset
`0x30eebc`. The capture pipeline calls it 9 times per shot, once for each
kind of buffer it could dump:

```
mov   r0, #0xC4
bl    getParam            ; r0 = factory parameter 0xC4      <-- replaced
tst   r4, r0              ; r4 = 1 << file type
...                       ; bit clear: return; bit set: write the buffer
```

The patch replaces the call with a constant:

| | instruction | meaning |
|---|---|---|
| official | `bl getParam` (`EBF6593C`) | read the factory switch (0) |
| `--raw` | `mov r0, #0x0C` (`E3A0000C`) | bits 0x08 (`.RAW`) + 0x04 (`.AM`) |
| `--raw-only` | `mov r0, #0x08` (`E3A00008`) | bit 0x08 (`.RAW`) |

Nothing else changes. Because the switch is not stored anywhere, nothing is
written to the camera's factory parameter memory, and returning to stock
(`--restore`) undoes it completely.

## What you get per shot

The Super CCD EXR sensor has two interleaved sets of photosites, which the
firmware calls **main** and **sub**. Both are read on every full capture and
pass through the same correction step (amplifier and defect correction).
After that step, the dump gate is called for the main set as type 2
(extension `.am`, bit 0x04) and for the sub set as type 3 (`.raw`, bit 0x08).

The camera gives every file the next free number, so one shot uses up to
three numbers:

```
DSCF4168.AM    main set   (bit 0x04, --raw only)
DSCF4169.RAW   sub set    (bit 0x08)
DSCF4170.JPG   the normal JPEG, with all the EXIF data
```

What the sets contain depends on how the camera reads the sensor in that
mode (tested on one camera):

| Shooting mode | `--raw` writes | `--raw-only` writes |
|---|---|---|
| Auto, P, M, scene modes, EXR HR | `.AM` + `.RAW`, same exposure | `.RAW` |
| EXR DR at DR 400% / 800% | `.AM` (shorter exposure, about 2 EV darker) + `.RAW` | `.RAW` (the brighter one) |
| EXR DR at DR 100%, EXR SN | one `.AM`: both sets averaged by the sensor (binned readout) | nothing |
| EXR DR at DR 200% / AUTO | either of the rows above, decided by the camera per shot | same |

The `--raw` column was observed on the camera. The `--raw-only` column is
inferred from it, because the `.RAW` bit takes the same code path in both
builds. On hardware, `--raw-only` was checked in M mode (`.RAW` saved), and in
an EXR mode where it saved nothing, which matches the binned row.

In the binned modes the camera combines the two sets on the sensor, so there
is only one buffer, and it is the main one. That is why `--raw-only` saves
nothing in EXR SN, and why the `.AM` file is the one to keep.

The JPEG is not affected. It is built from the same buffers, in the same way
as on a stock camera.

## Files, sizes, card

- `.RAW` and normal `.AM`: 12,510,720 bytes each.
- Binned `.AM` (EXR SN, low DR): 12,637,440 bytes.
- A normal shot writes about 25 MB plus the JPEG. A fast SD/SDHC card helps
  the time between shots.
- The files have no header and no EXIF data: see
  [RAW_FILE_FORMAT.md](RAW_FILE_FORMAT.md). Use the JPEG numbered after them
  for the shooting data.

## Why the `.AM` file matters

The two sets are offset diagonally by half a photosite. Together they form a
grid with twice as many samples, rotated 45°. In normal modes, merging them
gives more real detail than either set alone, up to the 12 MP the JPEG has. In
EXR DR the darker `.AM` keeps the highlights that clip in the `.RAW`. With
`--raw-only` you get a 6 MP image from one set only.

[superccd](https://github.com/anibarro/superccd) does both merges.

## Is it safe?

- The change is in a function that only decides whether to write debug files.
  It has no other effect on capture or image processing.
- The camera's own code writes the files, as its factory engineers would.
- Tested on hardware: `--raw` in all the modes listed, and `--raw-only` in M
  mode. Both produce files that decode to correct images, and the camera works
  normally otherwise.
- Not tested: long-term use, every scene mode, movie mode, burst modes, very
  full or slow cards. If a mode behaves badly, flash `--restore`.

## Undoing it

```
python f200exr_patch.py FPUPDATE.DAT --restore --version <higher than now>
```
