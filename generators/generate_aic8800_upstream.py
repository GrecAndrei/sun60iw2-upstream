#!/usr/bin/env python3
"""Generate the AIC8800 driver from its templates and aic8800-upstream.json."""

import argparse
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "generators/data/aic8800-upstream.json"
TEMPLATES = ROOT / "generators/templates/aic8800"

# Markers in the templates, and the values in the JSON file that replace them
MARKERS = {
    "__BT_UART_SPEED__": "bt_uart_speed",
    "__HT_RX_HIGHEST__": "wifi_ht_rx_highest_mbps",
    "__RX_BUDGET__": "wifi_rx_budget",
    "__RX_DATA_PORT__": "wifi_rx_data_port_addr",
    "__RX_LEN_PORT__": "wifi_rx_len_port_addr",
    "__RX_WORK_MAX_BATCHES__": "wifi_rx_work_max_batches",
    "__TX_PORT__": "wifi_tx_port_addr",
    "__TX_QUEUE_LIMIT__": "wifi_tx_queue_limit",
    "__TX_QUEUE_WAKE_TH__": "wifi_tx_queue_wake_threshold",
    "__TX_REINIT_COOLDOWN_MS__": "wifi_tx_reinit_cooldown_ms",
    "__TX_REINIT_STALL_TH__": "wifi_tx_reinit_stall_threshold",
    "__TX_RETRY_DELAY_US__": "wifi_tx_retry_delay_us",
    "__TX_RETRY_MAX__": "wifi_tx_retry_max",
    "__VHT_MCS_MAP__": "wifi_vht_mcs_map",
    "__VHT_RX_HIGHEST__": "wifi_vht_rx_highest_mbps",
    "__WIFI_MAX_BANDWIDTH__": "wifi_max_bandwidth",
}


def replacements(data):
    def flags(key):
        # joined over several lines, as a C expression with line continuations
        return " | \\\n\t\t\t ".join(data[key]) or "0"

    values = {marker: str(data[key]) for marker, key in MARKERS.items()}
    values["__VENDOR__"] = data["sdio_id"]["vendor"]
    values["__DEVICE__"] = data["sdio_id"]["device"]
    values["__HT_CAP_FLAGS__"] = flags("wifi_ht_cap_flags")
    values["__HT_MCS32__"] = "0x01" if data["wifi_ht_mcs32"] else "0"
    values["__VHT_CAP_FLAGS__"] = flags("wifi_vht_cap_flags")
    # the whole template line is replaced, one line per firmware name
    values['\t\t"__FW_FALLBACKS__",'] = "\n".join(
        f'\t\t"{name}",' for name in data["wifi_fw_fallback_names"])
    return values


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--output-root", type=Path, default=ROOT / "generated/aic8800",
                        help="where to put the copy for review")
    args = parser.parse_args()

    data = json.loads(args.data.read_text())
    values = replacements(data)

    for template in sorted(p for p in TEMPLATES.rglob("*") if p.is_file()):
        name = template.relative_to(TEMPLATES)
        text = template.read_text()
        for marker, value in values.items():
            text = text.replace(marker, value)
        write(args.output_root / name, text)
        # kernel-files/ templates also go to their place in the source tree
        if name.parts[0] == "kernel-files":
            write(ROOT / name.relative_to("kernel-files"), text)

    with (args.output_root / "aic8800d80-bsp-debt.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, ["file", "symbol", "reason", "upstream_replacement"],
                                lineterminator="\n")
        writer.writeheader()
        writer.writerows(data["bsp_debt"])


if __name__ == "__main__":
    main()
