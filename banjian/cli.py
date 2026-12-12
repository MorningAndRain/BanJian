# -*- coding: utf-8 -*-
"""``bj`` 命令行入口。"""

import argparse
import json
import math
import os
import sys
import time
import traceback
from collections import Counter

from . import __version__, contract, diff, eprj, geometry, netlist, render, rules, sarif, sch

EXIT_OK = 0
EXIT_PROBLEM = 1
EXIT_USAGE = 2
EXIT_INTERNAL = 3

SEVERITY_RANK = {"note": 0, "warning": 1, "error": 2}


def _blocking(findings, fail_on):
    threshold = SEVERITY_RANK.get(fail_on, SEVERITY_RANK["error"])
    return [item for item in findings
            if SEVERITY_RANK.get(item.get("severity"), 2) >= threshold]

USAGE = """bj - 板鉴 · 参考板设计契约检查

  bj extract <工程目录> [-o 契约.json] [--catalog 器件.json] [--pcb 名称]
                                    从参考板抽设计契约
  bj check   <工程目录> --contract 契约.json [--catalog 器件.json] [--json]
                                     [--pcb 名称] [--only PWR,IF] [--sarif 结果.sarif]
                                     [--fail-on note|warning|error]
                                     按契约检查改版板
  bj diff    <旧契约.json> <新契约.json> [--json]
                                    比两份契约，约束被改松了才报错
  bj demo                            一条命令跑完三个案例
  bj netlist <工程目录> [--json]     打印 PCB 网表（PAD_NET 视图）
  bj render  <参考板工程> [<改版板工程>] -o 图.svg [--contract 契约.json]
                                     [--verdict 文案]   出板级对照图
  bj doctor  <工程目录>              体检：文档、记录分布、悬空网络

  退出码：0 通过 / 1 发现违规 / 2 用法或输入有错 / 3 板鉴内部错误（带完整栈）
"""

CASES = (("case_a", "案例 A 电源域"), ("case_b", "案例 B 接口"), ("case_c", "案例 C 几何"))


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
    records = eprj.read_source(path, strict=False)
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
    unknown = sorted({record.type for record in document.records} - eprj.KNOWN_TYPES,
                     key=lambda value: str(value))
    if unknown:
        print("   未知类型: %s（check 会在此直接失败）"
              % ", ".join(repr(value) for value in unknown))
        return len(unknown)
    if dangling:
        print("   未声明 : %s" % ", ".join(sorted(dangling)))
        return len(dangling)
    return 0


def cmd_extract(args):
    project = _open(args)
    catalog = _load_catalog(args.catalog)
    index = _select_pcb(project, args.pcb)
    if index is None:
        return EXIT_USAGE
    data = contract.extract(project, catalog, pcb_index=index,
                            allow_unnamed=args.allow_unnamed)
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
    index = _select_pcb(project, args.pcb, data)
    if index is None:
        return EXIT_USAGE
    pcb_name, pcb_path = project.pcbs[index]
    if data.get("board") and data["board"] != pcb_name:
        sys.stderr.write("契约属于 %s，当前选择 %s；请用 --pcb 选择契约对应的板\n"
                         % (data["board"], pcb_name))
        return EXIT_USAGE
    board = netlist.pcb_netlist(pcb_path, pcb_name, project.root)
    prefixes = None
    only_modules = None
    if args.only:
        prefixes = [item.strip().upper() for item in args.only.split(",") if item.strip()]
        known = rules.known_prefixes()
        unknown = [item for item in prefixes if item not in known]
        if unknown:
            sys.stderr.write("未知规则前缀：%s（可用：%s）\n"
                             % (", ".join(unknown), ", ".join(known)))
            return EXIT_USAGE
        # 空前缀列表（如 --only ","）保持旧行为：不跑任何规则族。
        only_modules = rules.modules_for_prefixes(prefixes) or {"__none__"}
    copper = None
    if only_modules is None or "geometry" in only_modules:
        copper = geometry.read_copper(pcb_path, project.root)
    schematic = None
    if (_needs_schematic(data)
            and (only_modules is None or "bom" in only_modules)):
        schematic = _read_schematic(project)
    findings = rules.run(data, board, catalog,
                         only=only_modules,
                         geometry=copper.stats() if copper is not None else None,
                         schematic=schematic)
    if prefixes:
        findings = [item for item in findings
                    if rules.rule_prefix(item["rule"]) in prefixes]
    blocking = _blocking(findings, args.fail_on)
    if args.sarif:
        try:
            sarif.write(findings, args.sarif, __version__, _sarif_base(project.root))
        except OSError as exc:
            sys.stderr.write("写 SARIF 失败：%s\n" % exc)
            return EXIT_USAGE
        print("---- SARIF 已写入 %s（%d 条结果）" % (args.sarif, len(findings)),
              file=sys.stderr if args.json else sys.stdout)
    if args.json:
        sys.stdout.write(json.dumps(findings, ensure_ascii=False, indent=1) + "\n")
        return EXIT_PROBLEM if blocking else EXIT_OK
    for item in findings:
        where = ""
        if item.get("file"):
            where = "  [%s:%d]" % (item["file"], item["line"])
        print("%s %-6s %s%s" % (item["severity"].upper(), item["rule"], item["message"], where))
    if findings:
        counter = Counter(item["rule"] for item in findings)
        print("---- %d 处违规：%s" % (len(findings),
                                     "  ".join("%s×%d" % (r, counter[r]) for r in sorted(counter))))
        if not blocking:
            print("---- 未达到 --fail-on %s，退出码 0" % args.fail_on)
            return EXIT_OK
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
            schematic = (_read_schematic(project)
                         if _needs_schematic(data) else None)
            findings = rules.run(data, boards[0], catalog,
                                 geometry=copper.stats(), schematic=schematic)
        panels.append(render.load_panel(project.pcbs[0][1], project.root, title))
        results.append(findings)

    target = render.write_svg(panels, results, args.out, verdict=args.verdict)
    print("已写入 %s（%d 块板 / %d 条违规）" % (
        target, len(panels), sum(len(item) for item in results)))
    return EXIT_OK


