# Board session of 2026-12-28: temperature sensors and RAM timings

Kernel on the card: `7.4.0-a733-v74-00191-g507c8c8edb38`. At the end `7.4.0-a733-v74-00192-g5b3faedb8bd6` replaced it.

| Log | SHA-256 |
|---|---|
| `artifacts/logs/uart/a733-uart-thstest-20261228T100841Z.log` | `f596fce8427a41f64216aface91374dffe489aa30d7200bb54657779bbd57301` |
| `artifacts/logs/uart/a733-uart-dram-tuning-1-20261228T101552Z.log` | `85e263c81b0cb6073a51c1a9ae4de0e55c5d87674d25e5a9a1cfab1a9191e0f9` |
| `artifacts/logs/uart/a733-uart-dram-tuning-2-20261228T101627Z.log` | `e035f9d4d7c0323a721dc81622afc568d85cd66f9725d960ce8a609604f17b02` |
| `artifacts/logs/uart/a733-uart-dram-tuning-3-cold-20261228T102026Z.log` | `df233632c467c056eef0697ed1d16f6b505d6103c45fc9b29de9130b4e1c95f8` |
| `artifacts/logs/uart/a733-uart-cleanup-38-5b3faedb8bd6-20261228T101827Z.log` | `a7ddc847c0bcaedd43dd423fb6e4e8f0008a9521025f2b8f92c8fd3755f6a800` |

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

## Temperature sensors, our kernel

`7.4.0-a733-v74-00192-g5b3faedb8bd6` (Image `2c36d71a9a84a3e77a89b8138132c8db230173c5f0287ae8fe2a33d5c8ed8155`, DTB
`b5d767ce1b91f32d751a2e55f4319b7035e73f7a09a3b3b05d1e4095e978f9a7`) uses SPI 39 for the sensors. It booted as a trial and was
promoted: the interrupt counts about 3 times a second, and Wi-Fi, Bluetooth, USB and both sound cards work.

## RAM timings

`scripts/capture-a733-dram-tuning.py commands` was entered at the U-Boot prompt after two warm boots. The board did not
hang, and Linux started afterwards both times. Of 438 registers 185 differ between the two boots. Most
move by 1 to 3 steps; some data delays move by about `0x40`, which looks like one period.

`convert` refuses both logs, as it should: these values were taken from a simulator and are different on the chip.

| PHY register | Simulator | Board, warm 1 / warm 2 / cold |
|---|---|---|
| `2000d` | 2 | 4 / 4 / 4 |
| `1x000`, bytes 0 to 3 | 2 | 4 / 4 / 4 |
| `1x1b0` to `1x8b0`, lanes 1 to 8 | 4 | 0 / 0 / 0 |
| `120aa` | `1c00` | `4801` / `4801` / `443d` |
| `130aa` | `1c00` | `480b` / `480d` / `4807` |

`120aa` and `130aa` change between boots, so they are results and belong in the table. **No SPL with a fixed table may run on the
board before this is understood and the simulator comparison is repeated.**

The third capture followed a cold start: `poweroff`, power cut, and a start a few minutes later. 278 registers
differ among the three runs. In 257 of them the cold value is within 3 steps of the warm ones; most others are 4 steps
lower. boot0 trains at 1200, 800, 400 and 1800 MHz, all with result 7, and finds 8192 MB.
