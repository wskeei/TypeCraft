@echo off
setlocal
chcp 65001 >nul
set "TOOL_DIR=%~dp0"

if exist "%TOOL_DIR%runtime\python.exe" (
    "%TOOL_DIR%runtime\python.exe" -I -S -B "%TOOL_DIR%launcher.py" %*
    if %errorlevel%==0 exit /b 0
    goto :fail
)

where py >nul 2>&1
if %errorlevel%==0 (
    py -3 -I -S -B -c "import sys; assert sys.version_info >= (3, 10)" >nul 2>&1
    if %errorlevel%==0 (
        py -3 -I -S -B "%TOOL_DIR%launcher.py" %*
        if %errorlevel%==0 exit /b 0
        goto :fail
    )
)

where python >nul 2>&1
if %errorlevel%==0 (
    python -I -S -B -c "import sys; assert sys.version_info >= (3, 10)" >nul 2>&1
    if %errorlevel%==0 (
        python -I -S -B "%TOOL_DIR%launcher.py" %*
        if %errorlevel%==0 exit /b 0
        goto :fail
    )
)

echo 未找到 Python 3.10 及以上运行环境。请安装 Python 3.10+ 或使用完整独立使用包。
pause
exit /b 2

:fail
echo 启动没有完成，请查看上方提示。
pause
exit /b 2
