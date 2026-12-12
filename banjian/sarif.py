# -*- coding: utf-8 -*-
"""把检查结果写成 SARIF 2.1.0 —— GitHub 代码扫描认识这个格式。"""

import hashlib
import importlib
import json
import re

from . import output
from . import rules as rules_package

SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
VERSION = "2.1.0"
REPO = "https://github.com/MorningAndRain/BanJian"
DOCS = {"PWR": "案例A-电源域.md", "IF": "案例B-接口.md",
        "GEO": "案例C-几何.md", "INT": "项目说明.md",
        "BOM": "项目说明.md", "CONN": "项目说明.md"}
LEVELS = ("none", "note", "warning", "error")
MAX_TEXT = 400

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MD_LINK = re.compile(r"\[([^\]]*)\]\(([^)]*)\)")


def _text(value):
    """GitHub 把 message 当 Markdown 渲染：去掉控制字符、压平换行、掐掉超长尾巴。"""
    text = _CONTROL.sub("", "%s" % value).replace("\r", " ").replace("\n", " ")
    text = _MD_LINK.sub(r"\\[\1\\](\2)", text)
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT - 1] + "…"
    return text


def _help_uri(rule_id):
    doc = DOCS.get(rules_package.rule_prefix(rule_id))
    if not doc:
        return REPO
    return "%s/blob/main/%s" % (REPO, doc.replace(" ", "%20"))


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


def _fingerprint(item, uri):
    """行号会漂，指纹不能漂：用「规则 + 文件 + 文案」定身份。"""
    raw = "%s|%s|%s" % (item["rule"], uri, item.get("message") or "")
    return {"primaryLocationLineHash": hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]}


def _line(item):
    try:
        number = int(item.get("line") or 1)
    except (TypeError, ValueError):
        number = 1
    return max(1, number)


def _result(item, index, base):
    result = {
        "ruleId": item["rule"],
        "level": item.get("severity") if item.get("severity") in LEVELS else "warning",
        "message": {"text": _text(item["message"])},
    }
    if item["rule"] in index:
        result["ruleIndex"] = index[item["rule"]]
    if item.get("file"):
        uri = base + item["file"].replace("\\", "/")
        result["locations"] = [{
            "physicalLocation": {
                "artifactLocation": {"uri": uri.replace(" ", "%20"), "uriBaseId": "SRCROOT"},
                "region": {"startLine": _line(item)},
            }
        }]
        result["partialFingerprints"] = _fingerprint(item, uri)
    extra = {key: _text(item[key]) if isinstance(item[key], str) else item[key]
             for key in ("title", "subject", "expected", "actual", "nets")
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
    return output.dump_json(build(findings, version, base), path)
