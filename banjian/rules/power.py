# -*- coding: utf-8 -*-
"""电源域规则 PWR001–PWR004。

- PWR001 电源脚挂错轨：契约里某个电源脚接的轨，改版后换了。
- PWR002 电压域超限：电源脚所在轨的电压高于器件额定电压。
- PWR003 轨去耦缺失：电源轨上没有任何对地的电容。
- PWR004 使能脚连接漂移：EN/RST 这类脚不再是契约里的那个网络。
"""

from ..contract import ENABLE_PINS, GROUND_PINS, POWER_PINS

RULE_TITLES = {
    "PWR001": "电源脚挂错轨",
    "PWR002": "电压域超限",
    "PWR003": "轨去耦缺失",
    "PWR004": "使能脚连接漂移",
}


def _finding(rule, message, pad=None, ref=None, pin=None, expected=None, actual=None,
             severity="error"):
    item = {
        "rule": rule,
        "title": RULE_TITLES[rule],
        "severity": severity,
        "message": message,
        "ref": ref,
        "pin": pin,
        "expected": expected,
        "actual": actual,
    }
    if pad is not None:
        item["file"] = pad.file
        item["line"] = pad.lineno
    return item


def _voltage_limit(catalog, component, ref):
    """返回 (maxV, derating, 实际上限)；catalog 没给 maxV 时返回 (None, None, None)。"""
    parts = (catalog or {}).get("parts") or {}
    default_derating = (catalog or {}).get("derating", 1.0)
    for key in (component.get("value") or "", ref):
        spec = parts.get(key)
        if isinstance(spec, dict) and spec.get("maxV") is not None:
            derating = spec.get("derating", default_derating)
            if (not isinstance(derating, (int, float))
                    or isinstance(derating, bool)
                    or not 0 < derating <= 1):
                derating = 1.0
            return spec["maxV"], derating, spec["maxV"] * derating
    return None, None, None


def _ground_rails(contract):
    return set(name for name, rail in contract["rails"].items() if rail.get("ground"))


def _rail_voltage(contract, name, catalog=None):
    rail = contract["rails"].get(name) or {}
    if rail.get("voltage") is not None:
        return rail["voltage"]
    known = (catalog or {}).get("rails") or {}
    return known.get(name)


def _decoupled_in_reference(contract, rail_name, ground):
    """参考板契约里这条轨上有没有「一端本轨、另一端地」的电容。"""
    for ref, component in (contract.get("components") or {}).items():
        if not str(ref).startswith("C"):
            continue
        pins = (component or {}).get("pins") or {}
        nets = set(pin.get("net") for pin in pins.values() if pin.get("net"))
        if rail_name in nets and nets & ground:
            return True
    return False


def check(contract, netlist, catalog=None):
    findings = []
    pads = {(pad.ref, pad.num): pad for pad in netlist.pads}
    rails = contract["rails"]
    ground = _ground_rails(contract)

    for ref in sorted(contract["components"]):
        component = contract["components"][ref]
        expected_pins = component.get("pins") or {}
        for num in sorted(expected_pins):
            pin = expected_pins[num]
            name = pin.get("name") or ""
            expected_net = pin.get("net") or ""
            pad = pads.get((ref, num))
            if pad is None:
                continue
            if GROUND_PINS.match(name):
                # 契约没有地轨时（例如只有几何约束的契约）不要拿空集合报 PWR001；
                # 契约本身缺地轨由 INT 规则负责。
                if ground and pad.net not in ground:
                    findings.append(_finding(
                        "PWR001",
                        "%s.%s（%s）应接地，实际接 %s" % (ref, num, name, pad.net or "（悬空）"),
                        pad, ref, num, "地", pad.net))
            elif POWER_PINS.match(name) and expected_net in rails:
                if pad.net != expected_net:
                    findings.append(_finding(
                        "PWR001",
                        "%s.%s（%s）应接 %s，实际接 %s" % (ref, num, name, expected_net, pad.net or "（悬空）"),
                        pad, ref, num, expected_net, pad.net))
            elif ENABLE_PINS.match(name):
                if pad.net != expected_net:
                    findings.append(_finding(
                        "PWR004",
                        "%s.%s（%s）应接 %s，实际接 %s" % (ref, num, name, expected_net, pad.net or "（悬空）"),
                        pad, ref, num, expected_net, pad.net))

            maxv, derating, limit = _voltage_limit(catalog, component, ref)
            voltage = _rail_voltage(contract, pad.net, catalog)
            if limit is not None and voltage is not None and POWER_PINS.match(name):
                if voltage > limit + 1e-9:
                    if derating < 1.0:
                        message = (
                            "%s（%s）额定 %.3gV，按 %.0f%% 降额后上限 %.3gV，"
                            "却挂在 %s（%.3gV）上"
                            % (ref, component.get("value") or name, maxv,
                               derating * 100, limit, pad.net, voltage))
                    else:
                        message = ("%s（%s）额定 %.3gV，却挂在 %s（%.3gV）上"
                                   % (ref, component.get("value") or name,
                                      maxv, pad.net, voltage))
                    findings.append(_finding(
                        "PWR002", message, pad, ref, num, limit, voltage))

    caps_by_net = {}
    for pad in netlist.pads:
        if pad.ref.startswith("C") and pad.net:
            caps_by_net.setdefault(pad.net, []).append(pad)
    ends = {}
    for pad in netlist.pads:
        ends.setdefault(pad.ref, set()).add(pad.net)

    for name in sorted(rails):
        if name in ground:
            continue
        # 只在参考板本来就有去耦的轨上要求保留；不要对参考板自己都没要求的轨误报
        if not _decoupled_in_reference(contract, name, ground):
            continue
        fed = any(POWER_PINS.match((contract["components"].get(pad.ref, {}).get("pins", {})
                                    .get(pad.num, {}).get("name") or ""))
                  for pad in netlist.nodes.get(name, []))
        if not fed:
            continue
        decoupled = False
        for pad in caps_by_net.get(name, []):
            if ends.get(pad.ref, set()) & ground:
                decoupled = True
                break
        if not decoupled:
            findings.append(_finding(
                "PWR003",
                "电源轨 %s 上没有对地电容（参考板有）" % name,
                (netlist.nodes.get(name) or [None])[0], None, None, "对地电容", "无",
                severity="warning"))
    return findings
