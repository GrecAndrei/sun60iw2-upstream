# Build guide

Run repository and factory validation before changing an integration tree:

```bash
cd projects/sun60iw2-upstream
python3 scripts/check-repository-layout.py
python3 scripts/validate-factory.py
```

## Current integration build

There is no active reproducible patch series. `scripts/apply-patches.sh`
intentionally refuses the historical implicit series; use `--list` only to
inspect the archived/WIP inventory. The current integration reference is the
Linux v7.2.9 migration tree. Hardware results apply only to exact sealed
bundles, not a moving checkout or the latest WIP export. An earlier 16-patch
export passed clean replay/build and guarded board boot/recovery tests;
see [the exact hardware evidence](../archive/2026-10-08-linux-7.2.9-hardware-trial.md).
The default-off [combo0 SuperSpeed trial](../archive/2026-11-12-combo0-superspeed-trial.md)
proved a 5 Gbit/s link and read-only storage I/O on the upper blue Type-A
port. The normal boot does not enable this fixture.
Consult the current export manifest for patch count, base and exact tip.
Retain the proven 7.1.3 tree and hashed Image/DTB/module bundles for guarded
rollback. Rebuilds are new candidates, not automatically hardware-validated:

Install the repository-owned defconfigs before configuring the integration
checkout; its copies may lag source changes:

```bash
install -m 0644 configs/sun60iw2*_defconfig \
  ../../kernels/a733-v7.2.9/arch/arm64/configs/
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

A future clean-tree patch baseline must be regenerated and tested
as a complete sequence before these instructions may describe it as active.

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
