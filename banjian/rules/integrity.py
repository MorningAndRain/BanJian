# -*- coding: utf-8 -*-
"""契约完整性规则 INT001–INT003：契约和板必须对得上。

契约是从参考板抽的，改版板可能改了位号、删了引脚、换了网名。只要对不上，
电源/接口/几何规则就会静默跳过——那正是「检查通过，但板是错的」。这里把
对不上一律报出来，而不是让每条规则各自 ``continue``。

注意只查「契约里有、板上没有」。反过来（板上多出元件）不报：加测试点、
加结构件是合法改动，报了就是误报。
"""

RULE_TITLES = {
    "INT000": "契约没有可检查的约束",
    "INT001": "契约元件在板上不存在",
    "INT002": "契约引脚在板上不存在",
    "INT003": "契约网络在板上不存在",
}


def _finding(rule, message, subject=None):
    return {"rule": rule, "title": RULE_TITLES[rule], "severity": "error",
            "message": message, "subject": subject, "file": None, "line": None,
            "ref": None, "pin": None}


def check(contract, netlist):
    findings = []
    geometry = contract.get("geometry") or {}
    if not (contract.get("rails") or contract.get("interfaces")
            or geometry.get("nets") or geometry.get("pairs")):
        findings.append(_finding(
            "INT000", "契约里没有任何可检查的约束（电源轨/接口/几何全空）"))
    pads = set((pad.ref, pad.num) for pad in netlist.pads if pad.ref)
    refs = set(pad.ref for pad in netlist.pads if pad.ref)
    nets = set(pad.net for pad in netlist.pads if pad.net)

    for ref in sorted(contract["components"]):
        pins = (contract["components"][ref] or {}).get("pins") or {}
        if ref not in refs:
            findings.append(_finding(
                "INT001", "契约里的元件 %s 在板上找不到（位号改过或元件被删）" % ref, ref))
            continue
        for num in sorted(pins):
            if (ref, num) not in pads:
                findings.append(_finding(
                    "INT002", "契约里的引脚 %s.%s 在板上不存在" % (ref, num),
                    "%s.%s" % (ref, num)))

    wanted = set(contract["rails"])
    for item in (contract.get("interfaces") or {}).values():
        wanted.update((item.get("lines") or {}).values())
    for pair in ((contract.get("geometry") or {}).get("pairs") or {}).values():
        wanted.update(pair.values())
    for net in sorted(name for name in wanted if name):
        if net not in nets:
            findings.append(_finding(
                "INT003", "契约里的网络 %s 在板上找不到（网名改过或连接被删）" % net, net))
    return findings
