# `.RAW` and `.AM` file format

Both are plain dumps of a sensor buffer: no header, no metadata.

## Layout

| | normal `.RAW` / `.AM` | binned `.AM` (EXR SN, low DR) |
|---|---|---|
| Size | 12,510,720 bytes | 12,637,440 bytes |
| Samples | 2880 × 2172 | 2880 × 2194 |
| Sample format | unsigned 16-bit, little-endian | same |
| Bit depth | 14 bits (white level 16383) | same |
| Colour filter | Bayer **RGGB**, starting at (0, 0) | same |
| Byte order of rows | top row first, 5760 bytes per row | same |

A binned `.AM` has the same layout as a normal file in its first 2172 rows.
The rows after that hold no image and can be ignored.

Read it with numpy:

```python
import numpy as np
raw = np.fromfile("DSCF4169.RAW", "<u2")
raw = raw[: 2880 * 2172].reshape(2172, 2880)
```

### Regions (row and column numbers from 0)

| Rows | Columns | Content |
|---|---|---|
| 23 – 2150 | 29 – 2851 | image area (exposed photosites) |
| all | 4 – 27 | optically masked: use it to measure the black level |
| 20 | | calibration line, not image |
| 21 | | empty |
| after 2150 | | not image; the end of the file is padded with `0xFFFF` |

A safe crop for the image is rows 23 to 2150 (2128 rows) and columns 30 to
2851 (2822 columns). An odd start column shifts the pattern to GBRG.

### Black and white

- **Black level**: about 617, but it varies slightly from shot to shot and
  between the two pixel sets. Measure it on the masked columns 4–27 of each
  file, per colour channel.
- **White level**: 16383. Clipped photosites read exactly that.

### Colour

The F200EXR and the FinePix S200EXR use the same sensor and readout: same
width, same Bayer phase, same 14-bit range. The S200EXR's colour matrix (as
used by LibRaw and Adobe, XYZ → camera, ×10000) suits these files well:

```
11401 -4498 -1312   -5088 12751 2613   -838 1568 5941
```

White balance is not in the file. It can be estimated from the JPEG taken with
the same shot, or from a neutral area.

## The two sets

The Super CCD EXR has two sets of photosites, read as two separate
2880 × 2172 buffers:

- `.RAW` = the **sub** set
- `.AM` = the **main** set

Each set is a normal Bayer grid on its own. The main photosite with index
(row, col) lies half a photosite down and to the right of the sub photosite
with the same index. Together the two sets form a grid with twice the samples,
rotated 45° (the Super CCD EXR layout). That grid can be turned into an
upright image with more detail than either set: about 12 MP, the size of the
camera's JPEG.

In **EXR DR**, at DR 400% or 800%, the main set (`.AM`) is exposed for less
time, about 2 EV darker in the shots tested. Merging it in recovers
highlights that clip in `.RAW`. In **binned** readouts (EXR SN, low DR) the
sensor averages each pair before readout. There is then only one buffer,
written as the larger `.AM`.

## Metadata

None in the files. The JPEG written with the shot has the next number after
them (`DSCF4168.AM`, `DSCF4169.RAW` → `DSCF4170.JPG`) and holds everything:
exposure, ISO, lens, white balance, orientation and Fujifilm's maker notes,
including the EXR mode (tag `0x1034`: `0x100` HR, `0x200` SN, `0x300` DR)
and the DR setting.

## Converters

- [superccd](https://github.com/anibarro/superccd) reads them directly and
  merges both sets. It can also write an S200EXR-format `.RAF` with the JPEG's
  EXIF, which raw developers open with Fujifilm's colour profile.
