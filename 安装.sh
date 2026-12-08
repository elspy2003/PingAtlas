#!/bin/sh
# PingAtlas 管理员安装脚本（麒麟 V10 / UKUI）
#   检测架构与 python3/PyQt5（缺失则 apt 安装，离线时读 offline/），
#   拷贝到 /opt/pingatlas，生成菜单/桌面快捷方式与 /usr/local/bin 启动器。
set -e
cd "$(dirname "$0")"
[ "$(id -u)" = "0" ] || { echo "请用 sudo 运行：sudo bash 安装.sh"; exit 1; }
ARCH=$(uname -m)
echo "== PingAtlas 安装（架构 $ARCH）=="

# ---- 依赖 ----
if ! python3 -c "import PyQt5" 2>/dev/null; then
    echo "-- 安装 python3-pyqt5 --"
    if [ -d offline ] && ls offline/python3-pyqt5*.deb >/dev/null 2>&1; then
        dpkg -i offline/python3-pyqt5*.deb || apt-get install -y -f
    else
        apt-get install -y python3-pyqt5
    fi
fi

# ---- 拷贝 ----
DEST=/opt/pingatlas
rm -rf "$DEST"
mkdir -p "$DEST"
cp -r pingatlas run.py assets "$DEST"/
find "$DEST" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true

# ---- 启动器 ----
cat > /usr/local/bin/pingatlas <<'EOF'
#!/bin/sh
cd /opt/pingatlas && exec python3 run.py "$@"
EOF
chmod +x /usr/local/bin/pingatlas

# ---- 菜单 + 桌面快捷方式 ----
ICON="$DEST/assets/pingatlas.png"
cat > /usr/share/applications/pingatlas.desktop <<EOF
[Desktop Entry]
Type=Application
Name=PingAtlas
Name[zh_CN]=PingAtlas 网络监视
Comment=网络连通性监视
Exec=pingatlas
Icon=$ICON
Terminal=false
Categories=Network;Monitor;
EOF
DESK="$(sudo -u ${SUDO_USER:-root} xdg-user-dir DESKTOP 2>/dev/null || echo /root/Desktop)"
if [ -d "$DESK" ]; then
    USER_DESK="$DESK/PingAtlas.desktop"
    cp /usr/share/applications/pingatlas.desktop "$USER_DESK"
    gio set "$USER_DESK" metadata::trusted true 2>/dev/null || true
    chmod +x "$USER_DESK"
fi

echo "安装完成：菜单/桌面双击 PingAtlas 启动；卸载 sudo bash 卸载.sh"