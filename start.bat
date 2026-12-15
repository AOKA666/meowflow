@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在启动 MewFlows AI萌宠田园短剧批量自动化工厂...
start "" http://127.0.0.1:8000
python run.py
pause
