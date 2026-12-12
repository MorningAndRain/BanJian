# -*- coding: utf-8 -*-
"""把 PCB 画成 SVG：板框、焊盘、走线、过孔，违规网络描红。

只用标准库拼字符串，不引第三方，图能直接进 git、进 Markdown、被 GitHub 渲染。
"""

import json
import math
import os
from xml.sax.saxutils import escape

from . import eprj, geometry, netlist, output

# 网络配色：先按固定顺序分配，保证同一网络每次出图颜色一致
PALETTE = ("#2f6feb", "#0ca678", "#7048e8", "#f08c00", "#0b7285",
           "#c2255c", "#5c940d", "#a15c00", "#1c7ed6", "#6741d9")
GROUND = {"GND", "AGND", "DGND", "VSS"}
GROUND_COLOR = "#8c959e"
ALERT = "#d7263d"
INK = "#22252a"
PAPER = "#ffffff"
FRAME = "#c9cfd6"
FONT = "'Microsoft YaHei','PingFang SC','Noto Sans CJK SC',sans-serif"

PANEL_W = 1560
MAX_PANEL_H = 2200
MARGIN = 24
BANNER_H = 54
TITLE_H = 26
PANEL_GAP = 34
CAPTION_H = 22
LEGEND_ROW_H = 22


def _meta(doc):
    for record in doc.records:
        if record.type == "META":
            return record.body or {}
    return {}


def _finite(*values):
    """NaN / inf / None 都不进 SVG —— 浏览器遇到这些坐标会拒画整张图。"""
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
        if not math.isfinite(value):
            return False
    return True


def _outline(records):
    """板框：``polyType = BOARD_OUTLINE`` 的 POLY，取它的包围盒。"""
    for record in eprj.live_records(records):
        if record.type != "POLY":
            continue
        body = record.body or {}
        if body.get("polyType") != "BOARD_OUTLINE":
            continue
        numbers = [value for value in body.get("path") or [] if _finite(value)]
        xs, ys = numbers[0::2], numbers[1::2]
        if xs and ys and max(xs) > min(xs) and max(ys) > min(ys):
            return min(xs), min(ys), max(xs), max(ys)
    return None


def _rotate(x, y, angle):
    if not angle:
        return x, y
    rad = math.radians(angle)
    cos, sin = math.cos(rad), math.sin(rad)
    return x * cos - y * sin, x * sin + y * cos


def _footprints(records):
    """footprint uuid → [(pad 号, 相对 x, 相对 y, 宽, 高)]。"""
    table = {}
    for doc in eprj.iter_documents(records):
        if doc.doc_type != "FOOTPRINT":
            continue
        pads = []
        for record in doc.records:
            if record.type != "PAD":
                continue
            body = record.body or {}
            shape = body.get("defaultPad") or {}
            width = shape.get("width") or 0
            height = shape.get("height") or 0
            if body.get("relativeAngle") in (90, 270):
                width, height = height, width
            pads.append((str(body.get("num")), body.get("centerX") or 0,
                         body.get("centerY") or 0, width, height))
        table[doc.uuid] = pads
    return table


def _devices(records):
    """device uuid → footprint uuid。"""
    table = {}
    for doc in eprj.iter_documents(records):
        if doc.doc_type != "DEVICE":
            continue
        attributes = _meta(doc).get("attributes") or {}
        if attributes.get("Footprint"):
            table[doc.uuid] = attributes["Footprint"]
    return table


