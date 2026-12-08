# -*- coding: utf-8 -*-
"""把检查结果写成 SARIF 2.1.0 —— GitHub 代码扫描认识这个格式。"""

import importlib
import json
from urllib.parse import quote

from . import rules as rules_package

SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
VERSION = "2.1.0"
REPO = "https://github.com/MorningAndRain/BanJian"
DOCS = {"PWR": "案例A-电源域.md", "IF": "案例B-接口.md", "GEO": "案例C-几何.md"}
LEVELS = ("none", "note", "warning", "error")


def _help_uri(rule_id):
    doc = DOCS.get(rule_id[:3])
    if not doc:
        return REPO
    return "%s/blob/main/%s" % (REPO, quote(doc))


def rule_metadata():
    """所有规则的中文标题，顺序稳定（按模块、按规则号）。"""
    metadata = []
    for name in rules_package.MODULES:
        module = importlib.import_module(".rules." + name, "banjian")
        for rule_id in sorted(module.RULE_TITLES):
            metadata.append({
                "id": rule_id,
                "shortDescription": {"text": module.RULE_TITLES[rule_id]},
                "helpUri": _help_uri(rule_id),
            })
    return metadata


def _result(item, index, base):
    result = {
        "ruleId": item["rule"],
        "level": item.get("severity") if item.get("severity") in LEVELS else "warning",
        "message": {"text": item["message"]},
    }
    if item["rule"] in index:
        result["ruleIndex"] = index[item["rule"]]
    if item.get("file"):
        result["locations"] = [{
            "physicalLocation": {
                "artifactLocation": {"uri": base + item["file"].replace("\\", "/"),
                                     "uriBaseId": "SRCROOT"},
                "region": {"startLine": item.get("line") or 1},
            }
        }]
    extra = {key: item[key] for key in ("title", "subject", "expected", "actual", "nets")
             if item.get(key) not in (None, "", [])}
    if extra:
        result["properties"] = extra
    return result


def build(findings, version, base=""):
    """base 是工程目录相对仓库根的前缀，例如 ``tests/fixtures/case_c/revb/``。"""
    metadata = rule_metadata()
    index = {rule["id"]: position for position, rule in enumerate(metadata)}
    return {
        "$schema": SCHEMA,
        "version": VERSION,
        "runs": [{
            "tool": {"driver": {
                "name": "板鉴 bj",
                "informationUri": REPO,
                "semanticVersion": version,
                "rules": metadata,
            }},
            "results": [_result(item, index, base) for item in findings],
        }],
    }


def write(findings, path, version, base=""):
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(build(findings, version, base), handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return path
