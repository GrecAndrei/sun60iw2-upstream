# A733 PCIe and M.2 slot, draft

Base: `5b3faedb8bd6` (`feature/a733-v7.4`, not a plain v7.4). Tip: `7567139b4260005e98ddf2bb3f56cb95096e1b65`.
Apply with `git am`. Ran on the board with an **empty slot** on 2026-12-28, built from `0c15c69293de`, which has the
same tree and only other commit messages. An NVMe drive was read the same day
(up to 788 MB/s); writing and sleep are untested. See
[the record](../../../docs/archive/2026-12-23-pcie-nvme-driver.md).

Not for upstream as it is: the PHY belongs in mainline's Cadence Torrent driver (review of
D'Silva's series, Patchwork 1226285).

Before sending, change the maintainer line in the binding to `Alexander Grec <alex092lap@gmail.com>`.
