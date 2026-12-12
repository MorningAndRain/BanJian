# -*- coding: utf-8 -*-
"""输出落地：写文件先写同目录临时文件，再原子替换，避免留下半截文件。"""

import json
import os
import tempfile


def write_text(path, text):
    target = os.path.abspath(path)
    directory = os.path.dirname(target)
    if not os.path.isdir(directory):
        raise OSError("目录不存在：%s" % directory)
    handle, temp = tempfile.mkstemp(dir=directory, prefix=".bj-", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        os.replace(temp, target)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise
    return target


def dump_json(payload, path, indent=2):
    return write_text(path, json.dumps(
        payload, ensure_ascii=False, indent=indent, sort_keys=True) + "\n")
