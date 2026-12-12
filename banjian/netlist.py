# -*- coding: utf-8 -*-
"""网表层：``PAD_NET`` 记录 → 连接关系。

与官方 ``scripts/lib/netlist.js`` 的 ``pcbNetlist`` 语义保持一致（已对拍）：

1. 位号表必须**先扫全量**再解析焊盘——文件里 ``PAD_NET`` 排在 ``Designator``
   属性**之前**，单遍扫描会把位号解析成裸元件 id。
2. 空网络（``padNet == ""``）不计入网表。
3. ``PAD_NET`` 的 ``id`` 是键式 id：``["PAD_NET", 元件id, 焊盘号, 封装内局部id]``。
"""

import json
import os
from collections import OrderedDict

from . import eprj


class Pad(object):
    """一个焊盘的网络归属。"""

    __slots__ = ("ref", "num", "net", "component", "file", "lineno")

    def __init__(self, ref, num, net, component, file, lineno):
        self.ref = ref
        self.num = num
        self.net = net
        self.component = component
        self.file = file
        self.lineno = lineno

    @property
    def key(self):
        return "%s.%s" % (self.ref, self.num)

    def as_dict(self):
        return {"ref": self.ref, "num": self.num, "net": self.net,
                "file": self.file, "line": self.lineno}

    def __repr__(self):
        return "<Pad %s=%s>" % (self.key, self.net)


class Netlist(object):
    """一块板的网表。"""

    def __init__(self, pcb, pads, nodes):
        self.pcb = pcb
        self.pads = pads
        self.nodes = nodes  # OrderedDict: 网络名 -> [Pad]

    @property
    def nets(self):
        return list(self.nodes.keys())

    def as_dict(self):
        return {
            "pcb": self.pcb,
            "pads": [pad.as_dict() for pad in self.pads],
            "nets": [{"name": name, "pins": [{"ref": p.ref, "num": p.num, "file": p.file,
                                              "line": p.lineno} for p in pads]}
                     for name, pads in self.nodes.items()],
        }


def pcb_document(records):
    """取一块板的主文档（``docType == "PCB"``）。"""
    for document in eprj.iter_documents(records):
        if document.doc_type == "PCB":
            return document
    return None


def keyed_id(raw):
    """解析键式 id（``"[\"PAD_NET\",...]"``）；不是数组就返回 None。"""
    if not raw:
        return None
    try:
        value = json.loads(raw)
    except ValueError:
        return None
    return value if isinstance(value, list) and value else None


def designators(records):
    """元件 id → 位号。只看 ``Designator`` 属性。"""
    table = {}
    for record in records:
        if record.type != "ATTR" or not record.body:
            continue
        if record.body.get("key") != "Designator":
            continue
        parent = record.body.get("parentId")
        if parent:
            table[parent] = record.body.get("value") or ""
    return table


def pcb_netlist(path, pcb_name=None, root=None):
    """从一块 ``.epcb2`` 抽出网表。"""
    records = eprj.read_source(path)
    document = pcb_document(records)
    if document is None:
        raise eprj.SourceError(path, 0, "找不到 docType=PCB 的文档")

    live = eprj.live_records(document.records)
    refs = designators(live)
    display = os.path.relpath(path, root) if root else os.path.basename(path)

    pads = []
    nameless = []
    for record in live:
        if record.type != "PAD_NET" or not record.body:
            continue
        parsed = keyed_id(record.id)
        if not parsed or parsed[0] != "PAD_NET" or len(parsed) < 3:
            raise eprj.SourceError(
                path, record.lineno,
                'PAD_NET 的 id 不是 ["PAD_NET", 元件id, 焊盘号, ...]：%r' % (record.id,))
        component = parsed[1]
        ref = refs.get(component)
        if not ref:
            nameless.append(component)
        pads.append(Pad(
            ref=ref or "",
            num=str(parsed[2]),
            net=record.body.get("padNet") or "",
            component=component,
            file=display,
            lineno=record.lineno,
        ))

    if nameless:
        raise eprj.SourceError(
            path, 0,
            "%d 个焊盘所属元件没有 Designator 属性（如 %s），位号对不上就无法检查"
            % (len(nameless), "、".join(sorted(set(nameless))[:3])))

    nodes = OrderedDict()
    for pad in pads:
        if not pad.net:
            continue
        nodes.setdefault(pad.net, []).append(pad)
    return Netlist(pcb_name or os.path.basename(path), pads, nodes)


def project_netlist(project):
    """整个工程每块板的网表。"""
    return [pcb_netlist(path, name, project.root) for name, path in project.pcbs]


def net_metadata(path):
    """PCB 里 ``NET`` 记录的原生元数据：差分对名与正负端。

    有些板子的差分线叫 ``D+`` / ``D-``，光靠网名正则认不出来；
    ``NET`` 记录里的 ``differentialName`` / ``isPositiveNet`` 才是权威来源。
    """
    records = eprj.read_source(path)
    document = pcb_document(records)
    if document is None:
        return {}
    table = {}
    for record in eprj.live_records(document.records):
        if record.type != "NET" or not record.body:
            continue
        parsed = keyed_id(record.id)
        if not parsed or parsed[0] != "NET" or len(parsed) < 2:
            continue
        name = parsed[1]
        table[name] = {
            "differential": record.body.get("differentialName") or "",
            "positive": record.body.get("isPositiveNet"),
        }
    return table
