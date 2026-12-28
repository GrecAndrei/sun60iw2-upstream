# HYM8563 clock chip: alarm event

One fix for `drivers/rtc/rtc-hym8563.c`, on branch `wip/hym8563-alarm` (worktree `artifacts/worktrees/hym8563`), based on
next-20261218. Not sent. The owner signs off and sends with `send.sh`.

The driver clears the alarm but never tells the RTC core. Tested on the board on 2026-12-28 with the plain driver and the fixed one
as modules: with both the alarm interrupt came once; without the fix `/dev/rtc0` reported nothing until the test gave up 6 s after
the alarm, with it the event came on the minute. No fix was in Linus' tree, rtc-next or the linux-rtc mails since July 2026.

The driver also left its clock output registered on removal. Guangshuo Li posted a fix on 2026-11-10; it was tested here instead, see
`../hym8563-clkout-tested-by/`. Test modules and scripts: `artifacts/builds/hymtest/`.
