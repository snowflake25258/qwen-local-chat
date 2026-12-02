@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================
echo   Qwen2.5-1.5B 问答 - 本地前端
echo   浏览器会自动打开 http://127.0.0.1:5000
echo   用完直接关掉这个窗口即可
echo ============================================

if exist "%~dp0.venv\Scripts\python.exe" (
    "%~dp0.venv\Scripts\python.exe" app.py
) else (
    python app.py
)

pause
