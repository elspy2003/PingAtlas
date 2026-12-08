#!/bin/sh
# PingAtlas 麒麟（Kylin V10 / UKUI, x86_64）自包含打包
#   产出：dist/PingAtlas-1.0.0-linux-<arch>.tar.gz
#   目标机无需 Python/联网/依赖（PyInstaller onedir 内置全套）。
set -e
cd "$(dirname "$0")"
ARCH=$(uname -m)
echo "== PingAtlas 麒麟打包 =="
echo "目标架构 : $ARCH"

# ---- 构建环境：优先系统已有 PyQt5，否则建 venv ----
if python3 -c "import PyQt5" 2>/dev/null; then
    echo "-- 使用系统 PyQt5 --"
else
    echo "-- 创建 venv 并安装 PyInstaller + PyQt5 --"
    rm -rf .venv-pack
    python3 -m venv .venv-pack
    # shellcheck disable=SC1091
    . .venv-pack/bin/activate
    pip install --upgrade pip
    pip install pyinstaller PyQt5
fi
python3 -m pip install --quiet pyinstaller 2>/dev/null || true

# ---- 清理旧产物 ----
rm -rf build dist

# ---- PyInstaller onedir ----
python3 -m PyInstaller --noconfirm --clean --onedir --windowed \
    --name PingAtlas \
    --icon assets/pingatlas.ico \
    --add-data "docs:docs" \
    --add-data "assets:assets" \
    run.py

BIN="dist/PingAtlas/PingAtlas"
[ -f "$BIN" ] || { echo "错误：未生成 $BIN"; exit 1; }

# ---- 启动脚本 ----
cat > dist/PingAtlas/启动.sh <<'EOF'
#!/bin/sh
cd "$(dirname "$0")"
export QT_AUTO_SCREEN_SCALE_FACTOR=1
exec ./PingAtlas "$@"
EOF
chmod +x dist/PingAtlas/启动.sh

# ---- 免 root 桌面快捷方式创建脚本 ----
if [ -f 创建快捷方式.sh ]; then
    cp 创建快捷方式.sh dist/PingAtlas/
    chmod +x dist/PingAtlas/创建快捷方式.sh
fi

# ---- 打 tar.gz ----
TAR="PingAtlas-1.0.0-linux-$ARCH.tar.gz"
tar -czf "dist/$TAR" -C dist PingAtlas

echo ""
echo "打包完成：dist/$TAR"
echo "部署：拷到麒麟 → 解压 → 双击「启动.sh」（或终端 ./PingAtlas/启动.sh）"
echo "提示：若麒麟报 GLIBC_x.xx not found，说明构建机 glibc 偏高，请在麒麟上重跑本脚本。"