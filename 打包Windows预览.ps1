# PingAtlas Windows 预览包构建脚本（目录版 onedir + requireAdministrator 清单）
# 用法：在工程根目录执行  powershell -ExecutionPolicy Bypass -File .\打包Windows预览.ps1
# 说明：v2 起只交付目录版（onedir）+ zip；onefile 与安装器已弃用（受控桌面禁止 %TEMP% 解压）。
$ErrorActionPreference = "Continue"  # 不用 Stop：PyInstaller 把进度写 stderr，会被当错误中断
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$pkgName = "PingAtlas-1.0-windows-x64"
$icon = Join-Path $root "assets\pingatlas.ico"

Write-Host "== PingAtlas Windows 预览包构建 ==" -ForegroundColor Cyan

# 1) 图标
if (-not (Test-Path $icon)) {
    Write-Host "-- 生成图标 --"
    python (Join-Path $root "tools\make_icon.py")
    if ($LASTEXITCODE -ne 0) { throw "图标生成失败" }
}

# 2) 清理旧产物
$distDir = Join-Path $root "dist"
# 用独立 build-py 作 workpath，避免 PyInstaller 清理时误删项目 build/ 辅助脚本
$buildDir = Join-Path $root "build-py"
if (Test-Path (Join-Path $distDir $pkgName)) { Remove-Item (Join-Path $distDir $pkgName) -Recurse -Force }
if (Test-Path (Join-Path $distDir ($pkgName + ".zip"))) { Remove-Item (Join-Path $distDir ($pkgName + ".zip")) -Force }
if (Test-Path $buildDir) { Remove-Item $buildDir -Recurse -Force }

# 3) PyInstaller：onedir + windowed + uac-admin（高完整性运行，规避安全软件按进程链拦截 ICMP）
Write-Host "-- PyInstaller 打包（onedir / uac-admin）--"
python -m PyInstaller --noconfirm --clean --onedir --windowed --uac-admin `
    --name "PingAtlas" `
    --icon $icon `
    --add-data "$root\docs;docs" `
    --distpath $distDir --workpath $buildDir --specpath $buildDir `
    (Join-Path $root "run.py") 2>&1
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 打包失败" }

# 4) 目录重命名为交付名
$appDir = Join-Path $distDir "PingAtlas"
$finalDir = Join-Path $distDir $pkgName
Move-Item $appDir $finalDir
$exe = Join-Path $finalDir "PingAtlas.exe"
if (-not (Test-Path $exe)) { throw "未找到 exe：$exe" }

# 5) 压缩同名 zip
Write-Host "-- 压缩 zip --"
Compress-Archive -Path $finalDir -DestinationPath (Join-Path $distDir ($pkgName + ".zip")) -Force

# 6) 校验 requireAdministrator 清单
Write-Host "-- 校验 UAC 清单 --"
$bytes = [System.IO.File]::ReadAllBytes($exe)
$text = [System.Text.Encoding]::ASCII.GetString($bytes)
if ($text.Contains("requireAdministrator")) {
    Write-Host "OK：exe 含 requireAdministrator 清单" -ForegroundColor Green
} else {
    Write-Host "警告：未在 exe 中检测到 requireAdministrator 清单" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "完成：$finalDir" -ForegroundColor Green
Write-Host "      $(Join-Path $distDir ($pkgName + '.zip'))" -ForegroundColor Green
Write-Host "双击目录内 PingAtlas.exe（UAC 确认后）即可运行。"