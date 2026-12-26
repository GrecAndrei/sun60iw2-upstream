# A733 IR receiver, untested draft

Base: `76e47a7cdb77` (`feature/a733-v7.4`, not a plain v7.4). Tip: `aad5882bfb3af37161f2c96d0b04a6b98b4354a8`.
Apply with `git am`. No driver change: the existing `sunxi-cir` driver is used. It has
**never run on hardware**, and no receiver was found on the board. See
[the record](../../../docs/archive/2026-12-26-ir-receiver.md).
