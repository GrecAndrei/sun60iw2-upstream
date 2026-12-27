#!/usr/bin/env python3
"""Dump name and clk_init_data flags of every clock in the vendor sun60iw2 CCU descs.

Reads the raw arm64 Image plus System.map and resolves pointers through the
R_AARCH64_RELATIVE entries (the Image is linked with --no-apply-dynamic-relocs).
Layouts are Linux 5.15: sunxi_ccu_desc {ccu_clks, num, hw_clks, resets, num_resets},
clk_hw_onecell_data {u32 num; hws[]}, clk_hw {core, clk, init},
clk_init_data {name, ops, parent_names, parent_data, parent_hws, u8 num_parents, flags}.
"""
import json, struct, sys

img = open(sys.argv[1], "rb").read()
syms = {}
for line in open(sys.argv[2]):
    a, t, n = line.split()[:3]
    syms[n] = int(a, 16)
TEXT = syms["_text"]
rela_off, rela_size = syms["__rela_offset"], syms["__rela_size"]
ptr = {}
for i in range(rela_off, rela_off + rela_size, 24):
    r_off, r_info, r_add = struct.unpack_from("<QQq", img, i)
    if r_info & 0xffffffff == 1027:  # R_AARCH64_RELATIVE
        ptr[r_off] = r_add & 0xffffffffffffffff

# Stored pointers are not relocated in the Image, so prefer the RELA addend.
def q(va):
    v = struct.unpack_from("<Q", img, va - TEXT)[0]
    return ptr.get(va, v)

def cstr(va):
    o = va - TEXT
    return img[o:img.index(b"\0", o)].decode()

FLAGS = {0x1: "SET_RATE_GATE", 0x2: "SET_PARENT_GATE", 0x4: "SET_RATE_PARENT",
         0x8: "IGNORE_UNUSED", 0x40: "GET_RATE_NOCACHE", 0x80: "SET_RATE_NO_REPARENT",
         0x100: "GET_ACCURACY_NOCACHE", 0x200: "RECALC_NEW_RATES", 0x400: "SET_RATE_UNGATE",
         0x800: "IS_CRITICAL", 0x1000: "OPS_PARENT_ENABLE", 0x2000: "DUTY_CYCLE_PARENT"}
out = {}
for desc in ("sun60iw2_ccu_desc", "sun60iw2_r_ccu_desc", "sun60iw2_rtc_ccu_desc"):
    d = syms[desc]
    hw_clks = q(d + 16)
    num = struct.unpack_from("<I", img, hw_clks - TEXT)[0]
    rows = []
    for idx in range(num):
        # hws[] starts at +8: the u32 num is padded to pointer alignment.
        hw = q(hw_clks + 8 + 8 * idx)
        if not hw:
            continue
        init = q(hw + 16)
        if not init:
            continue
        name = cstr(q(init))
        # flags is at +48: num_parents (u8) at +40 is padded to 8 bytes.
        flags = struct.unpack_from("<Q", img, init + 48 - TEXT)[0]
        rows.append({"index": idx, "name": name, "flags": flags,
                     "decoded": [v for k, v in FLAGS.items() if flags & k]})
    out[desc] = rows
json.dump(out, sys.stdout, indent=1)
