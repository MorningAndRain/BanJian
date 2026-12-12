# -*- coding: utf-8 -*-
"""两份契约的差异：谁把约束放松了。

`bj check` 回答「这块板还符合契约吗」；`bj diff` 回答「契约本身被改了什么」——
签入前 review 用：挡住「删掉一条电源轨，检查就永远绿」这种改法。
"""

import json

# 只有这几类变化算「变松」，其余差异照常列出，但不阻断
LOOSER_TOLERANCES = ("width_ratio", "skew")


def _flatten(value, prefix=""):
    """把嵌套契约压成 {点分路径: 叶子值}；列表和标量都当叶子。"""
    if isinstance(value, dict):
        for key in value:
            for item in _flatten(value[key], "%s%s." % (prefix, key)):
                yield item
        return
    yield prefix[:-1], value


def _looser(path, kind, old, new):
    parts = path.split(".")
    if kind == "removed":
        if parts[0] == "rails" and len(parts) >= 2:
            return True
        if parts[0] == "components" and len(parts) >= 2:
            return True
        if parts[0] == "interfaces" and len(parts) >= 4 and parts[2] in ("members", "pullups"):
            return True
        if parts[0] == "geometry" and len(parts) >= 3 and parts[1] in ("nets", "pairs"):
            return True
        if parts[:2] == ["geometry", "tolerances"]:
            return True
        return False
    if kind != "changed":
        return False
    if parts[0] == "components" and len(parts) >= 3 and "pins" in parts:
        # 改掉期望的网或引脚名，等于让规则以后不再管这一脚
        return True
    if parts[0] == "interfaces" and len(parts) >= 4 and parts[2] == "pullups":
        # 上拉从「两根」减到「一根」也算丢约束
        return isinstance(old, list) and isinstance(new, list) and set(new) < set(old)
    if len(parts) == 3 and parts[:2] == ["geometry", "tolerances"] and parts[2] in LOOSER_TOLERANCES:
        try:
            before, after = float(old), float(new)
        except (TypeError, ValueError):
            return False
        # width_ratio 变小、skew 变大，都是「更容易过」
        return after < before if parts[2] == "width_ratio" else after > before
    return False


def _show(value):
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    if value is True:
        return "true"
    if value is False:
        return "false"
    if value is None:
        return "null"
    return str(value)


def _collapse_rails(changes, rails_after):
    """整条电源轨没了：别逐字段报，合成一条。"""
    kept, gone = [], set()
    for item in changes:
        parts = item["path"].split(".")
        if (item["kind"] == "removed" and parts[0] == "rails" and len(parts) >= 3
                and parts[1] not in rails_after):
            gone.add(parts[1])
            continue
        kept.append(item)
    for name in sorted(gone):
        kept.append({"path": "rails." + name, "kind": "removed", "old": None, "new": None,
                     "looser": True, "whole": True})
    return sorted(kept, key=lambda item: item["path"])


def _collapse_components(changes, components_after):
    """整个元件没了：别逐引脚报，合成一条。"""
    kept, gone = [], set()
    for item in changes:
        parts = item["path"].split(".")
        if (item["kind"] == "removed" and parts[0] == "components" and len(parts) >= 2
                and parts[1] not in components_after):
            gone.add(parts[1])
            continue
        kept.append(item)
    for ref in sorted(gone):
        kept.append({"path": "components." + ref, "kind": "removed", "old": None,
                     "new": None, "looser": True, "whole": True})
    return kept


def compare(old, new):
    """返回差异列表，每条带 path / kind / old / new / looser，按路径排序。"""
    before = dict(_flatten(old))
    after = dict(_flatten(new))
    changes = []
    for path in sorted(set(before) | set(after)):
        if path not in after:
            changes.append({"path": path, "kind": "removed", "old": before[path], "new": None,
                            "looser": _looser(path, "removed", before[path], None)})
        elif path not in before:
            changes.append({"path": path, "kind": "added", "old": None, "new": after[path],
                            "looser": False})
        elif before[path] != after[path]:
            changes.append({"path": path, "kind": "changed", "old": before[path],
                            "new": after[path],
                            "looser": _looser(path, "changed", before[path], after[path])})
    collapsed = _collapse_rails(changes, new.get("rails") or {})
    return _collapse_components(collapsed, new.get("components") or {})


def describe(change):
    """一行中文说明，给终端看。"""
    if change["kind"] == "removed":
        if change.get("whole"):
            kind = "整个元件" if change["path"].startswith("components.") else "整条电源轨"
            return "删除  %s（%s）" % (change["path"], kind)
        return "删除  %s = %s" % (change["path"], _show(change["old"]))
    if change["kind"] == "added":
        return "新增  %s = %s" % (change["path"], _show(change["new"]))
    return "修改  %s : %s → %s" % (change["path"], _show(change["old"]), _show(change["new"]))
