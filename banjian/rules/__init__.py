# -*- coding: utf-8 -*-
"""规则包：每个模块导出 ``check(contract, netlist, catalog, ...) -> [finding]``。"""

import importlib
import inspect

MODULES = ("power", "interface", "geometry")


def load_all():
    rules = []
    for name in MODULES:
        rules.append(importlib.import_module("%s.%s" % (__name__, name)))
    return rules


def run(contract, netlist, catalog=None, only=None, geometry=None):
    """按模块声明的形参挑参数：电源/接口规则只吃契约和网表，几何规则还要铜箔实测。"""
    context = {"contract": contract, "netlist": netlist, "catalog": catalog,
               "geometry": geometry}
    findings = []
    for module in load_all():
        if only and module.__name__.rsplit(".", 1)[-1] not in only:
            continue
        accepted = inspect.signature(module.check).parameters
        findings.extend(module.check(**dict((key, value) for key, value in context.items()
                                            if key in accepted)))
    return findings
