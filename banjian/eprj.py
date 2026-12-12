# -*- coding: utf-8 -*-
"""`.eprj3` 文件层：记录流 → 文档树。

格式要点：
- 源码文件（`.esch2` / `.epcb2` / `.epan2`）每行一条 ``外层JSON||原子JSON|``；
  文件最后一行没有结尾竖线。
- 原子数据为空字符串表示该对象已被删除。
- 同一 id 出现多行表示历史版本，ticket 大者胜；ticket 相同时比 client。
"""

import json
import os

SOURCE_SUFFIXES = {
    ".esch2": "sheet",
    ".epcb2": "pcb",
    ".epan2": "panel",
}
INDEX_SUFFIX = ".eprj3"

# 已认得并验证过的记录类型。两个来源：
# 1. 官方格式说明（easyeda/easyeda-file-format）示例里出现过的 63 种；
# 2. 本仓库 7 个样本工程里实际出现、但说明里还没写的 2 种
#    （D3_ATTRIBUTE、ELE_PLACEHOLDER，由官方 build 脚本写出）。
# 遇到这个集合之外的类型时，板鉴直接失败而不是"看不懂就跳过"——
# 静默跳过会让检查在不知不觉中少看一块板。
KNOWN_TYPES = frozenset("""
ACTIVE_LAYER ARC ATTR BEZIER BOSS BUS BUSENTRY CANVAS CIRCLE COMPONENT CONNECT
CREASE D3_ATTRIBUTE DELETE_DOC DIMENSION DOCHEAD ELE_PLACEHOLDER ELLIPSE EQLEN_GRP
FILL FPC_FILL GROUP GROUP_DATA GROUP_INDEX IMAGE INSTANCE_ATTR ITEM_ORDER LAYER
LAYER_PHYS LINE META META_CREATE META_MODIFY NET OBJ PAD PAD_NET PANELIZE
PANELIZE_SIDE PANELIZE_STAMP PART PIN POLY POUR POURED PREFERENCE PRIMITIVE PROP
RADIUS RECT REGION REUSE_BLOCK RULE RULE_SELECTOR RULE_TEMPLATE SHELL SHELL_ENTITY
SILK_OPTS STRING TABLE TEARDROP TEXT TYPE VIA WIRE
""".split())


class SourceError(Exception):
    """源码文件在某一行不合法。"""

    def __init__(self, path, lineno, message):
        self.path = path
        self.lineno = lineno
        self.message = message
        Exception.__init__(self, "%s:%d: %s" % (path, lineno, message))


class Record(object):
    """一条记录：外层头 + 原子数据。"""

    __slots__ = ("lineno", "head", "body", "deleted")

    def __init__(self, lineno, head, body, deleted):
        self.lineno = lineno
        self.head = head
        self.body = body
        self.deleted = deleted

    @property
    def type(self):
        return self.head.get("type")

    @property
    def id(self):
        return self.head.get("id")

    @property
    def ticket(self):
        value = self.head.get("ticket")
        return value if isinstance(value, int) else -1

    @property
    def client(self):
        return self.head.get("client") or ""

    def __repr__(self):
        return "<%s ticket=%s id=%s L%d>" % (self.type, self.ticket, self.id, self.lineno)


def _read_lines(path, strict):
    """严格模式用严格 UTF-8 解码；坏字节不能被替换成 U+FFFD 后蒙混过关。"""
    errors = "strict" if strict else "replace"
    try:
        with open(path, "r", encoding="utf-8", errors=errors) as handle:
            for line in handle:
                yield line
    except UnicodeDecodeError as exc:
        if strict:
            raise SourceError(path, 0, "不是合法 UTF-8：%s" % exc)
        raise


