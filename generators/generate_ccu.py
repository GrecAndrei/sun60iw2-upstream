#!/usr/bin/env python3
"""
Generate sun60i-a733 CCU driver code from structured data.

Design goals:
- Merge canonical IDs from ccu-main.json with richer extracted shapes from
  ccu-main-extracted.json.
- Emit only framework-supported clock shapes.
- Keep unsupported/vendor-only details visible as TODO comments.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Set

# Ensure project root is in path for plugin imports.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
from generators.plugins import DOMAINS

HELPER_PATTERNS = ("-sdm-pat",)
SUPPORTED_TYPES = {
    "nm",
    "nkmp",
    "divider",
    "divider_gate",
    "fixed_factor",
    "gate",
    "gate_with_fixed_rate",
    "gate_with_key",
    "mux",
    "mux_gate",
    "mux_gate_key",
    "mux_divider",
    "mux_divider_gate",
    "mp_mux_gate_no_index",
}

DEFAULT_KEY_LITERALS = {
    "AHB_MASTER_KEY_VALUE": "0x10000FF",
    "MBUS_MASTER_KEY_VALUE": "0x41055800",
    "MBUS_GATE_KEY_VALUE": "0x40302",
    "UPD_KEY_VALUE": "0x8000000",
}


def c_name(name: str) -> str:
    return name.replace("-", "_")


def reg_hex(value) -> str:
    return f"0x{int(value, 0) if isinstance(value, str) else int(value):03x}"


def is_helper(name: str) -> bool:
    return any(marker in name for marker in HELPER_PATTERNS)


def load_json(path: Path) -> Dict:
    with path.open() as f:
        return json.load(f)


def display_path(path: object) -> str:
    """Return a stable repository-relative path for generated banners."""
    candidate = Path(path)
    try:
        return candidate.resolve().relative_to(PROJECT_ROOT).as_posix()
    except (OSError, ValueError):
        return candidate.as_posix()


def parse_binding_ids(path: Path) -> Set[str]:
    if not path.exists():
        return set()
    text = path.read_text()
    return {
        m.group(1)
        for m in re.finditer(r"^#define\s+CLK_([A-Z0-9_]+)\s+\d+", text, re.M)
    }


def norm_id_token(name: str) -> str:
    token = re.sub(r"[^A-Za-z0-9]+", "_", name.upper())
    return re.sub(r"_+", "_", token).strip("_")


def strip_instance_suffix(token: str) -> str:
    return re.sub(r"\d+$", "", token)


def bus_id_candidates(root: str) -> List[str]:
    cands: List[str] = []

    def add(value: str):
        if value and value not in cands:
            cands.append(value)

    add(f"BUS_{root}")
    stripped = strip_instance_suffix(root)
    if stripped != root:
        add(f"BUS_{stripped}")

    return cands


def mbus_id_candidates(root: str) -> List[str]:
    cands: List[str] = []

    def add(value: str):
        if value and value not in cands:
            cands.append(value)

    add(f"{root}_MBUS")
    add(f"MBUS_{root}")

    return cands


def mbus_gate_id_candidates(root: str) -> List[str]:
    cands: List[str] = []

    def add(value: str):
        if value and value not in cands:
            cands.append(value)

    add(f"MBUS_{root}_GATE")

    return cands


def id_candidates(name: str, known_clock_names: Set[str] | None = None) -> List[str]:
    base = norm_id_token(name)
    cands: List[str] = []

    def add(value: str):
        if value and value not in cands:
            cands.append(value)

    add(base)
    if base.endswith("_BUS"):
        root = base[:-4]
        for cand in bus_id_candidates(root):
            add(cand)
        add(root)
        add(f"{root}_GATE")
    elif base.endswith("_MCLK"):
        root = base[:-5]
        for cand in mbus_id_candidates(root):
            add(cand)
        add(root)
    elif base.endswith("_GATE"):
        root = base[:-5]
        if root.endswith("_MBUS"):
            for cand in mbus_gate_id_candidates(root[:-5]):
                add(cand)
        else:
            root_exists = bool(known_clock_names and root in known_clock_names)
            if root_exists:
                for cand in bus_id_candidates(root):
                    add(cand)
                add(root)
            else:
                add(root)
                for cand in bus_id_candidates(root):
                    add(cand)
    elif base.startswith("BUS_"):
        root = base[4:]
        add(root)
        add(f"{root}_GATE")
    else:
        add(f"BUS_{base}")
        add(f"{base}_GATE")

    return cands


def flag_expr(value) -> str:
    if not value:
        return "0"
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return " | ".join(value) if value else "0"
    return str(value)


def infer_clock_id(
    name: str, binding_ids: Set[str], known_clock_names: Set[str] | None = None
) -> str | None:
    for cand in id_candidates(name, known_clock_names):
        if cand in binding_ids:
            return cand
    return None


def merge_data(primary: Dict, extracted: Dict, binding_ids: Set[str]) -> Dict:
    primary_clocks = primary.get("clocks", [])
    extracted_clocks = extracted.get("clocks", [])
    known_clock_names = {
        norm_id_token(item.get("name"))
        for item in primary_clocks + extracted_clocks
        if item.get("name")
    }

    primary_by_name = {
        item.get("name"): item for item in primary_clocks if item.get("name")
    }

    merged: List[Dict] = []
    seen = set()

    for item in extracted_clocks:
        name = item.get("name")
        if not name:
            continue
        out = dict(item)
        canon = primary_by_name.get(name)
        if canon:
            if "id" in canon:
                out["id"] = canon["id"]
                out["_id_source"] = "canonical"
            elif out.get("type") != "parent_array":
                inferred = infer_clock_id(name, binding_ids, known_clock_names)
                if inferred:
                    out["id"] = inferred
                    out["_id_source"] = "inferred"
            if "flags" in canon and "flags" not in out:
                out["flags"] = canon["flags"]
        elif out.get("type") != "parent_array":
            inferred = infer_clock_id(name, binding_ids, known_clock_names)
            if inferred:
                out["id"] = inferred
                out["_id_source"] = "inferred"
        merged.append(out)
        seen.add(name)

    for item in primary_clocks:
        name = item.get("name")
        if not name or name in seen:
            continue
        extra = dict(item)
        if "id" in extra:
            extra["_id_source"] = "canonical"
        elif extra.get("type") != "parent_array":
            inferred = infer_clock_id(name, binding_ids, known_clock_names)
            if inferred:
                extra["id"] = inferred
                extra["_id_source"] = "inferred"
        merged.append(extra)

    extracted_resets = extracted.get("resets", [])
    primary_resets = primary.get("resets", [])
    reset_order: List[str] = []
    reset_by_id: Dict[str, Dict] = {}
    for item in extracted_resets:
        reset_id = item.get("id")
        if not reset_id:
            continue
        if reset_id not in reset_by_id:
            reset_order.append(reset_id)
        reset_by_id[reset_id] = dict(item)
    for item in primary_resets:
        reset_id = item.get("id")
        if not reset_id:
            continue
        merged_item = {**reset_by_id.get(reset_id, {}), **item}
        if reset_id not in reset_by_id:
            reset_order.append(reset_id)
        reset_by_id[reset_id] = merged_item

    return {
        **primary,
        "clocks": merged,
        "resets": [reset_by_id[reset_id] for reset_id in reset_order],
    }


def build_metrics(data: Dict, generated: Generator | None = None) -> Dict:
    clocks = data.get("clocks", [])
    extracted = [c for c in clocks if c.get("type") != "parent_array"]
    parent_arrays = [c for c in clocks if c.get("type") == "parent_array"]
    supported = [
        c
        for c in extracted
        if c.get("type") in SUPPORTED_TYPES and not is_helper(c.get("name", ""))
    ]
    ids = [c for c in extracted if c.get("id")]
    canonical_ids = [c for c in extracted if c.get("_id_source") == "canonical"]
    inferred_ids = [c for c in extracted if c.get("_id_source") == "inferred"]

    metrics = {
        "total_clocks": len(clocks),
        "extractable_clocks": len(extracted),
        "parent_arrays": len(parent_arrays),
        "supported_clocks": len(supported),
        "id_mapped_clocks": len(ids),
        "id_mapped_canonical": len(canonical_ids),
        "id_mapped_inferred": len(inferred_ids),
        "support_coverage": round((len(supported) / len(extracted)) * 100, 2)
        if extracted
        else 0.0,
        "id_coverage": round((len(ids) / len(extracted)) * 100, 2)
        if extracted
        else 0.0,
    }

    if generated is not None:
        emitted_common = set(generated.emitted_common)
        emitted_hw = set(generated.emitted_hw)
        metrics.update(
            {
                "emitted_common": len(emitted_common),
                "emitted_hw": len(emitted_hw),
                "unsupported_entries": len(set(generated.unsupported)),
                "emit_common_coverage": round(
                    (len(emitted_common) / len(supported)) * 100, 2
                )
                if supported
                else 0.0,
                "emit_hw_coverage": round((len(emitted_hw) / len(supported)) * 100, 2)
                if supported
                else 0.0,
                "key_gate_native_emitted": len(set(generated.key_gate_emitted)),
                "key_gate_fallbacks": max(
                    0,
                    sum(1 for c in generated.clocks if c.get("type") == "gate_with_key")
                    - len(set(generated.key_gate_emitted)),
                ),
            }
        )

    return metrics


def tabs(clk_id: str) -> str:
    """Align the values of the clock table at column 40."""
    return "\t" * max(1, (40 - 16 - len(f"[CLK_{clk_id}]") + 7) // 8)


class Generator:
    def __init__(self, data: Dict, domain: Dict):
        self.data = data
        self.domain = domain
        self.all_clocks = data.get("clocks", [])
        self.resets = data.get("resets", []) if domain.get("has_resets", True) else []

        self.parent_arrays = {
            c["name"]: c.get("parents", [])
            for c in self.all_clocks
            if c.get("type") == "parent_array"
        }

        self.clocks = [
            c
            for c in self.all_clocks
            if c.get("type") != "parent_array"
            and c.get("name")
            and not is_helper(c["name"])
        ]
        self.by_name = {c["name"]: c for c in self.clocks}

        self.unsupported: List[str] = []
        self.emitted_common: List[str] = []
        self.emitted_hw: List[str] = []
        self.key_gate_emitted: List[str] = []
        self.defined_names: set[str] = set()

    @staticmethod
    def is_special_gate(node: Dict | None) -> bool:
        return bool(
            node
            and node.get("type") == "gate"
            and (node.get("key_reg") or node.get("key_value") or node.get("features"))
        )

    def key_literal(self, token) -> str:
        if token is None:
            return "0"
        key_literals = {**DEFAULT_KEY_LITERALS, **self.domain.get("key_literals", {})}
        return key_literals.get(token, token)

    def hw_ref(self, parent_name: str) -> str:
        if parent_name not in self.defined_names:
            return ""
        node = self.by_name.get(parent_name)
        if not node:
            return ""
        t = node.get("type")
        if t == "fixed_factor":
            return f"&{c_name(parent_name)}_clk.hw"
        if t == "gate_with_key" or self.is_special_gate(node):
            return f"&{c_name(parent_name)}_clk.gate.common.hw"
        if t == "gate_with_fixed_rate":
            return f"&{c_name(parent_name)}_clk.gate.common.hw"
        return f"&{c_name(parent_name)}_clk.common.hw"

    def parent_data_entries(self, parents: List[str]) -> List[str]:
        entries = []
        for parent in parents:
            ref = self.hw_ref(parent)
            if ref:
                entries.append(f"\t{{ .hw = {ref} }},")
            elif parent in self.by_name or self.domain.get("cross_domain_parents"):
                entries.append(
                    f'\t{{ .fw_name = "{parent}", .name = "{parent}" }},'
                )
            else:
                entries.append(f'\t{{ .fw_name = "{parent}" }},')
        return entries

    def emit_header(self) -> str:
        d = self.domain
        compat = d["compat"]
        mod = d["module_name"]
        binding = d["binding_header"]
        has_resets = d.get("has_resets", True)
        has_key_gates = d.get("has_key_gates", True)
        has_special_gates = any(self.is_special_gate(c) for c in self.clocks)
        has_fixed_rate_gates = any(
            c.get("type") == "gate_with_fixed_rate" for c in self.clocks
        )
        include_block = """#include <linux/clk-provider.h>
