# Workspace and repository boundaries

The A733 effort is a workspace containing several repositories and large local
outputs. Directory placement communicates authority; do not treat neighboring
trees as interchangeable copies.

## Authority order

1. `projects/sun60iw2-upstream/` — reviewable source, generators, maintained
   documentation, and generated outputs.
2. `kernels/a733-v7.4/` — current integration build and board default; hardware
   validation is artifact-specific. `kernels/a733-v7.2.9/`, and `kernels/a733-v7.1.3/`
   with its captured build bundles, are the fallbacks. No branch represents merged upstream work.
3. `artifacts/` — local binaries, logs, root filesystems, backups, and test
   material. An artifact is evidence only when its revision/checksum and test
   record are known. The hashed, proven-working vendor-image extraction under
   `artifacts/re/vendor-iso-extract/` is primary evidence of shipped behavior.
4. `references/` — secondary vendor/BSP source comparison only. Source may not
   match the image or board and cannot override DTB, binary, or runtime
   evidence. Never copy vendor implementation or APIs into the source project.
5. `archive/` and `docs/archive/` — superseded context; never current guidance.

`kernels/mainline-v7/` and the lab trees (`kernels/a733-v7.4-lab/`,
`kernels/a733-v7.2.9-usb3/`) contain preserved experimental or comparison
changes. Reproduce useful work in the source project rather than copying a
working tree wholesale. See [`reverse-engineering.md`](reverse-engineering.md)
for the hardware-evidence hierarchy.

## Repository-owned paths

- `arch/`, `drivers/`, `include/`, `configs/` — kernel-facing source.
- `generators/data/` and `generators/templates/` — authoritative inputs for
  generated files.
- `generated/` and generated files under `drivers/` — tracked review output.
- `patches/archive/` and `patches/wip/` — non-active patch material. There is
  currently no reproducible active patch series.
- `scripts/` — validation, export, deployment, and board-operation helpers;
  see [`../../scripts/README.md`](../../scripts/README.md) before using commands
  that mount media, write raw sectors, or reboot hardware.
- `.tmp/` — ignored local validation output only.

## Stable board SSH identity

Use the local SSH alias `a733` with `HostName a733.local`, not the board's
current DHCP address. The designated board has static hostname `a733`;
systemd-resolved advertises it through mDNS on `wlan0`. Both board and
workstation need mDNS enabled on the connected LAN interface. Verify with
`resolvectl query -4 a733.local` and `getent ahostsv4 a733.local`.
A DHCP address change should not require editing the alias.

Retain `HostKeyAlias a733-board`, `StrictHostKeyChecking yes`, the existing
UART-established key in `artifacts/config/a733-known-hosts`, and the authorized
SSH identity. mDNS is discovery, not authentication: never replace the pinned
key just because a hostname resolves. Verify the designated card UUID
(`6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf`) on the partition behind `/boot` after
connecting; the system root itself is on the NVMe drive
(`c2880d30-71d0-41e0-9ff4-61f2e506d1ab`, label `a733-ssd`). If resolution
fails (for example across VLANs that do not pass
multicast), use trusted UART to discover the address; do not disable host-key
verification or guess a replacement identity.

## Local-output policy

Keep builds, root filesystems, firmware copies, UART logs, and temporary staged
boot trees under workspace `artifacts/`, not in the source repository. Do not
silently delete unknown artifacts: move stale but potentially useful material
under a dated `artifacts/experiments/` directory and document its provenance.

Git-linked worktrees must be moved with `git worktree move`, never plain `mv`.
Reference repositories should remain read-only except for their own explicitly
reviewed maintenance branches.
