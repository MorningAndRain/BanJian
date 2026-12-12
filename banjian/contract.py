# -*- coding: utf-8 -*-
"""契约层：从参考板抽出一份可复用的电气意图，写成 JSON。"""

import hashlib
import json
import math
import os
import re

from . import __version__
from . import geometry as geometry_mod
from . import netlist as netlist_mod
from . import output
from . import sch

VERSION = 3
RULESET = 1

# 几何容差：线宽不低于参考板的 90%；差分对长度差最多比参考板多 50 mil
GEOMETRY_TOLERANCES = {"width_ratio": 0.9, "skew": 50.0}

# 引脚名里算「电源脚」的那些：决定哪些网络是电源轨
POWER_PINS = re.compile(
    r"^(?:\+?\d+V\d*|(?:[ADP]?VDD|[ADP]?VCC)[A-Z0-9_]*|VIN[A-Z0-9_]*|VOUT[A-Z0-9_]*"
    r"|VBAT[A-Z0-9_]*|VBUS[A-Z0-9_]*|VEE[A-Z0-9_]*|VSS[A-Z0-9_]*)$")
# 引脚名里算「地脚」的那些：要求接在地轨上
GROUND_PINS = re.compile(r"^(?:[ADP]?GND[A-Z0-9_]*|VSS[A-Z0-9_]*|0V)$")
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
# 地网：GND / AGND / DGND / PGND / GNDA / GND_P / VSS / VSSA / 0V ...
_GROUND_NET = re.compile(r"^(?:[ADP]?GND[A-Z0-9_]*|VSS[A-Z0-9_]*|0V)$", re.IGNORECASE)

# 差分对：``USB_DP`` / ``USB_DN``，也认 ``TX_P`` / ``TX_N``
_PAIR = re.compile(r"^(?P<base>[A-Za-z][A-Za-z0-9]*?)_(?P<role>DP|DN|[PN])$")
_PAIR_ROLE = {"DP": "P", "DN": "N", "P": "P", "N": "N"}

# 连接器位号前缀：J1 / CN2 / P3 / X4 / USB1 ...
CONNECTOR_PREFIXES = frozenset(("J", "CN", "CON", "P", "X", "USB"))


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


def value_of(attrs):
    """从原理图 COMPONENT 的属性里取物料值；取不到返回空串。"""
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


def _pairs_from_metadata(nets, metadata):
    groups = {}
    for net in nets:
        meta = metadata.get(net) or {}
        base = meta.get("differential") or ""
        positive = meta.get("positive")
        if not isinstance(base, str) or not base:
            continue
        if positive is True:
            role = "P"
        elif positive is False:
            role = "N"
        else:
            continue
        groups.setdefault(base, {})[role] = net
    return dict((base, pair) for base, pair in groups.items()
                if "P" in pair and "N" in pair)


def extract_geometry(copper, metadata=None):
    """参考板的铜箔实测：每个网的线宽下限、总长、过孔/层，以及差分对归属。

    存的是「参考板长什么样」，不是绝对下限——改版板跟它比，容差写在同一段里。
    差分对优先用 NET 记录里的原生 ``differentialName``/``isPositiveNet``，
    认不出时才退回网名正则。
    """
    stats = copper.stats()
    nets = {}
    for net in sorted(stats):
        nets[net] = {
            "width": stats[net]["width"],
            "length": stats[net]["length"],
            "vias": stats[net].get("vias", 0),
            "layers": list(stats[net].get("layers") or []),
        }
    pairs = _pairs_from_metadata(nets, metadata or {})
    used = set()
    for pair in pairs.values():
        used.update(pair.values())
    fallback = {}
    for net in nets:
        if net in used:
            continue
        match = _PAIR.match(net)
        if not match:
            continue
        base = match.group("base")
        role = _PAIR_ROLE[match.group("role")]
        fallback.setdefault(base, {})[role] = net
    for base, pair in fallback.items():
        if base not in pairs:
            pairs[base] = pair
    pairs = dict((base, pair) for base, pair in pairs.items()
                 if "P" in pair and "N" in pair)
    unsupported = getattr(copper, "unsupported", {}) or {}
    for base in sorted(pairs):
        for role, net in sorted(pairs[base].items()):
            if unsupported.get(net):
                raise ContractError(
                    "差分对 %s 的 %s 端 %s 含有 %d 个 POLY/ARC/POUR/FILL "
                    "铜箔图元；当前几何统计只支持 LINE/VIA，"
                    "无法可靠计算长度/线宽"
                    % (base, role, net, unsupported[net]))
    return {"tolerances": dict(GEOMETRY_TOLERANCES),
            "nets": nets,
            "pairs": dict(sorted(pairs.items()))}


