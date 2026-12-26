# Code cleanup, 2026-12-26

Branch `cleanup/a733-v7.4` of the kernel, based on `4f477a2808c4` of
`feature/a733-v7.4`, tip `6fa2c51ac5f9`. U-Boot: branch `cleanup/a733`,
`9f83963c`. TF-A needed no change. **None of this has run on the board.** The
feature branch stays the known-good kernel, and `patches/wip/linux-v7.4` still
exports that one.

Checked on the host: a full build without warnings, `check-a733-build.py`, and
a start in QEMU up to the missing root file system, like the kernel before.
The comment-only commits were compared as machine code and are identical, as
are the U-Boot images and, except for the Wi-Fi supply, the device trees.

## To test on the board

Tell the owner before the first start: the AXP8191 driver changed. No voltage
did, but the order of the checks and the power-off path have to be proven.

| Change | Test |
| --- | --- |
| AXP8191 handled like the other AXP chips | compare all supplies with the old kernel, then a real power-off |
| Wi-Fi supply in the DT, no more rescan file for SDIO | cold start, Wi-Fi after suspend |
| Wi-Fi driver: deferred probe, no second receive queue | join, throughput, suspend, module unload |
| Bluetooth: double free, order of the shutdown | pair, restart the adapter |
| CPU PLL driver: one parent list, same values | all CPU frequencies |
| MMC clean-up | SD card, checksum of a large file |
| Watchdog through the A523 fallback, PSCI, timer | reboot, watchdog expiry, suspend |
| Thermal: average over 0.25 s | temperatures under load |
| GPU power sequence | desktop, suspend |
| Crypto: shared code, order of the removal | self tests, module unload |
| E902: memory table | start and stop the firmware |
| YT8531: GMII only without a MAC | suspend with Ethernet never used, then connect it |

## Generators

Most of `generators/` made drivers that Linux 7.4 does not use, and is gone.
`0e9e353` is the last commit that has it. With it, `validate-factory.py` went
from 54 checks to 17: the others tested the removed code. The thermal test now
runs the driver in use. It no longer covers failing register writes, because
that driver ignores them.

## Tests and tools

The tests are in `tests/`, one file for each area. To compare them with the
old single file, 22 faults were planted in the scripts: both versions notice
the same ones. Two tests are new: a trial of another release, and an invalid
health timeout. `tools/a733-uart.py` was rewritten and compared with the old
one on pseudo terminals, not yet on the real adapter.

## Left as it is

- The scripts for deployment. They need a test on the board after any change.
- The USB2 power domain stays on in suspend. Without that, the xHCI does not
  leave reset. A better way needs the board.
- The Wi-Fi start scripts, which the 7.1.3 fallback needs.
- `ccu-sun60i-a733.c` and the R clock driver, which are the posted series of
  Junhui Liu.
