#!/usr/bin/env python3
"""Notify about kernel.org releases; never download kernels or change the board."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.request

FEED_URL = "https://www.kernel.org/releases.json"
BASELINE = "7.4"
MAX_FEED_BYTES = 1024 * 1024


def version(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d+\.\d+(?:\.\d+)?", value):
        raise ValueError(f"invalid stable version: {value!r}")
    parts = tuple(int(part) for part in value.split("."))
    return parts if len(parts) == 3 else (*parts, 0)


def read_feed(path):
    if path:
        data = Path(path).read_bytes()
    else:
        request = urllib.request.Request(FEED_URL, headers={"User-Agent": "a733-release-monitor/1"})
        with urllib.request.urlopen(request, timeout=15) as response:
            # one byte over the limit, so that a larger feed is seen as too big
            data = response.read(MAX_FEED_BYTES + 1)
    if len(data) > MAX_FEED_BYTES:
        raise ValueError("release feed exceeds size limit")
    return json.loads(data)


def alerts(feed, baseline):
    current = version(baseline)
    latest = feed["latest_stable"]["version"]
    latest_version = version(latest)
    releases = feed["releases"]
    if not isinstance(releases, list) or not releases:
        raise ValueError("release list is missing or empty")
    maintained = []
    for release in releases:
        if not isinstance(release, dict):
            raise ValueError("invalid release record")
        moniker = release.get("moniker")
        # kernel.org lists a new X.Y as mainline until its first stable update.
        new_release = moniker == "mainline" and release.get("version") == latest
        if moniker not in ("stable", "longterm") and not new_release:
            continue
        parsed = version(release["version"])
        eol = release.get("iseol", False)
        if not isinstance(eol, bool):
            raise ValueError("invalid end-of-life flag")
        maintained.append((release, parsed, eol))
    if not any(r["moniker"] in ("stable", "mainline") and r["version"] == latest
               for r, _, _ in maintained):
        raise ValueError("latest stable disagrees with release list")
    result = []
    branch = ".".join(str(part) for part in current[:2])
    same_branch = [(r, v, eol) for r, v, eol in maintained if v[:2] == current[:2]]
    if not same_branch:
        result.append((f"unlisted:{branch}",
                       f"Linux {branch} is no longer listed by kernel.org; check maintenance/EOL status."))
    else:
        release, newest, eol = max(same_branch, key=lambda item: item[1])
        if eol:
            result.append((f"eol:{branch}", f"Linux {branch} is marked end-of-life by kernel.org."))
        if newest > current:
            name = release["version"]
            result.append((f"patch:{name}", f"Linux {name} is available; configured baseline is {baseline}."))
    if latest_version[:2] > current[:2]:
        # Notify once per new branch, rather than every patch of that branch.
        new_branch = ".".join(str(part) for part in latest_version[:2])
        result.append((f"branch:{new_branch}", f"New stable branch Linux {new_branch}; latest stable is {latest}."))
    return result, latest


def save_state(path, state):
    path.parent.mkdir(parents=True, exist_ok=True)
    # write a temporary file in the same directory, then rename it over the old state
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
            name = stream.name
            json.dump(state, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if name and os.path.exists(name):
            os.unlink(name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", default=BASELINE,
                        help="host integration baseline, NOT an assertion about the board (default: %(default)s)")
    parser.add_argument("--state", type=Path, default=Path(os.environ.get(
        "XDG_STATE_HOME", str(Path.home() / ".local/state"))) / "a733-kernel-monitor/state.json")
    parser.add_argument("--feed-file", type=Path, help="local JSON fixture for offline checks")
    parser.add_argument("--desktop-notify", action="store_true", help="also deliver new alerts with notify-send")
    args = parser.parse_args()
    try:
        findings, latest = alerts(read_feed(args.feed_file), args.baseline)
        state = json.loads(args.state.read_text()) if args.state.exists() else {}
        if not isinstance(state, dict):
            raise ValueError("invalid state object")
        # alerts seen for another baseline are sent again
        seen = state.get("seen", []) if state.get("baseline") == args.baseline else []
        if not isinstance(seen, list) or not all(isinstance(item, str) for item in seen):
            raise ValueError("invalid notification state")
        fresh = [(key, message) for key, message in findings if key not in seen]
        # a failed notification raises here, so its alerts are not saved as seen
        if fresh and args.desktop_notify:
            subprocess.run(["notify-send", "A733 kernel release monitor",
                            "\n".join(message for _, message in fresh)], check=True, timeout=10)
        for _, message in fresh:
            print("ALERT: " + message, flush=True)
        if not fresh:
            print(f"No new alerts. Baseline={args.baseline}; latest stable={latest}.")
        save_state(args.state, {"baseline": args.baseline,
                               "seen": sorted(set(seen) | {key for key, _ in fresh}),
                               "latest_stable": latest})
        return 0
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f"Kernel release check failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