def read_source(path, strict=True):
    """读一个源码文件，返回 :class:`Record` 列表。

    strict=False 时跳过坏行（供 ``doctor`` 做体检用），否则抛 :class:`SourceError`。
    """
    records = []
    for lineno, raw in enumerate(_read_lines(path, strict), 1):
        line = raw.rstrip("\r\n")
        if not line.strip():
            continue
        if line.endswith("|"):
            line = line[:-1]
        head_text, sep, body_text = line.partition("||")
        try:
            head = json.loads(head_text)
        except ValueError as exc:
            if strict:
                raise SourceError(path, lineno, "外层头不是合法 JSON：%s" % exc)
            continue
        if not isinstance(head, dict):
            if strict:
                raise SourceError(path, lineno, "外层头不是 JSON 对象")
            continue
        if not sep:
            if strict:
                raise SourceError(path, lineno, "缺少 '||' 分隔符")
            continue
        record_type = head.get("type")
        if record_type not in KNOWN_TYPES:
            if strict:
                raise SourceError(
                    path, lineno,
                    "不认识的记录类型 %r —— 板鉴只解析已验证的格式。"
                    "遇到新类型请把该文件发回项目维护者，不要静默跳过" % (record_type,))
        body_text = body_text.strip()
        if not body_text:
            records.append(Record(lineno, head, None, True))
            continue
        try:
            body = json.loads(body_text)
        except ValueError as exc:
            if strict:
                raise SourceError(path, lineno, "原子数据不是合法 JSON：%s" % exc)
            continue
        if not isinstance(body, dict):
            if strict:
                raise SourceError(path, lineno, "原子数据不是 JSON 对象")
            continue
        records.append(Record(lineno, head, body, False))
    return records


class Document(object):
    """一个 DOCHEAD 切出来的文档段。"""

    def __init__(self, index, header):
        self.index = index
        self.header = header
        self.records = []

    @property
    def doc_type(self):
        body = self.header.body if self.header is not None else None
        return (body or {}).get("docType") or ""

    @property
    def uuid(self):
        body = self.header.body if self.header is not None else None
        return (body or {}).get("uuid") or ""

    @property
    def client(self):
        body = self.header.body if self.header is not None else None
        return (body or {}).get("client") or ""

    def __repr__(self):
        return "<Document %s uuid=%s records=%d>" % (self.doc_type, self.uuid, len(self.records))


def iter_documents(records):
    """按 DOCHEAD 切段。首个 DOCHEAD 之前出现的孤儿记录单独成段。"""
    documents = []
    orphan = None
    for record in records:
        if record.type == "DOCHEAD":
            documents.append(Document(len(documents), record))
            orphan = None
            continue
        if not documents:
            orphan = Document(len(documents), None)
            documents.append(orphan)
        documents[-1].records.append(record)
    return documents


def _wins(candidate, current):
    """官方 :func:`Fe`：ticket 大者胜，ticket 相同则 client 大者胜。"""
    if candidate.ticket != current.ticket:
        return candidate.ticket > current.ticket
    return candidate.client > current.client


def live_records(records):
    """同一 (type, id) 只保留最终版本；被删除的对象不返回。"""
    winners = {}
    order = []
    for record in records:
        if record.type == "DOCHEAD":
            continue
        key = (record.type, record.id)
        current = winners.get(key)
        if current is None:
            winners[key] = record
            order.append(key)
        elif _wins(record, current):
            winners[key] = record
    return [winners[key] for key in order if not winners[key].deleted]


class Project(object):
    """一个 ``.eprj3`` 工程目录。"""

    def __init__(self, root):
        self.root = root
        self.index_path = None
        self.pcbs = []      # [(标题, 绝对路径)]
        self.sheets = []    # [(原理图名, 图页名, 绝对路径)]

    @classmethod
    def open(cls, root):
        root = os.path.abspath(root)
        if not os.path.isdir(root):
            raise SourceError(root, 0, "不是目录")
        project = cls(root)
        for name in sorted(os.listdir(root)):
            if name.endswith(INDEX_SUFFIX):
                project.index_path = os.path.join(root, name)
                break
        pcb_dir = os.path.join(root, "pcb")
        if os.path.isdir(pcb_dir):
            for name in sorted(os.listdir(pcb_dir)):
                if name.endswith(".epcb2"):
                    project.pcbs.append((name[:-len(".epcb2")], os.path.join(pcb_dir, name)))
        sch_dir = os.path.join(root, "sch")
        if os.path.isdir(sch_dir):
            for schematic in sorted(os.listdir(sch_dir)):
                sheet_dir = os.path.join(sch_dir, schematic)
                if not os.path.isdir(sheet_dir):
                    continue
                for name in sorted(os.listdir(sheet_dir)):
                    if name.endswith(".esch2"):
                        project.sheets.append(
                            (schematic, name[:-len(".esch2")], os.path.join(sheet_dir, name)))
        return project

    def __repr__(self):
        return "<Project %s pcbs=%d sheets=%d>" % (self.root, len(self.pcbs), len(self.sheets))