#include <linux/io.h>
#include <linux/module.h>
#include <linux/platform_device.h>
"""
        extra_includes = d.get("extra_includes", [])
        if extra_includes:
            include_block += "\n".join(extra_includes) + "\n"
        extra_header_code = d.get("extra_header_code", "")
        if extra_header_code and not extra_header_code.endswith("\n"):
            extra_header_code += "\n"

        reset_include = f"#include <dt-bindings/reset/{binding}>" if has_resets else ""

        key_gate_struct = (
            """struct sun60i_key_gate {
	struct ccu_gate gate;
	u32 key_value;
};

static inline struct sun60i_key_gate *hw_to_sun60i_key_gate(struct clk_hw *hw)
{
	struct ccu_gate *cg = hw_to_ccu_gate(hw);

	return container_of(cg, struct sun60i_key_gate, gate);
}

static int sun60i_key_gate_enable(struct clk_hw *hw)
{
	struct sun60i_key_gate *kg = hw_to_sun60i_key_gate(hw);
	struct ccu_common *common = &kg->gate.common;
	unsigned long flags;
	u32 reg;

	spin_lock_irqsave(common->lock, flags);
	reg = readl(common->base + common->reg);
	reg |= kg->key_value;
	reg |= kg->gate.enable;
	if (common->features & CCU_FEATURE_UPDATE_BIT)
		reg |= CCU_SUNXI_UPDATE_BIT;
	writel(reg, common->base + common->reg);
	spin_unlock_irqrestore(common->lock, flags);

	return 0;
}