def load_panel(path, root, title):
    """读一块板的绘制素材：尺寸、焊盘（带网络）、走线、过孔、位号。"""
    records = eprj.read_source(path)
    live = eprj.live_records(records)
    board = netlist.pcb_netlist(path, None, root)
    nets = dict(((pad.ref, pad.num), pad.net) for pad in board.pads)
    designators = netlist.designators(live)
    footprints = _footprints(records)
    devices = _devices(records)

    pads, comps = [], []
    for record in live:
        if record.type != "COMPONENT":
            continue
        body = record.body or {}
        ref = designators.get(str(record.id))
        raw = ((body.get("attrs") or {}).get("DeviceName")) or "{}"
        try:
            device = json.loads(raw).get("uuid")
        except ValueError:
            device = None
        footprint = footprints.get(devices.get(device), [])
        angle = body.get("angle") or 0
        ox, oy = body.get("x") or 0, body.get("y") or 0
        comps.append({"ref": ref, "x": ox, "y": oy})
        for num, cx, cy, width, height in footprint:
            if not _finite(cx, cy, width, height):
                continue
            dx, dy = _rotate(cx, cy, angle)
            if not _finite(ox + dx, oy + dy):
                continue
            pads.append({"ref": ref, "num": num, "x": ox + dx, "y": oy + dy,
                         "w": width, "h": height, "net": nets.get((ref, num)) or ""})

    copper = geometry.read_copper(path, root)
    tracks = [{"net": s.net, "x1": s.x1, "y1": s.y1, "x2": s.x2, "y2": s.y2,
               "width": s.width or 0} for s in copper.segments
              if _finite(s.x1, s.y1, s.x2, s.y2)]
    vias = [{"net": v.net, "x": v.x, "y": v.y, "d": v.diameter or 0} for v in copper.vias
            if _finite(v.x, v.y)]

    box = _outline(records)
    if not box:
        xs = [p["x"] for p in pads] + [t["x1"] for t in tracks] + [t["x2"] for t in tracks]
        ys = [p["y"] for p in pads] + [t["y1"] for t in tracks] + [t["y2"] for t in tracks]
        box = (min(xs), min(ys), max(xs), max(ys)) if xs and ys else (0, 0, 1, 1)
    x0, y0, x1, y1 = box
    return {"title": title, "x0": x0, "y0": y0, "width": x1 - x0, "height": y1 - y0,
            "pads": pads, "tracks": tracks, "vias": vias, "comps": comps}


def _colors(panels):
    nets = set()
    for panel in panels:
        nets.update(track["net"] for track in panel["tracks"])
    table = dict((net, GROUND_COLOR if net in GROUND else PALETTE[i % len(PALETTE)])
                 for i, net in enumerate(sorted(nets)))
    return table


def _caption(finding):
    return finding["message"]


def _legend_rows(colors, width):
    """图例按宽度换行；先把行数算出来，SVG 高度才不会裁掉最后几行。"""
    rows, x = 1, MARGIN + 84
    for net in sorted(colors):
        x += 17 + 9 * len(net) + 26
        if x > width - 140:
            rows += 1
            x = MARGIN + 84
    return rows


def _scale_for(panels):
    """等比缩放到版面宽度；细长板再按高度封顶，避免出一张几万像素高的图。"""
    width = max(panel["width"] for panel in panels)
    height = max(panel["height"] for panel in panels)
    if width <= 0:
        return 1.0
    scale = PANEL_W / width
    if height > 0:
        scale = min(scale, MAX_PANEL_H / height)
    return scale


