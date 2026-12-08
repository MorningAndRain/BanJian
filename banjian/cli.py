# -*- coding: utf-8 -*-
"""``bj`` 命令行入口。"""

import argparse
import json
import sys
from collections import Counter

from . import __version__, contract, eprj, geometry, netlist, render, rules

EXIT_OK = 0
EXIT_PROBLEM = 1
EXIT_USAGE = 2

USAGE = """bj - 板鉴 · 参考板设计契约检查

  bj extract <工程目录> [-o 契约.json] [--catalog 器件.json]
                                    从参考板抽设计契约
  bj check   <工程目录> --contract 契约.json [--catalog 器件.json] [--json]
                                    按契约检查改版板
  bj netlist <工程目录> [--json]     打印 PCB 网表（PAD_NET 视图）
  bj render  <参考板工程> [<改版板工程>] -o 图.svg [--contract 契约.json]
                                     [--verdict 文案]   出板级对照图
  bj doctor  <工程目录>              体检：文档、记录分布、悬空网络
"""


def _open(args):
    return _open_project(args.project)


def _open_project(path):
    try:
        return eprj.Project.open(path)
    except eprj.SourceError as exc:
        sys.stderr.write("打开工程失败：%s\n" % exc)
        raise SystemExit(EXIT_USAGE)


def cmd_netlist(args):
    project = _open(args)
    if not project.pcbs:
        sys.stderr.write("工程里没有 .epcb2 文件\n")
        return EXIT_USAGE
    boards = netlist.project_netlist(project)
    if args.json:
        payload = [board.as_dict() for board in boards]
        sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=1) + "\n")
        return EXIT_OK
    for board in boards:
        print("== %s ==" % board.pcb)
        for name in board.nodes:
            pads = board.nodes[name]
            print("   %-14s %s" % (name, "  ".join(pad.key for pad in pads)))
        print("   ---- %d 网络 / %d 焊盘" % (len(board.nodes), len(board.pads)))
    return EXIT_OK


def cmd_doctor(args):
    project = _open(args)
    print("工程   : %s" % project.root)
    print("索引   : %s" % (project.index_path or "（缺失）"))
    print("板子   : %d  图页: %d" % (len(project.pcbs), len(project.sheets)))
    problems = 0
    for name, path in project.pcbs:
        problems += _doctor_pcb(project, name, path)
    return EXIT_PROBLEM if problems else EXIT_OK


def _doctor_pcb(project, name, path):
    records = eprj.read_source(path)
    documents = eprj.iter_documents(records)
    document = netlist.pcb_document(records)
    if document is None:
        print("\n[%s] 没有 PCB 主文档" % name)
        return 1

    histogram = Counter(record.type for record in document.records)
    live = eprj.live_records(document.records)
    declared = set()
    for record in live:
        if record.type != "NET":
            continue
        parsed = netlist.keyed_id(record.id)
        if parsed and parsed[0] == "NET" and len(parsed) > 1:
            declared.add(parsed[1])

    board = netlist.pcb_netlist(path, name, project.root)
    dangling = Counter(pad.net for pad in board.pads if pad.net and pad.net not in declared)
    floating = sum(1 for pad in board.pads if not pad.net)

    print("\n[%s] %s" % (name, path))
    print("   文档   : %s" % ", ".join(d.doc_type or "?" for d in documents))
    print("   记录   : %d 条（有效 %d）" % (len(document.records), len(live)))
    print("   类型   : %s" % ", ".join("%s×%d" % (t, c) for t, c in histogram.most_common(8)))
    print("   位号   : %d  焊盘: %d  网络: %d" % (
        len(netlist.designators(live)), len(board.pads), len(board.nodes)))
    print("   悬空脚 : %d（无网络归属）" % floating)
    if dangling:
        print("   未声明 : %s" % ", ".join(sorted(dangling)))
        return len(dangling)
    return 0


def cmd_extract(args):
    project = _open(args)
    catalog = _load_catalog(args.catalog)
    data = contract.extract(project, catalog)
    if args.out:
        contract.dump(data, args.out)
        print("契约已写入 %s（%d 个元件 / %d 条电源轨）" % (
            args.out, len(data["components"]), len(data["rails"])))
    else:
        sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    return EXIT_OK


