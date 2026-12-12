#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""bj 的可执行入口：``python bj.py <子命令>``。"""

import sys

from banjian.cli import main

if __name__ == "__main__":
    sys.exit(main())
