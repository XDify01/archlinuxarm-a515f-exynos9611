#!/usr/bin/env python3
"""Summarize A51 clock and VDD_INT snapshots without inferring DSP readiness."""
import argparse
from pathlib import Path
import re
import sys

CLOCK_STATES = {
    "present", "pmu-unavailable", "power-guard-rejected", "cmu-claimed",
    "cmu-unavailable", "unstable", "clock-config-unverified",
}
RAIL_STATES = {
    "present", "pmic-read-failed", "unstable", "unsupported-pmic-channel",
}
CLOCK_RAW = {
    "dispaud", "cpu_request", "cpu_status", "cpu_option", "pll", "pll_k",
    "audif_div", "bus_div", "bus_mux", "ref_user",
}
CLOCK_RATES = {"pll_out_hz", "audif_config_hz", "bus_config_hz"}
BUS_PARENTS = {"aud-pll-divider", "oscillator", "top-aud-reference-not-read"}
RAIL_RAW = {"b4ctrl", "b4out"}
RAIL_NUMS = {"mode", "selector_uv", "error"}


def snapshot(path, kind):
    with path.open("rb") as f:
        raw = f.read(4097)
    if len(raw) > 4096:
        raise ValueError("snapshot too large")
    lines = raw.decode("ascii").splitlines()
    marker = "a51-audio-clock-v1" if kind == "clock" else "a51-audio-vdd-int-v1"
    if not lines or lines.pop(0) != marker:
        raise ValueError(f"expected {kind} snapshot")
    data = {}
    for line in lines:
        key, sep, val = line.partition("=")
        if not sep or key in data:
            raise ValueError(f"duplicate or malformed {kind} field")
        if key == "status":
            if val not in (CLOCK_STATES if kind == "clock" else RAIL_STATES):
                raise ValueError(f"unknown {kind} status")
            data[key] = val
        elif kind == "clock" and key == "bus_parent":
            if val not in BUS_PARENTS:
                raise ValueError("unknown clock bus parent")
            data[key] = val
        elif key in (CLOCK_RAW if kind == "clock" else RAIL_RAW) and re.fullmatch(r"0x[0-9a-f]{1,8}", val):
            data[key] = int(val, 16)
        elif key in (CLOCK_RATES if kind == "clock" else RAIL_NUMS) and re.fullmatch(r"-?[0-9]{1,10}", val):
            data[key] = int(val, 10)
        else:
            raise ValueError(f"unknown or malformed {kind} field: {key}")
    if "status" not in data:
        raise ValueError(f"missing {kind} status")
    if data["status"] != "present":
        if kind == "clock" and set(data) & (CLOCK_RATES | {"bus_parent"}):
            raise ValueError("a rejected capture cannot have decoded rates")
        if kind == "rail" and set(data) - {"status", "error"}:
            raise ValueError("a rejected capture cannot have a decoded selector")
        return data
    expected = (CLOCK_RAW | CLOCK_RATES | {"status", "bus_parent"}) if kind == "clock" else (RAIL_RAW | {"status", "mode", "selector_uv"})
    if set(data) != expected:
        raise ValueError(f"incomplete {kind} snapshot")
    if kind == "clock":
        if (data["dispaud"] & 15 != 15 or data["cpu_request"] not in (0, 1) or
                data["cpu_status"] != 0x10010000 or data["cpu_option"] != 0 or
                not 0 < data["pll_out_hz"] <= 3000000000 or
                not 0 < data["audif_config_hz"] <= data["pll_out_hz"] or
                ((data["bus_config_hz"] == 0) !=
                 (data["bus_parent"] == "top-aud-reference-not-read")) or
                not 0 <= data["bus_config_hz"] <= max(26000000, data["pll_out_hz"])):
            raise ValueError("inconsistent clock data")
    elif (not 0 <= data["b4ctrl"] <= 255 or not 0 <= data["b4out"] <= 255 or
          data["mode"] != (data["b4ctrl"] >> 6) or
          data["selector_uv"] != 300000 + 6250 * data["b4out"]):
        raise ValueError("inconsistent VDD_INT data")
    return data


def stable(paths, kind):
    first, second = (snapshot(path, kind) for path in paths)
    if first != second:
        raise ValueError(f"{kind} snapshots disagree")
    return first


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("clock", nargs=2, type=Path, help="two clock snapshots")
    p.add_argument("--vdd-int", nargs=2, type=Path, help="two optional VDD_INT snapshots")
    args = p.parse_args()
    try:
        clock = stable(args.clock, "clock")
        rail = stable(args.vdd_int, "rail") if args.vdd_int else None
    except (OSError, ValueError) as err:
        print(f"INVALID: {err}", file=sys.stderr)
        return 1
    print(f"Clock snapshot: {clock['status']}.")
    if clock["status"] == "present":
        print(f"PLL output configuration: {clock['pll_out_hz']} Hz; "
              f"AUDIF configuration: {clock['audif_config_hz']} Hz.")
        if clock["bus_config_hz"]:
            print(f"Bus configuration: {clock['bus_config_hz']} Hz via {clock['bus_parent']}.")
        else:
            print("Bus selects the TOP reference; its rate was not read.")
    if rail:
        print(f"VDD_INT snapshot: {rail['status']}.")
        if rail["status"] == "present":
            print(f"BUCK4 VDD_INT selector: {rail['selector_uv']} µV (mode {rail['mode']}); "
                  "not a voltage measurement or a verified AUD DSP rail.")
    print("AUD DVFS gear and DSP supply are unverified; no DSP boot authorized.")
    return 0 if clock["status"] == "present" and (rail is None or rail["status"] == "present") else 2


if __name__ == "__main__":
    sys.exit(main())
