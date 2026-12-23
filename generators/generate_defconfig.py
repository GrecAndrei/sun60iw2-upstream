#!/usr/bin/env python3
"""
Kernel defconfig generator for Orange Pi 4 Pro.

Generates a board-specific defconfig from a structured specification.
Avoids manual .config editing.

Usage:
    python3 generators/generate_defconfig.py > configs/sun60iw2_defconfig
"""

import sys
from pathlib import Path

# Structured specification of kernel config options
DEFCONFIG_SPEC = {
    "_metadata": {
        "board": "Orange Pi 4 Pro",
        "soc": "Allwinner A733 (sun60iw2)",
        "purpose": "A733 board integration - boot, PMIC, thermals, and Wi-Fi",
    },
    "architecture": {
        "CONFIG_ARCH_SUNXI": "y",
        "CONFIG_64BIT": "y",
        "CONFIG_ARM64": "y",
        "CONFIG_ARM64_4K_PAGES": "y",
        "CONFIG_ARM64_VA_BITS_39": "y",
    },
    "cpu": {
        "CONFIG_SMP": "y",
        "CONFIG_NR_CPUS": "8",
        "CONFIG_ARM_PSCI": "y",
        "CONFIG_CPU_FREQ": "y",
        "CONFIG_CPU_FREQ_DEFAULT_GOV_SCHEDUTIL": "y",
        "CONFIG_CPU_FREQ_GOV_PERFORMANCE": "y",
        "CONFIG_CPU_FREQ_GOV_POWERSAVE": "y",
        "CONFIG_CPU_FREQ_GOV_USERSPACE": "y",
        "CONFIG_CPU_FREQ_GOV_ONDEMAND": "y",
        "CONFIG_CPU_FREQ_GOV_CONSERVATIVE": "y",
        "CONFIG_CPU_FREQ_GOV_SCHEDUTIL": "y",
        "CONFIG_CPUFREQ_DT": "y",
        "CONFIG_CPUFREQ_DT_PLATDEV": "y",
        "CONFIG_ARM_ALLWINNER_SUN50I_CPUFREQ_NVMEM": "y",
    },
    "thermal": {
        "CONFIG_THERMAL": "y",
        "CONFIG_THERMAL_OF": "y",
        "CONFIG_THERMAL_GOV_STEP_WISE": "y",
        "CONFIG_CPU_THERMAL": "y",
        "CONFIG_SUN8I_THERMAL": "y",
        "CONFIG_NVMEM": "y",
        "CONFIG_NVMEM_SUNXI_SID": "y",
    },
    "userspace": {
        "CONFIG_CGROUPS": "y",
        "CONFIG_CGROUP_BPF": "y",
        "CONFIG_BPF_SYSCALL": "y",
        "CONFIG_FHANDLE": "y",
        "CONFIG_BINFMT_ELF": "y",
        "CONFIG_BINFMT_SCRIPT": "y",
    },
    "serial": {
        "CONFIG_SERIAL_8250": "y",
        "CONFIG_SERIAL_8250_CONSOLE": "y",
        "CONFIG_SERIAL_8250_NR_UARTS": "8",
        "CONFIG_SERIAL_8250_RUNTIME_UARTS": "8",
        "CONFIG_SERIAL_8250_DW": "y",
        "CONFIG_SERIAL_OF_PLATFORM": "y",
        "CONFIG_SERIAL_DEV_BUS": "y",
        "CONFIG_SERIAL_DEV_CTRL_TTYPORT": "y",
    },
    "clocks": {
        "CONFIG_COMMON_CLK": "y",
        "CONFIG_CLK_SUNXI": "y",
        "CONFIG_CLK_SUNXI_CLOCKS": "y",
        "CONFIG_CLK_SUNXI_PRCM": "y",
        "CONFIG_SUNXI_CCU": "y",
        "CONFIG_SUN50I_A64_CCU": "y",
        "CONFIG_SUN50I_H6_CCU": "y",
        "CONFIG_SUN50I_H616_CCU": "y",
        "CONFIG_SUN55I_A523_CCU": "y",
        "CONFIG_SUN60I_A733_CCU": "y",  # Our new driver
    },
    "pinctrl": {
        "CONFIG_PINCTRL": "y",
        "CONFIG_PINCTRL_SUNXI": "y",
        "CONFIG_PINCTRL_SUN50I_A64": "y",
        "CONFIG_PINCTRL_SUN50I_H6": "y",
        "CONFIG_PINCTRL_SUN50I_H616": "y",
        "CONFIG_PINCTRL_SUN55I_A523": "y",
        "CONFIG_PINCTRL_SUN55I_A523_R": "y",
        "CONFIG_PINCTRL_SUN60I_A733": "y",  # Our new driver
    },
    "mmc": {
        "CONFIG_MMC": "y",
        "CONFIG_MMC_BLOCK": "y",
        "CONFIG_MMC_SUNXI": "y",
        "CONFIG_PWRSEQ_SIMPLE": "y",
        "CONFIG_REGULATOR": "y",
        "CONFIG_REGULATOR_FIXED_VOLTAGE": "y",
    },
    "i2c_pmic": {
        "CONFIG_I2C": "y",
        "CONFIG_I2C_CHARDEV": "y",
        "CONFIG_I2C_MV64XXX": "y",
        "CONFIG_MFD_AXP20X": "y",
        "CONFIG_MFD_AXP20X_I2C": "y",
        "CONFIG_REGULATOR_AXP20X": "y",
    },
    "rtc_leds": {
        "CONFIG_RTC_CLASS": "y",
        "CONFIG_RTC_HCTOSYS": "y",
        "CONFIG_RTC_DRV_HYM8563": "y",
        # SoC RTC; its probe also registers the RTC clock controller.
        "CONFIG_RTC_DRV_SUN6I": "y",
        "CONFIG_NEW_LEDS": "y",
        "CONFIG_LEDS_CLASS": "y",
        "CONFIG_LEDS_GPIO": "y",
        "CONFIG_LEDS_TRIGGERS": "y",
        "CONFIG_LEDS_TRIGGER_TIMER": "y",
        "CONFIG_LEDS_TRIGGER_ONESHOT": "y",
        "CONFIG_LEDS_TRIGGER_HEARTBEAT": "y",
        "CONFIG_LEDS_TRIGGER_CPU": "y",
        "CONFIG_LEDS_TRIGGER_ACTIVITY": "y",
        "CONFIG_LEDS_TRIGGER_DEFAULT_ON": "y",
        "CONFIG_LEDS_TRIGGER_NETDEV": "y",
        "CONFIG_LEDS_TRIGGER_PANIC": "y",
    },
    "spi_mtd": {
        "CONFIG_SPI": "y",
        "CONFIG_SPI_MASTER": "y",
        "CONFIG_SPI_MEM": "y",
        "CONFIG_SPI_SUN6I": "m",
        "CONFIG_MTD": "m",
        "CONFIG_MTD_SPI_NOR": "m",
    },
    "bluetooth": {
        "CONFIG_BT": "m",
        "CONFIG_BT_BREDR": "y",
        "CONFIG_BT_LE": "y",
        "CONFIG_BT_HCI_AIC8800": "m",
    },
    "remoteproc_mailbox": {
        "CONFIG_MAILBOX": "y",
        "CONFIG_SUN60I_MSGBOX": "m",
        "CONFIG_REMOTEPROC": "y",
        "CONFIG_REMOTEPROC_CDEV": "y",
        "CONFIG_SUN60I_E902_RPROC": "m",
        "CONFIG_RPMSG_VIRTIO": "m",
        "CONFIG_RPMSG_CHAR": "m",
        "CONFIG_RPMSG_CTRL": "m",
        "CONFIG_RPMSG_TTY": "m",
    },
    "watchdog": {
        "CONFIG_WATCHDOG": "y",
        "CONFIG_WATCHDOG_SYSFS": "y",
        "CONFIG_SUNXI_WATCHDOG": "y",
        # Keep nowayout disabled while validating expiry/recovery on hardware.
        "CONFIG_WATCHDOG_NOWAYOUT": "n",
    },
    "network": {
        "CONFIG_MODULES": "y",
        "CONFIG_MODULE_UNLOAD": "y",
        "CONFIG_NET": "y",
        "CONFIG_INET": "y",
        "CONFIG_IPV6": "y",
        "CONFIG_UNIX": "y",
        "CONFIG_PACKET": "y",
        "CONFIG_NETDEVICES": "y",
        "CONFIG_ETHERNET": "y",
        "CONFIG_NET_VENDOR_STMICRO": "y",
        "CONFIG_STMMAC_ETH": "m",
        "CONFIG_STMMAC_PLATFORM": "m",
        "CONFIG_DWMAC_SUN55I": "m",
        "CONFIG_PHYLIB": "m",
        "CONFIG_MOTORCOMM_PHY": "m",
        "CONFIG_WLAN": "y",
        # A module, so cfg80211 loads regulatory.db from the root filesystem
        # with the Wi-Fi driver instead of failing before root is mounted.
        "CONFIG_CFG80211": "m",
        "CONFIG_WLAN_VENDOR_AICSEMI": "y",
        "CONFIG_AIC8800_CORE": "m",
        "CONFIG_AIC8800_SDIO": "m",
    },
    "usb": {
        "CONFIG_USB": "y",
        "CONFIG_USB_SUPPORT": "y",
        "CONFIG_USB_COMMON": "y",
        "CONFIG_USB_EHCI_HCD": "y",
        "CONFIG_USB_EHCI_ROOT_HUB_TT": "y",
        "CONFIG_USB_OHCI_HCD": "y",
        # Load platform hosts/PHY only after watchdog feeding is established.
        # Core HCD selection alone does not bind the board's generic DT nodes.
        "CONFIG_USB_EHCI_HCD_PLATFORM": "m",
        "CONFIG_USB_OHCI_HCD_PLATFORM": "m",
        "CONFIG_EXTCON": "y",
        "CONFIG_PHY_SUN4I_USB": "m",
        "CONFIG_USB_HID": "y",
        "CONFIG_INPUT_EVDEV": "y",
        "CONFIG_INPUT_MISC": "y",
        "CONFIG_INPUT_UINPUT": "m",
        "CONFIG_SCSI": "y",
        "CONFIG_BLK_DEV_SD": "m",
        "CONFIG_USB_STORAGE": "m",
        # Register native xHCI before the watchdog-gated legacy hosts bind.
        "CONFIG_SUN55I_PCK600": "y",
        "CONFIG_PHY_SUN60I_A733_SERDES": "y",
        "CONFIG_PHY_SUN60I_A733_DWC3_USB2": "y",
        "CONFIG_USB_XHCI_HCD": "y",
        "CONFIG_USB_XHCI_PLATFORM": "y",
        "CONFIG_USB_DWC3": "y",
        "CONFIG_USB_DWC3_GENERIC_PLAT": "y",
        "CONFIG_USB_DWC3_OF_SIMPLE": "y",
        "CONFIG_USB_DWC3_HOST": "y",
    },
    "filesystems": {
        "CONFIG_AUTOFS_FS": "y",
        "CONFIG_EXT4_FS": "y",
        "CONFIG_VFAT_FS": "y",
        "CONFIG_TMPFS": "y",
        "CONFIG_DEVTMPFS": "y",
        "CONFIG_DEVTMPFS_MOUNT": "y",
        "CONFIG_PROC_FS": "y",
        "CONFIG_SYSFS": "y",
    },
    "debug": {
        "CONFIG_DEBUG_KERNEL": "y",
        "CONFIG_DEBUG_FS": "y",
        "CONFIG_DEBUG_LL": "y",
        "CONFIG_EARLY_PRINTK": "y",
        "CONFIG_PRINTK_TIME": "y",
        "CONFIG_DYNAMIC_DEBUG": "y",
        "CONFIG_IKCONFIG": "y",
        "CONFIG_IKCONFIG_PROC": "y",
        "CONFIG_DEVMEM": "y",  # Temporary guarded SMHC1 clock workaround.
        "CONFIG_DEBUG_INFO_DWARF_TOOLCHAIN_DEFAULT": "y",
        "CONFIG_KALLSYMS_ALL": "y",
    },
    "tracing": {
        "CONFIG_FTRACE": "y",
        "CONFIG_FUNCTION_TRACER": "y",
        "CONFIG_FUNCTION_GRAPH_TRACER": "y",
        "CONFIG_FTRACE_SYSCALLS": "y",
        "CONFIG_BOOTTIME_TRACING": "y",
        "CONFIG_HIST_TRIGGERS": "y",
        "CONFIG_KPROBES": "y",
        "CONFIG_KPROBE_EVENTS": "y",
        "CONFIG_UPROBE_EVENTS": "y",
        "CONFIG_PERF_EVENTS": "y",
    },
    "dma": {
        "CONFIG_DMADEVICES": "y",
        "CONFIG_DMA_SUN6I": "y",
    },
    "iio": {
        "CONFIG_IIO": "y",
        "CONFIG_SUN20I_GPADC": "m",
    },
    "pwm": {
        "CONFIG_PWM": "y",
        "CONFIG_PWM_SUN20I": "m",
    },
    "crypto-engine": {
        "CONFIG_CRYPTO_DEV_SUN60I_CE": "m",
        "CONFIG_CRYPTO_AES": "m",
        "CONFIG_CRYPTO_CBC": "m",
        "CONFIG_CRYPTO_CTR": "m",
        "CONFIG_CRYPTO_XTS": "m",
        "CONFIG_CRYPTO_HMAC": "m",
        "CONFIG_CRYPTO_GCM": "m",
        "CONFIG_CRYPTO_DES": "m",
        "CONFIG_CRYPTO_SM4_GENERIC": "m",
        "CONFIG_EXPERT": "y",
        "CONFIG_CRYPTO_SELFTESTS": "y",
        "CONFIG_CRYPTO_SELFTESTS_FULL": "y",
        "CONFIG_CRYPTO_USER_API_SKCIPHER": "m",
        "CONFIG_CRYPTO_MD5": "m",
        "CONFIG_CRYPTO_SHA1": "m",
        "CONFIG_CRYPTO_SHA256": "m",
        "CONFIG_CRYPTO_SHA512": "m",
        "CONFIG_HW_RANDOM": "m",
    },
    "hwspinlock": {
        "CONFIG_HWSPINLOCK": "y",
        "CONFIG_HWSPINLOCK_SUN6I": "m",
    },
    "audio": {
        "CONFIG_SOUND": "y",
        "CONFIG_SND": "m",
        "CONFIG_SND_SOC": "m",
        "CONFIG_SND_SUN4I_I2S": "m",
        # TWI7 codec reads chip ID 0x83/0x89 at 0xfd/0xfe: ES8389.
        "CONFIG_SND_SOC_ES8389": "m",
        "CONFIG_SND_SIMPLE_CARD": "m",
        "CONFIG_SND_SIMPLE_CARD_UTILS": "m",
    },
    "gpu": {
        "CONFIG_DRM": "m",
        "CONFIG_DRM_EXEC": "m",
        "CONFIG_DRM_GPUVM": "m",
        "CONFIG_DRM_GEM_SHMEM_HELPER": "m",
        "CONFIG_DRM_SCHED": "m",
        "CONFIG_DRM_BRIDGE": "y",
        "CONFIG_DRM_PANEL_BRIDGE": "y",
        "CONFIG_DRM_POWERVR": "m",
        "CONFIG_DRM_PANEL": "y",
        "CONFIG_DRM_PANEL_ORIENTATION_QUIRKS": "m",
        # HDMI output through the display engine, with a text console on it.
        "CONFIG_DRM_FBDEV_EMULATION": "y",
        "CONFIG_FRAMEBUFFER_CONSOLE": "y",
        "CONFIG_DRM_SUN4I": "m",
        "CONFIG_DRM_SUN6I_DSI": "n",
        "CONFIG_DRM_SUN8I_DW_HDMI": "m",
        "CONFIG_DRM_DW_HDMI_I2S_AUDIO": "m",
        "CONFIG_DRM_SUN8I_MIXER": "m",
        "CONFIG_SUN60I_A733_TCON_TOP": "m",
    },
    "video_decoder": {
        "CONFIG_STAGING": "y",
        "CONFIG_STAGING_MEDIA": "y",
        "CONFIG_MEDIA_SUPPORT": "m",
        "CONFIG_MEDIA_SUPPORT_FILTER": "y",
        "CONFIG_MEDIA_PLATFORM_SUPPORT": "y",
        "CONFIG_V4L_MEM2MEM_DRIVERS": "y",
        "CONFIG_VIDEO_SUNXI": "y",
        "CONFIG_VIDEO_SUNXI_CEDRUS": "m",
        "CONFIG_SRAM": "y",
        "CONFIG_CMA": "y",
        "CONFIG_DMA_CMA": "y",
        "CONFIG_CMA_SIZE_MBYTES": "512",
    },
    "cpu_performance": {
        "CONFIG_NO_HZ_IDLE": "y",
        "CONFIG_UCLAMP_TASK": "y",
        "CONFIG_HIGH_RES_TIMERS": "y",
        "CONFIG_ENERGY_MODEL": "y",
        "CONFIG_TRANSPARENT_HUGEPAGE": "y",
        "CONFIG_TRANSPARENT_HUGEPAGE_MADVISE": "y",
        "CONFIG_LRU_GEN": "y",
        "CONFIG_LRU_GEN_ENABLED": "y",
        "CONFIG_ZRAM": "m",
        "CONFIG_ZRAM_BACKEND_LZ4": "y",
        "CONFIG_ZRAM_BACKEND_ZSTD": "y",
        "CONFIG_ARM_PMUV3": "y",
        "CONFIG_CRYPTO_AES_ARM64_CE_BLK": "m",
        "CONFIG_CRYPTO_AES_ARM64_CE_CCM": "m",
        "CONFIG_CRYPTO_GHASH_ARM64_CE": "m",
    },
    "virtualization": {
        "CONFIG_VIRTUALIZATION": "y",
        "CONFIG_KVM": "y",
        "CONFIG_TUN": "m",
        "CONFIG_VHOST_NET": "m",
        "CONFIG_MACVLAN": "m",
        "CONFIG_MACVTAP": "m",
    },
}

