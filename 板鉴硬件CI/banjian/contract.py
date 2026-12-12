# -*- coding: utf-8 -*-
"""契约层：从参考板抽出一份可复用的电气意图，写成 JSON。"""

import json
import re

from . import geometry as geometry_mod
from . import netlist as netlist_mod
from . import output
from . import sch

VERSION = 3

# 几何容差：线宽不低于参考板的 90%；差分对长度差最多比参考板多 50 mil
GEOMETRY_TOLERANCES = {"width_ratio": 0.9, "skew": 50.0}

# 引脚名里算「电源脚」的那些：决定哪些网络是电源轨
POWER_PINS = re.compile(
    r"^(?:\+?\d+V\d*|V?DD[A-Z0-9_]*|V?CC[A-Z0-9_]*|VIN[A-Z0-9_]*|VOUT[A-Z0-9_]*"
    r"|VBAT[A-Z0-9_]*|VBUS[A-Z0-9_]*|VDDA|AVDD|DVDD|VEE[A-Z0-9_]*|VSS[A-Z0-9_]*)$")
# 引脚名里算「地脚」的那些：要求接在地轨上
GROUND_PINS = re.compile(r"^(?:GND|AGND|DGND|VSS|VSSA|GNDA|0V)$")
# 引脚名里算「使能/复位脚」的那些：要求连接不漂移
ENABLE_PINS = re.compile(
    r"^(?:[nN]?RST[A-Z0-9_]*|[nN]?RESET[A-Z0-9_]*|EN(?:_[A-Z0-9]+|[0-9]+)?"
    r"|ENABLE|STBY|SHDN|PWR_EN|PDWN|PDN)$")

# 总线：网名后缀 → 角色；一条总线至少凑齐两个角色才算接口
BUS_ROLES = (
    ("i2c", ("SCL", "SDA")),
    ("spi", ("SCK", "MOSI", "MISO", "CS")),
    ("uart", ("TX", "RX")),
)
_LINE = re.compile(r"^(?P<bus>[A-Za-z][A-Za-z0-9]*)_(?P<role>SCL|SDA|SCK|MISO|MOSI|CS|TX|RX)$")

_RAIL_VOLTAGE = re.compile(r"^(\d+)V(\d*)$")
# 地网：GND / AGND / DGND / GNDA / VSS / VSSA / 0V
_GROUND_NET = re.compile(r"^(?:[AD]?GND|VSS[A-Z]*|0V)$", re.IGNORECASE)

# 差分对：``USB_DP`` / ``USB_DN``，也认 ``TX_P`` / ``TX_N``
_PAIR = re.compile(r"^(?P<base>[A-Za-z][A-Za-z0-9]*?)_(?P<role>DP|DN|[PN])$")
_PAIR_ROLE = {"DP": "P", "DN": "N", "P": "P", "N": "N"}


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


def _interface_type(roles):
    for kind, known in BUS_ROLES:
        if len(roles) >= 2 and roles <= set(known):
            return kind
    return None


def _pullups(pads, lines, rails):
    """每条线上「一端在本线、另一端在非地电源轨」的电阻。"""
    ground = set(name for name, rail in rails.items() if rail.get("ground"))
    ends = {}
    for pad in pads:
        if pad.ref:
            ends.setdefault(pad.ref, set()).add(pad.net)
    pullups = {}
    for role, net in lines.items():
        refs = []
        for ref in sorted(ends):
            other = ends[ref] - {net}
            if not ref.startswith("R") or len(ends[ref]) != 2 or net not in ends[ref]:
                continue
            rail = other.pop()
            if rail in rails and rail not in ground:
                refs.append(ref)
        pullups[role] = refs
    return pullups


def extract_interfaces(pads, rails):
    """按网名把总线归组：``I2C_SCL`` + ``I2C_SDA`` → 一条 I2C 接口。

    这层是官方工具没有的：它只知道「谁和谁在一个网」，不知道
    「这两根线是一对差分以外的总线，芯片的哪个脚应该接哪根线」。
    """
    groups = {}
    for pad in pads:
        match = _LINE.match(pad.net or "")
        if not pad.ref or not match:
            continue
        groups.setdefault(match.group("bus"), {})[match.group("role")] = pad.net
    interfaces = {}
    for bus, lines in groups.items():
        kind = _interface_type(set(lines))
        if not kind:
            continue
        members = {}
        for role, net in lines.items():
            for pad in pads:
                if pad.net == net:
                    members.setdefault(pad.ref, {})[pad.num] = role
        interfaces[bus] = {
            "type": kind,
            "lines": dict(sorted(lines.items())),
            "members": {ref: dict(sorted(members[ref].items())) for ref in sorted(members)},
            "pullups": _pullups(pads, lines, rails),
        }
    return interfaces


