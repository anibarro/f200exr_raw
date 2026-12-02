# Option 2: the RawDebug menu (`--debug-menu`)

```
python f200exr_patch.py FPUPDATE.DAT --debug-menu --version 1.30
```

The F200EXR firmware contains Fujifilm's factory service menus: **RawDebug
Mode**, **EEPROMSetting Mode** and **WBManualSetting Mode**. They are reached
through a debug "sub-mode" byte that the camera loads from factory parameter
`0xD023` at start-up. That parameter is 0 on retail cameras, and no firmware
code ever writes it, so the menus are unreachable.

This option turns on **RawDebug Mode**. It is a small editor that writes
one value into the factory parameter memory. In this mode the address is
fixed at `0x00C4`, the debug-dump switch, so in practice it lets you choose,
shot by shot, which engineering files the camera writes.

## Using it

1. Turn the camera on in a shooting mode (live view on the screen).
2. **Hold DOWN** on the 4-way pad. The RawDebug Mode screen appears, showing
   the address (`00C4`) and the value.
3. Change the value:

   | Button | Action |
   |---|---|
   | LEFT / RIGHT | move the cursor to another digit |
   | UP / DOWN | increase / decrease that digit |
   | MENU/OK | **write** the value |
   | DISP/BACK | leave the menu |

4. Press **MENU/OK** to write, then **DISP/BACK**.
5. Shoot. With `08` you get `DSCFnnnn.RAW` next to the JPEG. With `0C` you get
   `.AM` and `.RAW`, the same files option 1 writes (see
   [OPTION_RAW.md](OPTION_RAW.md)).

**The value is lost when the camera turns off.** In this mode the menu only
changes the copy of the parameters in RAM and never saves it to flash. That
is how Fujifilm wrote it: only the EEPROM editor sub-mode (3) saves on exit.
Set it again after each power-on. Until you do, the camera behaves exactly
like stock.

Apart from the menu, nothing changes. The patch does remove the camera-state
checks, so holding DOWN in some other screen might also open the menu. That
was not seen in use, but it was not tested screen by screen either. If it
happens, press DISP/BACK to leave.

## The dump bits

Parameter `0xC4` is a bit mask. Each bit makes the camera write one more
buffer from the capture pipeline, using the file extension below. Types come
in main/sub pairs, matching the two photosite sets of the Super CCD EXR.

| Value (hex) | Extension | Buffer | Tested |
|---|---|---|---|
| `01` | `.cm` | main set, straight from the sensor, before correction | no |
| `02` | `.cs` | sub set, before correction | no |
| `04` | **`.am`** | **main set after amplifier/defect correction** | **yes** |
| `08` | **`.raw`** | **sub set after correction** | **yes** |
| `10` | `.cmp` | main set, processed output | no |
| `20` | `.csp` | sub set, processed output | no |
| `40` | `.yc` | YCbCr image from the image processor | no |
| `80` | `.pst` | no writer found in the code | no |

Add the values to combine them: `0C` = `.am` + `.raw`.

Only `08` and `0C` have been tried on a camera. The others are decoded from
the firmware's own tables, and what their files contain, or how large they
are, is unknown. Each one adds a write of several MB per shot, so expect slower
shooting and a fuller card. Try one bit at a time, on a card with nothing you
need. Leave the value at `00` (or power-cycle) to stop.

## What the patch changes

Five instructions, each replaced by one of the same size:

| File offset | Official | Patched | Purpose |
|---|---|---|---|
| `0x0FC69C` | `bl getParam` | `mov r0, #1` | at boot, the sub-mode byte becomes 1 instead of factory parameter 0xD023 |
| `0x1EDF68` | `ldrb r3, [r3, #0x75]` | `mov r3, #1` | menu enable: the sub-mode range check reads 1 |
| `0x1EDF90` | `ldrb r3, [r3, #0x75]` | `mov r3, #1` | menu enable: the "sub-mode is not 0" check reads 1 |
| `0x1EDFC4` | `ldr r3, [fp, #-0x1c]` | `b +0x98` | once DOWN is held, skip the checks for a special UI event, an empty key queue and the camera state, and go straight to "open the menu" |
| `0x1EE0F0` | `ldrb r3, [r3, #0x75]` | `mov r3, #1` | menu dispatch: sub-mode 1 = RawDebug Mode |

### How the menu is reached

The camera's user-interface task (`ui`) runs an endless event loop. On every
event it calls a small function, at file offset `0x1edf50`, which decides
whether to open the service menu. The official code:

```
if (submode - 1 > 2)              return;    // sub-mode must be 1..3
if (submode == 0)                 goto end;
if (menu already open)            goto end;
if (!isKeyPressed(DOWN))          goto end;   // hardware key code 3 = KEY_DOWN
if (event.type != 7)              goto end;   // a special factory event
if (any of 5 key slots busy)      goto end;
if (camera state not 2 or 3, ...) goto end;
open the menu: state = 0x826, menuActive = 1
...
switch (submode): 1 -> RawDebug, 2 -> WBManual, 3 -> EEPROM editor
```

With the patch, the sub-mode is always 1, and once DOWN is held the code jumps
from the `event.type` check straight to "open the menu". The DOWN check stays
in place, so the menu only opens when you ask for it.

This took three attempts on a real camera, and the history explains each
patch:

1. **Sub-mode only** (`0x0FC69C`). It installed, but the menu never appeared.
   The emulator later showed why: the function still returned at the
   event-type check, because no real event ever has type 7.
2. **Plus the four enable patches.** Rejected: "Latest firmware is already
   installed". Every build until then carried the official version, 1.20,
   which led to finding the version rule (see
   [HOW_IT_WORKS.md](HOW_IT_WORKS.md#version)).
3. **Same, as version 1.30.** It installed. The menu opened on **DOWN**, not
   on UP as first assumed: the key-name table in the firmware gives code 3 =
   `KEY_DOWN`. Setting `08` gave the first `.RAW` files.

`f200exr_patch.py --debug-menu` produces exactly that third build, byte for
byte, with whatever version you choose.

## What it cannot do

- **Change other addresses.** RawDebug Mode locks the address to `0xC4`.
  Sub-mode 3, the EEPROM editor, can edit any address and saves the whole
  190 KB factory parameter block, which holds calibration data, to flash when
  you leave it. A mistake there could permanently affect the camera, so this
  tool does not offer it.
- **Keep the value after power-off**, for the reason above. If you want RAW
  permanently, use option 1.
- **Combine with option 1.** Option 1 replaces the only read of `0xC4`, so the
  menu's value would be ignored.

## Tested

On one camera: installed (as 1.30), the menu opened on DOWN in live view,
writing `08` produced `.RAW` files in M mode, and the value was gone after
power-off. The camera otherwise behaved normally. `verify/emulate.py` shows
the same logic: with the official file the menu stays closed whatever you
press; with the patched file it opens only while DOWN is held.
