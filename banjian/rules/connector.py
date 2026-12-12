# -*- coding: utf-8 -*-
"""连接器规则 CONN001：连接器 pin → net 漂移。

电源/地/使能脚已由 PWR001 管，总线成员已由 IF001 管；这里补的是
"普通信号脚"——比如 J1 的第 4 脚从 UART_TX 换到 UART_RX，网表结构
完全合法，但对外接口变了。
"""

from ..contract import ENABLE_PINS, GROUND_PINS, POWER_PINS

RULE_TITLES = {
    "CONN001": "连接器脚位漂移",
}


def _finding(rule, message, pad=None, ref=None, pin=None, expected=None, actual=None):
    item = {
        "rule": rule,
        "title": RULE_TITLES[rule],
        "severity": "error",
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


def _interface_pins(contract):
    covered = set()
    for bus in (contract.get("interfaces") or {}).values():
        members = (bus or {}).get("members") or {}
        for ref, pins in members.items():
            for num in pins:
                covered.add((ref, num))
    return covered


def check(contract, netlist):
    connectors = contract.get("connectors") or {}
    if not connectors:
        return []
    pads = dict(((pad.ref, pad.num), pad) for pad in netlist.pads if pad.ref)
    components = contract.get("components") or {}
    covered = _interface_pins(contract)
    findings = []

    for ref in sorted(connectors):
        pins = connectors[ref] or {}
        component = components.get(ref) or {}
        component_pins = component.get("pins") or {}
        for num in sorted(pins):
            if (ref, num) in covered:
                continue
            name = (component_pins.get(num) or {}).get("name") or ""
            if (POWER_PINS.match(name) or GROUND_PINS.match(name)
                    or ENABLE_PINS.match(name)):
                continue
            pad = pads.get((ref, num))
            if pad is None:
                continue
            expected, actual = pins[num], pad.net
            if actual != expected:
                findings.append(_finding(
                    "CONN001",
                    "%s 的第 %s 脚从 %s 改成了 %s"
                    % (ref, num, expected or "（空）", actual or "（空）"),
                    pad, ref, num, expected, actual))
    return findings
