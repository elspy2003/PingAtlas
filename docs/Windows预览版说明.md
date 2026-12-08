# Windows 预览版说明

本包为**交付前界面/交互验收**用途，与麒麟生产版共用同一源码；
不承诺长期支持。构建：`powershell -ExecutionPolicy Bypass -File 打包Windows预览.ps1`。

## 一、形态

- 目录版（onedir）：`dist/PingAtlas-1.0-windows-x64/PingAtlas.exe`
  + 同名 `.zip`；
- **onefile 与安装器已弃用**：受控桌面禁止 onefile 向 %TEMP% 解压、
  且安全软件拦截未签名安装器（v2 修订 R7）。

## 二、UAC 提权（重要）

exe 内嵌 `requireAdministrator` 清单：双击会弹 UAC 确认，**属正常设计**。
原因：部分受控桌面（实测 360 安全卫士·主动防御）按**进程链信任**拦截未签名
exe 派生的 `ping.exe`（表现："PING：传输失败。常见故障。"，Medium 完整性下
连 127.0.0.1 也失败）。已验证无效的绕行：cmd 中继、WMI/schtasks 派生、
进程内 IcmpSendEcho、目录信任。**以高完整性运行即可正常 Ping**（实测确认）。

诊断：设 `PINGVIEW_DEBUG_PING=1` 后复现，日志在
`%LOCALAPPDATA%\PingAtlas\ping_debug.log`（512KB 滚动）。

## 三、与麒麟版的差异（平台分支集中在 pingcmd.py / app.py）

| 项 | Windows | 麒麟/Linux |
|---|---|---|
| ping 参数 | `-n 1 -w <ms> -l <size>` | `-c 1 -W <sec> -s <size>`（IPv6 加 `-6`） |
| 输出语言 | 系统语言（中/英），解析器双兜底 | 强制 `LANG=C` 英文 |
| 单实例 | Win32 `CreateMutexW`（Qt 命名管道不具排他性） | `QLocalServer` unix socket |
| 托盘/字体/配置路径 | 各自平台分支 | 同左 |

界面布局、列、菜单、筛选语义、导出、配置两版完全一致。

## 四、验收步骤

1. 双击 exe → UAC 确认 → 主窗口出现（深色、中文正常）；
2. 添加 `127.0.0.1` 与一个不可达地址（如 `10.255.255.1`）→ 开始：
   前者成功（圆点绿）、后者失败（红）；
3. 筛选 chip 多选/搜索/排序、HTML 报告、托盘、置顶、深浅主题切换；
4. 第二次双击 exe：不产生第二个窗口（单实例），已有窗口置前。

## 五、已知限制

- 预览包不承担 6000 台真实 Ping 验收指标（容量验收在麒麟上进行）；
- Windows 控制台无窗口（--windowed），调试日志用上述 debug log。