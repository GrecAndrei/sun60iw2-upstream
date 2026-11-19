# Build guide

Run repository and factory validation before changing an integration tree:

```bash
cd projects/sun60iw2-upstream
python3 scripts/check-repository-layout.py
python3 scripts/validate-factory.py
```

## Reconstruct the 7.2.9 integration baseline

Use the [maintained WIP export](../../patches/wip/linux-v7.2.9/manifest.json),
not the loose source mirrors or `scripts/apply-patches.sh`. The complete
export reconstructs the integration tree; it is not an active upstream
submission. The manifest pins the base commit, integration tip, final tree,
patch order, and SHA-256 of every patch.

From the source project, with a full Linux Git checkout containing the signed
`v7.2.9` tag, a configured Git committer identity, and an
`aarch64-linux-gnu-` toolchain:

```bash
kernel=../../kernels/a733-v7.2.9  # Or a separate Linux checkout with the tag
git -C "$kernel" verify-tag v7.2.9  # Use the trusted stable release keyring
python3 scripts/check-a733-patch-series.py --kernel "$kernel" --build
```

The checker verifies patch hashes, applies all patches in a fresh detached
worktree at the pinned base, and requires the exact final Git tree before
building. It builds `sun60iw2_defconfig`, Image, DTBs, modules, and the
AIC8800 skeleton, then checks build metadata including module vermagic.
The input worktree is left untouched. The replay, build outputs, and
`patch-series-validation.json` are retained under workspace
`artifacts/patch-series/`. Omit `--build` for source-only verification.

This reconstructs source and configuration, not the hardware-tested binary
hashes. The [sealed normal-boot deployment](../archive/2026-11-12-combo0-superspeed-trial.md#default-deployment--2026-11-19)
has the exact hashes and USB3 evidence. Retain the proven 7.1.3 boot bundle
for rollback; do not substitute a build from the replay without a guarded trial.

## Build the integration checkout for development

Use the committed kernel defconfig; export any committed integration changes
and validate the resulting replay before relying on them as a baseline:

```bash
# Record this value with the build; dirty revisions alone are not unique.
trial_version=-a733-trial-$(date -u +%Y%m%dT%H%M%S)
make -C ../../kernels/a733-v7.2.9 \
  ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- LOCALVERSION="$trial_version" \
  sun60iw2_defconfig
make -C ../../kernels/a733-v7.2.9 \
  ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- LOCALVERSION="$trial_version" -j"$(nproc)" \
  Image dtbs modules
python3 scripts/check-a733-build.py ../../kernels/a733-v7.2.9
```

Expected outputs are `arch/arm64/boot/Image` and
`arch/arm64/boot/dts/allwinner/sun60i-a733-orangepi-4-pro.dtb` inside that
kernel tree. The full defconfig includes IPv4/IPv6, Unix and packet sockets,
cgroups, embedded configuration reporting, and the temporary `/dev/mem` clock
workaround. Its initial CPU governor is **userspace**, not schedutil; see
[testing.md](testing.md) for the hardware validation boundary. When running
additional module compile checks, pass the same `LOCALVERSION` in the environment
so they do not silently rebuild modules with a different release.

The normal DTB and `sun60iw2_defconfig` enable fixed-host USB3 Gen1, with
native xHCI built in and the legacy host modules still loaded by the
watchdog-gated service. The separately buildable `-usb2-trial.dtb` omits
SuperSpeed. The sealed [default deployment](../archive/2026-11-12-combo0-superspeed-trial.md#default-deployment--2026-11-19)
is the board's normal boot set. A rebuild does not inherit its hardware evidence.

The AIC8800 driver remains separate from any future boot-baseline patches. See
[`../aic8800.md`](../aic8800.md) before exporting it to a Linux tree.

## Update an existing SD boot partition

`scripts/update-sd-boot.sh` updates only the existing rootfs partition's boot
files; it never repartitions or writes the whole SD device. It preserves
timestamped backups, writes and syncs the new files, then unmounts, remounts
the partition read-only, and verifies SHA-256 checksums before its final
unmount.

```bash
./scripts/update-sd-boot.sh \
  --device /dev/mmcblk0p1 \
  --image /path/to/linux/arch/arm64/boot/Image \
  --dtb /path/to/linux/arch/arm64/boot/dts/allwinner/sun60i-a733-orangepi-4-pro.dtb
```

The legacy recovery U-Boot has an independent source tree, toolchain, package
format, and guarded flash procedure. Follow
[`bootloader.md`](bootloader.md) rather than placing its binary in the kernel
tree.
