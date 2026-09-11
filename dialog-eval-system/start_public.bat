@echo off
chcp 65001 >nul
echo ========================================
echo   启动评测系统 + 公网隧道
echo ========================================

:: 启动 Flask 服务
cd /d "%~dp0"
start "Flask Server" cmd /c "venv311\Scripts\python.exe app.py"

:: 等待 Flask 启动
timeout /t 3 /noq >nul

:: 启动 cloudflared 隧道
echo.
echo 正在创建公网隧道，请稍候...
echo 生成的链接将显示在下方，复制发给别人即可访问
echo ========================================
cloudflared tunnel --url http://localhost:5220
