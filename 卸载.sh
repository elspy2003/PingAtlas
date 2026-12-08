#!/bin/sh
# PingAtlas 卸载脚本
set -e
[ "$(id -u)" = "0" ] || { echo "请用 sudo 运行：sudo bash 卸载.sh"; exit 1; }
echo "== 卸载 PingAtlas =="
rm -rf /opt/pingatlas
rm -f /usr/local/bin/pingatlas
rm -f /usr/share/applications/pingatlas.desktop
DESK="$(sudo -u ${SUDO_USER:-root} xdg-user-dir DESKTOP 2>/dev/null || echo /root/Desktop)"
rm -f "$DESK/PingAtlas.desktop" 2>/dev/null || true
echo "已卸载"