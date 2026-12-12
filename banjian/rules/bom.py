# -*- coding: utf-8 -*-
"""BOM 规则 BOM001–BOM002：物料值漂移 / 无法核对。

契约里记了参考板的物料值；改版板原理图能解析出值时逐位号比对。
物料值缺失或原理图缺失时不要静默跳过——那正是"检查通过但物料换了"。
"""

from ..contract import value_of

RULE_TITLES = {
    "BOM001": "物料值漂移",
    "BOM002": "物料值无法核对",
}


def _finding(rule, message, pad=None, ref=None, expected=None, actual=None):
    item = {
        "rule": rule,
        "title": RULE_TITLES[rule],
        "severity": "error",
        "message": message,
        "ref": ref,
        "pin": None,
        "expected": expected,
        "actual": actual,
    }
    if pad is not None:
        item["file"] = pad.file
        item["line"] = pad.lineno
    return item


def _anchor(netlist, ref):
    for pad in netlist.pads:
        if pad.ref == ref:
            return pad
    return None


def check(contract, netlist, schematic=None):
    expected = {}
    for ref, component in (contract.get("components") or {}).items():
        value = (component or {}).get("value") or ""
        if value:
            expected[ref] = value
    if not expected:
        return []
    if not schematic:
        return [_finding(
            "BOM002",
            "契约要求核对 %d 个物料值，但改版板没有可解析的原理图" % len(expected))]

    findings = []
    for ref in sorted(expected):
        want = expected[ref]
        entry = schematic.get(ref)
        pad = _anchor(netlist, ref)
        if entry is None:
            findings.append(_finding(
                "BOM002",
                "%s 在改版板原理图里找不到，无法核对物料（参考板 %s）"
                % (ref, want), pad, ref, want, "（缺失）"))
            continue
        got = value_of(entry.get("attrs") or {})
        if not got:
            findings.append(_finding(
                "BOM002",
                "%s 的原理图物料值为空，无法核对（参考板 %s）"
                % (ref, want), pad, ref, want, "（空）"))
        elif got != want:
            findings.append(_finding(
                "BOM001",
                "%s 的物料从参考板的 %s 改成了 %s" % (ref, want, got),
                pad, ref, want, got))
    return findings
