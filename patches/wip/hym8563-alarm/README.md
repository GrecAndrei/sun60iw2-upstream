# HYM8563 clock chip: alarm event

One fix for `drivers/rtc/rtc-hym8563.c`, on branch `wip/hym8563-alarm` (worktree `artifacts/worktrees/hym8563`), based on
next-20261218. The owner signs off and sends with `send.sh`.

The driver clears the alarm but never tells the RTC core. Tested on the board on 2026-12-28 with the plain driver and the fixed one
as modules: with both the alarm interrupt came once; without the fix `/dev/rtc0` reported nothing until the test gave up 6 s after
the alarm, with it the event came on the minute. No fix was in Linus' tree, rtc-next or the linux-rtc mails since July 2026.

The driver also left its clock output registered on removal. Guangshuo Li posted a fix on 2026-11-10; it was tested here instead, see
`../hym8563-clkout-tested-by/`. Test modules and scripts: `artifacts/builds/hymtest/`.

## Review so far

Sent by the owner on 2026-12-28. `sashiko-bot` (kernel.org's AI reviewer) raised one medium point: the handler
writes `AF` = 0 even when it read `AF` as 0, so an alarm that latches between the read and the write is lost. It
suggests returning `IRQ_NONE` early, as `rtc-pcf8563.c` does. The write is older than this patch.

v2 (2026-12-29) returns `IRQ_NONE` when `AF` is not set. Tested on the board the same day with `artifacts/builds/hymtest/v2/hym_v2.ko`:
the event came on the minute, with one interrupt. The early return itself was not triggered. `send.sh` sends v2; the list of
changes is in the git note of the commit. The owner sent it on 2026-12-29, Message-ID
`20261229132211.1408577-1-alex092lap@gmail.com`. Waiting for the maintainer.