static void sun60i_key_gate_disable(struct clk_hw *hw)
{
	struct sun60i_key_gate *kg = hw_to_sun60i_key_gate(hw);
	struct ccu_common *common = &kg->gate.common;
	unsigned long flags;
	u32 reg;

	spin_lock_irqsave(common->lock, flags);
	reg = readl(common->base + common->reg);
	reg |= kg->key_value;
	reg &= ~kg->gate.enable;
	if (common->features & CCU_FEATURE_UPDATE_BIT)
		reg |= CCU_SUNXI_UPDATE_BIT;
	writel(reg, common->base + common->reg);
	spin_unlock_irqrestore(common->lock, flags);
}

static int sun60i_key_gate_is_enabled(struct clk_hw *hw)
{
	struct sun60i_key_gate *kg = hw_to_sun60i_key_gate(hw);

	return ccu_gate_helper_is_enabled(&kg->gate.common, kg->gate.enable);
}

static unsigned long sun60i_key_gate_recalc_rate(struct clk_hw *hw,
						 unsigned long parent_rate)
{
	return parent_rate;
}

static int sun60i_key_gate_determine_rate(struct clk_hw *hw,
					  struct clk_rate_request *req)
{
	if (clk_hw_get_flags(hw) & CLK_SET_RATE_PARENT)
		req->best_parent_rate = clk_hw_round_rate(clk_hw_get_parent(hw), req->rate);

	req->rate = req->best_parent_rate;
	return 0;
}

static int sun60i_key_gate_set_rate(struct clk_hw *hw, unsigned long rate,
				    unsigned long parent_rate)
{
	return 0;
}

static const struct clk_ops sun60i_key_gate_ops = {
	.disable	= sun60i_key_gate_disable,
	.enable		= sun60i_key_gate_enable,
	.is_enabled	= sun60i_key_gate_is_enabled,
	.determine_rate	= sun60i_key_gate_determine_rate,
	.set_rate	= sun60i_key_gate_set_rate,
	.recalc_rate	= sun60i_key_gate_recalc_rate,
};

"""
            if has_key_gates
            else ""
        )

        special_gate_struct = (
            """struct sun60i_special_gate {
	struct ccu_gate gate;
	u16 key_reg;
	u32 key_value;
	bool reverse;
};

static inline struct sun60i_special_gate *hw_to_sun60i_special_gate(struct clk_hw *hw)
{
	struct ccu_gate *cg = hw_to_ccu_gate(hw);

	return container_of(cg, struct sun60i_special_gate, gate);
}

static int sun60i_special_gate_enable(struct clk_hw *hw)
{
	struct sun60i_special_gate *sg = hw_to_sun60i_special_gate(hw);
	struct ccu_common *common = &sg->gate.common;
	unsigned long flags;
	u32 reg;
	u32 key_reg;

	spin_lock_irqsave(common->lock, flags);
	reg = readl(common->base + common->reg);
	if (sg->key_value) {
		if (common->reg == sg->key_reg) {
			reg |= sg->key_value;
		} else {
			key_reg = readl(common->base + sg->key_reg);
			key_reg |= sg->key_value;
			writel(key_reg, common->base + sg->key_reg);
		}
	}
	if (sg->reverse)
		reg &= ~sg->gate.enable;
	else
		reg |= sg->gate.enable;
	if (common->features & CCU_FEATURE_UPDATE_BIT)
		reg |= CCU_SUNXI_UPDATE_BIT;
	writel(reg, common->base + common->reg);
	spin_unlock_irqrestore(common->lock, flags);

	return 0;
}

