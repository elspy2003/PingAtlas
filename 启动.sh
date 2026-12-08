#!/bin/sh
# PingAtlas 源码启动器（需系统 python3 + PyQt5）；自包含包内另有同名启动.sh。
cd "$(dirname "$0")"
export QT_AUTO_SCREEN_SCALE_FACTOR=1
exec python3 run.py "$@"