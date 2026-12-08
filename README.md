# PingAtlas

网络连通性监视工具（多主机并发 Ping · 实时统计 · 筛选/排序/导出 · 跨平台）。
纯 Python3 + PyQt5，支持 **Windows** 与 **麒麟 / OpenKylin（Linux）**。

## 功能

- 多主机并发 Ping，实时显示 成功/失败/响应时间/丢包率/状态；
- 明细视图：逐次 Ping 记录（时间/回复IP/响应/TTL/状态）；
- 筛选（多选状态）、搜索、列排序、圆点图例；
- 导出 HTML 报告、剪贴板 TSV；
- 大规模支持（数千条目）、配置自动保存恢复；
- 深色/浅色主题、HiDPI 自适应。

## 快速开始（最终用户）

直接下载 Release 中的自包含包，**无需 Python / 无需联网 / 无需装依赖**：

- Windows：解压 `PingAtlas-1.0-windows-x64.zip` → 双击 `PingAtlas.exe`；
- 麒麟/Linux：解压 `PingAtlas-1.0.0-linux-x86_64.tar.gz` →
  `cd PingAtlas && ./启动.sh`，或双击 `创建快捷方式.sh` 生成桌面图标。

详见 [部署说明](docs/部署说明.md)（含 glibc / ping 权限说明）。

> 文中出现的 IP 地址（`127.0.0.1`、`10.0.0.1`、`192.168.1.1` 等）均为示例，
> 请替换为你自己的目标主机。

## 从源码构建

```bash
# 麒麟/Linux（自包含 onedir + tar.gz）
bash 打包麒麟.sh            # → dist/PingAtlas-1.0.0-linux-<arch>.tar.gz

# Windows（onedir + zip）
powershell -ExecutionPolicy Bypass -File .\打包Windows预览.ps1
```

构建依赖：`python3`、`PyQt5`、`PyInstaller`（脚本会自动建 venv 安装）。

## 目录结构

```
pingatlas/        源码包（engine/models/mainwindow/...）
tests/            单元测试（73 个）
tools/            图标生成、截图等辅助脚本
docs/             部署说明 / 使用手册 / 免责声明
assets/           图标（png/ico）
*.sh / *.ps1      打包、安装、自检、快捷方式脚本
run.py            入口
```

## 自检

```bash
bash 自检.sh      # 打印系统/Python/PyQt5/ping/ulimit + 本机三次 Ping
```

## 许可与免责

- 代码：[MIT](LICENSE)；
- 使用前请阅读 [免责声明](docs/免责声明.md)。