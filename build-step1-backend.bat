@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion

:: 配置：详细输出开关
set "VERBOSE_MODE=false"

:: 检查命令行参数
if "%1"=="-v" set "VERBOSE_MODE=true"
if "%1"=="--verbose" set "VERBOSE_MODE=true"

echo =========================================
echo   步骤1: 打包Python后端服务
echo =========================================
echo.

:: 检查必要文件
if not exist "app.py" (
    echo ❌ 未找到 app.py 文件
    pause
    exit /b 1
)

if not exist "aibid2-backend.spec" (
    echo ❌ 未找到 aibid2-backend.spec 文件
    pause
    exit /b 1
)

:: [1/3] 清理旧的Python构建文件
echo [1/3] 清理旧的Python构建文件...
if "%VERBOSE_MODE%"=="true" (
    echo 清理 dist\aibid2-backend...
    echo 清理 build...
    echo 清理 __pycache__...
)

if exist "dist\aibid2-backend" (
    rmdir /s /q "dist\aibid2-backend" >nul 2>&1
)
if exist "build" (
    rmdir /s /q build >nul 2>&1
)
if exist "__pycache__" (
    rmdir /s /q __pycache__ >nul 2>&1
)
echo ✅ 清理完成

:: [2/3] 执行PyInstaller打包
echo [2/3] 执行PyInstaller打包...
if "%VERBOSE_MODE%"=="true" (
    echo 开始PyInstaller打包...
    echo.
    python -m PyInstaller aibid2-backend.spec --clean --noconfirm
) else (
    echo 正在打包后端服务，请稍候... (可能需要2-5分钟)
    python -m PyInstaller aibid2-backend.spec --clean --noconfirm >nul 2>&1
)
set BACKEND_RESULT=%errorlevel%

echo.
echo [3/3] 验证打包结果...
echo PyInstaller返回码: %BACKEND_RESULT%

if "%BACKEND_RESULT%" neq "0" (
    echo ❌ Python后端服务打包失败
    echo 💡 请检查:
    echo    1. Python环境是否正确配置
    echo    2. 依赖包是否完整 (pip install -r requirements.txt)
    echo    3. aibid2-backend.spec配置是否正确
    echo    4. 查看上方PyInstaller输出的错误信息
    echo.
    pause
    exit /b 1
)

echo ✅ Python后端服务打包成功

:: 复制数据库文件 aibid.db 到打包目录
:: echo [+] 复制数据库文件...
:: copy /Y "aibid.db" "dist\aibid2-backend\aibid.db" >nul 2>&1
:: if exist "dist\aibid2-backend\aibid.db" (
::    echo ✅ 数据库文件已复制
:: ) else (
::    echo ⚠️  数据库复制失败，请检查 aibid.db 是否存在
::)

echo.
echo 📁 生成的文件:
echo    位置: dist\aibid2-backend\aibid2-backend.exe
for %%I in ("dist\aibid2-backend\aibid2-backend.exe") do (
    set /a size_mb=%%~zI/1048576
    echo    大小: %%~zI 字节 (约!size_mb! MB)
)

echo.
echo =========================================
echo ✅ 步骤1完成！
echo.
echo 💡 下一步操作:
echo    运行 build-step2-electron.bat 打包Electron应用
echo =========================================
echo.
pause
