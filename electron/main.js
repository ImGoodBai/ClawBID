const { app, BrowserWindow, shell, Menu, protocol, ipcMain, dialog } = require('electron');
const path = require('path');
const { spawn } = require('child_process');
const kill = require('tree-kill');
const WindowManager = require('./window-manager');
const MermaidService = require('./mermaid-service');
const fs = require('fs');
const os = require('os');
const https = require('https');
const http = require('http');
const { logger } = require('./logger');

// 加载 .env 配置文件
require('dotenv').config();

// 解决中文输出乱码问题

let mainWindow;
let splashWindow;
let services = {};
let mermaidService; // Mermaid渲染服务
let windowManager;
let fingerBrowserManagers = new Map(); // windowId -> WindowManager
let childWindows = new Set(); // 管理所有子窗口
let updateCheckInterval; // 更新检查定时器
let isStartupPhase = true; // 启动阶段标记
const CUSTOM_TITLEBAR_FLAG = '--enable-custom-titlebar';
const CUSTOM_TITLEBAR_HEIGHT = 40;
const LOCAL_SERVER_PORT_CANDIDATES = [18080, 18081, 18082, 18083, 28080];
let localServerPort = null;

// 根据事件获取对应的WindowManager
function getWindowManagerFromEvent(event) {
    const senderWindow = BrowserWindow.fromWebContents(event.sender);
    if (!senderWindow) {
        console.warn('无法获取发送者窗口');
        return null;
    }
    
    const windowId = senderWindow.id;
    
    // 检查是否是主窗口
    if (senderWindow === mainWindow) {
        return windowManager;
    }
    
    // 检查是否是指纹浏览器窗口
    const fingerWindowManager = fingerBrowserManagers.get(windowId);
    if (fingerWindowManager) {
        return fingerWindowManager;
    }
    
    console.warn(`未找到窗口 ${windowId} 对应的WindowManager`);
    return null;
}

// ==================== 应用更新相关功能 ====================

// 版本比较函数
function compareVersion(current, latest) {
    if (!current || !latest) return 0;
    
    try {
        const currentParts = current.split('.').map(Number);
        const latestParts = latest.split('.').map(Number);
        
        const maxLength = Math.max(currentParts.length, latestParts.length);
        currentParts.length = maxLength;
        latestParts.length = maxLength;
        
        for (let i = 0; i < maxLength; i++) {
            const currentPart = currentParts[i] || 0;
            const latestPart = latestParts[i] || 0;
            
            if (currentPart < latestPart) return -1;
            if (currentPart > latestPart) return 1;
        }
        return 0;
    } catch (error) {
        console.error('版本比较失败:', error);
        return 0;
    }
}

// 获取当前版本号
function getCurrentVersion() {
    try {
        const packageJson = require('../package.json');
        return packageJson.version;
    } catch (error) {
        console.error('获取当前版本失败:', error);
        return '1.0.11';
    }
}

function buildLocalServerUrl(port) {
    return `http://127.0.0.1:${port}`;
}

// 获取基础服务器URL（不包含路径）
function getBaseServerUrl() {
    // 优先级：环境变量SERVER_URL > ENVIRONMENT + config.json
    if (process.env.SERVER_URL) {
        // 如果是完整URL，提取基础URL
        const url = new URL(process.env.SERVER_URL);
        return `${url.protocol}//${url.host}`;
    }
    
    // 从config.json获取环境配置
    const config = getConfig();
    const environment = process.env.ENVIRONMENT || 'PROD'; // 默认生产环境
    
    if (!config.environments || !config.environments[environment]) {
        throw new Error(`配置错误：config.json中缺少 ${environment} 环境配置`);
    }
    
    const envConfig = config.environments[environment];
    console.log(`${environment}环境，使用基础URL: ${envConfig.host}`);
    return envConfig.host;
}

// 获取完整的主应用URL
function getServerUrl() {
    // 优先级：环境变量SERVER_URL > ENVIRONMENT + config.json
    if (process.env.SERVER_URL) {
        console.log(`使用环境变量SERVER_URL: ${process.env.SERVER_URL}`);
        return process.env.SERVER_URL;
    }
    
    // 从config.json获取环境配置
    const config = getConfig();
    const envValue = process.env.ENVIRONMENT;
    console.log(`调试信息 - 从环境变量读取到的ENVIRONMENT值: "${envValue}" (类型: ${typeof envValue})`);
    const environment = envValue || 'PROD'; // 默认生产环境
    
    if (!config.environments || !config.environments[environment]) {
        throw new Error(`配置错误：config.json中缺少 ${environment} 环境配置`);
    }
    
    const envConfig = config.environments[environment];
    const url = `${envConfig.host}${envConfig.basePath}`;
    console.log(`${environment}环境，使用URL: ${url}`);
    return url;
}

// 获取配置信息
function getConfig() {
    const configPath = path.join(__dirname, 'config.json');
    
    if (!fs.existsSync(configPath)) {
        throw new Error(`配置文件不存在: ${configPath}`);
    }
    
    try {
        const config = JSON.parse(fs.readFileSync(configPath, 'utf8'));
        
        // 验证配置结构
        if (!config.environments) {
            throw new Error('config.json缺少environments配置');
        }
        
        // 应用日志配置到logger
        if (config.logging) {
            logger.enableFileLogging = config.logging.fileLogging;
            logger.logLevel = config.logging.level || 'INFO';
            logger.maxLogSize = config.logging.maxLogSize || 10 * 1024 * 1024;
            logger.maxLogFiles = config.logging.maxLogFiles || 5;
            
            if (config.logging.logDirectory) {
                // 判断是否为开发环境
                const isDev = process.argv.includes('--dev');
                
                if (isDev) {
                    // 开发环境使用项目根目录
                    logger.logDir = path.join(process.cwd(), config.logging.logDirectory);
                } else {
                    // 生产环境使用用户数据目录
                    const userDataPath = app.getPath('userData');
                    logger.logDir = path.join(userDataPath, config.logging.logDirectory);
                }
                
                logger.logFile = path.join(logger.logDir, 'app.log');
                logger.errorLogFile = path.join(logger.logDir, 'error.log');
                logger.ensureLogDirectory();
            }
        }
        
        return config;
    } catch (error) {
        throw new Error(`读取配置文件失败: ${error.message}`);
    }
}

