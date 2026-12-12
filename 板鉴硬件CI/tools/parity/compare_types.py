# -*- coding: utf-8 -*-
"""把官方解析器的输出与板鉴解析器的输出逐文件、逐记录对齐（对拍用）。

比对三样：总记录数、类型分布、以及**逐条记录序列** `(type, id, body)`。
只有序列相同，才能说两边"看到的是同一个文件"；条数相同但顺序/内容不同不算一致。

`.eprj3` 是工程索引（多行 JSON，不是 `||` 记录文件），不参与记录级对拍；
脚本单独校验每个工程目录能被 `eprj.Project.open` 打开、且至少列出 1 块板 / 1 个图页。

用法：python tools/parity/compare_types.py official_counts.json
退出码：0 全部一致，1 有差异。
"""

import collections
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from banjian import eprj  # noqa: E402


def _sequence(records):
    return [[r.type, r.id, r.body if r.body is not None else {}] for r in records]


def _compare(path, expected):
    records = eprj.read_source(path)
    mine = dict(collections.Counter(r.type for r in records))
    problems = []
    if len(records) != expected["total"]:
        problems.append("总条数 %d≠%d" % (len(records), expected["total"]))
    if mine != dict(expected["perType"]):
        problems.append("类型分布不同")
    want = expected.get("sequence")
    if want is not None:
        got = _sequence(records)
        if got != want:
            for index, (left, right) in enumerate(zip(want, got)):
                if left != right:
                    problems.append("第 %d 条记录不同：官方 %r，板鉴 %r" % (index + 1, left, right))
                    break
            else:
                problems.append("序列长度不同：官方 %d，板鉴 %d" % (len(want), len(got)))
    return len(records), problems


def _project_root(path):
    current = os.path.dirname(path)
    for _ in range(4):
        if any(name.endswith(".eprj3") for name in os.listdir(current)):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    return None


def main(argv):
    if len(argv) != 2:
        print("用法：python tools/parity/compare_types.py official_counts.json", file=sys.stderr)
        return 2
    with open(argv[1], "r", encoding="utf-8-sig") as handle:
        official = json.load(handle)

    bad = 0
    records_total = 0
    print("%-58s %8s  %s" % ("文件", "记录数", "结论"))
    for path in sorted(official):
        total, problems = _compare(path, official[path])
        records_total += total
        bad += len(problems)
        print("%-58s %8d  %s" % (path, total, "一致" if not problems else "；".join(problems)))

    roots = []
    for path in sorted(official):
        root = _project_root(path)
        if root and root not in roots:
            roots.append(root)
    print("\n工程索引（.eprj3 → Project.open）")
    for root in roots:
        project = eprj.Project.open(root)
        ok = bool(project.pcbs) and bool(project.sheets)
        if not ok:
            bad += 1
        print("%-58s 板 %d / 图页 %d  %s" % (root, len(project.pcbs), len(project.sheets),
                                            "一致" if ok else "异常"))

    print("\n%d 个记录文件、%d 条记录、%d 个工程，%d 处差异"
          % (len(official), records_total, len(roots), bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
