# Board session of 2026-12-28: temperature sensors and RAM timings

Kernel on the card: `7.4.0-a733-v74-00191-g507c8c8edb38`. Nothing was installed.

| Log | SHA-256 |
|---|---|
| `artifacts/logs/uart/a733-uart-thstest-20261228T100841Z.log` | `f596fce8427a41f64216aface91374dffe489aa30d7200bb54657779bbd57301` |
| `artifacts/logs/uart/a733-uart-dram-tuning-1-20261228T101552Z.log` | `85e263c81b0cb6073a51c1a9ae4de0e55c5d87674d25e5a9a1cfab1a9191e0f9` |
| `artifacts/logs/uart/a733-uart-dram-tuning-2-20261228T101627Z.log` | `e035f9d4d7c0323a721dc81622afc568d85cd66f9725d960ce8a609604f17b02` |

## Supply voltages

Read only, with `scripts/check-a733-board.py`: DCDC7 `0x18` = `ba` (1080 mV), ELDO1 `0x3a` = `17` (1075 mV), and all other
supplies as expected. The script stops at "unexpected root", because the kernel command line now names
`/dev/mmcblk0p1` and not the UUID. The UUID was checked separately and is the right one.

## Temperature sensors, upstream patches

The kernel in `artifacts/upstream-review/ths-a733/test` ran once from RAM. All five sensors read 44 to 45 degrees when idle
and up to 54 under load, and interrupt SPI 39 counted 230 events.

**Sensors 0 and 3 seem to be the other way around than in the vendor's device tree**, which gives 3 to the small
cores and 0 to the big ones. Difference "sensor 0 minus sensor 3":

| Measurement | Small cores busy | Big cores busy |
|---|---|---|
| Test kernel, mean of 7 readings each | +1.2 | -1.0 |
| Installed kernel, load alternating, 9 rounds | +0.3 | -1.8 |
| The same with one big core, 10 rounds | +1.0 | -0.4 |

In degrees. The last row has the same direction in 10 of 10 rounds, the one before in 7 of 9. The change is only 1.4 to
2.2 degrees, and single small cores are lost in the noise. So sensor 3 is nearer to the big cores or their
heat, but this does not prove what the chip's designers call it. The trip points are the same for both zones.

## RAM timings

`scripts/capture-a733-dram-tuning.py commands` was entered at the U-Boot prompt after two warm boots. The board did not
hang, and Linux started afterwards both times. Of 438 registers 185 differ between the two boots. Most
move by 1 to 3 steps; some data delays move by about `0x40`, which looks like one period.

`convert` refuses both logs, as it should: these values were taken from a simulator and are different on the chip.

| PHY register | Simulator | Board, boot 1 / 2 |
|---|---|---|
| `2000d` | 2 | 4 / 4 |
| `1x000`, bytes 0 to 3 | 2 | 4 / 4 |
| `1x1b0` to `1x8b0`, lanes 1 to 8 | 4 | 0 / 0 |
| `120aa` | `1c00` | `4801` / `4801` |
| `130aa` | `1c00` | `480b` / `480d` |

`130aa` changes between boots, so it is a result and belongs in the table. **No SPL with a fixed table may run on the
board before this is understood and the simulator comparison is repeated.** Open: a capture after a cold start.
