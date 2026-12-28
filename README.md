# sun60iw2-upstream

This is the source repository for an upstream-quality Linux port of the
Allwinner A733 SoC and Orange Pi 4 Pro board. It owns Device Tree sources,
generator inputs, generated driver sources, defconfigs, and the inventory of
archived or work-in-progress patch exports.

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
| `bootloader/patches/` | Git-format fixes for the separate legacy U-Boot recovery source. `mainline-u-boot/` is the mainline port the board runs. |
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
- Treat `../../kernels/a733-debug/` as a separate experimental worktree, not a
  patch source.
- Treat `patches/archive/` and `patches/wip/` as non-active material. Do not
  use the source mirrors as a kernel overlay. See the
  [clean integration build](docs/guides/building.md#reconstruct-the-729-integration-baseline)
  for exact-tree reconstruction from the WIP export.
- Build and flash legacy A733 U-Boot through the checked procedure in
  [`docs/guides/bootloader.md`](docs/guides/bootloader.md); never overwrite
  the whole SD device with a sparse merged image.
