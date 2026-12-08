# -*- coding: utf-8 -*-
"""几何规则 GEO001–GEO002。

官方 DRC 守的是绝对下限（这条线细于 RULE 里的 minTrack 就报）；这两条守的是
设计意图：同一个网络相对参考板是不是变细了、差分对是不是变歪了。线宽 5mil
在 8mil 的下限面前完全合法，可参考板本来按 6mil 走的，那就是改版板欠考虑。
"""

RULE_TITLES = {
    "GEO001": "线宽塌陷",
    "GEO002": "差分对不等长",
}


def _finding(rule, message, file=None, line=None, subject=None, expected=None,
             actual=None, nets=None):
    return {
        "rule": rule,
        "title": RULE_TITLES[rule],
        "severity": "error",
        "message": message,
        "file": file,
        "line": line,
        "subject": subject,
        "expected": expected,
        "actual": actual,
        "nets": list(nets or ()),
    }


def _anchor(netlist, net):
    """找不到走线时退到该网的一个焊盘上，至少让使用者点得进去。"""
    for pad in netlist.pads:
        if pad.net == net:
            return pad.file, pad.lineno
    return None, None


def check(contract, netlist, catalog=None, geometry=None):
    spec = contract.get("geometry") or {}
    tolerances = spec.get("tolerances") or {}
    reference = spec.get("nets") or {}
    stats = geometry or {}
    findings = []

    ratio = tolerances.get("width_ratio", 0.9)
    for net in sorted(reference):
        limit = reference[net].get("width")
        current = stats.get(net) or {}
        now = current.get("width")
        if not limit or not now or now >= limit * ratio:
            continue
        file, line = current.get("file"), current.get("line")
        if file is None:
            file, line = _anchor(netlist, net)
        findings.append(_finding(
            "GEO001",
            "%s 的线宽从参考板的 %.0f mil 塌到 %.0f mil，低于 %.0f%% 容差" % (
                net, limit, now, ratio * 100),
            file=file, line=line, subject=net,
            expected="%.0f mil" % limit, actual="%.0f mil" % now, nets=(net,)))

    tolerance = tolerances.get("skew", 50.0)
    for base in sorted(spec.get("pairs") or {}):
        pair = spec["pairs"][base]
        positive, negative = pair.get("P"), pair.get("N")
        if not positive or not negative:
            continue
        if positive not in reference or negative not in reference:
            continue
        ref_skew = abs(reference[positive]["length"] - reference[negative]["length"])
        now_p = (stats.get(positive) or {}).get("length")
        now_n = (stats.get(negative) or {}).get("length")
        if now_p is None or now_n is None:
            continue
        now_skew = abs(now_p - now_n)
        if now_skew - ref_skew <= tolerance:
            continue
        longer = positive if now_p >= now_n else negative
        file, line = stats[longer].get("file"), stats[longer].get("line")
        if file is None:
            file, line = _anchor(netlist, longer)
        findings.append(_finding(
            "GEO002",
            "差分对 %s 的两条线差 %.0f mil（参考板差 %.0f mil，容差 %.0f mil）" % (
                base, now_skew, ref_skew, tolerance),
            file=file, line=line, subject=base,
            expected="±%.0f mil" % (ref_skew + tolerance),
            actual="%.0f mil" % now_skew, nets=(positive, negative)))

    return findings
