# U-Boot: wake up a PHY that was left powered down

One patch for `drivers/net/phy/phy.c`, from the local U-Boot branch `wip/a733-bios` (`85bd332d`). Not sent.
It still has to be rebased on U-Boot's current `master` or `next`, checked against the list for an existing fix, and signed off by the owner.

Tested on the board on 2026-12-28: with `end0` closed in Linux before the restart, the old image timed out
in `dhcp` and the fixed one had an address after 264 ms. With the interface left open both work.
