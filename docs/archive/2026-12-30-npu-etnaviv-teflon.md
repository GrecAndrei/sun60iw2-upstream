# NPU through etnaviv and Mesa Teflon (2026-12-30)

Board: Orange Pi 4 Pro, running release `7.4.0-a733-v74-00212-gbcc7cfb66ddb`
(`feature/a733-v7.4` at `bcc7cfb66ddb`, open boot chain on the card).

The NPU node `npu@3600000` is already enabled in the board DTS and the stock
`etnaviv` module binds it (`GC9000, revision 9202`), but the stock module has no
hwdb entry for this chip: all feature bits read as zero and `nn_core_count` is
0. Adding Juan Sanchez's GC9000 rev 9202 entry (kernel branch `lab/a733-npu-open`,
commit `11ade08c6981`) fills the identity from the hwdb:

| Field | Value |
|---|---|
| model / revision | `0x9000` / `0x9202` |
| product / customer / eco | `0x5090009` / `0x1000003b` / `0x8000000` |
| stream_count / thread_count | 8 / 256 |
| nn_core_count | 8 |
| shader_core_count / pixel_pipes | 1 / 1 |

The kernel warns that etnaviv has been instantiated on a NPU and its UAPI is
experimental. `SRAM_CTRL_REG2` (`0x3000008`) reads `0x00000000`, so the SRAM
mux bit Juan Sanchez's other patch clears is already clear on this board; that
patch is not needed here.

## Test

Userspace: `libteflon.so` built from Tim Michals' Mesa fork (`mesa-cubie`,
branch `cubie-npu-26.1`; source tree at
`artifacts/npu-open/mesa-cubie`), LiteRT 2.5.0 (`ai_edge_litert` cp314
aarch64 wheel), numpy 2.6.0 in a Python 3.14 venv on the board. Model:
MobileNet v1 1.0 224 quantized (`mobilenet_v1_1.0_224_quant.tflite`).

`artifacts/npu-open/npu-test.py` runs 8 random uint8 inputs through the
LiteRT CPU interpreter and through the Teflon delegate, 20 timed invocations
each after a warm-up.

| | median per inference |
|---|---|
| CPU (XNNPACK) | 77.97 ms |
| NPU (Teflon) | 3.95 ms |

Result, identical in every run (five 20-run repeats and one 3-run):

| Check | Result |
|---|---|
| Values that differ | 0 / 8008 |
| Largest difference | 0 |
| Same top result | 8 / 8 inputs |

During the run the NPU clocks are enabled (`pll-npu` and `npu` at 840 MHz,
`bus-npu` 26 MHz, `mbus-npu` 600 MHz, `ahb-npu` 200 MHz), so the work is on
the NPU and not a CPU fallback. No voltage was changed; VDD-NPU stays at the
0.80 V the boot chain sets.

## Files and hashes

- `etnaviv.ko` built from `artifacts/worktrees/a733-cleanup` at
  `bcc7cfb66ddb` with only the hwdb patch from `11ade08c6981` applied
  (module-only build, `KERNELRELEASE=7.4.0-a733-v74-00212-gbcc7cfb66ddb`):
  SHA-256 `f98aeec5d22ea41cf0b78fe9a5039944d0de7b6fe8bde64afc7909c554940960`
  (saved under `artifacts/builds/npu-open-etnaviv-7.4.0-a733-v74-00212-gbcc7cfb66ddb/`).
  Loaded with `insmod`; the board's stock module is unchanged (SHA-256
  `91b114fe50c2956c8571c31c45ea9d6fdf46fa177d369d4e0e94e00293bc49be`).
  The module was copied to `/tmp` only, so it is gone after a reboot.
- `libteflon.so` SHA-256 `104d8c27b68ace20315f647d54827b4ac5e862a3eeadb672b38849f3c7eee3c7`.
- Model SHA-256 `ecc3a67c47c5a609ec35f6a58a7d97532834e43df4cb7d3f1204a8164b7d20dd`.
- Output log: `artifacts/logs/a733-npu-open-test-20261230.log`.

## Not done

- The hwdb patch is only on `lab/a733-npu-open`; it is not merged into
  `feature/a733-v7.4` and not exported. Upstreaming should be coordinated
  with Juan Sanchez and Tim Michals.
- The vendor VIPLite run from the 2026-12-22 record used ResNet50/YOLOv5s;
  there is no vendor run of MobileNet v1 to compare the speed against.
  The earlier vendor numbers at 840 MHz were ResNet50 8.4 ms and YOLOv5s
  28.9 ms.
- The etnaviv driver was not autoloaded at boot; it was loaded by hand.
- No GPU driver comparison (the PowerVR GPU is separate), no sustained-load
  or thermal test, and no sleep/wake test with the NPU loaded.