static void sun60i_special_gate_disable(struct clk_hw *hw)
{
	struct sun60i_special_gate *sg = hw_to_sun60i_special_gate(hw);
	struct ccu_common *common = &sg->gate.common;
	unsigned long flags;
	u32 reg;
	u32 key_reg;

	spin_lock_irqsave(common->lock, flags);
	reg = readl(common->base + common->reg);
	if (sg->key_value) {
		if (common->reg == sg->key_reg) {
			reg |= sg->key_value;
		} else {
			key_reg = readl(common->base + sg->key_reg);
			key_reg |= sg->key_value;
			writel(key_reg, common->base + sg->key_reg);
		}
	}
	if (sg->reverse)
		reg |= sg->gate.enable;
	else
		reg &= ~sg->gate.enable;
	if (common->features & CCU_FEATURE_UPDATE_BIT)
		reg |= CCU_SUNXI_UPDATE_BIT;
	writel(reg, common->base + common->reg);
	spin_unlock_irqrestore(common->lock, flags);
}

static int sun60i_special_gate_is_enabled(struct clk_hw *hw)
{
	struct sun60i_special_gate *sg = hw_to_sun60i_special_gate(hw);
	struct ccu_common *common = &sg->gate.common;
	u32 val = readl(common->base + common->reg) & sg->gate.enable;

	return sg->reverse ? !val : !!val;
}

static unsigned long sun60i_special_gate_recalc_rate(struct clk_hw *hw,
						     unsigned long parent_rate)
{
	return parent_rate;
}

static int sun60i_special_gate_determine_rate(struct clk_hw *hw,
					      struct clk_rate_request *req)
{
	if (clk_hw_get_flags(hw) & CLK_SET_RATE_PARENT)
		req->best_parent_rate = clk_hw_round_rate(clk_hw_get_parent(hw), req->rate);

	req->rate = req->best_parent_rate;
	return 0;
}

static int sun60i_special_gate_set_rate(struct clk_hw *hw, unsigned long rate,
					unsigned long parent_rate)
{
	return 0;
}

static const struct clk_ops sun60i_special_gate_ops = {
	.disable	= sun60i_special_gate_disable,
	.enable		= sun60i_special_gate_enable,
	.is_enabled	= sun60i_special_gate_is_enabled,
	.determine_rate	= sun60i_special_gate_determine_rate,
	.set_rate	= sun60i_special_gate_set_rate,
	.recalc_rate	= sun60i_special_gate_recalc_rate,
};

"""
            if has_special_gates
            else ""
        )

        fixed_rate_gate_struct = (
            """struct sun60i_fixed_rate_gate {
	struct ccu_gate gate;
	unsigned long fixed_rate;
};

static inline struct sun60i_fixed_rate_gate *hw_to_sun60i_fixed_rate_gate(struct clk_hw *hw)
{
	struct ccu_gate *cg = hw_to_ccu_gate(hw);

	return container_of(cg, struct sun60i_fixed_rate_gate, gate);
}

static int sun60i_fixed_rate_gate_enable(struct clk_hw *hw)
{
	struct sun60i_fixed_rate_gate *fg = hw_to_sun60i_fixed_rate_gate(hw);

	return ccu_gate_helper_enable(&fg->gate.common, fg->gate.enable);
}

static void sun60i_fixed_rate_gate_disable(struct clk_hw *hw)
{
	struct sun60i_fixed_rate_gate *fg = hw_to_sun60i_fixed_rate_gate(hw);

	ccu_gate_helper_disable(&fg->gate.common, fg->gate.enable);
}

static int sun60i_fixed_rate_gate_is_enabled(struct clk_hw *hw)
{
	struct sun60i_fixed_rate_gate *fg = hw_to_sun60i_fixed_rate_gate(hw);

	return ccu_gate_helper_is_enabled(&fg->gate.common, fg->gate.enable);
}

static unsigned long sun60i_fixed_rate_gate_recalc_rate(struct clk_hw *hw,
							unsigned long parent_rate)
{
	struct sun60i_fixed_rate_gate *fg = hw_to_sun60i_fixed_rate_gate(hw);

	return fg->fixed_rate;
}

static int sun60i_fixed_rate_gate_determine_rate(struct clk_hw *hw,
						 struct clk_rate_request *req)
{
	struct sun60i_fixed_rate_gate *fg = hw_to_sun60i_fixed_rate_gate(hw);

	req->rate = fg->fixed_rate;
	return 0;
}

static int sun60i_fixed_rate_gate_set_rate(struct clk_hw *hw, unsigned long rate,
					   unsigned long parent_rate)
{
	return 0;
}

static const struct clk_ops sun60i_fixed_rate_gate_ops = {
	.disable	= sun60i_fixed_rate_gate_disable,
	.enable		= sun60i_fixed_rate_gate_enable,
	.is_enabled	= sun60i_fixed_rate_gate_is_enabled,
	.determine_rate	= sun60i_fixed_rate_gate_determine_rate,
	.set_rate	= sun60i_fixed_rate_gate_set_rate,
	.recalc_rate	= sun60i_fixed_rate_gate_recalc_rate,
};

"""
            if has_fixed_rate_gates
            else ""
        )

        return f"""// SPDX-License-Identifier: GPL-2.0
/*
 * Copyright (C) 2026 Alexander Grec
 *
 * GENERATED FILE - DO NOT EDIT MANUALLY
 * Generated by: generators/generate_ccu.py --domain {d["name"]}
 * Source data:  {display_path(d.get("data_file", "unknown"))}
 */

{include_block}\
#include <dt-bindings/clock/{binding}>
{reset_include}

#include "../clk.h"

#include "ccu_common.h"
#include "ccu_reset.h"

#include "ccu_div.h"
#include "ccu_gate.h"
#include "ccu_mp.h"
#include "ccu_nm.h"
#include "ccu_nkmp.h"
#include "ccu_mux.h"

