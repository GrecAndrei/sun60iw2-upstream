# A733 CPU thermals and DVFS

Goal: real cpufreq cooling on Orange Pi 4 Pro (little A55 + big A76), not
DT scaffolding alone.

## What is in source

- SoC thermal zones and THS calibration wiring:
  `arch/arm64/boot/dts/allwinner/sun60i-a733.dtsi`
- Conservative OPP tables:
  `arch/arm64/boot/dts/allwinner/sun60i-a733-cpu-opp.dtsi`
- Board supplies and `cpu-supply`:
  `arch/arm64/boot/dts/allwinner/sun60i-a733-orangepi-4-pro-common.dtsi`
  (DCDC5 little, DCDC3 big)
- Integration `.config` must have at least:
  `CONFIG_THERMAL`, `CONFIG_THERMAL_OF`, `CONFIG_THERMAL_GOV_STEP_WISE`,
  `CONFIG_CPU_THERMAL`, `CONFIG_SUN8I_THERMAL`, `CONFIG_CPUFREQ_DT`,
  `CONFIG_CPUFREQ_DT_PLATDEV`, `CONFIG_ARM_ALLWINNER_SUN50I_CPUFREQ_NVMEM`,
  `CONFIG_NVMEM_SUNXI_SID`
- IPA (`THERMAL_GOV_POWER_ALLOCATOR`) needs `ENERGY_MODEL`; this port uses
  **step_wise**. `sustainable-power` in DT is reserved for a later IPA pass.

The OPP tables carry `opp-supported-hw` and per-grade `opp-microvolt-speedN`
cells. `sun60i_a733_efuse_xlate()` in `sun50i-cpufreq-nvmem` reads the speed
grade from the SID efuse (`0x01`-`0x08` become grades 0-7, `0x14`/`0x15`
grades 8/9; an unknown grade warns and uses grade 0, the slowest). The values
follow the vendor VF table per grade, and the OPPs available to a board depend
on its grade. The board here is grade `vf0400` (index 3), see the
[2026-12-22 7.4 record](../archive/2026-12-22-linux-7.4-default.md). Do not
add voltages for a grade without vendor evidence, and do not flatten the
table to one voltage: the driver selects the matching `speedN` cell.

Out of scope for this pass: GPU/NPU cooling devices, fan, DSU/NPU OPP,
vendor idle/skin sensors 5–7.

## Trip policy (vendor-aligned)

| Zone | Sensor | Passive | Critical | Coolers |
|---|---|---|---|---|
| `cpu-l-thermal` | THS 3 | 70 °C / 80 °C, hyst 2 °C | 110 °C | cpu0–5 |
| `cpu-b-thermal` | THS 0 | same | 110 °C | cpu6–7 |
| ddr / npu / gpu | 1 / 2 / 4 | — | 110 °C | none yet |

## Calibration and transition safety

A733 calibration is mandatory: the generated driver rejects missing/short
calibration cells, invalid factory data, out-of-range sensor trims, and failed
calibration writes. It does not silently advertise uncalibrated sensors as
validated protection. The [2026-12-28 sensor record](../archive/2026-12-28-sensor-and-dram-readout.md)
covers the five sensors on the board: all read 44-45 °C idle and up to 54 °C
under load, and sensor interrupts are counted. Sensors 0 and 3 seem to be the
other way round from the vendor device tree; the trip points are the same for
both CPU zones, so it does not change the policy.

The defconfig selects **schedutil**. The [7.4 record](../archive/2026-12-22-linux-7.4-default.md)
covers board tests on the 80 °C trip: 45 s of random frequency hopping under
verified all-core load passed (80 °C peak), and uncapped `schedutil` passed
45 s of stress-ng with samples between 80 and 85 °C. Longer soaks were not
run; no fixed frequency cap was safe without a heatsink.

## Board check after flash

```sh
/root/thermal-check.sh
# or:
# ls /sys/class/thermal/
# cat /sys/devices/system/cpu/cpufreq/policy*/scaling_available_frequencies
# for d in /sys/class/regulator/regulator.*; do
#   n=$(cat "$d/name"); case $n in *dcdc3*|*dcdc5*) echo $n $(cat $d/microvolts);; esac
# done
```

Expect two cpufreq policies, sane zone temperatures, and visible
`axp8191-dcdc3` / `axp8191-dcdc5`. Stress the CPUs and confirm
`scaling_cur_freq` steps down near the 80 °C target trip.

## Risk notes

- Declaring a DCDC rail with voltage constraints can abort the whole AXP
  regulator probe (seen with DCDC1: `get_voltage` fails under `apply_uV`).
  `reg_dcdc1` is now declared without limits so it keeps the bootloader
  voltage and feeds DC1SW1/DC1SW2; do not add min/max to it. CPU rails use
  existing AXP8191 linear ranges.
- CPU rails are `regulator-always-on` so `regulator_init_complete()` cannot
  drop them when the use count hits zero.
- Undervolt risk is handled by the per-grade OPP voltages: the driver picks
  the cells for the board's efuse grade and falls back to the slowest grade
  for unknown values. A grade without vendor data must not get invented
  voltages.
