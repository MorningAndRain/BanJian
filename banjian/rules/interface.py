# -*- coding: utf-8 -*-
"""接口规则 IF001–IF002。

- IF001 线序/成员漂移：契约里某颗芯片的某根总线线，改版后换了脚位或者掉了成员。
- IF002 上拉归属漂移：总线上拉电阻缺失，或者被挪到另一根线上。

这两条是官方工具的空档：ERC 只校验「意图与网表一致」，不校验「哪根线该接哪个脚」。
"""

RULE_TITLES = {
    "IF001": "线序/成员漂移",
    "IF002": "上拉归属漂移",
    "IF003": "上拉电源轨漂移",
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


def _ends(netlist):
    ends = {}
    for pad in netlist.pads:
        if pad.ref:
            ends.setdefault(pad.ref, set()).add(pad.net)
    return ends


def _pullup_refs(ends, net, rails):
    """一端在本线、另一端在非地电源轨的电阻。"""
    ground = set(name for name, rail in rails.items() if rail.get("ground"))
    refs = []
    for ref in sorted(ends):
        nets = ends[ref]
        if not ref.startswith("R") or len(nets) != 2 or net not in nets:
            continue
        other = (nets - {net}).pop()
        if other in rails and other not in ground:
            refs.append(ref)
    return refs


def _pin_nets(component):
    return set(pin.get("net")
               for pin in ((component or {}).get("pins") or {}).values()
               if pin.get("net"))


def _contract_pullup_rail(contract, ref, line):
    nets = _pin_nets((contract.get("components") or {}).get(ref))
    if line not in nets or len(nets) != 2:
        return None
    return sorted(nets - {line})[0]


def _actual_pullup_rail(ends, ref, line, rails):
    nets = ends.get(ref) or set()
    if line not in nets or len(nets) != 2:
        return None
    other = sorted(nets - {line})[0]
    return other if other in rails else None


def check(contract, netlist, catalog=None):
    findings = []
    interfaces = contract.get("interfaces") or {}
    if not interfaces:
        return findings
    rails = contract.get("rails") or {}
    ends = _ends(netlist)
    pads_by_net = {}
    pads_by_pin = {}
    for pad in netlist.pads:
        if pad.ref:
            pads_by_pin[(pad.ref, pad.num)] = pad
        if pad.net:
            pads_by_net.setdefault(pad.net, []).append(pad)

    for bus in sorted(interfaces):
        spec = interfaces[bus]
        lines = spec.get("lines") or {}

        expected = {}
        for ref, roles in (spec.get("members") or {}).items():
            for pin, role in roles.items():
                expected.setdefault(role, {})[ref] = pin

        actual = {}
        for role, net in lines.items():
            actual[role] = {pad.ref: pad.num for pad in pads_by_net.get(net, []) if pad.ref}

        expected_pu = spec.get("pullups") or {}
        actual_pu = {role: _pullup_refs(ends, net, rails) for role, net in lines.items()}
        pulled = set()
        for refs in expected_pu.values():
            pulled.update(refs)
        for refs in actual_pu.values():
            pulled.update(refs)

        for role in sorted(expected):
            wants = expected[role]
            got = actual.get(role) or {}
            for ref in sorted(wants):
                if ref in pulled:
                    continue
                pad = pads_by_pin.get((ref, wants[ref]))
                if ref not in got:
                    now = (pad.net or "悬空") if pad else "未知"
                    findings.append(_finding(
                        "IF001",
                        "%s 不再接在 %s 的 %s 线上（参考板接第 %s 脚，该脚现在接 %s）" % (
                            ref, bus, role, wants[ref], now),
                        pad, ref, wants[ref], "第 %s 脚" % wants[ref], now))
                elif got[ref] != wants[ref]:
                    findings.append(_finding(
                        "IF001",
                        "%s 的 %s 接在第 %s 脚，参考板是第 %s 脚" % (ref, role, got[ref], wants[ref]),
                        pad, ref, wants[ref], "第 %s 脚" % wants[ref], "第 %s 脚" % got[ref]))
            for ref in sorted(got):
                if ref in wants or ref in pulled:
                    continue
                findings.append(_finding(
                    "IF001",
                    "%s 多接了一路 %s（参考板没有）" % (ref, role),
                    pads_by_pin.get((ref, got[ref])), ref, got[ref], "（无）", "第 %s 脚" % got[ref]))

        for role in sorted(expected_pu):
            for ref in expected_pu[role]:
                if ref in actual_pu.get(role, []):
                    line = lines.get(role)
                    if line:
                        expected_rail = _contract_pullup_rail(contract, ref, line)
                        actual_rail = _actual_pullup_rail(ends, ref, line, rails)
                        if (expected_rail and actual_rail
                                and expected_rail != actual_rail):
                            pad = next((item for item in pads_by_net.get(line, [])
                                        if item.ref == ref), None)
                            findings.append(_finding(
                                "IF003",
                                "%s 的上拉电源从 %s 挪到了 %s"
                                % (ref, expected_rail, actual_rail),
                                pad, ref, None, expected_rail, actual_rail))
                    continue
                moved_to = [other for other, net in sorted(lines.items())
                            if other != role and ref in _pullup_refs(ends, net, rails)]
                if moved_to:
                    pad = next((p for p in pads_by_net.get(lines[moved_to[0]], []) if p.ref == ref), None)
                    findings.append(_finding(
                        "IF002",
                        "%s 的上拉从 %s 挪到了 %s" % (ref, role, moved_to[0]),
                        pad, ref, None, role, moved_to[0]))
                else:
                    findings.append(_finding(
                        "IF002",
                        "%s 线上少了上拉 %s（参考板有）" % (role, ref),
                        None, ref, None, ref, "（缺失）"))
            for ref in actual_pu.get(role, []):
                if ref in expected_pu[role]:
                    continue
                if any(ref in expected_pu.get(other, []) for other in expected_pu if other != role):
                    continue
                findings.append(_finding(
                    "IF002",
                    "%s 多接了一颗上拉 %s（参考板没有）" % (role, ref),
                    None, ref, None, "（无）", ref))
    return findings
