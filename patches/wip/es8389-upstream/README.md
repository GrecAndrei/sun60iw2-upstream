# ES8389 codec fixes for upstream Linux

Three fixes to `sound/soc/codecs/es8389.c`, prepared on 2026-12-26 and **sent on 2026-12-27**
([Patchwork](https://patchwork.kernel.org/project/alsa-devel/patch/20261227152631.2812750-2-alex092lap@gmail.com/)).
They concern the codec driver only and do not need A733 support.

| Patch | Fixes | Seen and tested as |
|---|---|---|
| 0001 keep the pin pulls | codec moves off its I2C address until power is cut | repeated load and unload, a warm reboot, two cold starts |
| 0002 release the supplies | supplies stay enabled after removal | repeated load and unload; the enable count was not read |
| 0003 one register at a time | resume fails with -6 | s2idle resume without the error, I2C trace |

A fourth fix, "do not disable MCLK twice", was left out on 2026-12-27 to keep the first series
simple. It is on the kernel branch `wip/es8389-with-mclk` and can follow later. The board tests
ran with all four fixes together, and the cover letter says so.

The board tests ran on the 7.4 integration kernel, see
[the audio record](../../../docs/archive/2026-12-23-audio-jack.md). The export is based on
`for-next` of `git.kernel.org/pub/scm/linux/kernel/git/broonie/sound.git` at `eaaf7f79bea5`
(fetched 2026-12-26): each patch builds there with `W=1` and no warning, and
`checkpatch.pl --strict` reports only the missing sign-off and the `Co-Authored-By` trailers.

Posted patches were checked on 2026-12-26 through the Patchwork API of the ALSA list: 60
ES8389 patches, the newest from 9 December, none waiting that fixes these. Both `Fixes:`
titles match patches there. `lore.kernel.org` has a bot check, so it was not read.

## To send (owner)

1. Create an app password at <https://myaccount.google.com/apppasswords> (needs 2-step
   verification). Do not paste it into a chat.
   The script takes the password from `GMAIL_APP_PASSWORD` if that is set; otherwise git asks.
2. In a terminal: `bash patches/wip/es8389-upstream/send.sh test` sends the series to your own
   address only. Look at what arrives.
3. `bash patches/wip/es8389-upstream/send.sh` sends it to the maintainers and lists.

The script installs the two Perl modules `git send-email` lacks (asks for your sudo password),
adds your `Signed-off-by` only after you type `yes`, and asks before sending. By adding the
sign-off you certify the [Developer Certificate of Origin](https://developercertificate.org/):
read the patches first. The script removes the `Claude-Session` lines. Keep the
sentence that says an AI assistant was used: the kernel asks for that.

## Review

2026-12-27, `sashiko-bot@kernel.org` (kernel.org's AI reviewer), checked against the code:

- Patch 2: the register cache survives the power-off, so rebinding only the sound card can skip
  writes. Valid, caused by the patch. Fix in v2: drop the cache when the supplies go off.
- Patch 2: shutdown and card removal can overlap. Possible, very unlikely. Fix in v2: a mutex.
- Patch 1: drop `Claude-Session` and `Co-Authored-By`. Both go in v2; the text keeps the disclosure.

v2 (`v2-*.patch`) was built per patch with `W=1`. The change from v1 was
tested on the board on 2026-12-27 as a module built from the 7.4 integration driver: with v1,
removing and adding the sound card left `ADCL PGA Volume` reading 9 while the register held 0, and
setting 9 again wrote nothing; with v2 both agree. Recording and playback work, and mixer and
registers match v1 after a fresh load. The mutex was not provoked.

2026-12-27, Mark Brown (ASoC maintainer), on patch 2: the register cache gets out of sync if the
supplies really turn off; restore the defaults, reset the chip, or resync the cache. v2 drops the
cache with the supplies, so the next probe writes all of its values and other reads come from the
chip. The cover letter names this.

**v2 was sent by the owner on 2026-12-27.** `sashiko-bot` on patch 3: also set `use_single_read`, like
the other Everest drivers. Fair but without effect today: the driver has no bulk or raw reads. Add
it if a v3 is needed for another reason; it is not worth a new version alone.

2026-12-28, Zhang Yi (Everest Semiconductor), on patch 1 of v1: the address change has nothing to do
with `ES8389_PULL_DOWN`; it comes from `ES8389_RESET` = `0x7E` in `es8389_init()`. Advice: keep ASDOUT
low during resume, or let `es8389_init()` check the chip state first. Zhang Yi offers test code and
will then send a patch.

Our log of 2026-12-23 does not fit that fully: the codec moved to `0x12` right after `0xF2` = `0x00` in a
sequence without a `0x7E` write, and `0xF2` = `0x7F` brought it back. But clearing `0xF2` on a running
codec did not move it. ASDOUT may be the address pin, with the pull holding it low; that is a guess, and
the reply asks. Patches 2 and 3 do not apply without patch 1, so a v3 is needed if it is dropped.

Reply: `reply-zhangyi.txt`, **sent by the owner on 2026-12-28** with `send-reply.sh`
(`20261228092820.3731118-1-alex092lap@gmail.com`). Next: test the code Zhang Yi sends, then v3.

2026-12-28, Zhang Yi, after asking the chip's designer: set `ES8389_PULL_DOWN` to `0x10`, without other effects.
Tested on the board the same day, kernel `7.4.0-a733-v74-00191-g507c8c8edb38`, drivers loaded as modules:

| Test | Result |
|---|---|
| Unbind the sound card, last write `0xF2` = `0x00` | codec at `0x12`, 3 of 3 |
| The same with `0x10` | codec stays at `0x10`, 11 of 11 |
| Reboot, `0x10` written on shutdown | codec at `0x10`, `0xF2` reads `0x10` |
| The v3 driver itself (plus the MCLK fix): 6 rebinds | stays at `0x10`, both supply counts go down and up by one |
| v3: s2idle and resume, then playback | no error |
| v3: reboot | `0xF2` set to `0x7f` before; `0x10` and codec at `0x10` after |

Playback was checked for errors only, not by ear. The value stays at `0x10` while the card is in use, because the
driver does not write the register on start. Answer: `reply-zhangyi-2.txt`, **sent by the owner on 2026-12-28**
(`20261228101829.3795559-1-alex092lap@gmail.com`).

**v3** (`v3-*.patch`): patch 1 writes `0x10`, patch 3 also sets `use_single_read`. Each patch builds with `W=1` and
passes `checkpatch.pl --strict` apart from the sign-off; the driver is unchanged in `for-next` of 2026-12-28.
**Sent by the owner on 2026-12-28** at 12:25 (all three are on Patchwork). v2 is the kernel branch `es8389-upstream-v2`.

2026-12-28, `sashiko-bot` on patch 2 of v3, two smaller points, checked against the code:

- If binding the sound card fails halfway, the MCLK that `es8389_probe()` turned on stays on. Real, but
  `es8389_remove()` did not turn it off before this series either. It belongs with the MCLK fix that was left out.
- After removal, reading the registers through debugfs talks to a chip without power. Real and harmless
  (I2C errors); cache-only mode after the power-off would prevent it.

Neither needs a v4 alone. Wait for Mark Brown; if a new version is wanted, add the second one.

The second one is prepared on the kernel branch `wip/es8389-v4` (patch 2 is `ef38ecf9f290`, tip
`e34e5bfd585a`): cache-only after the power-off, back to normal in `probe`, and one sentence more
in the commit message. It builds with `W=1` without warnings, `checkpatch.pl --strict` reports only
the missing sign-off. **Not run on the board**: before sending, load and unload the module
repeatedly, check sound, and read the debugfs registers after removal.
