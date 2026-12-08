# -*- coding: utf-8 -*-
"""规则包：每个模块导出 ``check(contract, netlist, catalog) -> [finding]``。"""

import importlib

MODULES = ("power", "interface")


def load_all():
    rules = []
    for name in MODULES:
        rules.append(importlib.import_module("%s.%s" % (__name__, name)))
    return rules


def run(contract, netlist, catalog=None, only=None):
    findings = []
    for module in load_all():
        if only and module.__name__.rsplit(".", 1)[-1] not in only:
            continue
        findings.extend(module.check(contract, netlist, catalog))
    return findings
