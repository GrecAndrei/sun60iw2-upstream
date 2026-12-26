# sunxi-fel for the A733

On linux-sunxi/sunxi-tools `2549daa189bb3559470a667bddfa6e3afbc428bc`. Apply with `git am`, build with
`make sunxi-fel`. The first patch adds the A733 (values from pull request 258), the second
moves to the SRAM layout of pull request 223 and fixes the status read. The U-Boot patch
0029 depends on the address in the second one. Not tried on a board; see
[the record](../../../docs/archive/2026-12-26-usb-boot-rehearsal.md).
