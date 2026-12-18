# A733 reverse-engineering helpers

Host-only tools that read shipped vendor binaries. None of them touch the board.

| Tool | Purpose |
| --- | --- |
| `vendor-ccu-flags.py IMAGE SYSTEM.MAP` | Print, as JSON, each vendor sun60iw2 main/R/RTC CCU clock's index, name and decoded `clk_init_data` flags. Pointers are resolved through the Image's `R_AARCH64_RELATIVE` relocations. Assumes Linux 5.15 structure layouts. |