def extract_connectors(pads):
    """连接器 pin → net 映射；只收已连接引脚，按位号和脚号排序。"""
    connectors = {}
    for pad in pads:
        if not pad.ref or not pad.net:
            continue
        matched = re.match(r"[A-Za-z]+", pad.ref)
        if not matched or matched.group(0).upper() not in CONNECTOR_PREFIXES:
            continue
        connectors.setdefault(pad.ref, {})[pad.num] = pad.net
    return dict((ref, dict(sorted(connectors[ref].items())))
                for ref in sorted(connectors))


def _source_hashes(project, pcb_index):
    """参考板的源文件指纹；哈希前统一换行，避免 Windows/Linux checkout 差异。"""
    paths = [project.pcbs[pcb_index][1]]
    paths.extend(path for _, _, path in project.sheets)
    if project.index_path:
        paths.append(project.index_path)
    sources = []
    for path in sorted(set(paths)):
        with open(path, "rb") as handle:
            raw = handle.read()
        raw = raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        sources.append({
            "path": os.path.relpath(path, project.root).replace("\\", "/"),
            "sha256": hashlib.sha256(raw).hexdigest(),
        })
    return sorted(sources, key=lambda item: item["path"])


def extract(project, catalog=None, pcb_index=0, allow_unnamed=False):
    """抽契约：网表给「谁接在哪个网」，原理图给「这个脚叫什么」。

    没有原理图时直接失败：只靠 PCB 抽出来的契约没有电源域和接口，
    检查会永远通过。引脚名缺失同理，宁可报错，不要给假绿灯。
    """
    if not project.pcbs:
        raise ContractError("工程里没有 PCB")
    if not 0 <= pcb_index < len(project.pcbs):
        raise ContractError("PCB 索引越界：%d（共 %d 块）"
                            % (pcb_index, len(project.pcbs)))
    pcb_name, pcb_path = project.pcbs[pcb_index]
    board = netlist_mod.pcb_netlist(pcb_path, pcb_name, project.root)
    copper = geometry_mod.read_copper(pcb_path, project.root)
    metadata = netlist_mod.net_metadata(pcb_path)
    if not project.sheets:
        raise ContractError(
            "没有原理图（sch/ 目录），抽不出引脚名和电源域；请先确认工程导出完整")
    pin_names = sch.project_pins(project)
    if not pin_names:
        raise ContractError(
            "%d 张原理图里没解析出任何位号，先确认 sch/ 目录结构对不对"
            % len(project.sheets))

    if catalog is None:
        catalog = {}
    if not isinstance(catalog, dict):
        raise ContractError("器件表必须是 JSON 对象")
    rails = {}
    power_nets = set()
    ground_nets = set()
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
            entry["value"] = value_of(label.get("attrs") or {})
        if POWER_PINS.match(name or "") or GROUND_PINS.match(name or ""):
            rails.setdefault(pad.net, {})
        if POWER_PINS.match(name or "") and pad.net:
            power_nets.add(pad.net)
        if GROUND_PINS.match(name or "") and pad.net:
            ground_nets.add(pad.net)

    unnamed = []
    for ref in sorted(components):
        entry = components[ref]
        if not any(pin.get("net") for pin in entry["pins"].values()):
            continue
        for num in sorted(entry["pins"]):
            pin = entry["pins"][num]
            if pin.get("net") and not pin.get("name"):
                unnamed.append("%s.%s" % (ref, num))
    if unnamed and not allow_unnamed:
        raise ContractError(
            "%d 个已连接引脚没有从原理图解析出引脚名（如 %s）。"
            "这些引脚会静默跳过电源/接口检查；确认原理图完整后，"
            "如确需接受，请加 --allow-unnamed"
            % (len(unnamed), "、".join(unnamed[:5])))

    known = catalog.get("rails") or {}
    for net in rails:
        voltage = known.get(net)
        if voltage is None:
            voltage = guess_voltage(net)
        rails[net] = {
            "voltage": voltage,
            # 同一网络既有电源脚又有地脚，说明参考板本身可能短路；不要把它
            # 判成地网，否则会把 GND 脚短到电源轨这种错误"合法化"。
            "ground": ((net in ground_nets and net not in power_nets)
                       or bool(_GROUND_NET.match(net or ""))),
        }

    return {
        "version": VERSION,
        "units": "mil",
        "ruleset": RULESET,
        "tool_version": __version__,
        "board": board.pcb,
        "sources": _source_hashes(project, pcb_index),
        "rails": rails,
        "components": {ref: components[ref] for ref in sorted(components)},
        "connectors": extract_connectors(board.pads),
        "interfaces": extract_interfaces(board.pads, rails),
        "geometry": extract_geometry(copper, metadata),
    }


