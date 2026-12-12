# -*- coding: utf-8 -*-
"""原理图层：从 ``.esch2`` 还原「位号 → 引脚号 → 引脚名」。

``.esch2`` 里一条连线都没有引脚名：``SYMBOL`` 文档的 ``PIN`` 记录只有几何
（``x``/``y``/``length``/``rotation``），名字挂在 ``ATTR`` 上，按
``Pin Name`` / ``Pin Number`` / ``Pin Type`` 三连、以 ``parentId`` 指向 ``PIN``
记录。``COMPONENT`` 又只用 ``DeviceName.uuid`` 指向 ``DEVICE`` 文档，
``DEVICE`` 的 ``META.attributes.Symbol`` 才指向 ``SYMBOL``。所以拼一条链：

    SCH_PAGE.COMPONENT → DEVICE.uuid → DEVICE.META.Symbol → SYMBOL.PIN/ATTR
"""

import json

from . import eprj


def _device_table(documents):
    """DEVICE 文档 uuid → {symbol, name, designator, footprint}。"""
    table = {}
    for document in documents:
        if document.doc_type != "DEVICE":
            continue
        for record in eprj.live_records(document.records):
            if record.type != "META" or not record.body:
                continue
            attrs = record.body.get("attributes") or {}
            symbol = attrs.get("Symbol")
            if symbol:
                table[document.uuid] = {
                    "symbol": symbol,
                    "name": attrs.get("Name") or "",
                    "designator": attrs.get("Designator") or "",
                    "footprint": attrs.get("Footprint") or "",
                }
    return table


def _symbol_table(documents):
    """SYMBOL 文档 uuid → {引脚号: 引脚名}。"""
    table = {}
    for document in documents:
        if document.doc_type != "SYMBOL":
            continue
        names, numbers = {}, {}
        for record in eprj.live_records(document.records):
            if record.type != "ATTR" or not record.body:
                continue
            key = record.body.get("key")
            parent = record.body.get("parentId")
            if not parent:
                continue
            if key == "Pin Name":
                names[parent] = record.body.get("value") or ""
            elif key == "Pin Number":
                numbers[parent] = record.body.get("value") or ""
        pins = {}
        for parent, name in names.items():
            number = numbers.get(parent)
            if number:
                pins[str(number)] = name
        table[document.uuid] = pins
    return table


def _component_attrs(live):
    """COMPONENT 记录 id → 属性字典（Designator / Value / Name ...）。"""
    table = {}
    for record in live:
        if record.type != "ATTR" or not record.body:
            continue
        parent = record.body.get("parentId")
        key = record.body.get("key")
        if not parent or not key:
            continue
        table.setdefault(parent, {})[key] = record.body.get("value")
    return table


def _device_uuid(component):
    raw = (component.body or {}).get("attrs", {}).get("DeviceName")
    if not raw:
        return None
    try:
        return json.loads(raw).get("uuid")
    except (ValueError, AttributeError):
        return None


def sheet_pins(path):
    """读一张原理图，返回 ``{位号: {"pins": {号: 名}, "attrs": {...}}}``。"""
    records = eprj.read_source(path)
    documents = list(eprj.iter_documents(records))
    devices = _device_table(documents)
    symbols = _symbol_table(documents)

    pages = [d for d in documents if d.doc_type == "SCH_PAGE"]
    if not pages:
        raise eprj.SourceError(path, 0, "找不到 docType=SCH_PAGE 的文档")

    result = {}
    seen = 0
    for page in pages:
        live = eprj.live_records(page.records)
        attrs_by_parent = _component_attrs(live)
        for record in live:
            if record.type != "COMPONENT" or not record.body:
                continue
            seen += 1
            own = attrs_by_parent.get(record.id) or {}
            ref = own.get("Designator") or ""
            if not ref:
                continue
            device = devices.get(_device_uuid(record) or "")
            pins = symbols.get(device["symbol"]) if device else None
            result[ref] = {"pins": dict(pins or {}), "attrs": dict(own)}
    if seen and not result:
        raise eprj.SourceError(
            path, 0, "图页里有 %d 个元件，但一个位号都没解析出来" % seen)
    return result


def project_pins(project):
    """整个工程所有原理图的位号表，按页序合并。"""
    merged = {}
    origin = {}
    for schematic, sheet, path in project.sheets:
        for ref, entry in sheet_pins(path).items():
            if ref not in merged:
                merged[ref] = entry
                origin[ref] = "%s/%s" % (schematic, sheet)
                continue
            old = merged[ref]["pins"]
            new = entry["pins"]
            if old and new and old != new:
                raise eprj.SourceError(
                    path, 0, "位号 %s 在多张原理图里引脚不一致（另见 %s）"
                    % (ref, origin[ref]))
    return merged
