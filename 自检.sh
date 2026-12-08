#!/bin/sh
# PingAtlas 环境自检：系统/架构/Python/PyQt5/Qt/ping/ulimit + 本机三次 Ping
cd "$(dirname "$0")"
echo "== PingAtlas 自检 =="
uname -a
python3 --version 2>&1
python3 -c "import PyQt5; from PyQt5.QtCore import QT_VERSION_STR; print('PyQt5', PyQt5.PYQT_VERSION_STR, '| Qt', QT_VERSION_STR)" 2>&1
command -v ping >/dev/null && ping -c 1 -W 1 127.0.0.1 >/dev/null 2>&1 && echo "ping: OK" || echo "ping: 受限（见部署说明）"
echo "ulimit -n = $(ulimit -n)"
python3 - <<'EOF'
import sys
sys.path.insert(0, '.')
from pingatlas import pingcmd
print("build_command:", pingcmd.build_command('127.0.0.1', 1, 1))
EOF
echo "自检完成"