# Continuing the port on another machine

This is the handoff procedure for a new workstation or agent that has access to
the public repositories but none of the owner's local disks. It complements
[`workspace.md`](workspace.md), which defines which tree is authoritative.

The port is **not** a single repository. A `git clone` of one URL cannot
reproduce the working setup: the workspace is several repositories, the kernel
integration trees are disposable shallow checkouts, and about 51 GB of
evidence (73 GB for the whole workspace) lives under the untracked workspace
`artifacts/` directory.

## 1. Recreate the workspace layout

Use this directory layout; scripts and documentation assume it:

```
porting/
├── projects/
│   ├── sun60iw2-upstream/        # reviewable source, authoritative
│   └── sun60iw2-upstream.wiki/   # GitHub wiki checkout
├── kernels/                      # Linux integration worktrees
├── references/                   # vendor/BSP comparison only
├── tools/                        # workspace helpers + orangepi-build
└── artifacts/                    # local evidence; not in any repository
```

Clone the tracked repositories:

```bash
mkdir -p porting && cd porting
mkdir -p projects kernels references tools

git clone https://github.com/GrecAndrei/sun60iw2-upstream.git \
    projects/sun60iw2-upstream
git clone https://github.com/GrecAndrei/sun60iw2-upstream.wiki.git \
    projects/sun60iw2-upstream.wiki

# Vendor build-tool checkout (third party; branch "next").
git clone https://github.com/orangepi-xunlong/orangepi-build.git \
    tools/orangepi-build

# Vendor comparison trees (read-only reference material).
git clone https://gitee.com/orangepi-xunlong/u-boot-orangepi.git \
    references/orangepi-u-boot-sun60iw2
git clone https://github.com/orangepi-xunlong/linux-orangepi.git \
    references/orangepi-vendor-linux-6.6
git -C references/orangepi-vendor-linux-6.6 worktree add \
    ../orangepi-vendor-linux-5.15 orange-pi-5.15-sun60iw2
```

The GitHub default branch is `wip/a733-powervr-offline`, so a plain
`git clone` lands on it. The newest work is on `cleanup/a733-v7.4` (also
pushed to `origin`), which is ahead of the default branch and has not been
merged into it:

```bash
git -C projects/sun60iw2-upstream checkout cleanup/a733-v7.4
```

Contributors: start from [`CONTRIBUTING.md`](../../CONTRIBUTING.md) at the
repository root.

The workspace-level `AGENTS.md`, `README.md`, `.config`, and the `wifi-up.sh`
symlink are **not** tracked by any repository. Copy them from the original
workspace if you need identical prompts/configuration, or recreate the symlink:

```bash
ln -s projects/sun60iw2-upstream/scripts/wifi-up.sh wifi-up.sh
```

## 2. Kernel integration trees are not on a normal remote

`kernels/` contains linked worktrees backed by a **shallow** clone of
`stable/linux.git` (960 shallow boundary commits; tags up to `v7.4` are
present). It points at `git.kernel.org` as `origin`, so there is no writable
personal remote. A normal push is rejected because the receiver does not have
the missing history:

```
remote rejected ... (shallow update not allowed)
```

Do not expect `git clone` to bring back the A733 branches. Reconstruct them
from the tracked exports below, or copy the whole workspace (including
`.git`) from the original machine.

Exact handoff state (2026-12-30):

| Tree | Branch | Tip | Tags | Reconstruct from |
|---|---|---|---|---|
| `kernels/a733-v7.4` | `feature/a733-v7.4` | `bcc7cfb66ddb` | `v7.4` | `patches/wip/linux-v7.4/` |
| `kernels/a733-v7.2.9` | `feature/a733-next` (checked out); `debug/a733-v7.2.9` at `f421f38ef64e` | `dd4231ace31f` | `v7.2.9` | `patches/wip/linux-v7.2.9/` |
| `kernels/a733-v7.1.3` | `debug/a733-v7.1.3` | `23388f2c90d5` | `v7.1.3` | `patches/wip/linux-v7.1.3/` |
| `kernels/mainline-v7` | `base/mainline-v7.0-clean` | `028ef9c96e96` | `v7.0` | comparison tree only |
| `kernels/a733-v7.4-lab` | `lab/a733-v7.4-npu` | `906d3c13e91c` | — | lab branch (NPU clocked from its own PLL) |
| `kernels/a733-v7.2.9-usb3` | `feature/a733-accel` | `fcd86fb609e0` | — | lab tree, not a patch baseline |

There is no `kernels/a733-debug` tree any more. The `linux-v7.4` manifest pins
base `v7.4` `87b69755cfd3`, integration tip `bcc7cfb66ddb` and final tree
`9d1addd929010c72a25b341bb4cf71ca6342e964`; the `linux-v7.2.9` manifest pins
base `v7.2.9` `5fce161649b4` and tip `dd4231ace31f`. The NPU hwdb entry is on
`lab/a733-npu-open` (`11ade08c6981`), not merged into `feature/a733-v7.4`.

