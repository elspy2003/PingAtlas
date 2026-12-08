#!/bin/sh
# PingAtlas deb 打包（备选，走系统安装器）；需先有 onefile 产物 dist/PingAtlas
set -e
cd "$(dirname "$0")"
[ -f dist/PingAtlas ] || { echo "请先执行 打包单文件.sh"; exit 1; }
ARCH=$(uname -m)
PKG="pingatlas_1.0.0_$ARCH"
rm -rf "build/$PKG"
mkdir -p "build/$PKG/DEBIAN" "build/$PKG/opt/pingatlas" "build/$PKG/usr/share/applications"
cp dist/PingAtlas "build/$PKG/opt/pingatlas/"
cat > "build/$PKG/DEBIAN/control" <<EOF
Package: pingatlas
Version: 1.0.0
Architecture: $ARCH
Maintainer: PingAtlas <noreply@local>
Depends: python3
Description: 网络连通性监视工具（自包含）
EOF
cat > "build/$PKG/usr/share/applications/pingatlas.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=PingAtlas
Name[zh_CN]=PingAtlas 网络监视
Exec=/opt/pingatlas/PingAtlas
Icon=pingatlas
Terminal=false
Categories=Network;Monitor;
EOF
dpkg-deb --build "build/$PKG"
echo "完成：build/$PKG.deb"