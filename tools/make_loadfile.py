# -*- coding: utf-8 -*-
"""生成 6000 主机负载文件（含重复/超长描述等边界用例），供压测与浸泡测试使用。

用法：python tools/make_loadfile.py [输出路径] [台数]
输出格式：每行 `主机|描述`（与“从文件载入地址列表”兼容）。
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "load6000.txt")
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 6000
    lines = []
    for i in range(n):
        host = "load-%05d.test" % i
        desc = u"负载主机%d" % i
        if i % 1000 == 999:
            desc = u"超长描述" * 60            # 超长描述边界
        if i % 500 == 499:
            desc = u'含"引号,逗号"的描述'      # 转义边界
        lines.append(u"%s|%s" % (host, desc))
    # 批内重复（去重边界）
    lines.append(u"load-00000.test|重复条目")
    with open(out, "w", encoding="utf-8") as f:
        f.write(u"\n".join(lines) + u"\n")
    print(u"已生成 %s（%d 行）" % (out, len(lines)))


if __name__ == "__main__":
    main()