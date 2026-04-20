# 一键打包脚本（Windows PowerShell）· 单文件模式
# 用法：在项目根目录执行 .\build.ps1
# 产物：dist\us-stock-watchdog.exe（单个文件，直接发给用户双击即用）

$ErrorActionPreference = "Stop"

Write-Host "==> 检查/安装 PyInstaller..." -ForegroundColor Cyan
python -m pip install --quiet pyinstaller

Write-Host "==> 确保项目依赖已安装..." -ForegroundColor Cyan
python -m pip install --quiet -r requirements.txt

Write-Host "==> 清理旧产物..." -ForegroundColor Cyan
if (Test-Path build) { Remove-Item -Recurse -Force build }
if (Test-Path dist)  { Remove-Item -Recurse -Force dist }

Write-Host "==> 开始打包（单文件模式，约 3-5 分钟）..." -ForegroundColor Cyan
python -m PyInstaller app.spec --noconfirm

$exePath = "dist\us-stock-watchdog.exe"
if (-not (Test-Path $exePath)) {
    Write-Host "==> 打包失败，请查看上方日志" -ForegroundColor Red
    exit 1
}

$size = [math]::Round((Get-Item $exePath).Length / 1MB, 1)
Write-Host ""
Write-Host "==> 打包成功！" -ForegroundColor Green
Write-Host "    单文件 exe: $exePath  ($size MB)" -ForegroundColor Green
Write-Host ""
Write-Host "    把这个 exe 直接发给用户，双击即可运行。" -ForegroundColor Yellow
Write-Host "    用户自选股会保存在 exe 同目录的 data\user_watchlist.json。" -ForegroundColor Yellow