def extract_geometry(copper):
    """参考板的铜箔实测：每个网的线宽下限与总长、差分对归属。

    存的是「参考板长什么样」，不是绝对下限——改版板跟它比，容差写在同一段里。
    """
    stats = copper.stats()
    nets = {}
    for net in sorted(stats):
        nets[net] = {"width": stats[net]["width"], "length": stats[net]["length"]}
    pairs = {}
    for net in nets:
        match = _PAIR.match(net)
        if not match:
            continue
        pairs.setdefault(match.group("base"), {})[_PAIR_ROLE[match.group("role")]] = net
    pairs = dict((base, pair) for base, pair in pairs.items() if "P" in pair and "N" in pair)
    return {"tolerances": dict(GEOMETRY_TOLERANCES),
            "nets": nets,
            "pairs": dict(sorted(pairs.items()))}


def extract(project, catalog=None, pcb_index=0):
    """抽契约：网表给「谁接在哪个网」，原理图给「这个脚叫什么」。"""
    boards = netlist_mod.project_netlist(project)
    if not boards:
        raise ContractError("工程里没有 PCB")
    board = boards[pcb_index]
    copper = geometry_mod.read_copper(project.pcbs[pcb_index][1], project.root)
    pin_names = {}
    if project.sheets:
        pin_names = sch.project_pins(project)
        if not pin_names:
            raise ContractError(
                "%d 张原理图里没解析出任何位号，先确认 sch/ 目录结构对不对"
                % len(project.sheets))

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
        if POWER_PINS.match(name or "") or GROUND_PINS.match(name or ""):
            rails.setdefault(pad.net, {})

    known = catalog.get("rails") or {}
    for net in rails:
        voltage = known.get(net)
        if voltage is None:
            voltage = guess_voltage(net)
        rails[net] = {"voltage": voltage, "ground": bool(_GROUND_NET.match(net or ""))}

    return {
        "version": VERSION,
        "board": board.pcb,
        "rails": rails,
        "components": {ref: components[ref] for ref in sorted(components)},
        "interfaces": extract_interfaces(board.pads, rails),
        "geometry": extract_geometry(copper),
    }


def _validate(data):
    """契约内部自洽：差分对和接口成员都得指着真实存在的条目。"""
    geometry = data["geometry"]
    nets = geometry.get("nets") or {}
    for base in sorted(geometry.get("pairs") or {}):
        for role, net in sorted(geometry["pairs"][base].items()):
            if net not in nets:
                raise ContractError(
                    "差分对 %s 的 %s 端 %s 不在 geometry.nets 里" % (base, role, net))
    components = data["components"]
    for bus in sorted(data.get("interfaces") or {}):
        members = (data["interfaces"][bus] or {}).get("members") or {}
        for ref in sorted(members):
            if ref not in components:
                raise ContractError("接口 %s 的成员 %s 不在 components 里" % (bus, ref))
            for num in sorted(members[ref]):
                if num not in (components[ref].get("pins") or {}):
                    raise ContractError(
                        "接口 %s 的成员 %s.%s 不在 components 里" % (bus, ref, num))


def load(path):
    with open(path, "r", encoding="utf-8-sig") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ContractError("契约顶层不是对象：%s" % type(data).__name__)
    if data.get("version") != VERSION:
        raise ContractError("契约版本不支持：%r（本工具只认 %d）" % (data.get("version"), VERSION))
    for key in ("rails", "components", "interfaces", "geometry"):
        if not isinstance(data.get(key), dict):
            raise ContractError("契约缺少 %s 段（或不是对象）" % key)
    if not data["components"]:
        raise ContractError("契约的 components 是空的")
    _validate(data)
    return data


def dump(contract, path):
    return output.dump_json(contract, path)