// 检查更新
async function checkUpdate() {
    return { disabled: true, message: '源码候选未配置签名更新渠道' };
}
async function legacyCheckUpdate() {
    try {
        const baseServerUrl = getBaseServerUrl();
        const currentVersion = getCurrentVersion();
        
        logger.info(`检查更新: 当前版本 ${currentVersion}, 服务器 ${baseServerUrl}`, 'update');
        
        // 发送HTTP请求获取配置信息
        const response = await fetch(`${baseServerUrl}/api/v1/new/config`);
        
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}: ${response.statusText}`);
        }
        
        const data = await response.json();
        const updateInfo = data.update_info;
        
        if (!updateInfo) {
            logger.info('服务器未返回更新信息', 'update');
            return;
        }
        
        const comparison = compareVersion(currentVersion, updateInfo.version);
        
        if (comparison < 0) {
            logger.info(`发现新版本: ${updateInfo.version} (当前: ${currentVersion})`, 'update');
            
            // 通知渲染进程有新版本可用
            if (mainWindow && !mainWindow.isDestroyed()) {
                mainWindow.webContents.send('update-available', updateInfo);
            }
        } else {
            logger.info(`当前版本已是最新: ${currentVersion}`, 'update');
        }
        
    } catch (error) {
        logger.error('检查更新失败: ' + error.message, 'update');
    }
}

// 下载更新文件
async function downloadUpdate(downloadData) {
    throw new Error('源码候选已停用自动更新下载');
    logger.info('开始下载更新: ' + downloadData.downloadUrl, 'update');
    
    try {
        const response = await fetch(downloadData.downloadUrl);
        if (!response.ok) {
            throw new Error(`下载失败: ${response.status} ${response.statusText}`);
        }
        
        const buffer = await response.arrayBuffer();
        
        // 创建版本专用文件夹
        const versionDir = path.join(os.tmpdir(), `install_exe_${downloadData.version}`);
        if (!fs.existsSync(versionDir)) {
            fs.mkdirSync(versionDir, { recursive: true });
        }
        
        // 从URL提取文件名
        const url = new URL(downloadData.downloadUrl);
        const fileName = path.basename(url.pathname) || `update-${downloadData.version}.exe`;
        
        const filePath = path.join(versionDir, fileName);
        fs.writeFileSync(filePath, Buffer.from(buffer));
        
        logger.info('更新文件下载完成: ' + filePath, 'update');
        
        // 发送下载完成事件到渲染进程
        BrowserWindow.getAllWindows().forEach(window => {
            window.webContents.send('update-downloaded', { filePath, version: downloadData.version });
        });
        
        return filePath;
    } catch (error) {
        logger.error('下载更新失败: ' + error.message, 'update');
        
        // 发送错误事件到渲染进程
        BrowserWindow.getAllWindows().forEach(window => {
            window.webContents.send('update-error', error.message);
        });
        
        throw error;
    }
}

// 安装更新
function installUpdate(filePath) {
    throw new Error('源码候选已停用自动更新安装');
    try {
        logger.info(`启动安装程序: ${filePath}`, 'update');
        
        // 检查文件是否存在
        if (!fs.existsSync(filePath)) {
            throw new Error(`安装文件不存在: ${filePath}`);
        }
        
        // 规范化文件路径，确保正确的路径分隔符
        const normalizedPath = path.normalize(filePath);
        logger.debug(`规范化路径: ${normalizedPath}`, 'update');
        
        // 启动安装程序
        const child = spawn(normalizedPath, [], { // 移除静默安装参数，显示安装界面
            detached: true,
            stdio: 'ignore'
        });
        
        child.on('error', (error) => {
            logger.error('spawn错误: ' + error.message, 'update');
            // 通知渲染进程安装失败
            if (mainWindow && !mainWindow.isDestroyed()) {
                mainWindow.webContents.send('update-install-error', {
                    error: error.message
                });
            }
        });
        
        // 退出当前应用
        setTimeout(() => {
            app.quit();
        }, 1000);
        
    } catch (error) {
        logger.error('启动安装程序失败: ' + error.message, 'update');
        
        // 通知渲染进程安装失败
        if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.webContents.send('update-install-error', {
                error: error.message
            });
        }
    }
}

// 启动定时检查更新
function startUpdateChecker() {
    // 应用启动时立即检查一次
    setTimeout(() => {
        checkUpdate();
    }, 10000); // 延迟10秒，等待服务启动完成
    
    // 每24小时检查一次更新
    updateCheckInterval = setInterval(() => {
        checkUpdate();
    }, 24 * 60 * 60 * 1000);
    
    logger.info('更新检查器已启动，每24小时检查一次', 'update');
}

// 停止更新检查
function stopUpdateChecker() {
    if (updateCheckInterval) {
        clearInterval(updateCheckInterval);
        updateCheckInterval = null;
        logger.info('更新检查器已停止', 'update');
    }
}

// ==================== Python服务相关功能 ====================

// 启动所有Python服务
async function startServices() {
    logger.info('启动clawBID后端服务...', 'service');

    // 检测是否为打包环境
    const isDev = process.argv.includes('--dev');

    if (isDev) {
        // 开发环境：使用Python源码启动
        logger.info('开发模式: 启动Python源码 (app.py)', 'service');

        services.main = spawn('python', ['app.py'], {
            cwd: path.join(__dirname, '..'),
            stdio: 'pipe',
            windowsHide: true,
            env: {
                ...process.env,
                PYTHONIOENCODING: 'utf-8',
                AIBID_SERVER_PORT: process.env.AIBID_SERVER_PORT || '18080'
            }
        });
    } else {
        // 生产环境：使用打包后的可执行文件
        const resourcePath = process.resourcesPath;
        const exePath = path.join(resourcePath, 'aibid2-backend', 'aibid2-backend.exe');
        const userDataPath = app.getPath('userData');

        fs.mkdirSync(userDataPath, { recursive: true });

        logger.info(`生产模式: 启动打包后端: ${exePath}`, 'service');

        services.main = spawn(exePath, [], {
            cwd: userDataPath,
            stdio: 'pipe',
            windowsHide: true,
            env: {
                ...process.env,
                PYTHONIOENCODING: 'utf-8',
                PYTHONLEGACYWINDOWSSTDIO: 'utf-8',
                RESOURCES_PATH: resourcePath,
                AIBID_USER_DATA_DIR: userDataPath,
                AIBID_HOT_RELOAD: '0',
                AIBID_SERVER_PORT: process.env.AIBID_SERVER_PORT || '18080'
            }
        });
    }
    
    // 监听服务输出 - 使用统一日志格式
    Object.keys(services).forEach(name => {
        services[name].stdout.on('data', (data) => {
            // 使用logger的专门方法处理Python输出
            logger.logPythonOutput(data, `${name}-stdout`);
        });
        
        services[name].stderr.on('data', (data) => {
            // stderr通常是错误或调试信息，也统一处理
            logger.logPythonOutput(data, `${name}-stderr`);
        });
        
        services[name].on('close', (code) => {
            logger.warn(`${name}进程退出，代码: ${code}`, 'service');
        });
        
        services[name].on('error', (error) => {
            logger.error(`${name}进程错误: ${error.message}`, 'service');
        });
    });
    
    // 等待服务器启动
    return new Promise((resolve) => {
        setTimeout(() => {
            console.log('所有Python服务启动完成');
            resolve();
        }, 5000);
    });
}

// 创建菜单模板
function createMenu() {
    const template = [
        {
            label: '文件',
            submenu: [
                {
                    label: '新建窗口',
                    accelerator: 'CmdOrCtrl+N',
                    click: () => {
                        createWindow();
                    }
                },
                { type: 'separator' },
                {
                    label: '退出',
                    accelerator: process.platform === 'darwin' ? 'Cmd+Q' : 'Ctrl+Q',
                    click: () => {
                        app.quit();
                    }
                }
            ]
        },
        {
            label: '导航',
            submenu: [
                {
                    label: '后退',
                    accelerator: 'Alt+Left',
                    click: () => {
                        const focusedWindow = BrowserWindow.getFocusedWindow();
                        if (focusedWindow && focusedWindow.webContents.canGoBack()) {
                            focusedWindow.webContents.goBack();
                        }
                    }
                },
                {
                    label: '前进',
                    accelerator: 'Alt+Right',
                    click: () => {
                        const focusedWindow = BrowserWindow.getFocusedWindow();
                        if (focusedWindow && focusedWindow.webContents.canGoForward()) {
                            focusedWindow.webContents.goForward();
                        }
                    }
                },
                {
                    label: '刷新',
                    accelerator: 'F5',
                    click: () => {
                        const focusedWindow = BrowserWindow.getFocusedWindow();
                        if (focusedWindow) {
                            focusedWindow.webContents.reload();
                        }
                    }
                },
                {
                    label: '强制刷新',
                    accelerator: 'CmdOrCtrl+Shift+R',
                    click: () => {
                        const focusedWindow = BrowserWindow.getFocusedWindow();
                        if (focusedWindow) {
                            focusedWindow.webContents.reloadIgnoringCache();
                        }
                    }
                },
                { type: 'separator' },
                {
                    label: '主页',
                    accelerator: 'Alt+Home',
                    click: () => {
                        const focusedWindow = BrowserWindow.getFocusedWindow();
                        if (focusedWindow) {
                            focusedWindow.loadURL(getServerUrl());
                        }
                    }
                }
            ]
        },
        {
            label: '视图',
            submenu: [
                {
                    label: '放大',
                    accelerator: 'CmdOrCtrl+Plus',
                    click: () => {
                        const focusedWindow = BrowserWindow.getFocusedWindow();
                        if (focusedWindow) {
                            const currentZoom = focusedWindow.webContents.getZoomLevel();
                            focusedWindow.webContents.setZoomLevel(currentZoom + 1);
                        }
                    }
                },
                {
                    label: '缩小',
                    accelerator: 'CmdOrCtrl+-',
                    click: () => {
                        const focusedWindow = BrowserWindow.getFocusedWindow();
                        if (focusedWindow) {
                            const currentZoom = focusedWindow.webContents.getZoomLevel();
                            focusedWindow.webContents.setZoomLevel(currentZoom - 1);
                        }
                    }
                },
                {
                    label: '实际大小',
                    accelerator: 'CmdOrCtrl+0',
                    click: () => {
                        const focusedWindow = BrowserWindow.getFocusedWindow();
                        if (focusedWindow) {
                            focusedWindow.webContents.setZoomLevel(0);
                        }
                    }
                },
                { type: 'separator' },
                {
                    label: '全屏',
                    accelerator: 'F11',
                    click: () => {
                        const focusedWindow = BrowserWindow.getFocusedWindow();
                        if (focusedWindow) {
                            const isFullScreen = focusedWindow.isFullScreen();
                            focusedWindow.setFullScreen(!isFullScreen);
                        }
                    }
                }
            ]
        },
        {
            label: '工具',
            submenu: [
                {
                    label: '开发者工具',
                    accelerator: 'F12',
                    click: () => {
                        const focusedWindow = BrowserWindow.getFocusedWindow();
                        if (focusedWindow) {
                            focusedWindow.webContents.openDevTools();
                        }
                    }
                }
            ]
        }
    ];

    // macOS特殊处理
    if (process.platform === 'darwin') {
        template.unshift({
            label: 'clawBID',
            submenu: [
                {
                    label: '关于 clawBID',
                    role: 'about'
                },
                { type: 'separator' },
                {
                    label: '隐藏 clawBID',
                    accelerator: 'Command+H',
                    role: 'hide'
                },
                {
                    label: '隐藏其他',
                    accelerator: 'Command+Alt+H',
                    role: 'hideothers'
                },
                {
                    label: '显示全部',
                    role: 'unhide'
                },
                { type: 'separator' },
                {
                    label: '退出',
                    accelerator: 'Command+Q',
                    click: () => app.quit()
                }
            ]
        });
    }

    return Menu.buildFromTemplate(template);
}

// 创建新窗口（用于target="_blank"链接）
function createNewWindow(url, parentWindow = null) {
    const newWindow = new BrowserWindow({
        width: 1200,
        height: 800,
        minWidth: 800,
        minHeight: 600,
        frame: false,
        autoHideMenuBar: true,
        webPreferences: {
            nodeIntegration: false,
            contextIsolation: true,
            enableRemoteModule: false,
            webSecurity: true,
            allowRunningInsecureContent: false,
            preload: path.join(__dirname, 'preload.js'),
            additionalArguments: [CUSTOM_TITLEBAR_FLAG, '--aibid-origin=' + new URL(getBaseServerUrl()).origin],
            // 继承父窗口的session（如果存在）
            session: parentWindow ? parentWindow.webContents.session : undefined
        },
        icon: path.join(__dirname, '../favicon-256.ico'),
        title: 'clawBID - 新窗口'
        // parent: parentWindow // 注释掉父子关系，让窗口独立运行
    });

    // 加载目标URL
    newWindow.webContents.on('will-navigate', (event, destination) => {
        try { if (new URL(destination).origin !== new URL(getBaseServerUrl()).origin) { event.preventDefault(); shell.openExternal(destination); } } catch { event.preventDefault(); }
    });
    newWindow.loadURL(url);

    // 开发模式下打开开发者工具
    if (process.argv.includes('--dev')) {
        newWindow.webContents.openDevTools();
    }

    // 为新窗口也设置窗口打开处理器
    newWindow.webContents.setWindowOpenHandler(({ url }) => {
        return handleWindowOpen(url, newWindow);
    });


    // 窗口关闭时从集合中移除
    newWindow.on('closed', () => {
        childWindows.delete(newWindow);
    });

    // 添加到子窗口集合
    childWindows.add(newWindow);
    
    console.log('创建新窗口');
    return newWindow;
}

// 处理窗口打开请求
function handleWindowOpen(url, parentWindow) {
    try {
        let fullUrl = url;
        
        // 处理相对路径，转换为完整URL
        if (url.startsWith('/')) {
            const currentUrl = parentWindow.webContents.getURL();
            const baseUrl = new URL(currentUrl);
            fullUrl = `${baseUrl.protocol}//${baseUrl.host}${url}`;
        }
        
        const parsedUrl = new URL(fullUrl);
        const currentUrl = parentWindow.webContents.getURL();
        const currentHost = new URL(currentUrl).host;
        
        // 如果是同域链接（包括localhost、127.0.0.1、自定义端口等），在新electron窗口中打开
        if (parsedUrl.host === currentHost) {
            createNewWindow(fullUrl, parentWindow);
            return { action: 'deny' };
        }
        
        // 如果是外部链接，使用系统默认浏览器打开
        if (parsedUrl.protocol === 'https:' || parsedUrl.protocol === 'http:') {
            shell.openExternal(fullUrl);
            return { action: 'deny' }; // 阻止默认行为
        }
        
        // 其他情况使用系统默认浏览器
        shell.openExternal(fullUrl);
        return { action: 'deny' };
        
    } catch (error) {
        console.error('处理窗口打开请求失败:', error);
        // 出错时使用系统默认浏览器
        shell.openExternal(url);
        return { action: 'deny' };
    }
}

