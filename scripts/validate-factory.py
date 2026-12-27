#!/usr/bin/env python3
"""Check that the generated files are current and fit the device trees.

Prints a JSON report, which refresh-documentation.py reads.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from generators import generate_ccu, generate_defconfig  # noqa: E402

DTS = ROOT / "arch/arm64/boot/dts/allwinner"
BINDINGS = ROOT / "include/dt-bindings"

# Without these the board does not boot, or loses its cooling or its network
REQUIRED_OPTIONS = """
    BINFMT_ELF=y BINFMT_SCRIPT=y CGROUPS=y DEVMEM=y FHANDLE=y IKCONFIG=y
    IKCONFIG_PROC=y MODULE_UNLOAD=y
    CPUFREQ_DT=y CPUFREQ_DT_PLATDEV=y CPU_FREQ_DEFAULT_GOV_SCHEDUTIL=y
    CPU_THERMAL=y SUN8I_THERMAL=y THERMAL=y THERMAL_GOV_STEP_WISE=y THERMAL_OF=y
    I2C=y I2C_MV64XXX=y MFD_AXP20X=y MFD_AXP20X_I2C=y NVMEM=y NVMEM_SUNXI_SID=y
    REGULATOR_AXP20X=y
    INET=y IPV6=y PACKET=y UNIX=y
    AIC8800_CORE=m AIC8800_SDIO=m CFG80211=m WLAN=y WLAN_VENDOR_AICSEMI=y
""".split()

checks = []


def check(name, problems):
    """Record a check. It passes if there are no problems."""
    problems = sorted(problems)
    checks.append({"name": name, "pass": not problems,
                   "detail": ", ".join(problems)})


def defines(header, prefix):
    text = (BINDINGS / header).read_text()
    return set(re.findall(rf"^#define\s+({prefix}_\w+)\s+\d+", text, re.M))


def table_entries(source, prefix):
    return set(re.findall(rf"\[({prefix}_\w+)\]\s*=", source))


def clock_names(source):
    """Names that a clock driver registers."""
    return set(re.findall(r'(?:_clk,|CLK_HW_INIT\w*\()\s*"([^"]+)"', source))


def strings(prop, node):
    match = re.search(rf"\b{prop} = ([^;]+);", node)
    return set(re.findall(r'"([^"]+)"', match[1])) if match else set()


def check_generated():
    for domain, (path, _) in generate_ccu.DOMAINS.items():
        current = (generate_ccu.OUTPUT / path.name).read_text()
        check(f"{path.name} is current",
              [] if current == generate_ccu.render(domain) else ["run generate_ccu.py"])

    defconfig = (ROOT / "configs/sun60iw2_defconfig").read_text()
    fresh = generate_defconfig.generate_defconfig(generate_defconfig.DEFCONFIG_SPEC)
    check("defconfig is current",
          [] if defconfig == fresh else ["run generate_defconfig.py"])
    check("defconfig has the options the board needs",
          {f"CONFIG_{option}" for option in REQUIRED_OPTIONS} - set(defconfig.splitlines()))


def check_clocks():
    drivers = {domain: (generate_ccu.OUTPUT / path.name).read_text()
               for domain, (path, _) in generate_ccu.DOMAINS.items()}
    main = drivers["main"]
    soc = (DTS / "sun60i-a733.dtsi").read_text()
    trees = "".join(path.read_text() for path in DTS.glob("sun60i-a733*.dts*"))

    # The drivers have what the binding headers promise and the trees use
    for domain, label, header, resets in (
            ("main", "ccu", "sun60i-a733-ccu.h", True),
            ("r", "r_ccu", "sun60i-a733-r-ccu.h", True),
            ("cpupll", "cpupll_ccu", "sun60i-a733-cpupll-ccu.h", False)):
        clocks = table_entries(drivers[domain], "CLK")
        ids = defines(f"clock/{header}", "CLK")
        # a *_NUMBER define is the count of clocks, not a clock (see the cpupll header)
        check(f"{domain}: all clock IDs have a clock",
              {i for i in ids if not i.endswith("_NUMBER")} - clocks)
        check(f"{domain}: all clocks in the device trees exist",
              set(re.findall(rf"&{label}\s+(CLK_\w+)", trees)) - clocks)
        if resets:
            check(f"{domain}: reset IDs and resets match",
                  defines(f"reset/{header}", "RST") ^ table_entries(drivers[domain], "RST"))

    # Inputs that a driver looks up by name have to be in its node
    for domain, label in (("main", "ccu"), ("cpupll", "cpupll_ccu")):
        node = re.search(rf"\b{label}: .*?\n\t\t\}};", soc, re.S)[0]
        inputs = set(re.findall(r'\.fw_name = "([^"]+)"', drivers[domain]))
        check(f"{domain}: the device tree has all inputs",
              inputs - clock_names(drivers[domain]) - strings("clock-names", node))

    provided = set().union(*map(clock_names, drivers.values()))
    fixed = set(re.findall(r'clock-output-names = "([^"]+)"', soc))
    check("fixed clocks do not take the name of another clock", fixed & provided)

    # Changing the reference divider of the PLLs would change all rates
    pll_regs = re.search(r"static const u32 pll_regs\[\] = \{(.*?)\n\};", main, re.S)
    check("main: probe leaves the PLL reference alone",
          [] if pll_regs and "PLL_REF_REG" not in pll_regs[1] else ["pll_regs"])


def main():
    check_generated()
    check_clocks()

    failed = [c for c in checks if not c["pass"]]
    print(json.dumps({"status": "FAIL" if failed else "PASS",
                      "passed": len(checks) - len(failed),
                      "failed": len(failed), "total": len(checks),
                      "checks": checks}, indent=2))
    for c in failed:
        print(f"FAILED: {c['name']}: {c['detail']}")
    if not failed:
        print(f"\nALL {len(checks)} CHECKS PASSED")

    return bool(failed)


if __name__ == "__main__":
    sys.exit(main())
