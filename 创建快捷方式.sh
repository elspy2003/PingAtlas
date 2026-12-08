#!/bin/sh
# PingAtlas 免 root 桌面快捷方式创建脚本。
# 解压后双击本脚本（Peony 询问时选"运行"），即在桌面生成可双击的 PingAtlas 图标。
DIR=$(cd "$(dirname "$0")" && pwd)
DESK=$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")
mkdir -p "$DESK" "$HOME/.local/share/applications"

# 图标：优先包内 _internal/assets，其次包根 assets
PNG=""
for c in "$DIR/_internal/assets/pingatlas.png" "$DIR/assets/pingatlas.png"; do
    [ -f "$c" ] && { PNG="$c"; break; }
done

cat > "$DESK/PingAtlas.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=PingAtlas
Name[zh_CN]=PingAtlas 网络监视
Comment=网络连通性监视
Exec=$DIR/启动.sh
Path=$DIR
Icon=$PNG
Terminal=false
Categories=Network;Monitor;
EOF
cp -f "$DESK/PingAtlas.desktop" "$HOME/.local/share/applications/" 2>/dev/null || true
gio set "$DESK/PingAtlas.desktop" metadata::trusted true 2>/dev/null || true
chmod +x "$DESK/PingAtlas.desktop"
echo "已创建桌面快捷方式：$DESK/PingAtlas.desktop（双击即可运行）"