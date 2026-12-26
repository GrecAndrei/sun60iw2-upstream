# ES8389 codec fixes for upstream Linux

Four fixes to `sound/soc/codecs/es8389.c`, prepared on 2026-12-26. **Not sent.**
They concern the codec driver only and do not need A733 support.

| Patch | Fixes | Seen and tested as |
|---|---|---|
| 0001 keep the pin pulls | codec moves off its I2C address until power is cut | repeated load and unload, a warm reboot, two cold starts |
| 0002 release the supplies | supplies stay enabled after removal | repeated load and unload; the enable count was not read |
| 0003 MCLK disabled twice | clock warning on removal | nine load and unload cycles without the warning |
| 0004 one register at a time | resume fails with -6 | s2idle resume without the error, I2C trace |

The board tests ran on the 7.4 integration kernel, see
[the audio record](../../../docs/archive/2026-12-23-audio-jack.md). The export is based on
plain `v7.4`: each patch builds there with `W=1` and no warning, and `checkpatch.pl --strict`
reports only the missing sign-off and the `Co-Authored-By` trailers. They also apply on top of
`e41691f44469` and `1d63dd3b7845`, the newer changes to this driver (their hunks were
recreated by hand for that check).

## Before sending (owner)

1. Posted patches were checked on 2026-12-26 through the Patchwork API of the ALSA list: 60
   ES8389 patches, the newest from 9 December, none waiting that fixes these. Both `Fixes:`
   titles match patches there. Look again if you send much later. `lore.kernel.org` has a bot
   check, so it was not read.
2. Rebase onto the `for-next` branch of
   `git.kernel.org/pub/scm/linux/kernel/git/broonie/sound.git` and build again. Check the two
   `Fixes:` hashes in that full tree; they were read from the file history on GitHub.
3. Add your own `Signed-off-by` (`git rebase --signoff v7.4`; the local git name is Alexander
   Grec), then export again. Only you can certify it.
4. The `Claude-Session` link opens only for you; remove it if you like. Keep the sentence that
   says an AI assistant was used: the kernel asks for that.
5. Send with `git send-email` (not set up yet; type the app password yourself):
   - To: `broonie@kernel.org`, `zhangyi@everest-semi.com`
   - Cc: `lgirdwood@gmail.com`, `perex@perex.cz`, `tiwai@suse.com`,
     `linux-sound@vger.kernel.org`, `linux-kernel@vger.kernel.org`
