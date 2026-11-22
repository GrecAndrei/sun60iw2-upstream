#!/usr/bin/env python3
"""
Thermal sensor chip descriptor generator for sun8i_thermal.c

Reads generators/data/thermal-main.json and emits a patched
sun8i_thermal.c with the new chip definitions merged in.

Usage (from the source repository):
    python3 generators/generate_thermal.py

The default input is a pinned upstream template so generation does not depend
on mutable workspace kernel trees. Existing A733 blocks are detected and not
inserted again, allowing the generator to consume newer upstream templates
that already contain some or all of the support.
"""

import argparse
import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
UPSTREAM_TEMPLATE = ROOT / "generators/data/upstream/sun8i_thermal.c"


def generate_calc_temp(chip):
    ct = chip["calc_temp"]
    name = chip["name"]
    prefix = name.upper()

    if ct["type"] == "piecewise":
        return f"""\
#define {prefix}_SENSOR_DATA_CODE\t({ct["threshold_reg"]})
#define {prefix}_OFFSET_BELOW\t({ct["below"]["offset"]})
#define {prefix}_SCALE_BELOW\t({ct["below"]["scale"]})
#define {prefix}_OFFSET_ABOVE\t({ct["above"]["offset"]})
#define {prefix}_SCALE_ABOVE\t({ct["above"]["scale"]})

static int {name}_calc_temp(struct ths_device *tmdev,
\t\t\t       int id, int reg)
{{
\tif (reg > {prefix}_SENSOR_DATA_CODE)
\t\treturn (reg + {prefix}_OFFSET_BELOW) * {prefix}_SCALE_BELOW;
\telse
\t\treturn (reg + {prefix}_OFFSET_ABOVE) * {prefix}_SCALE_ABOVE;
}}
"""
    raise ValueError(f"Unknown calc_temp type: {ct['type']}")


def generate_calibrate(chip):
    cal = chip["calibrate"]
    name = chip["name"]
    prefix = name.upper()

    if cal["type"] == "custom":
        sensor_cases = "\n".join(
            f"\t\tcase {s['id']}:\n\t\t\tsensor_reg = {s['reg_extract']};\n\t\t\tbreak;"
            for s in cal["sensors"]
        )
        return f"""\
static int {name}_ths_calibrate(struct ths_device *tmdev,
\t\t\t\t u16 *caldata, int callen)
{{
\tstruct device *dev = tmdev->dev;
\tu32 ths_cal[{cal["efuse_words"]}];
\tint i, ft_temp, ret;

\tif (callen < {cal["efuse_size"]} || !caldata[0])
\t\treturn -EINVAL;

\tths_cal[0] = caldata[0] | ((u32)caldata[1] << 16);
\tths_cal[1] = caldata[2] | ((u32)caldata[3] << 16);
\tths_cal[2] = caldata[4] | ((u32)caldata[5] << 16);

\tft_temp = ths_cal[0] & FT_TEMP_MASK;
\tif (!ft_temp)
\t\treturn -EINVAL;

\tfor (i = 0; i < tmdev->chip->sensor_num; i++) {{
\t\tint sensor_reg, sensor_temp, cdata, offset;

\t\tswitch (i) {{
{sensor_cases}
\t\tdefault:
\t\t\tcontinue;
\t\t}}

\t\tsensor_temp = {name}_calc_temp(tmdev, i, sensor_reg);

\t\tcdata = CALIBRATE_DEFAULT -
\t\t\t((ft_temp * 100 - sensor_temp) / {cal["scale_divisor"]});
\t\tif (cdata & ~TEMP_CALIB_MASK) {{
\t\t\tdev_err(dev, \"sensor%d calibration is out of range\\n\", i);
\t\t\treturn -ERANGE;
\t\t}}

\t\toffset = (i % 2) * 16;
\t\tret = regmap_update_bits(tmdev->regmap,
\t\t\t\t\t SUN50I_H6_THS_TEMP_CALIB + (i / 2 * 4),
\t\t\t\t\t TEMP_CALIB_MASK << offset,
\t\t\t\t\t cdata << offset);
\t\tif (ret)
\t\t\treturn ret;
\t}}

\treturn 0;
}}
"""
    raise ValueError(f"Unknown calibrate type: {cal['type']}")