`kernels/a733-v7.2.9/.git` is the main Git object store; the other trees are
linked worktrees (`.git` files pointing into it). Linked worktrees also live
under `artifacts/worktrees/` (`a733-cleanup`, `a733-pcie`, `hym8563`,
`next-usb`, `posted`, `usb-next`) and `artifacts/patch-series/replay-*`
(replay checkouts).

One vendor checkout carries a local-only maintenance commit that has no
writable vendor remote:

- `references/orangepi-u-boot-sun60iw2` branch `codex/a733-reliable-boot`
  (`625a779be`, reliable A733 MMC boot recovery) on top of
  `v2018.05-sun60iw2`. The same change is tracked in the repository as
  `bootloader/patches/0001-sunxi-a733-reliable-mmc-recovery.patch`.

`tools/orangepi-build` is a plain clone on `origin/next` (`7f24222`) with no
local branch. Neither vendor remote accepts local pushes.

### Rebuild the current 7.4 integration tree

The maintained WIP export reconstructs the exact tree even though the export is
not a submission-ready series. Use a Linux checkout that can resolve the signed
`v7.4` tag:

```bash
git clone https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git \
    kernels/a733-v7.4
git -C kernels/a733-v7.4 verify-tag v7.4

cd projects/sun60iw2-upstream
python3 scripts/check-a733-patch-series.py \
    --kernel ../../kernels/a733-v7.4 --build
```

The checker verifies the manifest (base commit, integration tip, final tree,
per-patch SHA-256), replays the patches in a fresh worktree, and builds
`sun60iw2_defconfig`, Image, DTBs, modules, and the AIC8800 skeleton. See
[`building.md`](building.md) for the manifest fields and build details.

### Rebuild the proven 7.1.3 fallback

`patches/wip/linux-v7.1.3/` is a plain ordered `git format-patch` export of the
18-commit fallback branch, with base prerequisite information:

```bash
git -C kernels/a733-v7.2.9 worktree add ../a733-v7.1.3 v7.1.3
git -C kernels/a733-v7.1.3 am \
    ../../projects/sun60iw2-upstream/patches/wip/linux-v7.1.3/00*.patch
git -C kernels/a733-v7.1.3 rev-parse 'HEAD^{tree}'
# Expected: 04451c8a1585365a316d60da6304d3f3d3830c4f
```

This reproduces the source, not the tested binaries. The hardware-proven boot
bundles and matching modules remain in `artifacts/` (see below). Neither export
is an active upstream series.

## 3. Copy the untracked evidence

`artifacts/` (51 GB on the original machine, 73 GB for the whole workspace)
cannot live in Git: it contains Image/DTB boot sets, root filesystems, vendor
image dumps, firmware, modules, and UART logs. Copy it with `rsync` to an
external disk or over the network:

```bash
rsync -aH --info=progress2 \
    /path/to/original/porting/ /path/to/new/porting/
```

If storage is tight, drop the reproducible scratch material
(`artifacts/patch-series`, `artifacts/tmp`, most of `artifacts/builds`,
`artifacts/experiments`, `artifacts/backups`) and keep at least:

- `artifacts/re/vendor-iso-extract/` and the other `artifacts/re/` captures —
  primary vendor-behavior evidence; prefer these over vendor source.
- `artifacts/boot-images/`, `artifacts/boot-backups/` — known-good and backup
  boot sets.
- `artifacts/a733-v7.1.3-a733-modules/` and
  `artifacts/a733-v7.2.9-deployed-modules/` — modules matching the preserved
  kernels.
- `artifacts/builds/uboot-open-card/` — the open first-stage card image and
  `card.py` (restore path).
- `artifacts/npu-open/` — NPU test scripts, LiteRT wheel, Mesa fork and
  `libteflon.so`.
- `artifacts/voltage-review-20261229/` — the independent review of the posted
  SPL supplies.
- `artifacts/firmware-builtin/` — firmware payloads.
- `artifacts/logs/` — UART and build evidence used by the hardware records.
- `artifacts/config/a733-known-hosts` — pinned board SSH host key.
- `artifacts/build-tools/` — including the vendor ARM toolchain used for the
  legacy U-Boot build.
- `artifacts/rootfs/` — root filesystem tarballs/images, if the SD card must
  be rebuilt from scratch.

Some paths that scripts mention as staging directories (for example
`artifacts/aic8800-board-install/`) are created on demand and may be absent
from a fresh copy.

Artifact presence alone is not a hardware result. Every claim needs the exact
payload hash plus its captured log, as recorded in `docs/archive/`.

## 4. Host toolchain

