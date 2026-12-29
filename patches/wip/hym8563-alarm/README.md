# HYM8563 clock chip: alarm event

One fix for `drivers/rtc/rtc-hym8563.c`, on branch `wip/hym8563-alarm` (worktree `artifacts/worktrees/hym8563`), based on
next-20261218. Not sent. The owner signs off and sends with `send.sh`.

The driver clears the alarm but never tells the RTC core. Tested on the board on 2026-12-28 with the plain driver and the fixed one
as modules: with both the alarm interrupt came once; without the fix `/dev/rtc0` reported nothing until the test gave up 6 s after
the alarm, with it the event came on the minute. No fix was in Linus' tree, rtc-next or the linux-rtc mails since July 2026.

The driver also left its clock output registered on removal. Guangshuo Li posted a fix on 2026-11-10; it was tested here instead, see
`../hym8563-clkout-tested-by/`. Test modules and scripts: `artifacts/builds/hymtest/`.

## Review so far

Sent by the owner on 2026-12-28. `sashiko-bot` (kernel.org's AI reviewer) raised one medium point: the handler
writes `AF` = 0 even when it read `AF` as 0, so an alarm that latches between the read and the write is lost. It
suggests returning `IRQ_NONE` early, as `rtc-pcf8563.c` does. The write is older than this patch.

v2 (2026-12-29) returns `IRQ_NONE` when `AF` is not set. It is built as `artifacts/builds/hymtest/v2/hym_v2.ko` for the
installed kernel, **not tested on the board yet**; the commit message has no test line until then. Do not send it before that.
`v2-0001-*.patch` is the export. `send.sh` still sends without a version and has no list of changes; adapt it first.