{key_gate_struct}{special_gate_struct}{fixed_rate_gate_struct}{extra_header_code}"""

    def emit_pll(self, c: Dict) -> str:
        name = c_name(c["name"])
        reg = reg_hex(c["reg"])
        parent = c.get("parent", "dcxo")
        is_nkmp = c.get("type") == "nkmp"

        self.emitted_common.append(c["name"])
        self.emitted_hw.append(c["name"])
        self.defined_names.add(c["name"])

        # Data-driven entries carry the full SoC register layout; legacy
        # entries keep the historical generic defaults.
        if "n_shift" in c:
            n_expr = (
                f"_SUNXI_CCU_MULT_OFFSET_MIN_MAX({c['n_shift']}, "
                f"{c['n_width']}, {c.get('n_offset', 0)}, "
                f"{c['n_min']}, {c['n_max']})"
            )
            enable = c.get("enable", "BIT(27)")
            lock = c.get("lock", "BIT(28)")
            clear = c.get("clear")
            flags = flag_expr(c.get("flags")) or "CLK_SET_RATE_GATE"
        else:
            n_expr = "_SUNXI_CCU_MULT_MIN(8, 8, 11)"
            enable = "BIT(27)"
            lock = "BIT(28)"
            clear = None
            flags = "CLK_SET_RATE_GATE"

        fields = [f"\t.enable\t\t= {enable},", f"\t.lock\t\t= {lock},"]
        if is_nkmp:
            if "n_shift" in c and c.get("p_reg"):
                fields.append(f"\t.p_reg\t\t= {reg_hex(c['p_reg'])},")
            fields.append(f"\t.n\t\t= {n_expr},")
            if "m_shift" in c:
                fields.append(
                    f"\t.m\t\t= _SUNXI_CCU_DIV({c.get('m_shift', 0)}, "
                    f"{c.get('m_width', 0)}),"
                )
            if "p_shift" in c:
                fields.append(
                    f"\t.p\t\t= _SUNXI_CCU_DIV({c.get('p_shift', 0)}, "
                    f"{c.get('p_width', 0)}),"
                )
        else:
            fields.append(f"\t.n\t\t= {n_expr},")
            if "n_shift" in c:
                fields.append(
                    f"\t.m\t\t= _SUNXI_CCU_DIV({c['m_shift']}, {c['m_width']}),"
                )
            else:
                fields.append("\t.m\t\t= _SUNXI_CCU_DIV(1, 1),")

        if c.get("min_rate"):
            fields.append(f"\t.min_rate\t= {c['min_rate']},")
        if c.get("max_rate"):
            fields.append(f"\t.max_rate\t= {c['max_rate']},")

        ops = "ccu_nkmp_ops" if is_nkmp else "ccu_nm_ops"
        fields.append("\t.common\t\t= {")
        fields.append(f"\t\t.reg\t\t= {reg},")
        if clear:
            fields.append("\t\t.features\t= CCU_FEATURE_CLEAR_MOD,")
            fields.append(f"\t\t.clear\t\t= {clear},")
        if c.get("parent_fw_name"):
            init = (
                f'CLK_HW_INIT_PARENTS_DATA("{c["name"]}", {name}_parents, '
            )
        else:
            init = f'CLK_HW_INIT("{c["name"]}", "{parent}", '
        fields.append(
            f'\t\t.hw.init\t= {init}'
            f"&{ops},\n\t\t\t\t\t      {flags}),"
        )
        fields.append("\t},")
        fields.append("};")

        struct = "ccu_nkmp" if is_nkmp else "ccu_nm"
        parent_decl = ""
        if c.get("parent_fw_name"):
            parent_decl = (
                f"static const struct clk_parent_data {name}_parents[] = {{\n"
                f'\t{{ .fw_name = "{c["parent_fw_name"]}" }},\n'
                "};\n\n"
            )
        return parent_decl + f"static struct {struct} {name}_clk = {{\n" + "\n".join(fields) + "\n\n"


    def emit_parent_arrays(self) -> str:
        out = []
        for arr, parents in sorted(self.parent_arrays.items()):
            out.append(f"static const struct clk_parent_data {arr}[] = {{")
            out.extend(self.parent_data_entries(parents))
            out.append("};\n")
        return "\n".join(out)

    def emit_divider(self, c: Dict) -> str:
        name = c_name(c["name"])
        self.emitted_common.append(c["name"])
        self.emitted_hw.append(c["name"])
        self.defined_names.add(c["name"])
        return (
            f'static SUNXI_CCU_M({name}_clk, "{c["name"]}", "{c["parent"]}",'
            f" {reg_hex(c['reg'])}, {c.get('shift', 0)}, {c.get('width', 0)}, 0);\n\n"
        )

    def emit_divider_gate(self, c: Dict) -> str:
        name = c_name(c["name"])
        self.emitted_common.append(c["name"])
        self.emitted_hw.append(c["name"])
        self.defined_names.add(c["name"])
        flags = flag_expr(c.get("flags"))
        return (
            f'static SUNXI_CCU_M_WITH_GATE({name}_clk, "{c["name"]}", "{c["parent"]}",'
            f" {reg_hex(c['reg'])}, {c.get('shift', 0)}, {c.get('width', 0)},"
            f" BIT({c['gate_bit']}), {flags});\n\n"
        )

    def emit_gate(self, c: Dict) -> str:
        name = c_name(c["name"])
        self.emitted_common.append(c["name"])
        self.emitted_hw.append(c["name"])
        self.defined_names.add(c["name"])
        if self.is_special_gate(c):
            flags = flag_expr(c.get("flags"))
            reverse = (
                "true"
                if "CCU_FEATURE_GATE_IS_REVERSE" in c.get("features", [])
                else "false"
            )
            key_reg = reg_hex(c.get("key_reg", c["reg"]))
            key_literal = self.key_literal(c.get("key_value"))
            return f"""static struct sun60i_special_gate {name}_clk = {{
	.gate		= {{
		.enable	= BIT({c["bit"]}),
		.common	= {{
			.reg		= {reg_hex(c["reg"])},
			.hw.init	= CLK_HW_INIT("{c["name"]}", "{c["parent"]}",
					      &sun60i_special_gate_ops,
					      {flags}),
		}},
	}},
	.key_reg	= {key_reg},
	.key_value	= {key_literal},
	.reverse	= {reverse},
}};