Install a normal Linux kernel build environment plus the media and serial tools:

```bash
sudo apt install build-essential git python3 python3-pil python3-scapy \
    gcc-aarch64-linux-gnu bison flex libssl-dev libelf-dev bc kmod \
    device-tree-compiler u-boot-tools rsync curl jq gh picocom
```

The legacy U-Boot build uses the vendor `arm-linux-gnueabi-` toolchain from
`artifacts/build-tools/toolchains/`, not the distro cross compiler. It is only
available after copying `artifacts/`; see [`bootloader.md`](bootloader.md).

Python scripts use the standard library plus optional Pillow and Scapy for the
PowerVR lab and Wi-Fi injection helpers. Prefer a venv under `artifacts/` if
the distribution packages are unavailable.

## 5. Board access and safety

- The board is reachable as SSH alias `a733` (`HostName a733.local`, user
  `root`) when mDNS works on the LAN. The alias pins the host key from
  `artifacts/config/a733-known-hosts` with `StrictHostKeyChecking yes`; never
  disable verification or replace the key because a hostname resolved.
  Private keys stay in `~/.ssh` and are never committed.
- The system runs from the NVMe drive (`c2880d30-71d0-41e0-9ff4-61f2e506d1ab`,
  label `a733-ssd`) since 2026-12-28; the SD card behind `/boot` is
  `6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf` (label `a733_root`) and also holds
  the fallback system. The guarded tools check the UUID of the partition
  behind `/boot`, which is the SD card. Verify that UUID before any media
  operation, and never identify an SD card or disk by its current `/dev/`
  name alone.
- UART is 115200 8N1 through `tools/a733-uart.py`, which defaults to the
  adapter's stable `/dev/serial/by-id/` path:

  ```bash
  cd projects/sun60iw2-upstream
  sudo tools/setup-a733-uart-access.sh          # once per host
  python3 tools/a733-uart.py console --reconnect
  ```

  Logs land in `artifacts/logs/uart/`. UART alone is not an authenticated
  shell; wait for a prompt and verify `id` and `tty`.
- Boot-file and media writes are **board write** operations with explicit
  target arguments and backups. Read the script catalog in
  [`scripts/README.md`](../../scripts/README.md) and use
  [`testing.md`](testing.md) for the guarded offline-OTA procedure. The OTA
  guard is next-reset recovery, not a watchdog; a hung board may need a
  physical reset.
- Some convenience scripts assume password-based `sudo` on the owner's
  workstation. Review them before use on a new machine.

## 6. First-run checks

From `projects/sun60iw2-upstream/`:

```bash
python3 scripts/check-repository-layout.py
python3 scripts/validate-factory.py
python3 scripts/refresh-documentation.py
python3 scripts/refresh-documentation.py --check
python3 scripts/test-a733-readiness.py
```

After a kernel build, also run `python3 scripts/check-a733-build.py <tree>`.
A successful compile is not hardware validation.

## 7. Reading order

1. `AGENTS.md` (repository rules and hardware authorization boundaries).
2. [`docs/status.md`](../status.md) — generated live state; do not hand-edit.
3. [`architecture.md`](../architecture.md) and [`hardware.md`](../hardware.md).
4. [`development.md`](../development.md) — generated-source rules.
5. [`workspace.md`](workspace.md) — authority order and repository boundaries.
6. [`building.md`](building.md), [`testing.md`](testing.md),
   [`bootloader.md`](bootloader.md), [`thermals.md`](thermals.md).
7. [`aic8800.md`](../aic8800.md) — generator-owned Wi-Fi/BT driver workflow.
8. [`reverse-engineering.md`](reverse-engineering.md) — evidence hierarchy for
   the vendor image.

## 8. Handoff limitations

- No kernel branch is published to a writable remote; the tracked patch
  exports are the only clone-independent copy of the kernel deltas.
- Hardware testing by others does not need this workspace's `artifacts/`:
  [`hardware-testing.md`](hardware-testing.md) defines the static, Tier A
  (kernel boot), and Tier B (full runtime) procedures, the downloadable
  `hw-test-kit-20261212` release payloads, and the official vendor-image
  bootstrap. Tier B still needs the owner's Arch rootfs copy; recreating
  that rootfs from the public upstream tarball alone is not yet documented
  end-to-end.
- `patches/wip/` is an inventory of WIP exports and drafts, not a reproducible
  active upstream series. Do not submit it as one.
- `kernels/mainline-v7` and the lab trees are comparison/experimental states,
  not the integration baseline. The `lab/a733-*` branches exist only in the
  shared object store and are not exported as patches.
- Hardware evidence is payload-specific. Rebuilds and copied artifacts do not
  inherit boot, reboot, watchdog, USB, or Wi-Fi results without a new guarded
  trial and captured UART log.