// 等待服务就绪
async function waitForService(url, maxRetries = 10) {
    logger.info('[waitForService] 函数开始执行', 'startup');
    const retryDelays = [2000, 3000, 4000, 6000, 8000, 10000, 12000, 15000, 20000, 30000];
    const testUrl = url;  // 直接检测主页，不再使用不存在的API端点

    logger.info(`[waitForService] 开始检测服务状态: ${testUrl}`, 'startup');

    for (let i = 0; i < maxRetries; i++) {
        try {
            const controller = new AbortController();
            const timeoutId = setTimeout(() => controller.abort(), 5000);

            const response = await fetch(testUrl, {
                method: 'GET',
                signal: controller.signal,
                headers: {
                    'Cache-Control': 'no-cache',
                    'User-Agent': 'clawBID-Electron/1.0.11'
                }
            });

            clearTimeout(timeoutId);

            if (response.ok) {
                logger.info(`服务检测成功 (第${i + 1}次尝试)`, 'startup');
                return true;
            }

            logger.warn(`服务返回错误状态: ${response.status}`, 'startup');
        } catch (error) {
            logger.info(`服务检测失败 (第${i + 1}/${maxRetries}次): ${error.message}`, 'startup');
        }

        // 更新加载页面状态
        if (mainWindow && !mainWindow.isDestroyed()) {
            const progress = Math.round((i + 1) / maxRetries * 100);
            mainWindow.webContents.send('loading-status', {
                status: `正在连接服务... (${i + 1}/${maxRetries})`,
                detail: i < 3 ? '初始化中' : i < 6 ? '服务启动中' : '等待响应',
                progress: progress
            });
        }

        // 如果还有重试机会，等待后继续
        if (i < maxRetries - 1) {
            const delay = retryDelays[Math.min(i, retryDelays.length - 1)];
            logger.info(`${delay/1000}秒后重试`, 'startup');
            await new Promise(resolve => setTimeout(resolve, delay));
        }
    }

    logger.error(`服务检测失败，已达到最大重试次数`, 'startup');
    return false;
}

