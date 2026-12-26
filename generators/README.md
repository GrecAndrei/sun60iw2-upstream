# Generators

| Script | Input | Output |
|---|---|---|
| `generate_ccu.py` | `data/ccu-sun60i-a733-cpupll.c`, `data/upstream/ccu-*.c` | `drivers/clk/sunxi-ng/ccu-sun60i-a733*.c` |
| `generate_defconfig.py` | the table in the script | `configs/sun60iw2_defconfig` |
| `generate_aic8800_upstream.py` | `templates/aic8800/`, `data/aic8800-upstream.json` | the AIC8800 driver in `drivers/`, and a copy for review in `generated/aic8800/` |

Change the input, run the script, then the checks:

```bash
python3 scripts/check-repository-layout.py
python3 scripts/validate-factory.py
python3 scripts/refresh-documentation.py
```

Commit input and output together.

`data/upstream/` holds the clock drivers of the posted A733 series. The JSON
files next to them say which version that is.

The pinctrl driver is part of Linux 7.4 and no longer generated here. Its
generator, those for the first clock drivers, and the data taken from the
vendor's sources are in the Git history up to `0e9e353`.