def cmd_diff(args):
    try:
        before = contract.load(args.old)
        after = contract.load(args.new)
    except (OSError, ValueError) as exc:
        sys.stderr.write("读取契约失败：%s\n" % exc)
        return EXIT_USAGE
    changes = diff.compare(before, after)
    loosened = [item for item in changes if item["looser"]]
    if args.json:
        sys.stdout.write(json.dumps(changes, ensure_ascii=False, indent=1) + "\n")
        return EXIT_PROBLEM if loosened else EXIT_OK
    for item in changes:
        print("%s %s" % ("变松" if item["looser"] else "    ", diff.describe(item)))
    if not changes:
        print("---- 两份契约一致")
    elif loosened:
        print("---- %d 处差异，其中 %d 处把约束改松了（确认是否故意）"
              % (len(changes), len(loosened)))
        return EXIT_PROBLEM
    else:
        print("---- %d 处差异，没有放松约束" % len(changes))
    return EXIT_OK


def cmd_demo(args):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    fixtures = os.path.join(root, "tests", "fixtures")
    if not os.path.isdir(fixtures):
        sys.stderr.write("找不到案例目录 %s（demo 需要在仓库里运行）\n" % fixtures)
        return EXIT_USAGE
    started = time.time()
    problems = 0
    for name, title in CASES:
        base = os.path.join(fixtures, name)
        catalog_path = os.path.join(base, "parts.json")
        catalog = _load_catalog(catalog_path if os.path.exists(catalog_path) else None)
        try:
            data = contract.load(os.path.join(base, "contract.json"))
        except (OSError, ValueError) as exc:
            sys.stderr.write("读取 %s 契约失败：%s\n" % (name, exc))
            return EXIT_USAGE
        found = []
        for side in ("reference", "revb"):
            try:
                project = _open_project(os.path.join(base, side))
                board = netlist.project_netlist(project)[0]
            except IndexError:
                sys.stderr.write("%s/%s 里没有 PCB\n" % (name, side))
                return EXIT_USAGE
            copper = geometry.read_copper(project.pcbs[0][1], project.root)
            schematic = _read_schematic(project) if _needs_schematic(data) else None
            found.append(rules.run(data, board, catalog,
                                   geometry=copper.stats(), schematic=schematic))
        reference, revision = found
        if reference or not revision:
            problems += 1
        counter = Counter(item["rule"] for item in revision)
        detail = "  ".join("%s×%d" % (rule, counter[rule]) for rule in sorted(counter))
        print("%-14s 参考板 %d 条   改版板 %d 条（%s）" % (
            title, len(reference), len(revision), detail or "无"))
    elapsed = time.time() - started
    if problems:
        print("---- %d 个案例不符合预期（参考板应 0 条、改版板至少 1 条）" % problems)
        return EXIT_PROBLEM
    print("---- 三个案例全部符合预期，用时 %.1f 秒" % elapsed)
    return EXIT_OK


def _sarif_base(root):
    """工程目录相对当前目录的前缀，让 SARIF 里的路径对得上仓库文件。"""
    try:
        relative = os.path.relpath(root, os.getcwd())
    except ValueError:
        return ""
    if relative == "." or relative.startswith(".."):
        return ""
    return relative.replace("\\", "/") + "/"


def _reject_constant(value):
    raise ValueError("非有限数值：%s" % value)


def _finite_number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def _needs_schematic(data):
    return any((component or {}).get("value")
               for component in (data.get("components") or {}).values())