def write_svg(panels, results, out, verdict=None):
    """panels / results 一一对应；results 是该板的板鉴结论（参考板通常为空）。"""
    colors = _colors(panels)
    scale = _scale_for(panels)
    heights = [panel["height"] * scale for panel in panels]
    captions = [(index, item) for index, found in enumerate(results) for item in found]
    width = PANEL_W + MARGIN * 2
    legend_h = (26 + CAPTION_H * len(captions) + 26
                + (_legend_rows(colors, width) - 1) * LEGEND_ROW_H)
    height = int(MARGIN + BANNER_H + sum(TITLE_H + h + PANEL_GAP for h in heights) + legend_h)

    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
             'viewBox="0 0 %d %d" font-family="%s">'
             % (width, height, width, height, FONT),
             '<rect width="100%%" height="100%%" fill="%s"/>' % PAPER]

    total = sum(len(item) for item in results)
    banner = verdict or "板鉴：%d 条违规%s" % (
        total, "" if not total else "（%s）" % "  ".join(
            "%s×%d" % (code, sum(1 for f in sum(results, []) if f["rule"] == code))
            for code in sorted(set(f["rule"] for f in sum(results, [])))))
    parts.append('<rect x="%d" y="%d" width="%d" height="%d" rx="8" fill="#f4f6f9" '
                 'stroke="%s"/>' % (MARGIN, MARGIN, PANEL_W, BANNER_H, FRAME))
    parts.append('<text x="%d" y="%d" font-size="17" fill="%s">%s</text>'
                 % (MARGIN + 18, MARGIN + 34, INK, escape(banner)))

    top = MARGIN + BANNER_H
    for index, panel in enumerate(panels):
        found = results[index]
        flagged = set()
        for finding in found:
            flagged.update(finding.get("nets") or [])
        panel_h = panel["height"] * scale
        parts.append('<text x="%d" y="%d" font-size="15" fill="%s">%s</text>'
                     % (MARGIN, top + 18, INK, escape(panel["title"])))
        fy = top + TITLE_H
        parts.append('<rect x="%d" y="%.1f" width="%d" height="%.1f" fill="#fbfcfd" '
                     'stroke="%s" stroke-width="1.2"/>' % (MARGIN, fy, PANEL_W, panel_h, FRAME))

        def px(x):
            return MARGIN + (x - panel["x0"]) * scale

        def py(y):
            return fy + (panel["height"] - (y - panel["y0"])) * scale

        for track in panel["tracks"]:
            if not _finite(track["x1"], track["y1"], track["x2"], track["y2"]):
                continue
            parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" '
                         'stroke-width="%.1f" stroke-linecap="round"/>'
                         % (px(track["x1"]), py(track["y1"]), px(track["x2"]), py(track["y2"]),
                            colors.get(track["net"], INK), max(track["width"] * scale, 1.2)))
        for via in panel["vias"]:
            if not _finite(via["x"], via["y"], via["d"]):
                continue
            parts.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="#5c636b"/>'
                         % (px(via["x"]), py(via["y"]), max(via["d"] * scale / 2.0, 1.0)))
        for pad in panel["pads"]:
            if not _finite(pad["x"], pad["y"], pad["w"], pad["h"]):
                continue
            fill = colors.get(pad["net"], "#b6bec7") if pad["net"] else "#b6bec7"
            parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="1.5" '
                         'fill="%s" fill-opacity="0.92"/>'
                         % (px(pad["x"] - pad["w"] / 2.0), py(pad["y"] + pad["h"] / 2.0),
                            max(pad["w"] * scale, 1.5), max(pad["h"] * scale, 1.5), fill))
        for comp in panel["comps"]:
            if comp["ref"]:
                parts.append('<text x="%.1f" y="%.1f" font-size="11" fill="#6b7280">%s</text>'
                             % (px(comp["x"]), py(comp["y"]) - 16, escape(comp["ref"])))

        top = fy + panel_h + PANEL_GAP
        # 违规网络：红色加粗重画一遍
        for track in panel["tracks"]:
            if track["net"] not in flagged:
                continue
            if not _finite(track["x1"], track["y1"], track["x2"], track["y2"]):
                continue
            parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" '
                         'stroke-width="%.1f" stroke-linecap="round" stroke-opacity="0.95"/>'
                         % (px(track["x1"]), py(track["y1"]), px(track["x2"]), py(track["y2"]),
                            ALERT, max(track["width"] * scale * 2.2, 3.4)))

    # 说明与图例都放在板外的底部，避免压到铜箔上
    cursor = top
    for index, item in captions:
        label = _caption(item)
        if len(panels) > 1:
            label = "%s · %s" % (panels[index]["title"], label)
        parts.append('<circle cx="%d" cy="%.1f" r="4" fill="%s"/>'
                     % (MARGIN + 6, cursor + 7, ALERT))
        parts.append('<text x="%d" y="%.1f" font-size="13" fill="%s">%s</text>'
                     % (MARGIN + 18, cursor + 12, ALERT, escape(label)))
        cursor += CAPTION_H

    parts.append('<text x="%d" y="%.1f" font-size="12" fill="#6b7280">网络配色</text>'
                 % (MARGIN, cursor + 22))
    legend_x, legend_y = MARGIN + 84, cursor + 10
    for net in sorted(colors):
        parts.append('<rect x="%d" y="%d" width="12" height="12" rx="2" fill="%s"/>'
                     % (legend_x, legend_y + 2, colors[net]))
        parts.append('<text x="%d" y="%d" font-size="12" fill="%s">%s</text>'
                     % (legend_x + 17, legend_y + 13, INK, escape(net)))
        legend_x += 17 + 9 * len(net) + 26
        if legend_x > width - 140:
            legend_x, legend_y = MARGIN + 84, legend_y + LEGEND_ROW_H
    if captions:
        parts.append('<rect x="%d" y="%d" width="12" height="12" rx="2" fill="%s"/>'
                     % (legend_x, legend_y + 2, ALERT))
        parts.append('<text x="%d" y="%d" font-size="12" fill="%s">违规铜箔</text>'
                     % (legend_x + 17, legend_y + 13, ALERT))
    parts.append("</svg>")

    target = os.path.abspath(out)
    output.write_text(target, "\n".join(parts) + "\n")
    return target
