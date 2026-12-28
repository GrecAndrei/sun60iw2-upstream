#!/usr/bin/env python3
"""Reconstruct subsystem-split WIP format-patch exports from a committed integration tip."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT.parents[1] / "artifacts"
BASES = ("v7.2.9", "v7.4")
# Full net-delta coverage, ordered by provider/dependency; AIC8800 is separate.
ENCODER = "media: cedrus-enc: add the A733 H.264 encoder"
# Posted by AICSemi as v6, Patchwork 1246175. The commits carry their author.
AICSEMI = "wifi: aic: AICSemi's AIC8800D80 driver, with Bluetooth firmware and monitor mode"
# People whose code was adapted, so that they are not the author of a commit
ORIGINS = {
    ENCODER: ["Paul Kocialkowski <paul.kocialkowski@bootlin.com> (cedrus/h264-encoding)",
              "Klebiano (https://github.com/Klebiano/sunxi-cedrus-h616-enc)"],
}
GROUPS = [
    ("boot", "dt-bindings: describe A733 clock reset RTC watchdog and USB hosts", [
        "Documentation/devicetree/bindings/", "include/dt-bindings/"]),
    ("boot", "clk: sunxi-ng: extend shared primitives for A733", [
        "drivers/clk/sunxi-ng/ccu_common.", "drivers/clk/sunxi-ng/ccu_div.",
        "drivers/clk/sunxi-ng/ccu_mux.", "drivers/clk/sunxi-ng/ccu_nkmp.",
        "drivers/clk/sunxi-ng/ccu_nm.", "drivers/clk/sunxi-ng/ccu_sdm."]),
    ("boot", "clk: sunxi-ng: add A733 controllers and RTC clock integration", [
        "drivers/clk/sunxi-ng/"]),
    ("boot", "pinctrl: sunxi: add A733 controllers and TYPE_4 layout", ["drivers/pinctrl/sunxi/"]),
    ("boot", "i2c: add A733 sunxi controller support", ["drivers/i2c/busses/"]),
    ("boot", "serial: 8250_dw: add A733 256-byte FIFO and AFCE support", ["drivers/tty/serial/"]),
    ("boot", "mfd: axp20x: add AXP8191 and sleepable power-off preparation", [
        "drivers/mfd/", "include/linux/mfd/axp20x.h"]),
    ("boot", "regulator: axp20x: add AXP8191 rails", ["drivers/regulator/"]),
    ("boot", "pmdomain: sunxi: initialize PCK600 domain owner", ["drivers/pmdomain/sunxi/"]),
    ("boot", "mmc: sunxi: add A733 clocks and SDIO bring-up handling", ["drivers/mmc/host/"]),
    ("boot", "dma: sun6i: add A733 controller support", ["drivers/dma/"]),
    ("boot", "clocksource: sun4i: guard an unset event handler", ["drivers/clocksource/"]),
    ("boot", "watchdog: sunxi: prioritize A733 hardware watchdog restart over PSCI", ["drivers/watchdog/"]),
    ("boot", "nvmem: sunxi: add A733 SID support", ["drivers/nvmem/"]),
    ("boot", "cpufreq: sun50i: add A733 speed-bin nvmem support", ["drivers/cpufreq/"]),
    ("boot", "thermal: sun8i: add A733 sensors and calibrated readiness handling", ["drivers/thermal/"]),
    ("boot", "mailbox: add Allwinner A733 dual-bank message box driver", ["drivers/mailbox/"]),
    ("boot", "remoteproc: add Allwinner A733 XuanTie E902 RISC-V driver", ["drivers/remoteproc/"]),
    ("boot", "usb: add experimental A733 USB PHYs and shared-bus wrapper", [
        "drivers/phy/allwinner/", "drivers/usb/dwc3/"]),
    ("boot", "PCI: dwc: add the Allwinner A733 host driver", ["drivers/pci/"]),
    ("boot", "rtc: hym8563: support A733 wake alarm integration", ["drivers/rtc/"]),
    ("boot", "firmware: psci: prepare A733 system suspend integration", ["drivers/firmware/psci/"]),
    ("boot", "net: phy: motorcomm: fix A733 YT8531 resume handling", ["drivers/net/phy/"]),
    ("boot", "net: stmmac: sun55i: Jerome Brunet's A733 GMAC210 support", ["drivers/net/ethernet/"]),
    ("boot", "drm/imagination: add A733 PowerVR power sequencing", ["drivers/gpu/drm/imagination/"]),
    ("boot", "drm/etnaviv: support cores with more than one reset line", ["drivers/gpu/drm/etnaviv/"]),
    ("boot", "drm/sun4i: add A733 display engine and HDMI output", [
        "drivers/gpu/drm/sun4i/", "drivers/gpu/drm/bridge/synopsys/dw-hdmi.c",
        "include/drm/bridge/dw_hdmi.h"]),
    ("boot", "pwm: add Allwinner D1-style PWM driver for A733", ["drivers/pwm/"]),
    ("boot", "hwspinlock: sun6i: request the clock and reset without a name", ["drivers/hwspinlock/"]),
    ("boot", "crypto: sun60i-ce: add A733 crypto engine AES driver", ["drivers/crypto/"]),
    ("boot", "ASoC: codecs: es8389: fix power-down, supplies and MCLK handling", ["sound/soc/codecs/"]),
    ("boot", "ASoC: sun4i-i2s: add an optional capture click filter", ["sound/soc/sunxi/"]),
    ("boot", "arm64: dts: add A733 Orange Pi 4 Pro board and OPP declarations", ["arch/arm64/boot/dts/"]),
    ("boot", ENCODER, [
        "drivers/staging/media/sunxi/cedrus-enc/", "drivers/staging/media/sunxi/Kconfig",
        "drivers/staging/media/sunxi/Makefile"]),
    ("boot", "media: cedrus: add Allwinner A733 support", ["drivers/staging/media/sunxi/cedrus/"]),
    ("integration", "testing: exercise A733 laboratory USB clock ownership and handoff", [
        "tools/testing/a733-"]),
    ("aic8800", AICSEMI, ["drivers/net/wireless/aic/", "MAINTAINERS"]),
    ("aic8800", "wifi: add separate AIC8800 SDIO integration draft", ["drivers/net/wireless/"]),
    ("aic8800", "bluetooth: add separate AIC8800 serdev integration draft", ["drivers/bluetooth/"]),
    ("integration", "arm64: configs: add A733 development boot and Wi-Fi configurations", ["arch/arm64/configs/"]),
]


def git(kernel, *args, **kwargs):
    return subprocess.check_output(["git", "-C", str(kernel), *args], text=True, **kwargs).strip()


def partition(paths):
    remaining = set(paths)
    groups = []
    for area, subject, prefixes in GROUPS:
        selected = sorted(path for path in remaining if any(path.startswith(p) for p in prefixes))
        if selected:
            groups.append((area, subject, selected))
            remaining.difference_update(selected)
    if remaining:
        raise ValueError("unclassified integration changes: " + ", ".join(sorted(remaining)))
    return groups


def credits(kernel, base, tip, subject, paths):
    """Name everyone but the owner whose work is in these files."""
    owner = git(kernel, "show", "-s", "--format=<%ae>", tip)
    authors = git(kernel, "log", "--format=%an <%ae>", f"{base}..{tip}", "--", *paths).splitlines()
    names = ORIGINS.get(subject, []) + sorted(a for a in set(authors) if not a.endswith(owner))
    return "\n\nIncludes work by:\n" + "\n".join("  " + name for name in names) if names else ""


def export(kernel, base, tip, replace):
    if base not in BASES:
        raise ValueError("this maintained export targets " + ", ".join(BASES) + "; review tooling for a new baseline")
    output = ROOT / f"patches/wip/linux-{base}"
    base_commit = git(kernel, "rev-parse", base + "^{commit}")
    tip_commit = git(kernel, "rev-parse", tip + "^{commit}")
    expected_tree = git(kernel, "rev-parse", tip_commit + "^{tree}")
    # Never export uncommitted work or silently merge experimental files.
    if git(kernel, "status", "--porcelain"):
        raise ValueError("integration worktree must be clean")
    groups = partition(git(kernel, "diff", "--name-only", base_commit, tip_commit).splitlines())
    if not groups:
        raise ValueError("no integration delta")
    if output.exists() and not replace:
        raise ValueError("export exists; use --replace to archive and refresh it")
    output.parent.mkdir(parents=True, exist_ok=True)
    scratch_root = ARTIFACTS / "patch-series"
    scratch_root.mkdir(parents=True, exist_ok=True)
    worktree = Path(tempfile.mkdtemp(prefix="export-", dir=scratch_root))
    stage = Path(tempfile.mkdtemp(prefix=".series-stage-", dir=output.parent))
    added = False
    try:
        git(kernel, "worktree", "add", "--detach", str(worktree), base_commit)
        added = True
        # each patch keeps the author and date of the integration tip
        author = git(kernel, "show", "-s", "--format=%an%n%ae%n%aI", tip_commit).splitlines()
        env = dict(os.environ, GIT_AUTHOR_NAME=author[0], GIT_AUTHOR_EMAIL=author[1],
                   GIT_COMMITTER_NAME=author[0], GIT_COMMITTER_EMAIL=author[1],
                   GIT_AUTHOR_DATE=author[2], GIT_COMMITTER_DATE=author[2])
        for area, subject, paths in groups:
            git(worktree, "restore", "--source=" + tip_commit, "--staged", "--worktree", "--", *paths)
            body = (f"{area} part of integration {tip_commit}.\n\n"
                    "WIP integration export: not an upstream submission or hardware-validation claim.\n"
                    "Preserve generated sources as committed; generated inputs live in the source project."
                    + credits(kernel, base_commit, tip_commit, subject, paths))
            git(worktree, "-c", "commit.gpgsign=false", "commit", "-m", subject, "-m", body, env=env)
        if git(worktree, "rev-parse", "HEAD^{tree}") != expected_tree:
            raise ValueError("split series does not exactly reconstruct integration tree")
        files = git(worktree, "format-patch", "--no-signature", "--full-index", "--binary",
                    "-o", str(stage), base_commit + "..HEAD").splitlines()
        if len(files) != len(groups):
            raise ValueError("unexpected format-patch output count")
        records = []
        for file, (area, subject, _) in zip(files, groups):
            original = Path(file)
            relative = Path(area) / original.name
            destination = stage / relative
            destination.parent.mkdir(exist_ok=True)
            original.rename(destination)
            records.append({"path": relative.as_posix(), "subject": subject,
                            "sha256": hashlib.sha256(destination.read_bytes()).hexdigest()})
        manifest = {"format": "a733-wip-series-v1", "base_tag": base,
                    "base_commit": base_commit, "integration_tip": tip_commit,
                    "expected_tree": expected_tree, "patches": records,
                    "status": "WIP; hardware validation pending"}
        (stage / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        (stage / "series").write_text("\n".join(r["path"] for r in records) + "\n")
        (stage / "README.md").write_text(
            f"# Linux {base[1:]} maintained WIP integration series\n\n"
            "Exported by `scripts/export-a733-patch-series.py`; do not hand-edit patches.\n"
            f"Base: `{base_commit}` (`{base}`). Integration tip: `{tip_commit}`.\n\n"
            "Apply paths in `series` order with `git am` to that exact clean base.\n"
            "`boot/` is the platform draft; `aic8800/` remains a separate driver draft.\n"
            "The final `integration/` config patch depends on both. Only the full\n"
            "sequence is checked for final-tree equality; intermediate commits and\n"
            "the boot-only subset have not been independently build-tested.\n\n"
            "This is not an active or submission-ready upstream series. It retains\n"
            "bring-up workarounds, inherited style issues, and unvalidated hardware\n"
            "declarations. Generated files are preserved from the integration tip.\n"
            "Host build success is not hardware evidence; preserve proven 7.1.3 fallback.\n\n"
            "Regenerate after integration changes; `--replace` archives the old export\n"
            "under workspace `artifacts/patch-series/`. Verify with the companion\n"
            "`scripts/check-a733-patch-series.py`, then run its optional clean build.\n")
        if output.exists():
            old = json.loads((output / "manifest.json").read_text())
            if old.get("format") != "a733-wip-series-v1":
                raise ValueError("refusing replacement of an unrecognized export")
            backup = scratch_root / ("previous-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f"))
            shutil.move(str(output), backup)
        stage.rename(output)
        print(f"Exported {len(records)} patches to {output}")
    finally:
        if added:
            git(kernel, "worktree", "remove", "--force", str(worktree))
        elif worktree.exists():
            worktree.rmdir()
        if stage.exists():
            shutil.rmtree(stage)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", type=Path, default=ROOT.parents[1] / "kernels/a733-v7.4")
    parser.add_argument("--base", default="v7.4")
    parser.add_argument("--tip", default="HEAD")
    parser.add_argument("--replace", action="store_true")
    args = parser.parse_args()
    export(args.kernel.resolve(), args.base, args.tip, args.replace)


if __name__ == "__main__":
    main()