# Sections written in the order given above, under these headings.
ORDERED_SECTIONS = {
    "video_decoder": "VIDEO DECODER",
    "cpu_performance": "CPU PERFORMANCE",
    "virtualization": "VIRTUALIZATION: needs a BL31 that starts the next stage at EL2",
}


def generate_defconfig(spec):
    """Generate defconfig text from specification."""
    lines = []

    lines.append("# Automatically generated defconfig")
    lines.append(f"# Board: {spec['_metadata']['board']}")
    lines.append(f"# SoC: {spec['_metadata']['soc']}")
    lines.append(f"# Purpose: {spec['_metadata']['purpose']}")
    lines.append("")

    for category, options in spec.items():
        if category.startswith("_"):
            continue

        ordered = category in ORDERED_SECTIONS
        lines.append(f"# {ORDERED_SECTIONS.get(category, category.upper())}")
        for key, value in options.items() if ordered else sorted(options.items()):
            lines.append(f"{key}={value}")
        lines.append("")

    return "\n".join(lines)


def generate_minimal_defconfig():
    """Generate absolute minimal defconfig for UART bringup only."""

    minimal = """# Minimal defconfig for Orange Pi 4 Pro UART bringup
# This is the smallest config that can boot to a shell prompt

CONFIG_ARCH_SUNXI=y
CONFIG_64BIT=y
CONFIG_ARM64=y

# CPU
CONFIG_SMP=y
CONFIG_NR_CPUS=8
CONFIG_ARM_PSCI=y

# Serial - CRITICAL for bringup
CONFIG_SERIAL_8250=y
CONFIG_SERIAL_8250_CONSOLE=y
CONFIG_SERIAL_8250_DW=y
CONFIG_SERIAL_OF_PLATFORM=y

# Clocks
CONFIG_COMMON_CLK=y
CONFIG_SUNXI_CCU=y
CONFIG_SUN60I_A733_CCU=y

# Pinctrl
CONFIG_PINCTRL=y
CONFIG_PINCTRL_SUNXI=y
CONFIG_PINCTRL_SUN60I_A733=y

# Timer
CONFIG_TIMER_OF=y

# Basic kernel features
CONFIG_BLOCK=y
CONFIG_BLK_DEV=y
CONFIG_BLK_DEV_INITRD=y
CONFIG_RD_GZIP=y

# Filesystems for initrd
CONFIG_PROC_FS=y
CONFIG_SYSFS=y
CONFIG_TMPFS=y
CONFIG_DEVTMPFS=y
CONFIG_DEVTMPFS_MOUNT=y

# Debug
CONFIG_PRINTK=y
CONFIG_EARLY_PRINTK=y
CONFIG_DEBUG_LL=y
CONFIG_PRINTK_TIME=y
"""
    return minimal


if __name__ == "__main__":
    out_dir = Path(__file__).parent.parent / "configs"
    out_dir.mkdir(exist_ok=True)

    # Generate full defconfig
    with open(out_dir / "sun60iw2_defconfig", "w") as f:
        f.write(generate_defconfig(DEFCONFIG_SPEC))

    # Generate minimal defconfig
    with open(out_dir / "sun60iw2_minimal_defconfig", "w") as f:
        f.write(generate_minimal_defconfig())

    print(f"Defconfigs written to {out_dir}/")
    print(f"  {out_dir}/sun60iw2_defconfig          - Full featured")
    print(f"  {out_dir}/sun60iw2_minimal_defconfig  - UART bringup only")