// 加载应用主流程
async function loadApplication(window) {
    logger.info('[loadApplication] 开始执行', 'startup');

    // 1. 先显示加载页面
    logger.info('[loadApplication] 步骤1: 准备加载loading.html', 'startup');
    const loadingPath = path.join(__dirname, 'loading.html');
    logger.info(`[loadApplication] loading.html路径: ${loadingPath}`, 'startup');

    try {
        await window.loadFile(loadingPath);
        logger.info('[loadApplication] loading.html加载完成', 'startup');
    } catch (error) {
        logger.error(`[loadApplication] loading.html加载失败: ${error.message}`, 'startup');
    }

    // 2. 等待页面加载完成
    logger.info('[loadApplication] 步骤2: 设置did-finish-load监听器', 'startup');

    await new Promise((resolve, reject) => {
        let resolved = false;

        // 添加超时保护
        const timeout = setTimeout(() => {
            if (!resolved) {
                logger.error('[loadApplication] 等待did-finish-load超时(10秒)', 'startup');
                resolved = true;
                resolve(); // 超时也继续执行，不阻塞
            }
        }, 10000);

        window.webContents.once('did-finish-load', () => {
            if (!resolved) {
                logger.info('[loadApplication] did-finish-load事件触发', 'startup');
                resolved = true;
                clearTimeout(timeout);
                resolve();
            }
        });

        logger.info('[loadApplication] 监听器已设置，等待事件...', 'startup');
    });

    // 3. 检查服务状态
    logger.info('[loadApplication] 步骤3: 准备检查服务状态', 'startup');
    const serverUrl = getServerUrl();
    logger.info(`[loadApplication] 服务URL: ${serverUrl}`, 'startup');

    // 从配置文件读取重试次数
    const config = getConfig();
    const maxRetries = config.errorPage?.maxRetries || 10;
    logger.info(`[loadApplication] 使用配置的重试次数: ${maxRetries}`, 'startup');

    const serviceReady = await waitForService(serverUrl, maxRetries);
    logger.info(`[loadApplication] 服务检测结果: ${serviceReady}`, 'startup');

    // 4. 根据服务状态加载相应页面
    logger.info('[loadApplication] 步骤4: 根据服务状态加载页面', 'startup');
    if (serviceReady) {
        logger.info('[loadApplication] 服务就绪，准备加载主页面', 'startup');

        // 设置主页面加载失败的错误处理
        const loadErrorHandler = (event, errorCode, errorDescription, validatedURL) => {
            // 忽略 ABORTED 错误（-3），这通常是正常的页面切换
            if (errorCode !== -3) {
                logger.error(`[loadApplication] 主页面加载失败: ${errorCode} - ${errorDescription}`, 'startup');
                logger.info('[loadApplication] 降级到错误页面', 'startup');

                // 移除错误监听器，避免重复触发
                window.webContents.removeListener('did-fail-load', loadErrorHandler);

                // 显示错误页面
                window.loadFile(path.join(__dirname, 'error.html'));
            }
        };

        // 注册错误处理器
        window.webContents.once('did-fail-load', loadErrorHandler);

        // 加载主页面
        window.loadURL(serverUrl);
        isStartupPhase = false;

        // 设置成功加载的处理（移除错误监听器）
        window.webContents.once('did-finish-load', () => {
            window.webContents.removeListener('did-fail-load', loadErrorHandler);
            logger.info('[loadApplication] 主页面加载成功', 'startup');
        });

        logger.info('[loadApplication] 主页面加载命令已发送', 'startup');
    } else {
        logger.error('[loadApplication] 服务不可用，准备显示错误页面', 'startup');
        window.loadFile(path.join(__dirname, 'error.html'));
        isStartupPhase = false;
        logger.info('[loadApplication] 错误页面加载命令已发送', 'startup');
    }

    logger.info('[loadApplication] 执行完成', 'startup');
}

// 添加错误处理逻辑
function addErrorHandling(window) {
    // 页面加载失败处理
    window.webContents.on('did-fail-load', (event, errorCode, errorDescription, validatedURL) => {
        console.error(`页面加载失败: ${errorCode} - ${errorDescription} - ${validatedURL}`);

        // 启动阶段的连接错误由重试机制处理，避免冲突
        if (isStartupPhase && [-102, -2, -6, -106].includes(errorCode)) {
            console.log('启动阶段连接错误，由重试机制处理');
            return;
        }

        // 常见的网络错误代码
        const networkErrors = [-2, -6, -102, -106, -108, -109, -118];

        if (networkErrors.includes(errorCode)) {
            console.log('检测到网络错误，显示错误页面');
            window.loadFile(path.join(__dirname, 'error.html'));
        }
    });
    
    // 页面崩溃处理
    window.webContents.on('render-process-gone', (event, details) => {
        console.error('渲染进程崩溃:', details);
        
        if (details.reason === 'crashed' || details.reason === 'oom') {
            console.log('页面崩溃，尝试重新加载');
            setTimeout(() => {
                if (!window.isDestroyed()) {
                    window.reload();
                }
            }, 1000);
        }
    });
    
    // 页面无响应处理
    window.webContents.on('unresponsive', () => {
        console.warn('页面无响应');
        // 可以选择显示一个对话框询问用户是否重载页面
    });
    
    window.webContents.on('responsive', () => {
        console.log('页面恢复响应');
    });
}

// 创建启动画面窗口
function createSplashWindow() {
    const config = getConfig();
    
    if (!config.splash || !config.splash.enabled) {
        return null;
    }
    
    splashWindow = new BrowserWindow({
        width: 400,
        height: 300,
        frame: false,
        alwaysOnTop: true,
        resizable: false,
        webPreferences: {
            nodeIntegration: false,
            contextIsolation: true,
            enableRemoteModule: false
        },
        icon: path.join(__dirname, '../favicon-256.ico')
    });
    
    splashWindow.loadFile(path.join(__dirname, 'splash.html'));
    
    splashWindow.on('closed', () => {
        splashWindow = null;
    });
    
    return splashWindow;
}

function getWindowStatePayload(window) {
    if (!window || window.isDestroyed()) {
        return { isMaximized: false, isFullScreen: false };
    }

    return {
        isMaximized: window.isMaximized(),
        isFullScreen: window.isFullScreen()
    };
}

function sendWindowStateUpdate(window) {
    if (!window || window.isDestroyed()) {
        return;
    }

    try {
        window.webContents.send('window-state-changed', getWindowStatePayload(window));
    } catch (error) {
        console.warn('发送窗口状态更新失败:', error);
    }
}