"""
        return (
            f'static SUNXI_CCU_GATE({name}_clk, "{c["name"]}", "{c["parent"]}",'
            f" {reg_hex(c['reg'])}, BIT({c['bit']}), 0);\n\n"
        )

    def emit_gate_with_key(self, c: Dict) -> str:
        name = c_name(c["name"])
        self.emitted_common.append(c["name"])
        self.emitted_hw.append(c["name"])
        self.key_gate_emitted.append(c["name"])
        self.defined_names.add(c["name"])

        key_literal = self.key_literal(c.get("key_value", "0"))
        flags = flag_expr(c.get("flags"))

        return f"""static struct sun60i_key_gate {name}_clk = {{
	.gate		= {{
		.enable	= BIT({c["bit"]}),
		.common	= {{
			.reg		= {reg_hex(c["reg"])},
			.hw.init	= CLK_HW_INIT("{c["name"]}", "{c["parent"]}",
					      &sun60i_key_gate_ops,
					      {flags}),
		}},
	}},
	.key_value	= {key_literal},
}};

"""

    def emit_gate_with_fixed_rate(self, c: Dict) -> str:
        name = c_name(c["name"])
        self.emitted_common.append(c["name"])
        self.emitted_hw.append(c["name"])
        self.defined_names.add(c["name"])

        return f"""static struct sun60i_fixed_rate_gate {name}_clk = {{
	.gate		= {{
		.enable	= BIT({c["bit"]}),
		.common	= {{
			.reg		= {reg_hex(c["reg"])},
			.hw.init	= CLK_HW_INIT("{c["name"]}", "{c["parent"]}",
					      &sun60i_fixed_rate_gate_ops,
					      0),
		}},
	}},
	.fixed_rate	= {c["rate"]},
}};

"""

    def emit_fixed_factor(self, c: Dict) -> str:
        name = c_name(c["name"])
        self.emitted_hw.append(c["name"])
        self.defined_names.add(c["name"])
        return (
            f'static CLK_FIXED_FACTOR({name}_clk, "{c["name"]}", "{c["parent"]}",'
            f" {c['div']}, {c['mult']}, 0);\n\n"
        )

    def emit_mux(self, c: Dict) -> str:
        name = c_name(c["name"])
        self.emitted_common.append(c["name"])
        self.emitted_hw.append(c["name"])
        self.defined_names.add(c["name"])
        flags = flag_expr(c.get("flags"))
        return (
            f'static SUNXI_CCU_MUX_DATA({name}_clk, "{c["name"]}", {c["parents_array"]},\n'
            f"\t\t\t  {reg_hex(c['reg'])}, {c['mux_shift']}, {c['mux_width']},\n"
            f"\t\t\t  {flags});\n\n"
        )

    def emit_mux_gate(self, c: Dict) -> str:
        name = c_name(c["name"])
        self.emitted_common.append(c["name"])
        self.emitted_hw.append(c["name"])
        self.defined_names.add(c["name"])
        flags = flag_expr(c.get("flags"))
        return (
            f'static SUNXI_CCU_MUX_DATA_WITH_GATE({name}_clk, "{c["name"]}", {c["parents_array"]},'
            f" {reg_hex(c['reg'])}, {c['mux_shift']}, {c['mux_width']}, BIT({c['gate_bit']}), {flags});\n\n"
        )

    def emit_mux_gate_key(self, c: Dict) -> str:
        name = c_name(c["name"])
        self.emitted_common.append(c["name"])
        self.emitted_hw.append(c["name"])
        self.defined_names.add(c["name"])
        flags = flag_expr(c.get("flags"))
        return f"""static struct ccu_mux {name}_clk = {{
	.enable	= BIT({c["gate_bit"]}),
	.mux	= _SUNXI_CCU_MUX({c["mux_shift"]}, {c["mux_width"]}),
	.common	= {{
		.reg		= {reg_hex(c["reg"])},
		.features	= CCU_FEATURE_KEY_FIELD,
		.hw.init	= CLK_HW_INIT_PARENTS_DATA("{c["name"]}",
							   {c["parents_array"]},
							   &ccu_mux_ops,
							   {flags}),
	}},
}};

