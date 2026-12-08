# -*- coding: utf-8 -*-
"""把官方解析器的统计与板鉴解析器的统计逐文件对齐（对拍用）。

用法：python tools/parity/compare_types.py official_counts.json
退出码：0 全部一致，1 有差异（DOCHEAD 口径差已排除）。
"""

import collections
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from banjian import eprj  # noqa: E402

BOUNDARY = "DOCHEAD"


def _compare(path, expected):
    records = eprj.read_source(path)
    mine = dict(collections.Counter(r.type for r in records))
    mine_live = dict(collections.Counter(r.type for r in eprj.live_records(records)))
    want_live = dict((k, v) for k, v in expected["livePerType"].items() if k != BOUNDARY)
    problems = []
    if len(records) != expected["total"]:
        problems.append("总条数 %d≠%d" % (len(records), expected["total"]))
    if mine != dict(expected["perType"]):
        problems.append("类型分布不同")
    if mine_live != want_live:
        problems.append("有效记录类型分布不同")
    return len(records), problems


def main(argv):
    if len(argv) != 2:
        print("用法：python tools/parity/compare_types.py official_counts.json", file=sys.stderr)
        return 2
    with open(argv[1], "r", encoding="utf-8-sig") as handle:
        official = json.load(handle)

    bad = 0
    print("%-58s %8s  %s" % ("文件", "记录数", "结论"))
    for path in sorted(official):
        total, problems = _compare(path, official[path])
        bad += len(problems)
        print("%-58s %8d  %s" % (path, total, "一致" if not problems else "；".join(problems)))
    print("\n%d 个文件，%d 处差异（DOCHEAD 口径差已排除）" % (len(official), bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
