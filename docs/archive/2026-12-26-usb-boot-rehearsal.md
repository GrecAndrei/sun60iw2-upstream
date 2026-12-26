# Booting our SPL over USB, rehearsed (2026-12-26)

The [open SPL](2026-12-23-boot0-replacement-survey.md) can be loaded over USB with
`sunxi-fel`, without writing a card. It had never been run that way, not even in the
emulator. Doing so showed three faults that would each have stopped it. **Nothing here has
run on the board.**

## Rehearsal

`scripts/emulate-a733-fel.py` runs the real `sunxi-fel`, with a stand-in for its USB
library, against an emulated A733: the tool loads the SPL, the SPL switches to AArch64,
sets up the emulated RAM and returns, the tool loads TF-A and U-Boot and starts them.

```
scripts/emulate-a733-fel.py <sunxi-fel> <U-Boot build directory>
```

It passes when the boot ROM's registers and memory come back unchanged, U-Boot reaches its
prompt and reports the RAM size that the SPL found. It fails, as it should, with the old
build and with a protected area placed where the SPL has its stack.

## Faults found and fixed

| Fault | Effect | Fix |
|---|---|---|
| `return_to_fel()` had no A733 case and wrote the hotplug magic to `0x080001ac` | the boot ROM would not come back to the SPL; U-Boot could not be loaded | U-Boot patch 0028: the `R_CPUCFG` registers, as on the A523 |
| `sunxi-fel` reads the SPL's `eGON.FEL` mark at its load address, which holds the boot ROM's data again by then | the tool reports failure after every good return | second patch in [`patches/sunxi-tools/`](../../bootloader/patches/sunxi-tools/README.md) |
| U-Boot looked for the moved SPL header at `0xe0000` | 2 GiB of RAM instead of 8 | U-Boot patch 0029: `0x72400`, where the tool puts it |

The Armbian A733 patches contain the same change as 0028. The status fault is also fixed, in
another way, in sunxi-tools pull request 223 (open), whose SRAM addresses we now use; pull
request 258, the source of our first entry, was closed without being merged.

## What the rehearsal cannot show

The boot ROM is not emulated. These are assumptions:

- After a warm reset into AArch32 it continues at the address in `0x070501c4` if
  `0x070501c0` holds `0xfa50392f`. Taken from the A523; no A733 boot ROM was read.
- It keeps data in `0x46e00-0x48bff` and its stack below `0xf3400`, and runs with the MMU
  off. The addresses are reports by others in pull request 223.
- USB itself, timing, and the real RAM.

The emulated SPL writes only its own image and a stack near `0x95000` in SRAM, clear of
those areas.

## On the board

The order of the [plan](2026-12-23-boot0-replacement-survey.md#plan) stays: first read DCDC7
and ELDO1 during a normal start.
`ssh a733 python3 - < scripts/check-a733-board.py` reads them, the SPI flash and the other
supplies in one run, and writes no register.

1. A-to-A cable with the 5 V contact covered, from the blue socket; normal card out.
2. `sunxi-fel version`. If the board is not there, the SPI flash may hold a boot loader.
3. The look-only image, with the serial console attached:
   `sunxi-fel spl artifacts/builds/spare-card-LOOK-ONLY-81453059/look-only.bin`.
   It prints the PMIC registers and stops, so the tool reports an error afterwards. That is
   expected. It writes nothing to the PMIC.
4. After checking those values: `sunxi-fel uboot` with
   `artifacts/builds/uboot-spl-fel/u-boot-sunxi-with-spl.bin`
   (SHA-256 `95a27943b047b0c0…`), then the two `mtest` ranges of the plan. The build in
   `uboot-spl` lacks the fixes and cannot return to USB.
