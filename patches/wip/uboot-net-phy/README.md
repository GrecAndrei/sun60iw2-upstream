# U-Boot: wake up a PHY that was left powered down

One patch for `drivers/net/phy/phy.c`, on branch `wip/net-phy-pdown` (worktree `artifacts/worktrees/uboot-phy`), based on U-Boot's
`next` of 2026-12-24. Not sent. The owner signs off and sends with `send.sh`. No fix for this was in `master`, `next` or the patches
for this file since June 2026.

Tested on the board on 2026-12-28, on an older base with the same file: with `end0` closed in Linux before the restart, the old image
timed out in `dhcp` and the fixed one had an address after 264 ms. With the interface left open both work.
