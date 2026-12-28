# Test report for the A733 AHB clock and MSI-Lite power domain series

Reply to patch 4 of Alastair D'Silva's series (v1, 20 December 2026), tested on 28 December.
`reply.txt` is the text, `send-reply.sh` sends it; only the owner runs it.

- Kernel: next-20261218 (`1c7085b7b1c1`) plus posted patches, built at `8b83dc038040` on the
  local branch `test/posted-msi-lite`. The two top commits there are a local `gmac0` node.
- Image SHA-256 `6e603bfb0a3bc97e24798ef98fda04d32a87aac8a034db67855110a37ac042dd`.
- DTB as posted (plus Jerome Brunet's DMA and SPI nodes and `gmac0`):
  `592f3a174109c2c227f4871436d86ca2a527ac60587d2b6c93e75d5fe07f96a4`.
- DTB with `power-domains = <&msi_lite0>` on `dma` and `gmac0`:
  `567315f4c0febdc62df2406082aa48e17f052235d0b01a992f534112034b0d6a`.
- Started from the U-Boot prompt with its own initramfs; the card was not mounted.
- Serial logs in `artifacts/upstream-review/msi-lite/test/`: `run3.log` (as posted, DMA times
  out), `run4-lite0.log` (bit 29 of `0x020025e0` set by hand), `run10-pd.log` (power
  domain). `run1.log` and `run2-lite0.log` were cut off by U-Boot's watchdog, which this
  tree has no node for, and show nothing about the series.
- `gmac0` received nothing in these runs because of the local test node: linux-next uses four
  interrupt cells for the GIC, the node had three, so `rx-queue-0` did not exist and the driver
  never requested a receive interrupt. Found by reading the code on 28 December, not yet
  retested. Fixed on the branch (`cf239eaa3daf`); the DTB for the next run is `board-irqfix.dtb`,
  SHA-256 `294dabeb15aab07a57d1192a73595de4f1a84217d3d1b8f278225559d2ce41be`, also copied to
  `board.dtb`. The test `init` now prints the `eth0` interrupts.