function registerWindowStateEvents(window) {
    if (!window) {
        return;
    }

    const emitState = () => sendWindowStateUpdate(window);
    window.on('maximize', emitState);
    window.on('unmaximize', emitState);
    window.on('enter-full-screen', emitState);
    window.on('leave-full-screen', emitState);
}

function getNavigationStatePayload(window) {
    if (!window || window.isDestroyed() || !window.webContents || window.webContents.isDestroyed()) {
        return { canGoBack: false, canGoForward: false };
    }

    return {
        canGoBack: window.webContents.canGoBack(),
        canGoForward: window.webContents.canGoForward()
    };
}

function sendNavigationStateUpdate(window) {
    if (!window || window.isDestroyed()) {
        return;
    }

    try {
        window.webContents.send('navigation-state-changed', getNavigationStatePayload(window));
    } catch (error) {
        console.warn('发送导航状态更新失败:', error);
    }
}

function registerNavigationEvents(window) {
    if (!window || !window.webContents) {
        return;
    }

    const emitNavigationState = () => sendNavigationStateUpdate(window);
    const events = ['did-start-navigation', 'did-navigate', 'did-navigate-in-page', 'did-frame-finish-load', 'did-finish-load'];

    events.forEach(eventName => {
        window.webContents.on(eventName, emitNavigationState);
    });
}

// 创建主窗口
function createWindow() {
    const appConfig = getConfig();
    const winCfg = (appConfig && appConfig.window) ? appConfig.window : {};
    mainWindow = new BrowserWindow({
        width: Number(winCfg.width) || 1100,
        height: Number(winCfg.height) || 800,
        minWidth: Number(winCfg.minWidth) || 900,
        minHeight: Number(winCfg.minHeight) || 700,
        show: false,  // 启动时隐藏窗口
        backgroundColor: '#f8f9fa',  // 设置背景色避免白屏
        frame: false,
        autoHideMenuBar: true,
        webPreferences: {
            nodeIntegration: false,
            contextIsolation: true,
            enableRemoteModule: false,
            webSecurity: true,
            allowRunningInsecureContent: false,
            backgroundThrottling: false,  // 防止后台限制
            preload: path.join(__dirname, 'preload.js'),
            additionalArguments: [CUSTOM_TITLEBAR_FLAG, '--aibid-origin=' + new URL(getBaseServerUrl()).origin]
        },
        icon: path.join(__dirname, '../favicon-256.ico'),
        title: 'clawBID'
    });

    Menu.setApplicationMenu(null);
    if (typeof mainWindow.removeMenu === 'function') {
        mainWindow.removeMenu();
    }
    mainWindow.setMenuBarVisibility(false);

    registerWindowStateEvents(mainWindow);
    registerNavigationEvents(mainWindow);

    // 加载主应用界面（新的启动流程）
    loadApplication(mainWindow);

    // 页面加载完成后显示窗口
    mainWindow.once('ready-to-show', () => {
        // 关闭启动画面
        if (splashWindow && !splashWindow.isDestroyed()) {
            splashWindow.close();
        }
        
        mainWindow.show();
        console.log('主窗口已显示');
        sendWindowStateUpdate(mainWindow);
        sendNavigationStateUpdate(mainWindow);
        isStartupPhase = false; // 启动阶段结束
    });

    // 添加加载超时保护
    setTimeout(() => {
        if (!mainWindow.isVisible()) {
            console.log('页面加载超时，强制显示窗口');
            mainWindow.show();
        }
    }, 10000);  // 10秒超时显示

    // 开发模式下打开开发者工具
    if (process.argv.includes('--dev')) {
        mainWindow.webContents.openDevTools();
    }

    // 初始化窗口管理器（指纹浏览器功能）
    windowManager = new WindowManager(mainWindow, { chromeOffsetHeight: CUSTOM_TITLEBAR_HEIGHT });
    
    // 监听窗口大小变化
    mainWindow.on('resize', () => {
        if (windowManager && windowManager.activeEnvId) {
            const tabInfo = windowManager.environmentTabs.get(windowManager.activeEnvId);
            if (tabInfo && tabInfo.browserView) {
                const { width, height } = mainWindow.getBounds();
                const headerHeight = 60 + CUSTOM_TITLEBAR_HEIGHT;
                const navHeight = 50;
                const tabsHeight = 50;
                const topOffset = headerHeight + navHeight + tabsHeight;
                
                tabInfo.browserView.setBounds({ 
                    x: 0, 
                    y: topOffset, 
                    width, 
                    height: height - topOffset 
                });
            }
        }
    });
    
    // 处理窗口关闭
    mainWindow.on('closed', () => {
        if (windowManager) {
            windowManager.cleanup();
        }
        // 关闭 MermaidService 隐藏窗口，确保 window-all-closed 能触发
        if (mermaidService) {
            mermaidService.stop();
        }
        mainWindow = null;
    });

    // 处理新窗口打开请求
    mainWindow.webContents.setWindowOpenHandler(({ url }) => {
        return handleWindowOpen(url, mainWindow);
    });

    // 防止导航到其他页面
    mainWindow.webContents.on('will-navigate', (event, navigationUrl) => {
        const parsedUrl = new URL(navigationUrl);
        const baseServerUrl = getBaseServerUrl();
        if (parsedUrl.origin !== new URL(baseServerUrl).origin) {
            event.preventDefault();
        }
    });

    // 添加错误处理
    addErrorHandling(mainWindow);
}

// 端口占用检测函数
async function checkPortAvailable(port) {
    const net = require('net');
    return new Promise((resolve) => {
        const server = net.createServer();
        server.listen({ port, host: '127.0.0.1', exclusive: true }, () => {
            server.close(() => resolve(true));
        });
        server.on('error', () => resolve(false));
    });
}

// 早期端口检测（在任何服务启动前）
async function checkRequiredPorts() {
    const port8012Available = await checkPortAvailable(8012);
    const port5555Available = await checkPortAvailable(5555);
    
    if (!port8012Available || !port5555Available) {
        const occupiedPorts = [];
        if (!port8012Available) occupiedPorts.push('8012(Electron服务)');
        if (!port5555Available) occupiedPorts.push('5555(TTD服务)');
        
        logger.error(`端口占用检测：以下端口被占用 - ${occupiedPorts.join(', ')}，应用启动失败`, 'startup');
        dialog.showErrorBox('端口被占用', 
            `以下端口被占用，无法启动应用:\n${occupiedPorts.join('\n')}\n\n请关闭占用端口的程序后重试。`);
        app.quit();
        return false;
    }
    return true;
}

async function ensureLocalServerUrl() {
    if (process.env.SERVER_URL) {
        return process.env.SERVER_URL;
    }

    if (localServerPort) {
        const url = buildLocalServerUrl(localServerPort);
        process.env.AIBID_SERVER_PORT = String(localServerPort);
        process.env.SERVER_URL = url;
        return url;
    }

    for (const port of LOCAL_SERVER_PORT_CANDIDATES) {
        if (await checkPortAvailable(port)) {
            localServerPort = port;
            process.env.AIBID_SERVER_PORT = String(port);
            process.env.SERVER_URL = buildLocalServerUrl(port);
            logger.info(`本地后端将使用端口 ${port}`, 'startup');
            return process.env.SERVER_URL;
        }
    }

    const portList = LOCAL_SERVER_PORT_CANDIDATES.join(', ');
    logger.error(`无法为内置后端分配可用端口: ${portList}`, 'startup');
    dialog.showErrorBox(
        '本地服务端口不可用',
        `本地后端候选端口都已被占用:\n${portList}\n\n请关闭占用端口的程序后重试。`
    );
    app.quit();
    return null;
}

