# f200exr_raw

RAW files from the **Fujifilm FinePix F200EXR**, a 2009 compact that never had
a RAW mode. The camera's firmware still contains Fujifilm's own engineering
tools, which can write the sensor data to the card. This tool patches the
**official** firmware update so that you can use them.

There is **no firmware in this repository**. You download the official update
from Fujifilm, and `f200exr_patch.py` changes a few instructions in it on your
own computer.

> **To process the RAW files, use [superccd](https://github.com/anibarro/superccd)**
> ([download](https://github.com/anibarro/superccd/releases/latest)), a companion
> project by the same author. No other raw developer can open these files. superccd
> reads them directly, combines both EXR pixel sets, and exports DNG, TIFF, JPEG or
> a `.RAF` that Lightroom and RawTherapee open. See
> [Processing the RAW files](#processing-the-raw-files-superccd).

> **Warning.** Flashing modified firmware can make the camera unusable, and
> there is no known recovery method for this model. Everything here was worked
> out by reverse engineering, not from Fujifilm documentation. You use it
> entirely at your own risk. Read this whole page before flashing anything.

## The two options

| | Option 1: RAW always on (`--raw`) | Option 2: debug menu (`--debug-menu`) |
|---|---|---|
| What it does | Every shot also saves the sensor data: `.RAW` and `.AM` | Holding **DOWN** in live view opens Fujifilm's hidden **RawDebug Mode** menu, where you set the debug-dump value yourself |
| RAW without extra steps | yes | no: set the value after every power-on |
| Survives power off | yes (it is in the firmware) | no: the value resets when the camera turns off |
| Other debug dumps | no | yes: any of the 8 dump types (see the docs) |
| Instructions changed | 1 | 5 |
| Docs | [docs/OPTION_RAW.md](docs/OPTION_RAW.md) | [docs/OPTION_DEBUG_MENU.md](docs/OPTION_DEBUG_MENU.md) |

There is also `--raw-only` (option 1 without the `.AM` file) and `--restore`
(the official firmware with a higher version number, to go back to stock).
Only one option can be chosen per file. Option 1 and option 2 do not combine:
option 1 makes the camera ignore the very value that the menu edits.

Most people want **option 1**. Option 2 is for experimenting.

## Quick start

1. **Get the official firmware**: FinePix F200EXR firmware **Ver 1.20**,
   `FPUPDATE.DAT`, 13,304,784 bytes, from Fujifilm's support site. The tool
   checks its SHA-256 and refuses any other file:
   `7d1d372c1b9a1d02ffeb737d50f193e3dd84760bdebc49f4b7ab730cbc4d092e`
2. **Check your camera's version** in its setup menu. The camera only installs
   a firmware whose version is **higher** than the one it runs. A camera on the
   official firmware shows 1.20 (or 1.00 if never updated).
3. **Get the tool**, either:
   - **Windows, no Python needed:** download `f200exr_patch.exe` from the
     [latest release](../../releases/latest). GitHub Actions builds it from
     this repository's source; the release page links to the build and gives
     its SHA-256. The exe is not code-signed, so Windows SmartScreen may warn
     about an unknown publisher: choose "More info" → "Run anyway".
   - **Any system:** install Python 3 (3.7 or newer, nothing else needed) and
     use `f200exr_patch.py` from this repository.
4. **Run it.** Put it in the same folder as `FPUPDATE.DAT`, double-click it
   (or drag `FPUPDATE.DAT` onto it) and answer the questions. Or use the
   command line:
   ```
   f200exr_patch.exe FPUPDATE.DAT --raw --version 1.30
   python f200exr_patch.py FPUPDATE.DAT --raw --version 1.30
   ```
   The result is `patched/FPUPDATE.DAT`.
5. **Flash it** exactly as Fujifilm's instructions for the official update say:
   copy `patched/FPUPDATE.DAT` to the root of a freshly formatted SD card
   (keep the name `FPUPDATE.DAT`), use a **fully charged battery**, start the
   update, and do **not** turn the camera off or open the battery door until
   it has finished.
6. **Check the version** in the setup menu: it now shows the one you chose.
7. **Shoot, then process the files with
   [superccd](https://github.com/anibarro/superccd/releases/latest)**: copy the
   whole `DCIM` folder (`.AM`, `.RAW` and `.JPG` together) and add the `.RAW`
   files to superccd.

### Choosing the version number

`--version` takes `1.21` to `1.99`; the default is `1.30`. It must be higher
than what the camera runs now. If it is not, the camera says
**"Latest firmware is already installed"** and changes nothing, which is
harmless: build again with a higher number.

Every flash raises the floor. Keep a note of the last version you flashed.
For example: official 1.20 → option 1 as 1.30 → back to stock as 1.40 →
option 2 as 1.50.

The number has no other meaning. The camera shows it in the setup menu and
compares it when you update. The firmware's code is the same whatever number
you choose.

### Going back to stock

```
python f200exr_patch.py FPUPDATE.DAT --restore --version 1.60
```

This writes the official firmware unchanged except for the version number
(one byte), with a version above whatever you flashed last. The official file
itself cannot go back on: it says 1.20, and the camera refuses that once it
runs anything higher.

## What you get

With option 1, every shot in every mode produces the normal JPEG plus raw
sensor files. The camera numbers them consecutively, so one shot uses up to
three numbers:

| Shooting mode | Files per shot |
|---|---|
| M, P, Auto, scenes, EXR HR | `DSCFnnnn.AM`, `DSCFnnnn+1.RAW`, `DSCFnnnn+2.JPG` |
| EXR DR at DR 400% / 800% | `.AM` (darker, shorter exposure) + `.RAW` + `.JPG` |
| EXR DR at DR 100%, EXR SN (low noise) | one `.AM` (the two pixel sets already averaged) + `.JPG` |
| EXR DR at DR 200% or AUTO | either of the two rows above, shot by shot |

Each `.RAW` and `.AM` is about 12.5 MB: 2880 × 2172 samples, 14-bit, no header.
The F200EXR's Super CCD EXR sensor has two interleaved sets of photosites. The
`.RAW` file holds one set, and the `.AM` file holds the other, offset diagonally
by half a pixel. Together they hold all the image data the sensor captured.

The files carry no EXIF data. Take it from the JPEG with the next number.
Details are in [docs/RAW_FILE_FORMAT.md](docs/RAW_FILE_FORMAT.md).

## Processing the RAW files: superccd

These files have no header and no EXIF, so Lightroom, RawTherapee, darktable
and the rest cannot open them. **[superccd](https://github.com/anibarro/superccd)**,
a companion project by the same author, was built to process them. It is a
free desktop app for Windows, macOS and Raspberry Pi. It started as a converter
for the Fujifilm S3 Pro and S5 Pro and supports the F200EXR from version 2.1.

**Download:** [superccd releases](https://github.com/anibarro/superccd/releases/latest)
(Windows build included).

What it does with F200EXR files:

- **Opens them directly.** Add the `.RAW` files, or the `.AM` for EXR SN shots.
  It finds the matching `.AM` and JPEG on its own, including across a
  `NNN_FUJI` folder change.
- **Takes the missing metadata from the JPEG:** date, exposure, ISO, focal
  length, orientation, shooting mode, film simulation and DR setting. It
  also measures the as-shot white balance and the brightness the camera
  rendered, so DR200/DR400 shots open as bright as the camera's JPEG.
- **Combines the two pixel sets for each mode:**
  - Normal modes (M, P, Auto, scenes, EXR HR): a joint demosaic of both sets,
    with more real detail than one set, giving a 3989 × 3008 (12 MP) image.
  - EXR DR: the darker `.AM` exposure is blended into the highlights, which
    gains up to about 2 EV of highlight range.
  - EXR SN: the binned `.AM` as a single, lower-noise set.
- **Corrects the sensor's quirks:** black level per file and channel, the
  level differences between the two sets and their two greens, hot and dead
  photosites (with a saved map per camera body), and colour fringes on thin
  detail.
- **Applies Fujifilm's colour:** the S200EXR colour matrix (same sensor).
  Noise reduction is adjustable.
- **Exports:**
  - DNG (2822 × 2128 Bayer data, opens in any raw developer)
  - JPEG or 16-bit TIFF of the full 12 MP merge
  - **`.RAF` in the FinePix S200EXR format**, with the JPEG's EXIF embedded.
    Lightroom, RawTherapee and other raw developers open it with Fujifilm's
    colour profile. Lightroom does not handle the two exposures of EXR DR
    RAFs; RawTherapee and superccd do.

superccd's F200EXR support is experimental, as is this firmware patch. See
its [README](https://github.com/anibarro/superccd#finepix-f200exr-raw-files-experimental)
for the details.

To write your own converter instead, the format is simple: see
[docs/RAW_FILE_FORMAT.md](docs/RAW_FILE_FORMAT.md).

## What has been tested

| | Bytes identical to a file flashed on a real camera | Ran on the camera | Emulated (`verify/emulate.py`) |
|---|---|---|---|
| `--raw` (.RAW + .AM) | yes | yes: files above, all modes | yes |
| `--raw-only` | yes | yes: `.RAW` in M mode | yes |
| `--debug-menu` | yes | yes: menu opens on DOWN, RAW saved after setting 0x08 | yes |
| `--restore` | n/a (official code) | no | yes |

"Bytes identical" means that with the same version number, the tool's output
matched those files byte for byte. One camera was used. Nobody has yet tested
other units, other card sizes, or every menu and mode. Long-term effects are
unknown, though the patches only decide which debug files get written.

### Checking a file before flashing (optional)

```
pip install unicorn
python verify/emulate.py FPUPDATE.DAT patched/FPUPDATE.DAT
```

This runs the patched code from your own files in an ARM emulator and shows,
for each file, which dump files a shot would write and whether DOWN opens the
menu. The official file shows "saves: nothing" and "menu stays closed". See
[docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md#emulation) for what this proves
and what it does not.

## How it works

The tool:

1. checks that the input is byte-for-byte the official 1.20 file (size, SHA-256,
   container structure and both checksums, as the camera's updater checks
   them);
2. checks that every instruction it will replace is exactly the expected one;
3. writes the new instructions (each the same size as the old one);
4. writes the version number and recomputes the payload checksum;
5. checks the result again the way the camera will, and reads the file back
   from disk.

It changes 7 bytes (option 1) or 20 bytes (option 2) of the 13 MB file. The
update container, the checksum, every changed instruction with its
disassembly, and how they were found are in
[docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md).

## Files

| | |
|---|---|
| `f200exr_patch.py` | the patcher (Python 3, standard library only; a Windows `.exe` is on the releases page) |
| `.github/workflows/release.yml` | builds the `.exe` and publishes a release when a `v*` tag is pushed |
| `verify/emulate.py` | optional emulator check (needs `pip install unicorn`) |
| `tests/test_patch.py` | unit tests on a synthetic file: `python -m unittest discover tests` |
| `docs/OPTION_RAW.md` | option 1 in depth |
| `docs/OPTION_DEBUG_MENU.md` | option 2 in depth: the menu, its controls, the dump bits |
| `docs/RAW_FILE_FORMAT.md` | layout of `.RAW` and `.AM` files |
| `docs/HOW_IT_WORKS.md` | firmware container, checksum, versions, each patch |

## FAQ

**Will this work on another camera (F70EXR, F80EXR, S200EXR, F550EXR...)?**
No. The tool only accepts the F200EXR 1.20 file, because the patch locations
are specific to it. The method might carry over; the addresses do not.

**Can I flash the official 1.20 file to undo it?** Not once the camera runs a
higher version: it says the latest firmware is already installed. Use
`--restore`.

**Does option 1 slow the camera down?** Each shot writes about 25 MB more to
the card, so the time between shots depends on your card's write speed. Use a
fast SD/SDHC card. The camera supports SDHC; whether it supports SDXC was not
tested.

**Why no EXIF in the raw files?** They are engineering dumps of the sensor
buffer, written before the camera builds the JPEG. The JPEG next to them has
all the shooting data.

**Is the camera's normal JPEG affected?** No. The patches only change which
debug dump files are written. The JPEG pipeline is untouched.

## Legal

This repository contains only original code and documentation. It does not
contain or redistribute any part of Fujifilm's firmware, apart from the
handful of 32-bit instruction words that the tool checks before it replaces
them. You need your own copy of the official update. Fujifilm and FinePix are
trademarks of FUJIFILM Corporation. This project has no connection with
Fujifilm, and Fujifilm does not support it.

## License

MIT, see [LICENSE](LICENSE).
