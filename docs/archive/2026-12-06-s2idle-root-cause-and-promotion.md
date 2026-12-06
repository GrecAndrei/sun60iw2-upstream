# s2idle root-cause fix and hardware promotion — 2026-12-06

## Release and artifacts

Kernel release: `7.2.9-00037-gb8af981e6b9f`
Vermagic: `7.2.9-00037-gb8af981e6b9f SMP preempt mod_unload aarch64`

Integration commits on `debug/a733-v7.2.9`:

- `4dc35589f` — `pmdomain: sunxi: keep A733 USB2 domain powered across s2idle`
- `eb4691c4e` — `net: phy: motorcomm: skip RGMII delay config on unattached PHY_READY resume`
- `b8af981e6` — `drm/imagination: route system sleep through runtime PM`

Exact artifact hashes (SHA-256):

| Artifact | SHA-256 |
|---|---|
| `Image` | `8c1282098199d7caa4170d907d2d823dff7a1d56ce7f5e807a5584e16720b7f7` |
| `sun60i-a733-orangepi-4-pro.dtb` | `eafc461ecfa24458efa58cf032fd3e0753da7fa6d2903b2322ce84e87590951c` |
| `sun60i-a733-orangepi-4-pro-pvr-lab.dtb` | `4ea402b0b21c85747cf678124233f02c0fba9ce8163aed4247afd984bf2cc946` |
| `aic8800_core.ko` | `a5095ba1beb3fc8a560a71ecebb2a8b70fddbbe701872d6159521e0815dad899` |
| `aic8800_sdio.ko` | `97d40319d534bcedd5c948a8002ee46a6801660ab57a1e1a6335e01f1b52f1f9` |

## Root causes

1. **USB2 power domain loss wiped xHCI state.** `PD_USB2`
   (`sun55i-pck600`) powered off during `genpd_suspend_noirq`, losing xHCI
   state. `xhci_resume()` hit `USBSTS 0x401` and timed out after 13.396 s
   (`-110`) because `a733-serdes-usb-bus-lab` had cleared
   `A733_USB3_UTMI_SELECT` (bit 21 of `0x6c00000`) after the boot handoff.
   The total resume (~15.84 s or more) tripped the 16 s WDT0 hardware
   reset. Fixed by marking the A733 `USB2` domain with
   `GENPD_FLAG_ALWAYS_ON` (matching vendor 5.15.147, which keeps USB2
   powered via `pd_usb2_test`) and by powering on always-on domains that
   start powered off in `sunxi_pck600_probe()`.
2. **Unattached YT8531 PHY resume failure.** The `YT8531` PHY
   (`stmmac-0:01`), while unattached in `PHY_READY` state, rejected the
   default `PHY_INTERFACE_MODE_GMII` with `-95` (`-EOPNOTSUPP`) during
   `mdio_bus_phy_resume()` -> `phy_init_hw()` -> `yt8531_config_init()`.
   Fixed in `ytphy_rgmii_clk_delay_config()` by returning early when the
   PHY is not yet attached.
3. **PowerVR system sleep sequencing.** `pvr_drv.c` wired
   `SYSTEM_SLEEP_PM_OPS(pm_runtime_force_suspend, pm_runtime_force_resume)`
   so the mandatory A733 power sequencing (domains, fabric clocks, bus
   reset) runs on every system power transition.

## Hardware validation (all passes)

Board: Orange Pi 4 Pro (`192.168.50.166`), HYM8563 RTC IRQ 164 wake,
`6a00000.usb` bound, UART capture `/tmp/uart-fix-225029.reconnect-565.raw`.

- **PVR-lab DTB** (`boot_id=897835de-641c-44a9-adee-0b3ab2fb480a`,
  `powervr exp_hw_support=1`):
  - 8 s s2idle with GPU auto/suspended: ~600 ms resume, 0 errors.
  - 27 s s2idle across the 16 s WDT0 with GPU active and E902 running:
    598 ms resume, 0 errors.
- **Normal DTB** (`boot_id=c8e377b3-123e-4982-9ee9-981d91f6eb6d`):
  - 8 s s2idle with `end0` down: 634 ms resume.
  - 27 s s2idle across the 16 s WDT0 with E902 running: 601 ms resume.
  - 8 s s2idle with `end0` up in `rgmii-id`: 822 ms resume.
  - 0 errors in all trials.
- **Guarded OTA promotion and normal reboot**
  (`boot_id=cb2d1196-ef9b-4fd0-a91f-04ea208036d2`): verified promoted
  `/boot/Image` and DTB hashes, clean normal boot without
  `a733.ota_trial=1`, and post-reboot 7 s s2idle + RTC wake PASS.

## Scope note

These results are specific to the exact artifacts above. Subsequent
rebuilds do not inherit this validation; any source or configuration
change requires fresh hardware evidence.