// 解析自定义协议URL（aibid://set-config?api_key=xxx&api_base=yyy）
function parseProtocolUrl(url) {
    try {
        if (!url || !url.startsWith('aibid://')) {
            return null;
        }

        // 提取参数部分
        const urlObj = new URL(url);
        const params = {};

        // 解析查询参数
        urlObj.searchParams.forEach((value, key) => {
            params[key] = decodeURIComponent(value);
        });

        logger.info('已接收模型配置协议参数（凭据不记录）', 'protocol');
        return params;
    } catch (error) {
        logger.error('模型配置协议格式无效（不记录输入）', 'protocol');
        return null;
    }
}

// 处理协议URL参数并发送到渲染进程
function handleProtocolUrl(url) {
    const params = parseProtocolUrl(url);
    if (!params) {
        return;
    }

    // 确保主窗口存在
    if (mainWindow && mainWindow.webContents) {
        // 强制加载设置页
        mainWindow.loadURL(getBaseServerUrl() + '/settings');

        // 等待页面加载完成后发送参数
        mainWindow.webContents.once('did-finish-load', () => {
            mainWindow.webContents.send('protocol-import', params);
        });
    }
}

// 注册自定义协议（必须在requestSingleInstanceLock之前）
if (process.defaultApp) {
    if (process.argv.length >= 2) {
        app.setAsDefaultProtocolClient('aibid', process.execPath, [path.resolve(process.argv[1])]);
    }
} else {
    app.setAsDefaultProtocolClient('aibid');
}

// 单实例检测
if (!app.requestSingleInstanceLock()) {
    app.quit();
    return;
}

// 当用户尝试运行第二个实例时，聚焦到现有窗口
app.on('second-instance', (event, commandLine, workingDirectory) => {
    console.log('检测到第二个实例启动，聚焦到现有窗口');
        // Sensitive protocol URLs are not logged.

    // 检查是否是协议URL启动
    const protocolUrl = commandLine.find(arg => arg.startsWith('aibid://'));
    if (protocolUrl) {
        // Sensitive protocol URLs are not logged.
        handleProtocolUrl(protocolUrl);
    }

    if (mainWindow) {
        if (mainWindow.isMinimized()) mainWindow.restore();
        mainWindow.focus();
    }
});

// Electron应用就绪
app.whenReady().then(async () => {
    console.log('Electron应用启动中...');
    
    // 早期端口检测
    const portsAvailable = await checkRequiredPorts();
    if (!portsAvailable) {
        return; // 端口被占用，已退出
    }
    
    // 创建启动画面
    const localServerUrl = await ensureLocalServerUrl();
    if (!localServerUrl) {
        return;
    }

    createSplashWindow();

    // 先启动Python服务（MermaidService依赖它加载mermaid.js）
    await startServices();

    // 启动Mermaid渲染服务（需要从后端加载mermaid.min.js）
    const baseUrl = getBaseServerUrl();
    mermaidService = new MermaidService(baseUrl);
    await mermaidService.start();

    // 然后创建窗口
    createWindow();

    // 启动更新检查器
    // Signed release channel not configured; no automatic update requests.

    // 处理首次启动时的协议URL（Windows）
    if (process.platform === 'win32') {
        const protocolUrl = process.argv.find(arg => arg.startsWith('aibid://'));
        if (protocolUrl) {
        // Sensitive protocol URLs are not logged.
            // 延迟处理，确保窗口已完全加载
            setTimeout(() => {
                handleProtocolUrl(protocolUrl);
            }, 2000);
        }
    }

    // 启动Electron内置HTTP服务器（端口已检测过）
    // Unrelated fingerprint-browser HTTP bridge is disabled in ClawBID.


    app.on('activate', () => {
        if (BrowserWindow.getAllWindows().length === 0) {
            createWindow();
        }
    });
});

// ==================== 进程清理相关功能 ====================

// 清理状态标记
let isCleaningUp = false;
let cleanupCompleted = false;

// 统一清理函数
async function cleanupResources() {
    if (isCleaningUp || cleanupCompleted) {
        logger.info('清理已在进行或已完成，跳过', 'cleanup');
        return;
    }
    
    isCleaningUp = true;
    logger.info('开始清理资源...', 'cleanup');
    
    try {
        // 1. 关闭所有子窗口
        childWindows.forEach(window => {
            if (!window.isDestroyed()) {
                window.close();
            }
        });
        childWindows.clear();
        logger.info('所有子窗口已关闭', 'cleanup');

        // 2. 杀死Python进程树（使用tree-kill）
        const killPromises = Object.keys(services).map(name => {
            return new Promise((resolve) => {
                if (services[name] && services[name].pid) {
                    const pid = services[name].pid;
                    logger.info(`清理 ${name} 进程 (PID: ${pid})`, 'cleanup');
                    kill(pid, 'SIGTERM', (err) => {
                        if (err) {
                            logger.error(`清理 ${name} 失败: ${err.message}`, 'cleanup');
                        } else {
                            logger.info(`${name} 进程已清理`, 'cleanup');
                        }
                        resolve();
                    });
                } else {
                    resolve();
                }
            });
        });
        
        // 等待所有进程清理完成（最多3秒）
        await Promise.race([
            Promise.all(killPromises),
            new Promise(resolve => setTimeout(resolve, 3000))
        ]);
        logger.info('Python进程清理完成', 'cleanup');

        // 3. 停止Mermaid渲染服务
        if (mermaidService) {
            mermaidService.stop();
            logger.info('Mermaid渲染服务已停止', 'cleanup');
        }

        // 4. 停止更新检查器
        stopUpdateChecker();
        
        cleanupCompleted = true;
        logger.info('资源清理完成', 'cleanup');
        
    } catch (error) {
        logger.error('清理资源时出错: ' + error.message, 'cleanup');
    } finally {
        isCleaningUp = false;
    }
}

// 关键节点1: before-quit (仅记录日志，不阻止退出)
app.on('before-quit', () => {
    logger.info('触发 before-quit 事件', 'lifecycle');
});

// 关键节点2: window-all-closed (所有窗口关闭时)
app.on('window-all-closed', () => {
    logger.info('触发 window-all-closed 事件', 'lifecycle');

    if (process.platform !== 'darwin') {
        // 同步开始清理，完成后退出
        cleanupResources().then(() => {
            logger.info('清理完成，调用 app.quit()', 'lifecycle');
            app.quit();
        }).catch((err) => {
            logger.error('清理出错: ' + err.message, 'lifecycle');
            app.quit();
        });
    }
});

// 关键节点3: 进程退出事件 (最后防线，只能同步操作)
process.on('exit', () => {
    logger.info('进程即将退出 (exit事件)', 'lifecycle');
    
    // 注意：这里只能执行同步操作
    if (!cleanupCompleted) {
        logger.warn('执行紧急同步清理', 'cleanup');
        
        // 同步版本的紧急清理
        Object.keys(services).forEach(name => {
            if (services[name] && services[name].pid) {
                try {
                    process.kill(services[name].pid, 'SIGKILL');
                    logger.info(`紧急终止 ${name} 进程 (PID: ${services[name].pid})`, 'cleanup');
                } catch (e) {
                    logger.error(`紧急终止 ${name} 失败: ${e.message}`, 'cleanup');
                }
            }
        });
    }
});

// 阻止证书错误
app.on('certificate-error', (event, webContents, url, error, certificate, callback) => {
    event.preventDefault();
    callback(true);
});