def _finite_number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def _require(condition, message):
    if not condition:
        raise ContractError(message)


def _validate(data):
    """结构 + 交叉引用一起校验。契约要能被人手改，错误必须干净地报出来。"""
    units = data.get("units", "mil")
    _require(units == "mil", "units 只支持 mil（当前 %r）" % (units,))
    ruleset = data.get("ruleset")
    if ruleset is not None:
        _require(isinstance(ruleset, int) and not isinstance(ruleset, bool)
                 and ruleset >= 1, "ruleset 不是正整数")
        if ruleset != RULESET:
            raise ContractError(
                "契约规则集版本 %s 与当前工具 %s 不一致；请重新抽取并审阅契约"
                % (ruleset, RULESET))
    tool_version = data.get("tool_version")
    if tool_version is not None:
        _require(isinstance(tool_version, str), "tool_version 不是字符串")
    sources = data.get("sources")
    if sources is not None:
        _require(isinstance(sources, list), "sources 不是数组")
        for item in sources:
            _require(isinstance(item, dict), "sources 条目不是对象")
            _require(isinstance(item.get("path"), str) and item["path"],
                     "sources 条目的 path 不是非空字符串")
            sha = item.get("sha256")
            _require(isinstance(sha, str)
                     and re.fullmatch(r"[0-9a-fA-F]{64}", sha) is not None,
                     "sources 条目的 sha256 不是 64 位十六进制")

    rails = data["rails"]
    for name in sorted(rails):
        rail = rails[name]
        _require(isinstance(rail, dict), "rails.%s 不是对象" % name)
        voltage = rail.get("voltage")
        _require(voltage is None or _finite_number(voltage),
                 "rails.%s.voltage 不是有限数字" % name)
        _require(isinstance(rail.get("ground", False), bool),
                 "rails.%s.ground 不是布尔值" % name)

    components = data["components"]
    for ref in sorted(components):
        component = components[ref]
        _require(isinstance(component, dict), "components.%s 不是对象" % ref)
        _require(isinstance(component.get("value", ""), str),
                 "components.%s.value 不是字符串" % ref)
        pins = component.get("pins")
        _require(isinstance(pins, dict), "components.%s.pins 不是对象" % ref)
        for num in sorted(pins):
            pin = pins[num]
            _require(isinstance(pin, dict),
                     "components.%s.pins.%s 不是对象" % (ref, num))
            _require(isinstance(pin.get("net", ""), str),
                     "components.%s.pins.%s.net 不是字符串" % (ref, num))
            _require(isinstance(pin.get("name", ""), str),
                     "components.%s.pins.%s.name 不是字符串" % (ref, num))

    connectors = data.get("connectors")
    if connectors is not None:
        _require(isinstance(connectors, dict), "connectors 不是对象")
        for ref in sorted(connectors):
            pins = connectors[ref]
            _require(isinstance(pins, dict), "connectors.%s 不是对象" % ref)
            _require(ref in components, "connectors.%s 不在 components 里" % ref)
            for num in sorted(pins):
                _require(isinstance(pins[num], str),
                         "connectors.%s.%s 不是字符串" % (ref, num))
                _require(num in (components[ref].get("pins") or {}),
                         "connectors.%s.%s 不在 components 里" % (ref, num))

    interfaces = data["interfaces"]
    for bus in sorted(interfaces):
        spec = interfaces[bus]
        _require(isinstance(spec, dict), "interfaces.%s 不是对象" % bus)
        _require(isinstance(spec.get("type", ""), str),
                 "interfaces.%s.type 不是字符串" % bus)
        lines = spec.get("lines") or {}
        _require(isinstance(lines, dict), "interfaces.%s.lines 不是对象" % bus)
        for role in sorted(lines):
            _require(isinstance(lines[role], str),
                     "interfaces.%s.lines.%s 不是字符串" % (bus, role))
        members = spec.get("members") or {}
        _require(isinstance(members, dict), "interfaces.%s.members 不是对象" % bus)
        for ref in sorted(members):
            _require(isinstance(members[ref], dict),
                     "interfaces.%s.members.%s 不是对象" % (bus, ref))
            for num in sorted(members[ref]):
                _require(isinstance(members[ref][num], str),
                         "interfaces.%s.members.%s.%s 不是字符串" % (bus, ref, num))
        pullups = spec.get("pullups") or {}
        _require(isinstance(pullups, dict), "interfaces.%s.pullups 不是对象" % bus)
        for role in sorted(pullups):
            refs = pullups[role]
            _require(isinstance(refs, list)
                     and all(isinstance(ref, str) for ref in refs),
                     "interfaces.%s.pullups.%s 不是字符串列表" % (bus, role))

    geometry = data["geometry"]
    tolerances = geometry.get("tolerances") or {}
    _require(isinstance(tolerances, dict), "geometry.tolerances 不是对象")
    for key in sorted(tolerances):
        _require(_finite_number(tolerances[key]),
                 "geometry.tolerances.%s 不是有限数字" % key)
    nets = geometry.get("nets") or {}
    _require(isinstance(nets, dict), "geometry.nets 不是对象")
    for net in sorted(nets):
        stat = nets[net]
        _require(isinstance(stat, dict), "geometry.nets.%s 不是对象" % net)
        width = stat.get("width")
        _require(width is None or _finite_number(width),
                 "geometry.nets.%s.width 不是有限数字" % net)
        _require(_finite_number(stat.get("length")),
                 "geometry.nets.%s.length 不是有限数字" % net)
        if "vias" in stat:
            _require(isinstance(stat["vias"], int)
                     and not isinstance(stat["vias"], bool)
                     and stat["vias"] >= 0,
                     "geometry.nets.%s.vias 不是非负整数" % net)
        if "layers" in stat:
            _require(isinstance(stat["layers"], list)
                     and all(_finite_number(layer) for layer in stat["layers"]),
                     "geometry.nets.%s.layers 不是数字列表" % net)
    pairs = geometry.get("pairs") or {}
    _require(isinstance(pairs, dict), "geometry.pairs 不是对象")
    for base in sorted(pairs):
        pair = pairs[base]
        _require(isinstance(pair, dict), "geometry.pairs.%s 不是对象" % base)
        for role in sorted(pair):
            _require(isinstance(pair[role], str),
                     "geometry.pairs.%s.%s 不是字符串" % (base, role))

    for base in sorted(pairs):
        for role, net in sorted(pairs[base].items()):
            if net not in nets:
                raise ContractError(
                    "差分对 %s 的 %s 端 %s 不在 geometry.nets 里" % (base, role, net))
    for bus in sorted(interfaces):
        members = (interfaces[bus] or {}).get("members") or {}
        for ref in sorted(members):
            if ref not in components:
                raise ContractError("接口 %s 的成员 %s 不在 components 里" % (bus, ref))
            for num in sorted(members[ref]):
                if num not in (components[ref].get("pins") or {}):
                    raise ContractError(
                        "接口 %s 的成员 %s.%s 不在 components 里" % (bus, ref, num))


def _reject_constant(value):
    raise ContractError("契约里出现了非有限数值：%s" % value)


def load(path):
    with open(path, "r", encoding="utf-8-sig") as handle:
        data = json.load(handle, parse_constant=_reject_constant)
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