def _read_schematic(project):
    """BOM 规则需要改版板原理图的物料值；没有原理图时返回 None。"""
    if not project.sheets:
        return None
    return sch.project_pins(project)


def _select_pcb(project, requested=None, contract_data=None):
    """选一块 PCB：显式 --pcb 优先；多板时按契约的 board 字段自动匹配。"""
    names = [name for name, _ in project.pcbs]
    if not names:
        sys.stderr.write("工程里没有 .epcb2 文件\n")
        return None
    if requested:
        if requested not in names:
            sys.stderr.write("找不到 PCB %s（可用：%s）\n"
                             % (requested, ", ".join(names)))
            return None
        return names.index(requested)
    if len(names) == 1:
        return 0
    board = (contract_data or {}).get("board")
    if board in names:
        return names.index(board)
    sys.stderr.write("工程里有 %d 块 PCB（%s），请用 --pcb 指定\n"
                     % (len(names), ", ".join(names)))
    return None


def _load_catalog(path):
    if not path:
        return {}
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            data = json.load(handle, parse_constant=_reject_constant)
        if not isinstance(data, dict):
            raise ValueError("顶层必须是 JSON 对象")
        for key in ("parts", "rails"):
            if key in data and not isinstance(data[key], dict):
                raise ValueError("%s 必须是 JSON 对象" % key)
        for name, voltage in (data.get("rails") or {}).items():
            if voltage is not None and not _finite_number(voltage):
                raise ValueError("rails.%s 不是有限数字" % name)
        derating = data.get("derating")
        if derating is not None and (not _finite_number(derating)
                                     or not 0 < derating <= 1):
            raise ValueError("derating 必须在 (0, 1] 内")
        for ref, spec in (data.get("parts") or {}).items():
            if not isinstance(spec, dict):
                raise ValueError("parts.%s 必须是 JSON 对象" % ref)
            maxv = spec.get("maxV")
            if maxv is not None and not _finite_number(maxv):
                raise ValueError("parts.%s.maxV 不是有限数字" % ref)
            part_derating = spec.get("derating")
            if part_derating is not None and (
                    not _finite_number(part_derating)
                    or not 0 < part_derating <= 1):
                raise ValueError("parts.%s.derating 必须在 (0, 1] 内" % ref)
        return data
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
    p_extract.add_argument("--pcb", help="多板工程里选择 PCB 名称（如 PCB1）")
    p_extract.add_argument(
        "--allow-unnamed", action="store_true",
        help="接受没有解析出引脚名的已连接引脚（默认直接失败）")
    p_extract.set_defaults(func=cmd_extract)

    p_check = sub.add_parser("check", help="按契约检查改版板")
    p_check.add_argument("project")
    p_check.add_argument("--contract", required=True)
    p_check.add_argument("--catalog")
    p_check.add_argument("--pcb", help="多板工程里选择 PCB 名称（如 PCB1）")
    p_check.add_argument("--json", action="store_true")
    p_check.add_argument(
        "--fail-on", choices=("note", "warning", "error"), default="warning",
        help="退出码门槛（默认 warning：warning 及以上算失败）")
    p_check.add_argument("--sarif")
    p_check.add_argument("--only", help="只报这些规则前缀，逗号分隔，如 PWR,IF")
    p_check.set_defaults(func=cmd_check)

    p_diff = sub.add_parser("diff", help="比两份契约，看约束有没有被改松")
    p_diff.add_argument("old")
    p_diff.add_argument("new")
    p_diff.add_argument("--json", action="store_true")
    p_diff.set_defaults(func=cmd_diff)

    p_demo = sub.add_parser("demo", help="一条命令跑完三个案例")
    p_demo.set_defaults(func=cmd_demo)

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


def _configure_streams():
    """输出被重定向到管道/文件时统一 UTF-8，避免 Windows 本地代码页写坏中文。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None or stream.isatty():
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass


def main(argv=None):
    _configure_streams()
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        sys.stdout.write(USAGE)
        return EXIT_USAGE
    args = build_parser().parse_args(argv)
    if not getattr(args, "func", None):
        sys.stdout.write(USAGE)
        return EXIT_USAGE
    try:
        return args.func(args)
    except contract.ContractError as exc:
        sys.stderr.write("契约错误：%s\n" % exc)
        return EXIT_USAGE
    except eprj.SourceError as exc:
        sys.stderr.write("%s\n" % exc)
        return EXIT_USAGE
    except OSError as exc:
        sys.stderr.write("读写失败：%s\n" % exc)
        return EXIT_USAGE
    except Exception:
        traceback.print_exc()
        sys.stderr.write("---- 板鉴内部错误：这是工具的 bug，请把上面完整栈附到 issue 里\n")
        return EXIT_INTERNAL