def generate_init(chip):
    init = chip["init"]
    name = chip["name"]

    if init["type"] == "h6_style":
        return f"""\
static int {name}_thermal_init(struct ths_device *tmdev)
{{
\tint val;

\tregmap_write(tmdev->regmap, SUN50I_THS_CTRL0,
\t\t     SUN50I_THS_CTRL0_T_ACQ({init["acq"]}) |
\t\t     SUN50I_THS_CTRL0_T_SAMPLE_PER({init["sample_per"]}));
\tregmap_write(tmdev->regmap, SUN50I_H6_THS_MFC,
\t\t     SUN50I_THS_FILTER_EN |
\t\t     SUN50I_THS_FILTER_TYPE({init["filter_type"]}));
\tregmap_write(tmdev->regmap, SUN50I_H6_THS_PC,
\t\t     SUN50I_H6_THS_PC_TEMP_PERIOD({init["pc_period"]}));
\tval = {init["enable_sensors"]};
\tregmap_write(tmdev->regmap, SUN50I_H6_THS_ENABLE, val);
\tval = {init["dic_sensors"]};
\tregmap_write(tmdev->regmap, SUN50I_H6_THS_DIC, val);

\treturn 0;
}}
"""
    raise ValueError(f"Unknown init type: {init['type']}")


def generate_chip_struct(chip):
    name = chip["name"]
    return f"""\
static const struct ths_thermal_chip {name}_ths = {{
\t.sensor_num = {chip["sensor_num"]},
\t.has_bus_clk_reset = {"true" if chip["has_bus_clk_reset"] else "false"},
\t.has_mod_clk = {"true" if chip["has_mod_clk"] else "false"},
\t.calibration_required = {"true" if chip.get("calibration_required") else "false"},
\t.ft_deviation = {chip["ft_deviation"]},
\t.temp_data_base = {chip["temp_data_base"]},
\t.calibrate = {name}_ths_calibrate,
\t.init = {name}_thermal_init,
\t.irq_ack = {chip["irq_ack"]},
\t.calc_temp = {name}_calc_temp,
}};
"""


def generate_of_match_entry(chip):
    return f'\t{{ .compatible = "{chip["compatible"]}", .data = &{chip["name"]}_ths }},'


