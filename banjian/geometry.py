# -*- coding: utf-8 -*-
"""PCB 铜箔几何：走线长度、最小线宽、过孔数。

这些量官方 DRC 不看：它只判单条走线是否低于 RULE 里的下限，不看「同一个
网络相对参考板是不是变细了、差分对是不是变歪了」。契约里存参考板的实测值，
改版板拿来比对。
"""

import math
import os

from . import eprj

TRACK = "LINE"
VIA = "VIA"
UNSUPPORTED = ("POLY", "ARC", "POUR", "FILL")


class Segment(object):
    __slots__ = ("net", "layer", "width", "x1", "y1", "x2", "y2", "file", "line")

    def __init__(self, net, layer, width, x1, y1, x2, y2, file, line):
        self.net = net
        self.layer = layer
        self.width = width
        self.x1 = x1
        self.y1 = y1
        self.x2 = x2
        self.y2 = y2
        self.file = file
        self.line = line

    @property
    def length(self):
        return math.hypot(self.x2 - self.x1, self.y2 - self.y1)


class Via(object):
    __slots__ = ("net", "x", "y", "diameter", "drill", "file", "line")

    def __init__(self, net, x, y, diameter, drill, file, line):
        self.net = net
        self.x = x
        self.y = y
        self.diameter = diameter
        self.drill = drill
        self.file = file
        self.line = line


class Copper(object):
    def __init__(self, segments, vias, unsupported=None):
        self.segments = segments
        self.vias = vias
        # 带网络名的 POLY/ARC/POUR/FILL：当前几何统计不解析，必须显式记下来，
        # 否则线宽/长度会静默少算。
        self.unsupported = unsupported or {}

    def by_net(self):
        groups = {}
        for segment in self.segments:
            groups.setdefault(segment.net, []).append(segment)
        return groups

    def stats(self):
        """每个网络的最小线宽、总长、段数、层数、过孔数，以及最窄一段的位置。"""
        stats = {}
        for net, segments in self.by_net().items():
            sized = [s for s in segments if s.width]
            narrow = min(sized, key=lambda s: s.width) if sized else segments[0]
            stats[net] = {
                "width": narrow.width if sized else None,
                "length": round(sum(s.length for s in segments), 1),
                "segments": len(segments),
                "layers": sorted(set(s.layer for s in segments)),
                "vias": 0,
                "file": narrow.file,
                "line": narrow.line,
            }
        for via in self.vias:
            stats.setdefault(via.net, {"width": None, "length": 0.0, "segments": 0,
                                       "layers": [], "vias": 0,
                                       "file": via.file, "line": via.line})
            stats[via.net]["vias"] += 1
        for net, count in self.unsupported.items():
            stats.setdefault(net, {"width": None, "length": 0.0, "segments": 0,
                                   "layers": [], "vias": 0,
                                   "file": None, "line": None})
            stats[net]["unsupported"] = count
        for net in stats:
            stats[net].setdefault("unsupported", 0)
        return stats


def _record_type(record):
    if isinstance(record.head, dict):
        return record.head.get("type")
    return record.type


def read_copper(path, root=None):
    display = os.path.relpath(path, root) if root else os.path.basename(path)
    segments, vias, unsupported = [], [], {}
    for record in eprj.live_records(eprj.read_source(path)):
        kind = _record_type(record)
        body = record.body or {}
        net = body.get("netName") or ""
        if not net:
            continue
        if kind == TRACK:
            segments.append(Segment(net, body.get("layerId"), body.get("width"),
                                    body.get("startX"), body.get("startY"),
                                    body.get("endX"), body.get("endY"),
                                    display, record.lineno))
        elif kind == VIA:
            vias.append(Via(net, body.get("centerX"), body.get("centerY"),
                            body.get("viaDiameter"), body.get("holeDiameter"),
                            display, record.lineno))
        elif kind in UNSUPPORTED:
            if kind == "POLY" and body.get("polyType") == "BOARD_OUTLINE":
                continue
            unsupported[net] = unsupported.get(net, 0) + 1
    return Copper(segments, vias, unsupported)
