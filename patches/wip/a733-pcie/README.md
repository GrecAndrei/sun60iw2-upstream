# A733 PCIe and M.2 slot, draft

Base: `5b3faedb8bd6` (`feature/a733-v7.4`, not a plain v7.4). Tip: `e23e4f0ebd30`.
Apply with `git am`. This tip read and wrote an NVMe drive on the board and slept four times with it on 2026-12-28. See
[the record](../../../docs/archive/2026-12-23-pcie-nvme-driver.md).

Not for upstream as it is: the PHY belongs in mainline's Cadence Torrent driver (review of
D'Silva's series, Patchwork 1226285).

Before sending, change the maintainer line in the binding to `Alexander Grec <alex092lap@gmail.com>`.
