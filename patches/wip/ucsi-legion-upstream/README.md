# USB-C ports of the Lenovo Legion 5 Pro for upstream Linux

One patch to `drivers/usb/typec/ucsi/ucsi_acpi.c`, prepared on 2026-12-27. **Not sent.** It is for the
development laptop, not for the A733 board. The laptop's firmware never fills in the version of its
USB-C controller, so the driver gives up and Linux shows no USB-C ports.

Base: `usb-next` of `git.kernel.org/pub/scm/linux/kernel/git/gregkh/usb.git` at `190437dbf86e`
(fetched 2026-12-27), kernel branch `wip/ucsi-legion`. It builds there with `W=1` and no warning.
`checkpatch.pl --strict` reports the missing sign-off and the form of the `Co-Authored-By` line.

Related patches on Patchwork, read on 2026-12-27:

- The same fix for an ASUS GX650PI was accepted; this one follows it.
- "Zero version quirk for Lenovo ThinkPad T14 Gen 2a" is pending and renames `ucsi_acer_ops`.
- A patch to turn the driver off on a Legion Pro 7 was withdrawn: its charging test had been too
  short. So test for longer than a few minutes here.

## Before sending

| Check | Result |
|---|---|
| ports register, charger is reported | yes, with UCSI 1.0 and with 1.2 |
| charging stays up for an hour | running since 18:52 on 2026-12-27 |
| charger unplugged and plugged in again | to do (owner) |
| a USB device in each port | to do (owner) |
| suspend and resume | to do (owner) |

Then, in a terminal: `bash patches/wip/ucsi-legion-upstream/send.sh test`, and without `test` for
the maintainers and lists.
