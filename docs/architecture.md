# Architecture and ownership

## Source layers

The clock drivers, the defconfig and the AIC8800 driver are generated, see
[`generators/README.md`](../generators/README.md). All other files under
`drivers/` are copies of what the kernel tree has.

Device tree sources, bindings and patches are written by hand. Run
`scripts/validate-factory.py` after changing clocks in them.

## Workspace boundaries

The source repository is separate from local kernel trees:

- `../../kernels/a733-v7.4/` is the integration target and board default.
  Preserve `../../kernels/a733-v7.2.9/` and `../../kernels/a733-v7.1.3/` with its
  proven Wi-Fi/watchdog/OTA boot bundles as fallback; do not infer board safety from
  host compilation.
- `../../kernels/mainline-v7/` is the mainline v7.0 comparison tree.
  Its preserved changes are not a current patch baseline.
- `../../kernels/a733-v7.4-lab/` and `../../kernels/a733-v7.2.9-usb3/` are lab
  worktrees (currently the NPU hwdb and NPU PLL branches, and the USB3
  experiment). Do not treat them as reviewable source until changes are
  reproduced here and exported as patches.

`../../references/orangepi-vendor-linux-5.15/`,
`../../references/orangepi-vendor-linux-6.6/`, and
`../../references/a733-powervr-fex/` are reference-only. Any new
implementation must use upstream Linux interfaces and coding patterns.

Historical Linux v7.0 patch exports live under `patches/archive/`; standalone
drafts live under `patches/wip/`. There is no active reproducible series.

## Generated AIC8800 material

`generated/aic8800/` holds bindings, a DTS fragment, a kernel-file snapshot,
and the BSP-dependency inventory. The standalone boot patch series intentionally
does not install the experimental AIC8800 driver. See
[`aic8800.md`](aic8800.md).
