#!/usr/bin/env python3
"""Install the A733 clock drivers from generators/data/ into drivers/."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "generators/data"
OUTPUT = ROOT / "drivers/clk/sunxi-ng"

SERIES = "Imported from the upstream A733 CCU v2 series: "
DOMAINS = {
    "main": (DATA / "upstream/ccu-sun60i-a733.c", SERIES + "ccu-sun60i-a733.c"),
    "r": (DATA / "upstream/ccu-sun60i-a733-r.c", SERIES + "ccu-sun60i-a733-r.c"),
    # the CPU PLL driver is not in the imported series; its source is kept here
    "cpupll": (DATA / "ccu-sun60i-a733-cpupll.c",
               "Source: generators/data/ccu-sun60i-a733-cpupll.c"),
}


def render(domain):
    """Return the source with a banner after its license line."""
    path, origin = DOMAINS[domain]
    license_line, rest = path.read_text().split("\n", 1)
    return (f"{license_line}\n/*\n * GENERATED FILE - DO NOT EDIT MANUALLY\n"
            f" * {origin}\n */\n{rest}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--domain", choices=DOMAINS, action="append",
                        help="only this driver (default: all)")
    parser.add_argument("--check", action="store_true",
                        help="only report the drivers that are out of date")
    args = parser.parse_args()

    stale = False
    for domain in args.domain or DOMAINS:
        output = OUTPUT / DOMAINS[domain][0].name
        text = render(domain)
        if output.read_text() == text:
            continue
        if args.check:
            print(f"{output.relative_to(ROOT)} is out of date")
            stale = True
        else:
            output.write_text(text)
            print(f"Wrote {output.relative_to(ROOT)}")

    return int(stale)


if __name__ == "__main__":
    sys.exit(main())