// IPC事件处理 - 指纹浏览器功能
ipcMain.handle('create-environment-tab', async (event, { envId, fingerprint }) => {
    console.log('收到创建标签请求:', { envId, fingerprint });
    const targetWindowManager = getWindowManagerFromEvent(event);
    if (!targetWindowManager) {
        return { success: false, message: '窗口管理器未找到' };
    }
    return await targetWindowManager.createEnvironmentTab(envId, fingerprint);
});

ipcMain.handle('switch-environment-tab', async (event, { envId }) => {
    console.log('收到切换标签请求:', envId);
    const targetWindowManager = getWindowManagerFromEvent(event);
    if (!targetWindowManager) {
        return { success: false, message: '窗口管理器未找到' };
    }
    const success = await targetWindowManager.switchToTab(envId);
    return { success, envId };
});

ipcMain.handle('close-environment-tab', async (event, { envId }) => {
    console.log('收到关闭标签请求:', envId);
    const targetWindowManager = getWindowManagerFromEvent(event);
    if (!targetWindowManager) {
        return { success: false, message: '窗口管理器未找到' };
    }
    const success = targetWindowManager.closeTab(envId);
    return { success, envId };
});

ipcMain.handle('navigate-tab-to-url', async (event, { envId, url }) => {
        // Sensitive protocol URLs are not logged.
    const targetWindowManager = getWindowManagerFromEvent(event);
    if (!targetWindowManager) {
        return { success: false, message: '窗口管理器未找到' };
    }
    const success = await targetWindowManager.navigateToUrl(envId, url);
    return { success, envId, url };
});

ipcMain.handle('get-tab-status', async (event, { envId }) => {
    const targetWindowManager = getWindowManagerFromEvent(event);
    if (!targetWindowManager) {
        return null;
    }
    return targetWindowManager.getTabStatus(envId);
});

ipcMain.handle('get-all-tabs', async (event) => {
    const targetWindowManager = getWindowManagerFromEvent(event);
    if (!targetWindowManager) {
        return [];
    }
    return targetWindowManager.getAllTabs();
});

// IPC事件处理 - 应用更新功能
ipcMain.handle('download-update', async (event, downloadData) => {
    console.log('收到下载更新请求:', downloadData);
    try {
        const filePath = await downloadUpdate(downloadData);
        return { success: true, filePath };
    } catch (error) {
        return { success: false, error: error.message };
    }
});

ipcMain.handle('install-update', async (event, { filePath }) => {
    console.log('收到安装更新请求:', filePath);
    try {
        installUpdate(filePath);
        return { success: true };
    } catch (error) {
        return { success: false, error: error.message };
    }
});

ipcMain.handle('check-update-now', async (event) => {
    console.log('收到立即检查更新请求');
    try {
        await checkUpdate();
        return { success: true };
    } catch (error) {
        return { success: false, error: error.message };
    }
});

// 检查更新文件缓存
ipcMain.handle('check-update-cache', async (event, downloadData) => {
    try {
        const versionDir = path.join(os.tmpdir(), `install_exe_${downloadData.version}`);
        
        // 检查版本文件夹是否存在
        if (!fs.existsSync(versionDir)) {
            return { exists: false };
        }
        
        // 查找文件夹中的exe文件
        const files = fs.readdirSync(versionDir);
        const exeFile = files.find(file => file.endsWith('.exe'));
        
        if (exeFile) {
            const filePath = path.join(versionDir, exeFile);
            console.log('发现缓存文件:', filePath);
            return { exists: true, filePath };
        }
        
        return { exists: false };
    } catch (error) {
        console.error('检查缓存失败:', error);
        return { exists: false, error: error.message };
    }
});

// 获取服务器配置信息（供前端使用）
ipcMain.handle('get-server-config', async (event) => {
    try {
        return {
            serverUrl: getServerUrl(),
            environment: process.env.ENVIRONMENT || 'DEV',
            customUrl: process.env.SERVER_URL || null
        };
    } catch (error) {
        console.error('获取服务器配置失败:', error);
        return { 
            serverUrl: getServerUrl(), // 使用统一的函数，不硬编码
            environment: 'DEV',
            customUrl: null,
            error: error.message 
        };
    }
});

// 打开指纹浏览器窗口
ipcMain.handle('open-finger-browser-window', async (event) => {
    console.log('收到打开指纹浏览器窗口请求');
    
    // 创建新的指纹浏览器窗口
    const fingerBrowserWindow = new BrowserWindow({
        width: 1200,
        height: 800,
        minWidth: 800,
        minHeight: 600,
        frame: false,
        autoHideMenuBar: true,
        webPreferences: {
            nodeIntegration: false,
            contextIsolation: true,
            enableRemoteModule: false,
            webSecurity: true,
            allowRunningInsecureContent: false,
            preload: path.join(__dirname, 'preload.js'),
            additionalArguments: [CUSTOM_TITLEBAR_FLAG, '--aibid-origin=' + new URL(getBaseServerUrl()).origin]
        },
        icon: path.join(__dirname, '../favicon-256.ico'),
        title: '指纹浏览器管理器',
        show: false // 先隐藏，加载完成后显示
    });

    // 加载指纹浏览器页面
    fingerBrowserWindow.loadURL(`${getBaseServerUrl()}/finger-static/index.html`);

    // 页面加载完成后显示窗口
    fingerBrowserWindow.once('ready-to-show', () => {
        fingerBrowserWindow.show();
    });

    // 开发模式下打开开发者工具
    if (process.argv.includes('--dev')) {
        fingerBrowserWindow.webContents.openDevTools();
    }

    // 在默认浏览器中打开外部链接
    fingerBrowserWindow.webContents.setWindowOpenHandler(({ url }) => {
        shell.openExternal(url);
        return { action: 'deny' };
    });

    // 防止导航到其他页面
    fingerBrowserWindow.webContents.on('will-navigate', (event, navigationUrl) => {
        const parsedUrl = new URL(navigationUrl);
        const baseServerUrl = getBaseServerUrl();
        if (parsedUrl.origin !== new URL(baseServerUrl).origin) {
            event.preventDefault();
        }
    });

    // 为这个指纹浏览器窗口创建独立的WindowManager
    const fingerWindowManager = new WindowManager(fingerBrowserWindow);
    const windowId = fingerBrowserWindow.id;
    fingerBrowserManagers.set(windowId, fingerWindowManager);

    // 监听窗口大小变化
    fingerBrowserWindow.on('resize', () => {
        if (fingerWindowManager && fingerWindowManager.activeEnvId) {
            const tabInfo = fingerWindowManager.environmentTabs.get(fingerWindowManager.activeEnvId);
            if (tabInfo && tabInfo.browserView) {
                const { width, height } = fingerBrowserWindow.getBounds();
                const headerHeight = 60;
                const navHeight = 50;
                const tabsHeight = 50;
                const topOffset = headerHeight + navHeight + tabsHeight;
                
                tabInfo.browserView.setBounds({ 
                    x: 0, 
                    y: topOffset, 
                    width, 
                    height: height - topOffset 
                });
            }
        }
    });

    // 处理窗口关闭
    fingerBrowserWindow.on('closed', () => {
        if (fingerWindowManager) {
            fingerWindowManager.cleanup();
        }
        fingerBrowserManagers.delete(windowId);
    });

    console.log(`创建指纹浏览器窗口成功，窗口ID: ${windowId}`);
    return { success: true, windowId };
});