"""

    def emit_mp_mux_gate(self, c: Dict) -> str:
        name = c_name(c["name"])
        self.emitted_common.append(c["name"])
        self.emitted_hw.append(c["name"])
        self.defined_names.add(c["name"])
        flags = flag_expr(c.get("flags"))
        return (
            f'static SUNXI_CCU_MP_DATA_WITH_MUX_GATE_FEAT({name}_clk, "{c["name"]}", {c["parents_array"]},'
            f" {reg_hex(c['reg'])}, {c['m_shift']}, {c['m_width']}, {c['n_shift']}, {c['n_width']},"
            f" {c['mux_shift']}, {c['mux_width']}, BIT({c['gate_bit']}), {flags}, CCU_FEATURE_DUAL_DIV);\n\n"
        )

    def emit_mux_divider(self, c: Dict, with_gate: bool = False) -> str:
        name = c_name(c["name"])
        self.emitted_common.append(c["name"])
        self.emitted_hw.append(c["name"])
        self.defined_names.add(c["name"])
        flags = flag_expr(c.get("flags"))
        if with_gate:
            return (
                f'static SUNXI_CCU_M_DATA_WITH_MUX_GATE({name}_clk, "{c["name"]}", {c["parents_array"]},'
                f" {reg_hex(c['reg'])}, {c['div_shift']}, {c['div_width']}, {c['mux_shift']}, {c['mux_width']},"
                f" BIT({c['gate_bit']}), {flags});\n\n"
            )
        return (
            f'static SUNXI_CCU_M_DATA_WITH_MUX({name}_clk, "{c["name"]}", {c["parents_array"]},'
            f" {reg_hex(c['reg'])}, {c['div_shift']}, {c['div_width']}, {c['mux_shift']}, {c['mux_width']}, {flags});\n\n"
        )

    def emit_clock(self, c: Dict) -> str:
        t = c.get("type")
        if t == "divider":
            return self.emit_divider(c)
        if t == "divider_gate":
            return self.emit_divider_gate(c)
        if t == "gate":
            return self.emit_gate(c)
        if t == "gate_with_fixed_rate":
            return self.emit_gate_with_fixed_rate(c)
        if t == "gate_with_key":
            return self.emit_gate_with_key(c)
        if t == "fixed_factor":
            return self.emit_fixed_factor(c)
        if t == "mux":
            return self.emit_mux(c)
        if t == "mux_gate":
            return self.emit_mux_gate(c)
        if t == "mux_gate_key":
            return self.emit_mux_gate_key(c)
        if t == "mux_divider":
            return self.emit_mux_divider(c, with_gate=False)
        if t == "mux_divider_gate":
            return self.emit_mux_divider(c, with_gate=True)
        if t == "mp_mux_gate_no_index":
            return self.emit_mp_mux_gate(c)

        self.unsupported.append(f"{t}: {c.get('name')}")
        return f"/* Unsupported clock type '{t}' for '{c.get('name')}' */\n\n"

    def emit_ccu_clks(self) -> str:
        suffix = (
            self.domain["module_name"].replace("sun60i-a733-", "").replace("-", "_")
        )
        var_name = f"sun60i_a733_{suffix}_clks"
        lines = []
        for c in self.clocks:
            if c["name"] in self.emitted_common:
                if c.get("type") in {"gate_with_key", "gate_with_fixed_rate"} or self.is_special_gate(c):
                    lines.append(f"\t&{c_name(c['name'])}_clk.gate.common,")
                else:
                    lines.append(f"\t&{c_name(c['name'])}_clk.common,")
        body = "\n".join(lines)
        return f"static struct ccu_common *{var_name}[] = {{\n{body}\n}};\n\n"

    def emit_hw_clks(self) -> str:
        suffix = (
            self.domain["module_name"].replace("sun60i-a733-", "").replace("-", "_")
        )
        var_name = f"sun60i_a733_{suffix}_hw_clks"
        lines = []
        for c in self.clocks:
            clk_id = c.get("id")
            if not clk_id or c["name"] not in self.emitted_hw:
                continue
            if c.get("type") == "fixed_factor":
                lines.append(f"\t\t[CLK_{clk_id}]{tabs(clk_id)}= &{c_name(c['name'])}_clk.hw,")
            elif c.get("type") in {"gate_with_key", "gate_with_fixed_rate"} or self.is_special_gate(c):
                lines.append(
                    f"\t\t[CLK_{clk_id}]{tabs(clk_id)}= &{c_name(c['name'])}_clk.gate.common.hw,"
                )
            else:
                lines.append(f"\t\t[CLK_{clk_id}]{tabs(clk_id)}= &{c_name(c['name'])}_clk.common.hw,")
        body = "\n".join(lines)
        domain_name = self.domain["name"].upper()
        num_macro = (
            f"CLK_{domain_name}_NUMBER" if domain_name != "MAIN" else "CLK_NUMBER"
        )
        return f"""static struct clk_hw_onecell_data {var_name} = {{
	.num	= {num_macro},
	.hws	= {{
{body}
	}},
}};

"""

    def emit_resets(self) -> str:
        if not self.resets:
            return ""
        suffix = self.domain["module_name"].replace("sun60i-a733-", "").replace("-", "_")
        resets_name = f"sun60i_a733_{suffix}_resets"
        lines = []
        for r in self.resets:
            lines.append(
                f"\t[RST_{r['id']}]\t= {{ {reg_hex(r['reg'])}, BIT({r['bit']}) }},"
            )
        body = "\n".join(lines)
        return f"static struct ccu_reset_map {resets_name}[] = {{\n{body}\n}};\n\n"

    def emit_desc(self) -> str:
        d = self.domain
        suffix = d["module_name"].replace("sun60i-a733-", "").replace("-", "_")
        desc_name = f"sun60i_a733_{suffix}_desc"
        resets_ptr = f"sun60i_a733_{suffix}_resets" if self.resets else "NULL"
        resets_num = f"ARRAY_SIZE(sun60i_a733_{suffix}_resets)" if self.resets else "0"
        clks_name = f"sun60i_a733_{suffix}_clks"
        hw_clks_name = f"sun60i_a733_{suffix}_hw_clks"
        return f"""static const struct sunxi_ccu_desc {desc_name} = {{
	.ccu_clks	= {clks_name},
	.num_ccu_clks	= ARRAY_SIZE({clks_name}),

	.hw_clks	= &{hw_clks_name},

	.resets		= {resets_ptr},
	.num_resets	= {resets_num},
}};

"""

    def emit_probe(self) -> str:
        d = self.domain
        compat = d["compat"]
        mod = d["module_name"]
        suffix = mod.replace("sun60i-a733-", "").replace("-", "_")
        desc_name = f"sun60i_a733_{suffix}_desc"
        probe_name = f"sun60i_a733_{suffix}_probe"
        ids_name = f"sun60i_a733_{suffix}_ids"
        drv_name = f"sun60i_a733_{suffix}_driver"
        init_name = f"{drv_name}_init"
        probe_preamble = d.get("probe_preamble", "")
        if probe_preamble and not probe_preamble.endswith("\n"):
            probe_preamble += "\n"
        probe_reg_setup = d.get("probe_reg_setup")
        if probe_reg_setup is None:
            probe_reg_setup = """	reg = devm_platform_ioremap_resource(pdev, 0);
	if (IS_ERR(reg))
		return PTR_ERR(reg);

"""
        elif probe_reg_setup and not probe_reg_setup.endswith("\n"):
            probe_reg_setup += "\n"

        registration_style = d.get("registration", "module")
        if registration_style == "core_initcall_if_builtin":
            driver_registration = f"""#ifdef MODULE
module_platform_driver({drv_name});
#else
static int __init {init_name}(void)
{{
	return platform_driver_register(&{drv_name});
}}
core_initcall({init_name});
#endif
"""
        else:
            driver_registration = f"module_platform_driver({drv_name});\n"

        return f"""static int {probe_name}(struct platform_device *pdev)
{{
	void __iomem *reg;
	int ret;

{probe_reg_setup}\
{probe_preamble}\
	ret = devm_sunxi_ccu_probe(&pdev->dev, reg, &{desc_name});
	if (ret)
		return ret;

	return 0;
}}

