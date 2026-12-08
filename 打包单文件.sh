#!/bin/sh
# PingAtlas 单文件（onefile）打包备选：启动稍慢、每次解压到 /tmp
set -e
cd "$(dirname "$0")"
python3 -m PyInstaller --noconfirm --clean --onefile --windowed \
    --name PingAtlas \
    --icon assets/pingatlas.ico \
    --add-data "docs:docs" \
    run.py 2>&1
ls -lh dist/PingAtlas
echo "完成：dist/PingAtlas（双击即用，不依赖 Python）"