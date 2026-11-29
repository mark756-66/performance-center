@echo off
chcp 65001 >nul
setlocal

echo ============================================
echo   Performance Center - 构建脚本
echo ============================================
echo.

where pyinstaller >nul 2>&1
if errorlevel 1 (
    echo [错误] 未找到 PyInstaller
    echo 请先运行: pip install pyinstaller
    pause
    exit /b 1
)

echo [1/2] 清理旧产物...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

echo [2/2] 开始打包...
pyinstaller --noconfirm --onefile --windowed --uac-admin ^
  --icon assets\icon.ico ^
  --name "PerformanceCenter" performance_center.py

if errorlevel 1 (
    echo.
    echo [失败] 打包出错，请检查上方日志
    pause
    exit /b 1
)

echo.
echo [完成] 产物: dist\PerformanceCenter.exe
dir /b dist
pause
