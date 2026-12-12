# -*- coding: utf-8 -*-
"""规则包：每个模块导出 ``check(contract, netlist, catalog, ...) -> [finding]``。"""

import importlib
import inspect
import re

MODULES = ("integrity", "power", "interface", "geometry", "bom", "connector")


def load_all():
    rules = []
    for name in MODULES:
        rules.append(importlib.import_module("%s.%s" % (__name__, name)))
    return rules


def rule_prefix(code):
    """PWR001 -> PWR，IF001 -> IF。"""
    matched = re.match(r"[A-Za-z]+", code or "")
    return matched.group(0) if matched else (code or "")[:3]


def known_prefixes():
    """所有规则号的字母前缀，例如 PWR / IF / GEO / INT / BOM。"""
    codes = set()
    for module in load_all():
        codes.update(getattr(module, "RULE_TITLES", {}))
    return sorted({rule_prefix(code) for code in codes})


def modules_for_prefixes(prefixes):
    """PWR -> power、IF -> interface 等，用于只加载/执行选中的规则族。"""
    wanted = set(prefixes)
    selected = set()
    for module in load_all():
        if any(rule_prefix(code) in wanted
               for code in getattr(module, "RULE_TITLES", {})):
            selected.add(module.__name__.rsplit(".", 1)[-1])
    return selected


def run(contract, netlist, catalog=None, only=None, geometry=None, schematic=None):
    """按模块声明的形参挑参数：电源/接口规则只吃契约和网表，几何规则还要铜箔实测。"""
    context = {"contract": contract, "netlist": netlist, "catalog": catalog,
               "geometry": geometry, "schematic": schematic}
    findings = []
    for module in load_all():
        if only and module.__name__.rsplit(".", 1)[-1] not in only:
            continue
        accepted = inspect.signature(module.check).parameters
        findings.extend(module.check(**dict((key, value) for key, value in context.items()
                                            if key in accepted)))
    return findings
