#!/usr/bin/env python3
"""Read-only validation of an A733 Image/DTB/AIC8800 build set."""

import argparse
import gzip
import hashlib
import json
import re
import struct
import subprocess
import sys
import zlib
from pathlib import Path

DTB = "sun60i-a733-orangepi-4-pro.dtb"
MODULE_METADATA = ("modules.order", "modules.builtin", "modules.builtin.modinfo")
REQUIRED_CONFIG = {
    "CONFIG_ARCH_SUNXI=y", "CONFIG_SMP=y", "CONFIG_MODULE_UNLOAD=y",
    "CONFIG_CGROUPS=y", "CONFIG_INET=y",
    "CONFIG_UNIX=y", "CONFIG_PACKET=y", "CONFIG_DEVTMPFS_MOUNT=y",
    "CONFIG_EXT4_FS=y", "CONFIG_MMC_SUNXI=y", "CONFIG_PWRSEQ_SIMPLE=y",
    "CONFIG_SERIAL_8250_CONSOLE=y", "CONFIG_SERIAL_8250_DW=y",
    "CONFIG_SUN60I_A733_CCU=y", "CONFIG_SUN60I_A733_R_CCU=y",
    "CONFIG_SUN6I_RTC_CCU=y", "CONFIG_PINCTRL_SUN60I_A733=y",
    "CONFIG_MFD_AXP20X_I2C=y", "CONFIG_REGULATOR_AXP20X=y",
    "CONFIG_CPUFREQ_DT=y", "CONFIG_CPU_THERMAL=y", "CONFIG_SUN8I_THERMAL=y",
    "CONFIG_NVMEM_SUNXI_SID=y",
    "CONFIG_IKCONFIG=y", "CONFIG_IKCONFIG_PROC=y", "CONFIG_DEVMEM=y",
    "CONFIG_CFG80211=m",
}
WIFI = "drivers/net/wireless/"
# The Wi-Fi driver, by the options that build it: AICSemi's, or our older pair
WIFI_MODULES = (
    ({"CONFIG_AIC8800_WLAN_SUPPORT=m"}, (WIFI + "aic/aic8800_fdrv/aic8800_fdrv.ko",)),
    ({"CONFIG_AIC8800_CORE=m", "CONFIG_AIC8800_SDIO=m"},
     (WIFI + "aicsemi/aic8800/aic8800_core.ko", WIFI + "aicsemi/aic8800/aic8800_sdio.ko")),
)
# At least one option of each set is needed
REQUIRED_ANY = (
    # 7.2.9 has a polled driver of its own; 7.4 uses the mainline one
    {"CONFIG_I2C_SUNXI=y", "CONFIG_I2C_MV64XXX=y"},
    # 7.2.9 carries its own R_PIO driver; 7.4 uses the upstream A523 one
    {"CONFIG_PINCTRL_SUN60I_A733_R=y", "CONFIG_PINCTRL_SUN55I_A523_R=y"},
    # 7.2.9 pins 1008 MHz; 7.4 scales and throttles from 80 C
    {"CONFIG_CPU_FREQ_DEFAULT_GOV_USERSPACE=y", "CONFIG_CPU_FREQ_DEFAULT_GOV_SCHEDUTIL=y"},
)


def embedded_config(image):
    start = 0
    while True:
        start = image.find(b"IKCFG_ST", start)
        if start < 0:
            raise ValueError("Image has no readable embedded kernel configuration")
        start += 8
        end = image.find(b"IKCFG_ED", start)
        if end >= 0:
            try:
                return gzip.decompress(image[start:end]).decode()
            except (OSError, EOFError, UnicodeError, zlib.error):
                pass


def image_vermagic(image_data):
    if len(image_data) < 64 or image_data[56:60] != b"ARM\x64":
        raise ValueError("not an arm64 Linux Image")
    releases = set(re.findall(rb"Linux version ([^\s\x00]+)", image_data))
    if len(releases) != 1:
        raise ValueError("Image has no unambiguous kernel release")
    release = releases.pop().decode()
    config = embedded_config(image_data)
    options = set(config.splitlines())
    if any(option in options for option in ("CONFIG_RANDSTRUCT_FULL=y", "CONFIG_RANDSTRUCT_PERFORMANCE=y")):
        raise ValueError("RANDSTRUCT requires the original build seed; cannot infer vermagic")
    flags = []
    if "CONFIG_SMP=y" in options:
        flags.append("SMP")
    if "CONFIG_PREEMPT_RT=y" in options:
        flags.append("preempt_rt")
    elif "CONFIG_PREEMPT_BUILD=y" in options:
        flags.append("preempt")
    if "CONFIG_MODULE_UNLOAD=y" in options:
        flags.append("mod_unload")
    if "CONFIG_MODVERSIONS=y" in options:
        raise ValueError("MODVERSIONS requires symbol CRC validation against the original build")
    return " ".join([release, *flags, "aarch64"])


