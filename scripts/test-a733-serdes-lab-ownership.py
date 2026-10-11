#!/usr/bin/env python3
"""Offline execution of real lab-provider C callbacks with mocked kernel primitives.

No board access/MMIO, kernel loading, electrical validation or full CCF execution.
Only use trusted laboratory source: the host compiler executes the test binary.
"""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile

DATA = Path(__file__).resolve().parent / 'tests/a733-serdes'
HEADERS = ('clk.h', 'clk-provider.h', 'io.h', 'module.h', 'of.h',
           'platform_device.h', 'pm.h', 'regulator/consumer.h', 'reset.h', 'slab.h')


def run_source(source, hardened, compiler, strict_probe=False):
    source = source.resolve(strict=True)
    if any(char in str(source) for char in ('"', '\\', '\n', '\r')):
        raise ValueError('source path cannot be encoded safely in a C include')
    print('SOURCE', 'hardened' if hardened else 'baseline', source,
          hashlib.sha256(source.read_bytes()).hexdigest(), flush=True)
    with tempfile.TemporaryDirectory(prefix='a733-serdes-host-test-') as temporary:
        work = Path(temporary)
        for relative in HEADERS:
            header = work / 'include/linux' / relative
            header.parent.mkdir(parents=True, exist_ok=True)
            header.write_text('#include "kernel-shim.h"\n')
        binary = work / 'ownership-test'
        args = [compiler, '-std=gnu11', '-g', '-O1', '-Wall', '-Wextra', '-Werror',
                '-Wno-unused-function', '-Wno-unused-parameter', '-Wno-unused-variable',
                '-fsanitize=address,undefined', '-fno-omit-frame-pointer',
                '-I', str(DATA), '-I', str(work / 'include'),
                f'-DA733_DRIVER_SOURCE="{source}"']
        if hardened:
            args.append('-DA733_HARDENED')
        if strict_probe:
            args.append('-DA733_STRICT_PROBE')
        args += [str(DATA / 'ownership-c-test.c'), '-o', str(binary)]
        subprocess.run(args, check=True)
        subprocess.run([str(binary)], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, help='trusted original laboratory source')
    parser.add_argument('--hardened', type=Path, help='trusted fail-closed laboratory source')
    parser.add_argument('--cc', default='cc')
    parser.add_argument('--strict-probe', action='store_true',
                        help='hardened source uses named embedded AHB/MBUS clocks')
    args = parser.parse_args()
    if args.baseline is None and args.hardened is None:
        parser.error('supply at least one explicit source path')
    if args.strict_probe and args.hardened is None:
        parser.error('--strict-probe requires --hardened')
    subprocess.run([args.cc, '--version'], check=True)
    if args.baseline is not None:
        run_source(args.baseline, False, args.cc)
    if args.hardened is not None:
        run_source(args.hardened, True, args.cc, args.strict_probe)
    print('PASS offline real-C mocked ownership tests; not hardware validation')


if __name__ == '__main__':
    main()