static const struct of_device_id {ids_name}[] = {{
	{{ .compatible = "{compat}" }},
	{{ }}
}};
MODULE_DEVICE_TABLE(of, {ids_name});

static struct platform_driver {drv_name} = {{
	.probe	= {probe_name},
	.driver	= {{
		.name			= "{mod}",
		.suppress_bind_attrs	= true,
		.of_match_table		= {ids_name},
	}},
}};
{driver_registration}\

MODULE_IMPORT_NS("SUNXI_CCU");
MODULE_DESCRIPTION("Support for the Allwinner A733 {suffix.replace("_ccu", "").upper()} CCU");
MODULE_LICENSE("GPL");
"""

    def render(self) -> str:
        out = [self.emit_header()]

        pll_types = {"nm", "nkmp"}
        parent_array_types = {
            "mux",
            "mux_gate",
            "mux_gate_key",
            "mux_divider",
            "mux_divider_gate",
            "mp_mux_gate_no_index",
        }

        # Phase 1: define PLL roots first.
        for c in self.clocks:
            if c.get("type") in pll_types:
                out.append(self.emit_pll(c))

        # Phase 2: define non-parent-array clocks (fixed factors, gates, dividers)
        # so parent arrays can safely reference them by .hw/.common.hw.
        for c in self.clocks:
            t = c.get("type")
            if t in pll_types or t in parent_array_types:
                continue
            if t not in SUPPORTED_TYPES:
                self.unsupported.append(f"{t}: {c.get('name')}")
                out.append(
                    f"/* Unsupported clock type '{t}' for '{c.get('name')}' */\n\n"
                )
                continue
            out.append(self.emit_clock(c))

        # Phase 3: now emit parent arrays; hw refs are used only for already-defined symbols.
        out.append(self.emit_parent_arrays())

        # Phase 4: emit parent-array consumers.
        for c in self.clocks:
            t = c.get("type")
            if t not in parent_array_types:
                continue
            if t not in SUPPORTED_TYPES:
                self.unsupported.append(f"{t}: {c.get('name')}")
                out.append(
                    f"/* Unsupported clock type '{t}' for '{c.get('name')}' */\n\n"
                )
                continue
            out.append(self.emit_clock(c))

        out.append(self.emit_ccu_clks())
        out.append(self.emit_hw_clks())
        out.append(self.emit_resets())
        out.append(self.emit_desc())
        out.append(self.emit_probe())

        return "".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate or report sun60i-a733 CCU output"
    )
    parser.add_argument(
        "--domain",
        choices=list(DOMAINS.keys()),
        default="main",
        help="CCU domain to generate (default: main)",
    )
    parser.add_argument(
        "--report",
        action="store_true",
        help="Print JSON metrics report to stderr",
    )
    parser.add_argument(
        "--no-output",
        action="store_true",
        help="Do not print generated C output",
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="Write generated C to the configured domain output",
    )
    parser.add_argument(
        "--output-file",
        type=Path,
        help="Write generated C to this path (requires --write)",
    )
    args = parser.parse_args()

    domain = DOMAINS[args.domain]

    upstream_template = domain.get("upstream_template")
    if upstream_template:
        template_path = Path(upstream_template)
        if not template_path.exists():
            print(f"Error: {template_path} not found", file=sys.stderr)
            return 1

        source = template_path.read_text()
        first_newline = source.find("\n")
        if first_newline < 0:
            print(f"Error: {template_path} is not C source", file=sys.stderr)
            return 1

        rendered = (
            source[: first_newline + 1]
            + "/*\n"
            + " * GENERATED FILE - DO NOT EDIT MANUALLY\n"
            + f" * Imported from the upstream A733 CCU v2 series: {template_path.name}\n"
            + " */\n"
            + source[first_newline + 1 :]
        )

        if args.output_file and not args.write:
            print("Error: --output-file requires --write", file=sys.stderr)
            return 1

        if args.write:
            output_path = args.output_file or domain["output_file"]
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(rendered)

        if not args.no_output:
            print(rendered, end="")
        if args.report:
            print(
                json.dumps(
                    {
                        "mode": "upstream-template",
                        "template": str(template_path),
                        "bytes": len(source),
                    },
                    indent=2,
                ),
                file=sys.stderr,
            )
        return 0

    data_dir = Path(__file__).parent / "data"
    primary_path = domain.get("data_file") or (data_dir / f"ccu-{args.domain}.json")
    extracted_path = domain.get("extracted_file")
    binding_path = domain.get("binding_path")

    # Fallback for main domain legacy paths
    if args.domain == "main":
        primary_path = data_dir / "ccu-main.json"
        extracted_path = data_dir / "ccu-main-extracted.json"

    if not primary_path.exists():
        print(f"Error: {primary_path} not found", file=sys.stderr)
        return 1

    primary = load_json(primary_path)
    extracted = (
        load_json(extracted_path)
        if extracted_path and extracted_path.exists()
        else {"clocks": []}
    )
    binding_ids = parse_binding_ids(binding_path) if binding_path else set()
    merged = merge_data(primary, extracted, binding_ids)

    gen = Generator(merged, domain)
    rendered = gen.render()

    if args.output_file and not args.write:
        print("Error: --output-file requires --write", file=sys.stderr)
        return 1
    if args.write:
        if gen.unsupported:
            print("Error: refusing to write unsupported clock entries", file=sys.stderr)
            return 1
        output_path = args.output_file or domain["output_file"]
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(rendered)

    if not args.no_output:
        print(rendered, end="")

    if args.report:
        metrics = build_metrics(merged, gen)
        print(json.dumps(metrics, indent=2), file=sys.stderr)

    if gen.unsupported:
        print("[generate_ccu] Unsupported clock entries:", file=sys.stderr)
        for item in sorted(set(gen.unsupported)):
            print(f"  - {item}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