def validate(kernel):
    release = (kernel / "include/config/kernel.release").read_text().strip()
    if not re.fullmatch(r"[A-Za-z0-9_.+-]+", release):
        raise ValueError("invalid kernel release")
    image = kernel / "arch/arm64/boot/Image"
    dtb = kernel / "arch/arm64/boot/dts/allwinner" / DTB
    image_data = image.read_bytes()
    if len(image_data) < 64 or image_data[56:60] != b"ARM\x64":
        raise ValueError("not an arm64 Linux Image")
    banners = set(re.findall(rb"Linux version ([^\s\x00]+)", image_data))
    if banners != {release.encode()}:
        raise ValueError(f"Image release does not match {release}")
    config = (kernel / ".config").read_text()
    if embedded_config(image_data).strip() != config.strip():
        raise ValueError("Image embedded configuration differs from active .config")
    enabled = set(config.splitlines())
    missing = REQUIRED_CONFIG - enabled
    missing |= {" or ".join(sorted(group)) for group in REQUIRED_ANY if not group & enabled}
    modules = next(([kernel / name for name in names]
                    for options, names in WIFI_MODULES if options <= enabled), None)
    if modules is None:
        missing.add("an AIC8800 Wi-Fi driver")
    if missing:
        raise ValueError("build lacks required boot/recovery features: " + ", ".join(sorted(missing)))
    dtb_data = dtb.read_bytes()
    if len(dtb_data) < 40:
        raise ValueError("truncated DTB")
    magic, size = struct.unpack_from(">II", dtb_data)
    if magic != 0xD00DFEED or size != len(dtb_data):
        raise ValueError("invalid DTB header/size")
    compatible = subprocess.check_output(
        ["fdtget", "-t", "s", str(dtb), "/", "compatible"], text=True).split()
    if "xunlong,orangepi-4-pro" not in compatible:
        raise ValueError("DTB is not for Orange Pi 4 Pro")
    cpu_input = subprocess.check_output(
        ["fdtget", "-t", "s", str(dtb), "/soc/clock-controller@8870000", "clock-names"], text=True).strip()
    if cpu_input.split() != ["dcxo", "pll-periph0-2x"]:
        raise ValueError("CPU PLL DT inputs are incomplete")
    calibration = subprocess.check_output(
        ["fdtget", "-t", "x", str(dtb), "/soc/thermal-sensor@2522000", "nvmem-cells"], text=True).strip()
    if not calibration:
        raise ValueError("DTB lacks THS calibration reference")
    vermagic = [subprocess.check_output(
        ["modinfo", "-F", "vermagic", str(module)], text=True).strip()
        for module in modules]
    if len(set(vermagic)) != 1 or vermagic[0] != image_vermagic(image_data):
        raise ValueError("Image/modules or module-pair vermagic mismatch")
    metadata = [kernel / name for name in MODULE_METADATA]
    for path in metadata:
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f"missing or empty module metadata: {path.name}")
    order = (kernel / "modules.order").read_text().splitlines()
    for module in modules:
        if not any(Path(entry).suffix in (".o", ".ko") and
                   Path(entry).with_suffix(".ko").name == module.name for entry in order):
            raise ValueError(f"modules.order omits {module.name}")
    return {"release": release, "vermagic": vermagic[0],
            "sha256": {str(path.relative_to(kernel)):
                       hashlib.sha256(path.read_bytes()).hexdigest()
                       for path in [image, dtb, *modules, *metadata]}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path, nargs="?")
    parser.add_argument("--image", type=Path, help="retained arm64 Image to inspect")
    parser.add_argument("--vermagic-only", action="store_true", help="infer full vermagic from embedded config")
    args = parser.parse_args()
    if args.image is not None:
        if args.kernel is not None or not args.vermagic_only:
            parser.error("use --image IMAGE --vermagic-only without a kernel path")
    elif args.kernel is None or args.vermagic_only:
        parser.error("supply a kernel path, or --image IMAGE --vermagic-only")
    try:
        if args.image is not None:
            print(image_vermagic(args.image.read_bytes()))
        else:
            print(json.dumps(validate(args.kernel.resolve()), indent=2))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"A733 build validation failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
