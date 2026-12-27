# Pin voltage modes and chip revisions (2026-12-28)

The kernel sets every bank of `GPIO_POW_MOD_SEL` to 0b01. A fix posted on
2026-12-21 ([Patchwork 15116035](https://patchwork.kernel.org/patch/15116035/))
wanted 0b10, because 0b01 broke a 1.8 V bank on a Radxa Cubie A7A. The replies
show that the chip exists in two revisions with different meanings:

| Value | Rev A | Rev B |
|---|---|---|
| 0b01 | forced 3.3 V | automatic |
| 0b10 | automatic | 3.3 V |
| 0b11 | forced 3.3 V | 1.8 V |

This board, read on release `7.4.0-a733-v74-00170-g7bd6e5056b35`:

| Register | Value |
|---|---|
| SMCCC SOC_ID (open BL31) | `jep106:091e:1903`, revision 1 (Rev B) |
| `GPIO_POW_MOD_SEL` 0x02000040 | `0x05555555` |
| `GPIO_POW_VAL` 0x02000048 | `0x020ff880` |
| `SGPIO_POW_MOD_SEL` 0x07025340 | `0x00055555` |
| `SGPIO_POW_VAL` 0x07025348 | `0x0000000e` |

The two `POW_VAL` readings equal those that another Orange Pi 4 Pro owner
posted. So 0b01 is right here. **Do not apply version 1 of that patch:** on that
other board 0b10 stopped Ethernet. The author put it on hold and plans a
version that knows the revision; take that one when it is merged.

Nothing was changed on the board.
