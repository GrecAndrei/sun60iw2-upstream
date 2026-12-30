# sun60iw2-upstream

Linux and boot firmware for the Allwinner A733 (sun60iw2) on the Orange Pi 4 Pro, aiming at mainline.
This repository holds the patches, generator inputs, tools and the test records.

**This is one person's bring-up, tested on one board** (board version V1.3.2, 8 GB LPDDR5). Nothing here is supported by the board or chip maker. Do not run the first-stage code on another board or
RAM size without checking its supply voltages and RAM settings first: wrong values can damage hardware.

## Just want it running?

[`tools/image/`](tools/image/README.md) builds one SD card image with the whole chain, Arch Linux ARM and the
drivers, and explains how to write it to a card.

## Where it stands (2026-12-30)

The board starts from its SD card without any vendor boot code:

| Step | What runs | Source |
|---|---|---|
| Boot ROM | in the chip | closed, cannot be replaced |
| First stage (supplies, RAM) | U-Boot SPL: Alastair D'Silva's posted series plus our changes | [`patches/wip/uboot-a733-dldo1/`](patches/wip/uboot-a733-dldo1/README.md), [`bootloader/patches/first-stage/`](bootloader/patches/first-stage/) |
| BL31 | Trusted Firmware-A, from Jernej Skrabec's A733 branch | `bootloader/patches/tf-a/` |
| U-Boot | mainline; the setup screen is in the patches, the installed card has a U-Boot without it | `bootloader/patches/mainline-u-boot/` |
| Linux | 7.4 with local drivers; root on an NVMe drive | [`patches/wip/linux-v7.4/`](patches/wip/linux-v7.4/README.md) |

One cold start and one restart from the card are recorded. Shutdown and sleep are not yet tested with this chain.
The first-stage patches in the repository carry the voltage fix and the local RAM settings; the installed card was
built from them (the `tools/image/` build uses the same set).

**Do not use the posted U-Boot series unchanged on this board:** it sets a 1.8 V supply to 3.3 V
([details](patches/wip/uboot-a733-dldo1/README.md)).

In Linux (several of these were tested with the earlier, vendor first stage; the records in
[`docs/archive/`](docs/archive/) name the exact builds):

- **Works:** eight cores with frequency scaling and thermal control, 8 GB of RAM, HDMI up to 4K60 with sound,
  headphone jack, GPU desktop, H.264/H.265/VP9 decoding, H.264 encoding, Wi-Fi, Bluetooth, gigabit Ethernet,
  USB 2 and 3, PCIe with NVMe, crypto engine, KVM.
- **With limits:** some VP9 files that change picture size decode wrongly, two GPU demo programs crash,
  and Wi-Fi sometimes stalls for a few seconds, Bluetooth sometimes needs a second reset. The NPU works through
  etnaviv and Mesa's Teflon (MobileNet v1 in 3.95 ms against 77.97 ms on the CPU, bit-exact) with the GC9000
  hwdb entry, which is still a lab patch ([record](docs/archive/2026-12-30-npu-etnaviv-teflon.md)).
- **Not done:** camera, DSI and other display outputs besides HDMI.
- **Closed firmware still loaded:** Wi-Fi/Bluetooth (AIC8800) and the PowerVR GPU.

### The setup screen

The U-Boot here has a graphical setup screen: boot order, kernel and device settings, live temperatures and
graphs, storage, network and RAM tools, the header pins, UEFI Secure Boot, settings changes from Linux, and keys over the network when there is no USB keyboard
([record](docs/archive/2026-12-28-setup-screen.md)). It has no voltage or overclocking settings.
So far it runs from RAM; the installed card has a U-Boot without it.

## Using the repository

The live, evidence-based state is generated at
[`docs/status.md`](docs/status.md). Do not infer validation or hardware success
from historical notes, generated-artifact timestamps, or the presence of a
local debug tree.

For the Orange Pi 4 Pro GPU, start with the [PowerVR lab](tools/powervr-lab/README.md).
Its kernel trial, graphics viewer and processing tools are separate deliverables;
their offline checks do not qualify the GPU on hardware.

To see what others have posted for this chip, use the [mailing list reader](tools/mailing-lists/README.md).

## Repository layout

| Path | Ownership |
|---|---|
| `arch/`, `drivers/`, `include/` | Kernel changes and generated driver outputs. |
| `generators/data/` | Input of the generators: clock drivers and AIC8800 parameters. |
| `generators/templates/aic8800/` | Sources of the AIC8800 driver. |
| `generators/` | Generators for the clock drivers, the defconfig and the AIC8800 driver. |
| `generated/aic8800/` | Generated AIC8800 bindings, DTS fragment, kernel snapshot, and debt inventory. |
| `patches/` | Patch inventory; archival and WIP material only until a complete active series is validated. |
| `bootloader/patches/` | `mainline-u-boot/` is the U-Boot the board runs, `tf-a/` the BL31, `first-stage/` the open SPL on the card. The file in the folder itself is for the old vendor U-Boot. |
| `configs/` | A733 defconfig sources for integration trees. |
| `scripts/` | Validation, export, deployment, and board helpers; see `scripts/README.md`. |
| `tests/` | Tests of the scripts, tools and drivers; run by `scripts/test-a733-readiness.py`. |
| `docs/` | Maintained process documentation; `status.md` is generated. |
| `.tmp/validation/` | Local, ignored validation evidence written by AIC8800 checks. |

## Start of work

```bash
python3 scripts/check-repository-layout.py
python3 scripts/validate-factory.py
python3 scripts/refresh-documentation.py
python3 scripts/refresh-documentation.py --check
```

Read [`docs/README.md`](docs/README.md) for the documentation contract and
[`AGENTS.md`](AGENTS.md) before editing generated files. For contribution
branching, validation, and PR requirements, see
[`CONTRIBUTING.md`](CONTRIBUTING.md).

## Core rules

- Edit generator data or templates, then regenerate; do not hand-edit generated
  C or AIC8800 outputs.
- Prefer reverse engineering the exact proven-working vendor image. Its shipped
  DTB, binaries, firmware, and runtime behavior outrank a potentially
  mismatched vendor source tree; see
  [`docs/guides/reverse-engineering.md`](docs/guides/reverse-engineering.md).
  Do not import BSP implementation.
- Treat `../../kernels/a733-v7.4-lab/` and `../../kernels/a733-v7.2.9-usb3/`
  as separate lab worktrees, not patch sources.
- Treat `patches/archive/` and `patches/wip/` as non-active material. Do not
  use the source mirrors as a kernel overlay. See the
  [clean integration build](docs/guides/building.md#reconstruct-the-74-integration-baseline)
  for exact-tree reconstruction from the WIP export.
- Build and flash legacy A733 U-Boot through the checked procedure in
  [`docs/guides/bootloader.md`](docs/guides/bootloader.md); never overwrite
  the whole SD device with a sparse merged image.