def patch_driver(orig_text, chips):
    text = orig_text

    # 1. Increase MAX_SENSOR_NUM if needed
    max_needed = max(c["sensor_num"] for c in chips)
    current_max = int(re.search(r"#define MAX_SENSOR_NUM\s+(\d+)", text).group(1))
    if max_needed > current_max:
        text = text.replace(
            f"#define MAX_SENSOR_NUM\t{current_max}",
            f"#define MAX_SENSOR_NUM\t{max_needed}",
        )

    # 2. Insert only calc_temp functions absent from the input.
    missing = [
        c for c in chips if f"static int {c['name']}_calc_temp(" not in text
    ]
    if missing:
        calc_temp_code = "\n".join(generate_calc_temp(c) for c in missing)
        match = re.search(r"(static int sun8i_ths_calc_temp\()", text)
        if not match:
            raise ValueError("cannot locate calc_temp insertion point")
        pos = match.start()
        text = text[:pos] + calc_temp_code + "\n" + text[pos:]

    # 3. Insert only calibration functions absent from the input.
    missing = [
        c for c in chips if f"static int {c['name']}_ths_calibrate(" not in text
    ]
    if missing:
        calibrate_code = "\n".join(generate_calibrate(c) for c in missing)
        match = re.search(r"(static int sun8i_h3_ths_calibrate\()", text)
        if not match:
            raise ValueError("cannot locate calibration insertion point")
        pos = match.start()
        text = text[:pos] + calibrate_code + "\n" + text[pos:]

    # 4. Insert only initialization functions absent from the input.
    missing = [
        c for c in chips if f"static int {c['name']}_thermal_init(" not in text
    ]
    if missing:
        init_code = "\n".join(generate_init(c) for c in missing)
        match = re.search(r"(static int sun8i_h3_thermal_init\()", text)
        if not match:
            raise ValueError("cannot locate initialization insertion point")
        pos = match.start()
        text = text[:pos] + init_code + "\n" + text[pos:]

    # 5. Insert only chip descriptors absent from the input.
    missing = [
        c
        for c in chips
        if f"static const struct ths_thermal_chip {c['name']}_ths =" not in text
    ]
    if missing:
        chip_code = "\n".join(generate_chip_struct(c) for c in missing)
        match = re.search(r"(static const struct ths_thermal_chip sun8i_a83t_ths =)", text)
        if not match:
            raise ValueError("cannot locate chip descriptor insertion point")
        pos = match.start()
        text = text[:pos] + chip_code + "\n" + text[pos:]

    # 6. Insert only OF match entries absent from the input.
    missing = [c for c in chips if f'compatible = "{c["compatible"]}"' not in text]
    if missing:
        match_code = "\n".join(generate_of_match_entry(c) for c in missing)
        sentinel = re.search(r"(\t\{ /\* sentinel \*/ \},)", text)
        if not sentinel:
            raise ValueError("cannot locate OF match sentinel")
        pos = sentinel.start()
        text = text[:pos] + match_code + "\n" + text[pos:]

    # 7. Make interrupt optional (only patch once)
    if "platform_get_irq_optional" not in text:
        text = text.replace(
            """\tirq = platform_get_irq(pdev, 0);
\tif (irq < 0)
\t\treturn irq;""",
            """\tirq = platform_get_irq_optional(pdev, 0);
\tif (irq == -ENXIO)
\t\tirq = 0;
\telse if (irq < 0)
\t\treturn irq;""",
        )
        text = text.replace(
            """\tret = devm_request_threaded_irq(dev, irq, NULL,
\t\t\t\t\tsun8i_irq_thread,
\t\t\t\t\tIRQF_ONESHOT, "ths", tmdev);
\tif (ret)
\t\treturn ret;""",
            """\tif (irq) {
\t\tret = devm_request_threaded_irq(dev, irq, NULL,
\t\t\t\t\t\tsun8i_irq_thread,
\t\t\t\t\t\tIRQF_ONESHOT, "ths", tmdev);
\t\tif (ret)
\t\t\treturn ret;
\t}""",
        )
        if "platform_get_irq_optional" not in text:
            raise ValueError("cannot make the THS interrupt optional")

    # The A733 data owns its calibration routine even when the pinned
    # template already contains an older implementation. Replace complete
    # owned blocks, then add strict error handling without changing other SoCs.
    for chip in chips:
        if not chip.get("calibration_required"):
            continue
        name = re.escape(chip["name"])
        text, count = re.subn(
            rf"static int {name}_ths_calibrate\(.*?\n\}}\n",
            lambda match: generate_calibrate(chip), text, flags=re.S,
        )
        if count != 1:
            raise ValueError("cannot replace owned calibration function")
        text, count = re.subn(
            rf"static const struct ths_thermal_chip {name}_ths = \{{.*?\n\}};\n",
            lambda match: generate_chip_struct(chip), text, flags=re.S,
        )
        if count != 1:
            raise ValueError("cannot replace owned chip descriptor")

    if "bool            calibration_required;" not in text:
        needle = "\tbool            has_bus_clk_reset;"
        if needle not in text:
            raise ValueError("cannot locate thermal chip flags")
        text = text.replace(needle, needle + "\n\tbool            calibration_required;")
    if "if (tmdev->chip->calibration_required)" not in text:
        needle = '\t\tif (PTR_ERR(calcell) == -EPROBE_DEFER)\n\t\t\treturn -EPROBE_DEFER;'
        if needle not in text:
            raise ValueError("cannot locate calibration lookup error handling")
        text = text.replace(needle, needle + '\n\t\tif (tmdev->chip->calibration_required)\n\t\t\treturn PTR_ERR(calcell);')
        needle = "\ttmdev->chip->calibrate(tmdev, caldata, callen);"
        if needle not in text:
            raise ValueError("cannot locate calibration callback")
        text = text.replace(needle,
            "\tret = tmdev->chip->calibrate(tmdev, caldata, callen);\n"
            "\tif (!tmdev->chip->calibration_required)\n\t\tret = 0;")

    return text


def main():
    parser = argparse.ArgumentParser(description="Generate thermal driver patches")
    parser.add_argument(
        "--data",
        default=ROOT / "generators/data/thermal-main.json",
        help="Path to thermal chip JSON data",
    )
    parser.add_argument(
        "--input",
        default=UPSTREAM_TEMPLATE,
        help="Path to original sun8i_thermal.c",
    )
    parser.add_argument(
        "--output",
        default=ROOT / "generators/output/sun8i_thermal.c",
        help="Path to write patched driver",
    )
    args = parser.parse_args()

    data = json.loads(Path(args.data).read_text())
    orig = Path(args.input).read_text()
    patched = patch_driver(orig, data["chips"])

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(patched)
    print(f"Patched driver written to {args.output}")


if __name__ == "__main__":
    main()
