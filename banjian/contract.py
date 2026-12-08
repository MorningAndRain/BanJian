# -*- coding: utf-8 -*-
"""契约层：从参考板抽出一份可复用的电气意图，写成 JSON。"""

import json
import re

from . import netlist as netlist_mod
from . import sch

VERSION = 1

# 引脚名里算「电源脚」的那些：决定哪些网络是电源轨
POWER_PINS = re.compile(r"^(V?DD|V?CC|VIN|VOUT|VBAT|VBUS|V\d+V\d*|VDDA|AVDD|DVDD|VEE|VSS)$")
# 引脚名里算「使能/复位脚」的那些：要求连接不漂移
ENABLE_PINS = re.compile(r"^(EN|ENABLE|RST|RESET|NRST|STBY|SHDN|PWR_EN|PDWN)$")

_RAIL_VOLTAGE = re.compile(r"^(\d+)V(\d*)$")


class ContractError(ValueError):
    pass


def guess_voltage(name):
    """``3V3`` → 3.3，``5V`` → 5.0，``1V8`` → 1.8；猜不出来返回 None。"""
    match = _RAIL_VOLTAGE.match(name or "")
    if not match:
        return None
    whole, frac = match.group(1), match.group(2)
    if not frac:
        return float(whole)
    return float(whole + "." + frac)


def _value_of(attrs):
    for key in ("Value", "Name", "Value2"):
        if attrs.get(key):
            return str(attrs[key])
    return ""


def extract(project, catalog=None, pcb_index=0):
    """抽契约：网表给「谁接在哪个网」，原理图给「这个脚叫什么」。"""
    boards = netlist_mod.project_netlist(project)
    if not boards:
        raise ContractError("工程里没有 PCB")
    board = boards[pcb_index]
    pin_names = {}
    if project.sheets:
        pin_names = sch.sheet_pins(project.sheets[0][2])

    catalog = catalog or {}
    rails = {}
    components = {}
    for pad in board.pads:
        ref = pad.ref
        if not ref:
            continue
        entry = components.setdefault(ref, {"value": "", "pins": {}})
        label = pin_names.get(ref, {})
        name = (label.get("pins") or {}).get(pad.num, "")
        entry["pins"][pad.num] = {"net": pad.net, "name": name}
        if not entry["value"]:
            entry["value"] = _value_of(label.get("attrs") or {})
        if POWER_PINS.match(name or ""):
            rails.setdefault(pad.net, {})
        if name == "GND":
            rails.setdefault(pad.net, {})

    known = catalog.get("rails") or {}
    for net in rails:
        voltage = known.get(net)
        if voltage is None:
            voltage = guess_voltage(net)
        rails[net] = {"voltage": voltage,
                      "ground": net in ("GND", "AGND", "DGND", "VSS") or net.lower() == "gnd"}

    return {
        "version": VERSION,
        "board": board.pcb,
        "rails": rails,
        "components": {ref: components[ref] for ref in sorted(components)},
    }


def load(path):
    with open(path, "r", encoding="utf-8-sig") as handle:
        data = json.load(handle)
    if data.get("version") != VERSION:
        raise ContractError("契约版本不支持：%r（本工具只认 %d）" % (data.get("version"), VERSION))
    if not isinstance(data.get("components"), dict) or not isinstance(data.get("rails"), dict):
        raise ContractError("契约缺少 components / rails 段")
    return data


def dump(contract, path):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(contract, handle, ensure_ascii=False, indent=2, sort_keys=False)
