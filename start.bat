@echo off
title KZQ PC Remote
cd /d "%~dp0"
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"

powershell -NoProfile -Command "if (@(Get-CimInstance Win32_SoundDevice | Where-Object Name -like '*VB-Audio*').Count -gt 0) { exit 0 } else { exit 1 }"
if not errorlevel 1 goto :run

echo.
echo [KZQ] 未检测到 VB-CABLE 虚拟声卡 —— 手机当电脑麦克风需要它（只需装一次）
echo [KZQ] 接下来会弹出 UAC 窗口: 点「是」，再点「Install Driver」，完成后重启电脑
choice /c YN /m "是否现在安装 VB-CABLE?"
if errorlevel 2 goto :run
if exist "vb-cable\VBCABLE_Setup_x64.exe" goto :inst
echo [KZQ] 没找到 vb-cable\VBCABLE_Setup_x64.exe，可从 https://vb-audio.com/Cable/ 下载解压到本目录
goto :run

:inst
powershell -NoProfile -Command "Start-Process '%~dp0vb-cable\VBCABLE_Setup_x64.exe' -Verb RunAs"
echo [KZQ] 安装完成后重启电脑，然后再双击 start.bat 即可
pause
goto :eof

:run
echo [KZQ] 服务启动中 —— 手机扫二维码，点一下麦克风按钮即可说话
"%PY%" server.py
pause