def cmd_check(args):
    project = _open(args)
    catalog = _load_catalog(args.catalog)
    try:
        data = contract.load(args.contract)
    except (OSError, ValueError) as exc:
        sys.stderr.write("读取契约失败：%s\n" % exc)
        return EXIT_USAGE
    boards = netlist.project_netlist(project)
    if not boards:
        sys.stderr.write("工程里没有 .epcb2 文件\n")
        return EXIT_USAGE
    copper = geometry.read_copper(project.pcbs[0][1], project.root)
    findings = rules.run(data, boards[0], catalog, geometry=copper.stats())
    if args.json:
        sys.stdout.write(json.dumps(findings, ensure_ascii=False, indent=1) + "\n")
        return EXIT_PROBLEM if findings else EXIT_OK
    for item in findings:
        where = ""
        if item.get("file"):
            where = "  [%s:%d]" % (item["file"], item["line"])
        print("%s %-6s %s%s" % (item["severity"].upper(), item["rule"], item["message"], where))
    if findings:
        counter = Counter(item["rule"] for item in findings)
        print("---- %d 处违规：%s" % (len(findings),
                                     "  ".join("%s×%d" % (r, counter[r]) for r in sorted(counter))))
        return EXIT_PROBLEM
    print("---- 契约检查通过（%d 个元件 / %d 条电源轨 / %d 条接口）" % (
        len(data["components"]), len(data["rails"]), len(data.get("interfaces") or {})))
    return EXIT_OK


def cmd_render(args):
    if len(args.projects) > 2:
        sys.stderr.write("最多给两个工程：参考板在前，改版板在后\n")
        return EXIT_USAGE
    data = None
    if args.contract:
        try:
            data = contract.load(args.contract)
        except (OSError, ValueError) as exc:
            sys.stderr.write("读取契约失败：%s\n" % exc)
            return EXIT_USAGE
    catalog = _load_catalog(args.catalog)

    panels, results = [], []
    for index, path in enumerate(args.projects):
        project = _open_project(path)
        if not project.pcbs:
            sys.stderr.write("%s 里没有 .epcb2 文件\n" % path)
            return EXIT_USAGE
        boards = netlist.project_netlist(project)
        last = index == len(args.projects) - 1
        if last and args.title:
            title = args.title
        elif len(args.projects) == 2:
            title = "改版板" if last else "参考板"
        else:
            title = project.pcbs[0][0]
        findings = []
        if last and data:
            copper = geometry.read_copper(project.pcbs[0][1], project.root)
            findings = rules.run(data, boards[0], catalog, geometry=copper.stats())
        panels.append(render.load_panel(project.pcbs[0][1], project.root, title))
        results.append(findings)

    target = render.write_svg(panels, results, args.out, verdict=args.verdict)
    print("已写入 %s（%d 块板 / %d 条违规）" % (
        target, len(panels), sum(len(item) for item in results)))
    return EXIT_OK


def _load_catalog(path):
    if not path:
        return {}
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            return json.load(handle)
    except (OSError, ValueError) as exc:
        sys.stderr.write("读取器件表失败：%s\n" % exc)
        raise SystemExit(EXIT_USAGE)


def build_parser():
    parser = argparse.ArgumentParser(prog="bj", add_help=True)
    parser.add_argument("--version", action="version", version="bj %s" % __version__)
    sub = parser.add_subparsers(dest="command")

    p_extract = sub.add_parser("extract", help="从参考板抽设计契约")
    p_extract.add_argument("project")
    p_extract.add_argument("-o", "--out")
    p_extract.add_argument("--catalog")
    p_extract.set_defaults(func=cmd_extract)

    p_check = sub.add_parser("check", help="按契约检查改版板")
    p_check.add_argument("project")
    p_check.add_argument("--contract", required=True)
    p_check.add_argument("--catalog")
    p_check.add_argument("--json", action="store_true")
    p_check.set_defaults(func=cmd_check)

    p_netlist = sub.add_parser("netlist", help="打印 PCB 网表")
    p_netlist.add_argument("project")
    p_netlist.add_argument("--json", action="store_true")
    p_netlist.set_defaults(func=cmd_netlist)

    p_render = sub.add_parser("render", help="把板子画成 SVG 对照图")
    p_render.add_argument("projects", nargs="+")
    p_render.add_argument("--contract")
    p_render.add_argument("--catalog")
    p_render.add_argument("-o", "--out", required=True)
    p_render.add_argument("--verdict")
    p_render.add_argument("--title")
    p_render.set_defaults(func=cmd_render)

    p_doctor = sub.add_parser("doctor", help="工程体检")
    p_doctor.add_argument("project")
    p_doctor.set_defaults(func=cmd_doctor)
    return parser


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        sys.stdout.write(USAGE)
        return EXIT_USAGE
    args = build_parser().parse_args(argv)
    if not getattr(args, "func", None):
        sys.stdout.write(USAGE)
        return EXIT_USAGE
    return args.func(args)