ipcMain.handle('window-control', async (event, { action } = {}) => {
    const targetWindow = BrowserWindow.fromWebContents(event.sender);

    if (!targetWindow || targetWindow.isDestroyed()) {
        return { success: false, error: '窗口不存在' };
    }

    switch (action) {
        case 'minimize':
            targetWindow.minimize();
            break;
        case 'toggle-maximize':
            if (targetWindow.isMaximized()) {
                targetWindow.unmaximize();
            } else {
                targetWindow.maximize();
            }
            break;
        case 'close':
            targetWindow.close();
            return { success: true };
        default:
            logger.warn(`收到未知的窗口控制操作: ${action}`);
            break;
    }

    const state = getWindowStatePayload(targetWindow);
    sendWindowStateUpdate(targetWindow);
    return { success: true, state };
});

ipcMain.handle('get-window-state', async (event) => {
    const targetWindow = BrowserWindow.fromWebContents(event.sender);
    if (!targetWindow || targetWindow.isDestroyed()) {
        return { isMaximized: false, isFullScreen: false };
    }
    return getWindowStatePayload(targetWindow);
});

ipcMain.handle('window-navigation', async (event, { action } = {}) => {
    const targetWindow = BrowserWindow.fromWebContents(event.sender);

    if (!targetWindow || targetWindow.isDestroyed() || !targetWindow.webContents || targetWindow.webContents.isDestroyed()) {
        return { success: false, error: '窗口不存在' };
    }

    const webContents = targetWindow.webContents;

    switch (action) {
        case 'back':
            if (webContents.canGoBack()) {
                webContents.goBack();
            }
            break;
        case 'forward':
            if (webContents.canGoForward()) {
                webContents.goForward();
            }
            break;
        case 'refresh':
            webContents.reload();
            break;
        case 'force-refresh':
            webContents.reloadIgnoringCache();
            break;
        case 'toggle-devtools':
            if (webContents.isDevToolsOpened()) {
                webContents.closeDevTools();
            } else {
                webContents.openDevTools();
            }
            break;
        default:
            logger.warn(`收到未知的导航操作: ${action}`);
            break;
    }

    const state = getNavigationStatePayload(targetWindow);
    sendNavigationStateUpdate(targetWindow);
    return { success: true, state };
});

ipcMain.handle('get-navigation-state', async (event) => {
    const targetWindow = BrowserWindow.fromWebContents(event.sender);
    return getNavigationStatePayload(targetWindow);
});

// HTTP服务器用于接收后端API调用
// http模块已在文件顶部声明，这里不需要重复声明

// 创建简单的HTTP服务器来接收后端的标签管理请求
const electronServer = http.createServer((req, res) => {
    res.setHeader('Access-Control-Allow-Origin', '*');
    res.setHeader('Access-Control-Allow-Methods', 'GET, POST, PUT, DELETE');
    res.setHeader('Access-Control-Allow-Headers', 'Content-Type');
    
    if (req.method === 'OPTIONS') {
        res.writeHead(200);
        res.end();
        return;
    }
    
    let body = '';
    req.on('data', chunk => {
        body += chunk.toString();
    });
    
    req.on('end', async () => {
        try {
            const url = req.url;
            console.log(`Electron HTTP请求: ${req.method}`);
            
            if (req.method === 'POST' && url.startsWith('/tab/create/')) {
                const envId = url.split('/').pop();
                const data = body ? JSON.parse(body) : {};
                const result = await windowManager.createEnvironmentTab(envId, data.fingerprint || {});
                
                res.writeHead(200, { 'Content-Type': 'application/json' });
                res.end(JSON.stringify(result));
                
            } else if (req.method === 'POST' && url.startsWith('/tab/switch/')) {
                const envId = url.split('/').pop();
                const result = await windowManager.switchToTab(envId);
                
                res.writeHead(200, { 'Content-Type': 'application/json' });
                res.end(JSON.stringify({ success: result, envId }));
                
            } else if (req.method === 'POST' && url.startsWith('/tab/navigate/')) {
                const envId = url.split('/').pop();
                const data = body ? JSON.parse(body) : {};
                const result = await windowManager.navigateToUrl(envId, data.url);
                
                res.writeHead(200, { 'Content-Type': 'application/json' });
                res.end(JSON.stringify({ success: result, envId, url: data.url }));
                
            } else if (req.method === 'DELETE' && url.startsWith('/tab/')) {
                const envId = url.split('/').pop();
                const result = windowManager.closeTab(envId);
                
                res.writeHead(200, { 'Content-Type': 'application/json' });
                res.end(JSON.stringify({ success: result, envId }));
                
            } else if (req.method === 'GET' && url.startsWith('/tab/status/')) {
                const envId = url.split('/').pop();
                
                // 尝试从主窗口WindowManager获取
                let status = windowManager ? windowManager.getTabStatus(envId) : null;
                
                // 如果主窗口没有，尝试从所有指纹浏览器窗口获取
                if (!status) {
                    for (const [windowId, fingerWindowManager] of fingerBrowserManagers) {
                        const fingerStatus = fingerWindowManager.getTabStatus(envId);
                        if (fingerStatus) {
                            status = fingerStatus;
                            break;
                        }
                    }
                }
                
                res.writeHead(200, { 'Content-Type': 'application/json' });
                res.end(JSON.stringify(status || null));
                
            } else if (req.method === 'GET' && url === '/tabs') {
                const tabs = windowManager.getAllTabs();
                
                res.writeHead(200, { 'Content-Type': 'application/json' });
                res.end(JSON.stringify(tabs));
                
            } else {
                res.writeHead(404, { 'Content-Type': 'application/json' });
                res.end(JSON.stringify({ error: 'Not Found' }));
            }
            
        } catch (error) {
            console.error('Electron HTTP服务器错误:', error);
            res.writeHead(500, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({ error: error.message }));
        }
    });
});

// 获取当前版本
ipcMain.handle('get-current-version', async (event) => {
    const version = getCurrentVersion();
    const env = process.env.ENVIRONMENT || 'PROD';
    console.log('版本号调试 - 环境变量ENVIRONMENT:', env);
    const envLabel = env === 'DEV' ? 'DEV' : (env === 'TEST' ? 'TEST' : '');
    const result = envLabel ? `${version} ${envLabel}` : version;
    console.log('版本号调试 - 最终返回:', result);
    return result;
});

// 获取日志目录路径
ipcMain.handle('get-log-directory', async (event) => {
    return logger.logDir;
});

// 打开日志目录
ipcMain.handle('open-log-directory', async (event) => {
    const { shell } = require('electron');
    try {
        await shell.openPath(logger.logDir);
        return { success: true };
    } catch (error) {
        return { success: false, error: error.message };
    }
});

// 选择视频文件
ipcMain.handle('select-video-file', async (event) => {
    const result = await dialog.showOpenDialog({
        properties: ['openFile'],
        filters: [
            { name: '视频文件', extensions: ['mp4', 'avi', 'mov', 'mkv', 'flv', 'wmv', 'webm'] },
            { name: '所有文件', extensions: ['*'] }
        ]
    });

    if (result.canceled || result.filePaths.length === 0) {
        return { canceled: true };
    }

    return {
        canceled: false,
        filePath: result.filePaths[0]
    };
});

// 选择目录
ipcMain.handle('select-directory', async (event) => {
    const result = await dialog.showOpenDialog({
        properties: ['openDirectory', 'createDirectory']
    });

    if (result.canceled || result.filePaths.length === 0) {
        return { canceled: true };
    }

    return {
        canceled: false,
        dirPath: result.filePaths[0]
    };
});

// 注意：Electron HTTP服务器将在app.whenReady()中启动
