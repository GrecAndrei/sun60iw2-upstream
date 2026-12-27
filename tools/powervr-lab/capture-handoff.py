#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect one A733 lab handoff; never change power policy or probe the GPU."""
import argparse
import hashlib
import json
import mmap
import os
import struct
import subprocess
import sys
from pathlib import Path

DT = Path('/sys/firmware/devicetree/base')
GPU = DT / 'soc/gpu@1800000'
PCK = Path('/sys/bus/platform/devices/7060000.power-controller')
CLK = Path('/sys/kernel/debug/clk')
BOOT = Path('/proc/sys/kernel/random/boot_id')
UUID = '6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf'
RELEASE = '7.2.9-a733-pvr-trial+'
NOTES_SHA256 = ('e6cbbb842b80ce64a022eff7fb846ea2990d8deed1984'
                '7975a55ea85e01d4af')


def need(ok, message):
    if not ok:
        raise ValueError(message)


def text(path):
    return path.read_text().strip()


def dtstrings(path):
    raw = path.read_bytes()
    need(raw.endswith(b'\0'), f'malformed DT property: {path}')
    return [s.decode('ascii') for s in raw[:-1].split(b'\0')]


def kernel_notes(path):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    need(digest == NOTES_SHA256,
         'running kernel notes differ from sealed trial')
    return digest


def identity():
    uname = os.uname()
    need(uname.machine == 'aarch64' and uname.release == RELEASE,
         'not the sealed arm64 trial release')
    notes = kernel_notes(Path('/sys/kernel/notes'))
    uuid = subprocess.check_output(
        ['findmnt', '-nro', 'UUID', '/'], text=True, timeout=5).strip()
    need(uuid == UUID, 'wrong root UUID')
    cmdline = text(Path('/proc/cmdline')).split()
    need('a733.ota_trial=1' in cmdline, 'not a guarded OTA trial boot')
    need('xunlong,orangepi-4-pro' in dtstrings(DT / 'compatible'),
         'wrong board')
    need(dtstrings(GPU / 'compatible') == ['allwinner,sun60i-a733-gpu'],
         'wrong GPU node')
    status = dtstrings(GPU / 'status')
    need(status in (['okay'], ['disabled']), 'unrecognized lab GPU status')
    gpu_bound = Path('/sys/bus/platform/devices/1800000.gpu/driver')
    need(not Path('/sys/module/powervr').exists() and not gpu_bound.exists(),
         'GPU already loaded/bound')
    wdog = text(Path('/sys/class/watchdog/watchdog0/state'))
    need(wdog == 'active', 'watchdog is not active')
    need((PCK / 'driver').resolve(strict=True).name == 'sunxi-pck-600',
         'PCK owner not bound')
    need(dtstrings(PCK / 'of_node/compatible')
         == ['allwinner,sun60i-a733-pck-600'], 'wrong PCK variant')
    # Device-tree reg values are big-endian: address, then size.
    need((PCK / 'of_node/reg').read_bytes()
         == struct.pack('>II', 0x07060000, 0xb000),
         'unexpected PCK aperture')
    count = int(text(CLK / 'bus-r-ppu/clk_enable_count'))
    need(count > 0, 'no enabled PCK bus clock vote')
    return {'release': RELEASE,
            'root_uuid': uuid,
            'boot_id': text(BOOT),
            'dt_status': status[0],
            'pck_bus_votes': count,
            'kernel_notes_sha256': notes}


def clocks():
    keys = ('clk_rate', 'clk_enable_count', 'clk_prepare_count')
    out = {}
    for name in ('gpu0', 'bus-gpu0', 'ahb-gpu0', 'mbus-gpu0', 'bus-r-ppu'):
        node = CLK / name
        out[name] = {k: int(text(node / k)) for k in keys}
        out[name]['parent'] = text(node / 'clk_parent')
    return out


def one_value(items, name, attr, data):
    matches = [p for p in items if text(p / attr) == name]
    need(len(matches) == 1, f'missing or ambiguous {name}')
    return int(text(matches[0] / data))


def pck_words():
    need(mmap.PAGESIZE == 4096, 'unqualified page size')
    fd = os.open('/dev/mem', os.O_RDONLY | os.O_SYNC | os.O_CLOEXEC)
    try:
        with mmap.mmap(fd, 0x2000, flags=mmap.MAP_SHARED,
                       prot=mmap.PROT_READ, offset=0x07065000) as region:
            out = {}
            # Two banks, 4 KiB apart: PCK banks 5 and 6 (README.md).
            for name, offset in [('top', 0), ('core', 0x1000)]:
                out[name] = {
                    reg: struct.unpack_from('<I', region,
                                            offset + delta)[0]
                    for reg, delta in [('pwpr', 0), ('pwsr', 8)]
                }
            return out
    finally:
        os.close(fd)


def collect(read_pck):
    before = identity()
    c = clocks()
    uv = one_value(Path('/sys/class/regulator').glob('regulator.*'),
                   'axp8191-dcdc4', 'name', 'microvolts')
    temp = one_value(Path('/sys/class/thermal').glob('thermal_zone*'),
                     'gpu-thermal', 'type', 'temp')
    words = None
    if read_pck:
        need(identity() == before, 'preconditions changed before sampling')
        words = pck_words()
    after = identity()
    need(before == after, 'preconditions changed during capture')
    reasons = []
    if words is None:
        reasons.append('no hardware PCK readback')
    # Low nibble 8 means ON in the policy and status registers (2026-11-24 record).
    elif (words['core']['pwsr'] & 15) != 8 or \
            (words['core']['pwpr'] & 15) != 8:
        reasons.append('GPU_CORE policy/status not both ON')
    # Passive bounds: 400 or 600 MHz, and 0.80 to 0.96 V on DCDC4.
    if c['gpu0']['clk_rate'] not in (400000000, 600000000) \
            or not 800000 <= uv <= 960000:
        reasons.append('rate/rail outside passive trial bounds')
    return {**before, 'clocks': c, 'dcdc4_uV': uv, 'gpu_temp_mC': temp,
            'pck': words, 'reasons': reasons,
            'result': 'HOLD' if reasons else 'OBSERVED_ONLY'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--read-pck', action='store_true',
                        help='read ONLY PCK banks 5 and 6, after identity, '
                             'clock-owner and watchdog checks')
    args = parser.parse_args()
    try:
        row = collect(args.read_pck)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        row = {'result': 'HOLD', 'reasons': [str(exc)]}
    print(json.dumps(row, sort_keys=True))
    return 2 if row['result'] == 'HOLD' else 0


if __name__ == '__main__':
    sys.exit(main())
