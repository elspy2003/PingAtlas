# -*- coding: utf-8 -*-
"""生成应用图标：assets/pingatlas.png（128px）与 pingatlas.ico（多尺寸）。

ICO 采用 PNG 压缩条目（Vista+ 支持），纯标准库打包，无 Pillow 依赖。
"""

import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ASSETS = os.path.join(ROOT, "assets")

sys.path.insert(0, ROOT)

SIZES_PNG = (16, 32, 48, 64, 128, 256)
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


def main():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt5.QtWidgets import QApplication
    from PyQt5.QtGui import QImage
    app = QApplication.instance() or QApplication(sys.argv[:1])

    from pingatlas.icons import app_pixmap
    os.makedirs(ASSETS, exist_ok=True)

    pixmaps = {}
    for s in SIZES_PNG:
        pm = app_pixmap(s)
        pixmaps[s] = pm
        pm.save(os.path.join(ASSETS, "pingatlas_%d.png" % s))
    pixmaps[128].save(os.path.join(ASSETS, "pingatlas.png"))
    print(u"已生成 assets/pingatlas.png 及多尺寸 PNG")

    # ---- 打包 ICO（PNG 压缩条目） ----
    blobs = []
    for s in ICO_SIZES:
        pm = pixmaps.get(s) or app_pixmap(s)
        img = pm.toImage()
        # QImage → PNG 字节
        ba = _png_bytes(img)
        blobs.append((s, ba))

    count = len(blobs)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + 16 * count
    entries = b""
    body = b""
    for s, ba in blobs:
        w = 0 if s >= 256 else s
        h = 0 if s >= 256 else s
        entries += struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, len(ba), offset)
        body += ba
        offset += len(ba)
    with open(os.path.join(ASSETS, "pingatlas.ico"), "wb") as f:
        f.write(header + entries + body)
    print(u"已生成 assets/pingatlas.ico（%d 个尺寸）" % count)


def _png_bytes(img):
    """QImage → PNG 字节（经临时文件，兼容各版本 PyQt5）。"""
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    try:
        ok = img.save(tmp, "PNG")
        if not ok:
            raise RuntimeError("QImage.save PNG failed")
        with open(tmp, "rb") as f:
            return f.read()
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


if __name__ == "__main__":
    main()