# USB-C ports of the Lenovo Legion 5 Pro for upstream Linux

One patch to `drivers/usb/typec/ucsi/ucsi_acpi.c`, version 1 sent by the owner on 2026-12-27: <https://patchwork.kernel.org/project/linux-usb/patch/20261227170638.2888458-1-alex092lap@gmail.com/>.
It is for the
development laptop, not for the A733 board. The laptop's firmware never fills in the version of its
USB-C controller, so the driver gives up and Linux shows no USB-C ports.

Base: `usb-next` of `git.kernel.org/pub/scm/linux/kernel/git/gregkh/usb.git` at `190437dbf86e`
(fetched 2026-12-27), kernel branch `wip/ucsi-legion`. It builds there with `W=1` and no warning.
`checkpatch.pl --strict` reports only the missing sign-off.

Related patches on Patchwork, read on 2026-12-27:

- The same fix for an ASUS GX650PI was accepted; this one follows it.
- "Zero version quirk for Lenovo ThinkPad T14 Gen 2a" is pending and renames `ucsi_acer_ops`.
- A patch to turn the driver off on a Legion Pro 7 was withdrawn: its charging test had been too
  short. So test for longer than a few minutes here.

## Tests

| Check | Result |
|---|---|
| ports register, charger is reported | yes, with UCSI 1.0 and with 1.2 |
| charging stays up for an hour | yes: watched 18:52 to 19:52 on 2026-12-27, the charger dropped only when unplugged; 50 minutes undisturbed after the last replug |
| charger unplugged and plugged in again | twice, reported each time, back to 3.25 A |
| a USB device in each port | phone in ports 2 and 3: contracts of 3 A and 0.9 A at 5 V, enumerates as USB 2.0; not tried in port 1 |
| suspend and resume | not tested: the owner skipped it, this laptop has older sleep problems under Linux |

Open: when the phone went into port 2, `GET_CONNECTOR_STATUS` for port 1 changed its power direction
bit to "source" although the charger still ran the laptop. It stayed wrong after the phone was
removed, and a replug of the charger cleared it. The `online` file of that port reads 0 meanwhile;
the ACPI adapter `ADP0` stays right. Seen once, with UCSI 1.2 assumed; not tried with 1.0.

## Review

2026-12-27, `sashiko-bot@kernel.org`: the `Fixes:` tag named the wrong commit (checked: the version
check came with `8243edf44152`), and the `Co-Authored-By` trailer is not a kernel tag. Both are
corrected in **v2, ready here, not sent**. The code is the same. No person has replied by
2026-12-28. The merge window for 7.5 is open, so send v2 after 7.5-rc1 (about 3 January 2027), or
earlier if a maintainer replies.

To send, in a terminal: `bash patches/wip/ucsi-legion-upstream/send.sh test`, and without `test` for
the maintainers and lists.
