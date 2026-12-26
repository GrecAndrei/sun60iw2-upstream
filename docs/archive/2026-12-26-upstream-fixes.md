# Which of our Linux fixes are still worth sending, 2026-12-26

Compared with mainline `master` read from GitHub. linux-next and lore refused automated
reading. Posted audio patches were then checked in Patchwork's ALSA project (newest ES8389
patch 9 December): none fixes these.

| Our commit | Mainline |
|---|---|
| `e165c5a600a7` DE33 channel colour conversion | **already fixed**: `sun8i_de33_ccsc_setup()` writes the CSC at `0x800` of each channel |
| `77667982473b` DE33 third UI plane | **already fixed**: the new planes driver has a regmap up to `0x17fffc` |
| `627f8c7c369b` ES8389 single writes | still missing |
| `15ddb98e062c`, `21537f8e1202`, `c63d343178a2` ES8389 power-down | still missing |

What else is open: [the survey](2026-12-26-upstream-survey.md).

Nothing to send for the display. Drop the two display commits when the kernel tree moves past
7.4. The codec fixes are exported in
[`patches/wip/es8389-upstream/`](../../patches/wip/es8389-upstream/README.md).
