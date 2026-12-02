@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion

:: 配置：详细输出开关
set "VERBOSE_MODE=false"

:: 检查命令行参数
if "%1"=="-v" set "VERBOSE_MODE=true"
if "%1"=="--verbose" set "VERBOSE_MODE=true"

echo =========================================
echo   步骤2: 打包Electron桌面应用
echo =========================================
echo.

:: 检查必要文件
if not exist "package.json" (
    echo ❌ 未找到 package.json 文件
    pause
    exit /b 1
)

:: 检查是否已完成步骤1
if not exist "dist\aibid2-backend\aibid2-backend.exe" (
    echo ❌ 未找到Python后端服务文件
    echo 💡 请先运行 build-step1-backend.bat 完成后端打包
    echo.
    pause
    exit /b 1
)

echo ✅ 已检测到Python后端服务文件

:: 安装Node.js依赖（如果需要）
if not exist "node_modules" (
    echo.
    echo [1/4] 安装Node.js依赖...
    if "%VERBOSE_MODE%"=="true" (
        npm install --no-bin-links --legacy-peer-deps
    ) else (
        npm install --no-bin-links --legacy-peer-deps >nul 2>&1
    )
    if "!errorlevel!" neq "0" (
        echo ❌ Node.js依赖安装失败
        pause
        exit /b 1
    )
    echo ✅ Node.js依赖安装完成
)

:: [2/4] 处理旧的Electron构建文件（重命名绕过锁定）
echo.
echo [2/4] 处理旧的Electron构建文件...

:: 生成时间戳用于重命名旧目录
for /f "tokens=2 delims==" %%I in ('wmic os get localdatetime /value') do set datetime=%%I
set "TIMESTAMP=%datetime:~0,8%-%datetime:~8,6%"

:: 如果旧目录存在，先重命名（绕过文件锁定）
if exist "dist\win-unpacked" (
    if "%VERBOSE_MODE%"=="true" echo 重命名旧目录: dist\win-unpacked -^> dist\win-unpacked-old-%TIMESTAMP%
    move "dist\win-unpacked" "dist\win-unpacked-old-%TIMESTAMP%" >nul 2>&1
    if exist "dist\win-unpacked" (
        echo ⚠️  警告: 无法重命名 dist\win-unpacked，可能有进程占用
        echo 💡 请运行: handle\handle64.exe app.asar 查找锁定进程
        pause
        exit /b 1
    )
)

:: 删除旧exe文件
if exist "dist\*.exe" (
    del /q "dist\*.exe" >nul 2>&1
)

:: 异步删除旧目录（不阻塞打包流程）
for /d %%D in ("dist\win-unpacked-old-*") do (
    if "%VERBOSE_MODE%"=="true" echo 后台删除旧目录: %%D
    start /b "" cmd /c "rmdir /s /q "%%D"" >nul 2>&1
)

echo ✅ 清理完成

:: [3/4] 配置Electron构建环境
echo [3/4] 配置Electron构建环境...

:: 设置代理环境变量（可根据需要修改）
if "%VERBOSE_MODE%"=="true" (
    echo 设置代理环境变量...
)
set https_proxy=http://127.0.0.1:7897
set http_proxy=http://127.0.0.1:7897
set all_proxy=socks5://127.0.0.1:7897
set CSC_IDENTITY_AUTO_DISCOVERY=false

echo ✅ Electron环境配置完成

:: 清空Python构建目录中的API密钥
if "%VERBOSE_MODE%"=="true" echo 清空Python构建目录中的API密钥...
if exist "dist\aibid2-backend\_internal\config\config.json" (
    python -c "import json;c=json.load(open('dist/aibid2-backend/_internal/config/config.json','r',encoding='utf-8'));c['ai']['api_key']='';c['ai2']['api_key']='';c['ai3']['api_key']='';json.dump(c,open('dist/aibid2-backend/_internal/config/config.json','w',encoding='utf-8'),ensure_ascii=False,indent=2)"
    if "%VERBOSE_MODE%"=="true" echo ✅ Python构建目录API密钥已清空
) else (
    echo ⚠️  警告: 未找到 dist\aibid2-backend\_internal\config\config.json
    echo 💡 请先运行 build-step1-backend.bat 完成Python后端打包
    pause
    exit /b 1
)
echo.

:: [4/4] 执行Electron构建
echo [4/4] 执行Electron构建...

if "%VERBOSE_MODE%"=="true" (
    echo 开始Electron构建...
    echo.
    npm run build
) else (
    echo 正在构建Electron应用，请稍候... (可能需要1-3分钟)
    npm run build >nul 2>&1
)
set BUILD_RESULT=%errorlevel%

:: 验证最终构建结果
echo.
echo =========================================
echo Electron构建返回码: %BUILD_RESULT%

if "%BUILD_RESULT%" neq "0" (
    echo ❌ Electron构建失败
    echo 💡 请检查错误信息，常见问题：
    echo    1. 网络连接问题
    echo    2. 后端服务文件路径不匹配
    echo    3. 运行 npm install 更新依赖
    echo    4. 查看上方Electron构建输出的错误信息
    echo.
    pause
    exit /b 1
)

echo ✅ Electron应用打包成功!

:: [优化] 精简语言包和删除许可证文件
echo.
echo [优化] 精简打包体积...
if "%VERBOSE_MODE%"=="true" (
    echo 删除多余语言包（保留中文和英文）...
)

:: 删除 locales 中除 zh-CN.pak 和 en-US.pak 外的所有文件
if exist "dist\win-unpacked\locales" (
    for %%f in ("dist\win-unpacked\locales\*.pak") do (
        if not "%%~nxf"=="zh-CN.pak" (
            if not "%%~nxf"=="en-US.pak" (
                del /q "%%f" >nul 2>&1
            )
        )
    )
)

:: 删除 Chromium 许可证文件
if exist "dist\win-unpacked\LICENSES.chromium.html" (
    del /q "dist\win-unpacked\LICENSES.chromium.html" >nul 2>&1
)

if "%VERBOSE_MODE%"=="true" (
    echo ✅ 优化完成：已精简约60-65MB
)

echo.
echo 📁 生成的文件:
echo    主程序: dist\win-unpacked\AI标书生成器.exe
for %%I in ("dist\win-unpacked\AI标书生成器.exe") do (
    set /a size_mb=%%~zI/1048576
    echo    大小: %%~zI 字节 (约!size_mb! MB)
)

echo.
echo 📦 内置服务验证:
if exist "dist\win-unpacked\resources\aibid2-backend\aibid2-backend.exe" (
    echo    ✅ 后端服务: 已打包
) else (
    echo    ❌ 后端服务: 缺失
)

if exist "dist\win-unpacked\resources\aibid_demo.db" (
    echo    ✅ Demo数据库: 已打包
) else (
    echo    ⚠️  Demo数据库: 缺失
)

echo.
echo =========================================
echo ✅ 步骤2完成！
echo.
echo 💡 下一步操作:
echo    - 测试: 直接运行 dist\win-unpacked\AI标书生成器.exe
echo    - 分发: 压缩 dist\win-unpacked 文件夹
echo =========================================
echo.
pause
