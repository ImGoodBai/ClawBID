// window-manager.js
const { BrowserView, session } = require('electron');
const fs = require('fs');
const path = require('path');

class WindowManager {
    constructor(targetWindow, options = {}) {
        this.targetWindow = targetWindow; // 可以是主窗口或指纹浏览器窗口
        this.environmentTabs = new Map(); // env_id -> {browserView, fingerprint, isActive}
        this.activeEnvId = null;
        this.tabCounter = 0;
        this.chromeOffsetHeight = options.chromeOffsetHeight || 0;
    }

    /**
     * 创建环境标签页
     * @param {string} envId 环境ID
     * @param {object} fingerprint 指纹配置
     * @returns {object} 创建结果
     */
    async createEnvironmentTab(envId, fingerprint = {}) {
        try {
            // 如果已存在，直接切换到该标签
            if (this.environmentTabs.has(envId)) {
                await this.switchToTab(envId);
                return { success: true, message: '切换到已存在的标签', envId };
            }

            console.log(`创建环境标签: ${envId}`, fingerprint);

            // 获取环境专用session并加载扩展
            const envSession = session.fromPartition(`persist:env_${envId}`);
            const loadedExtensions = await this.loadAllExtensions(envSession);

            // 创建新的BrowserView
            const browserView = new BrowserView({
                webPreferences: {
                    session: envSession,
                    partition: `persist:env_${envId}`, // 独立会话隔离
                    webSecurity: false, // 允许加载本地资源和跨域
                    contextIsolation: true,
                    nodeIntegration: false,
                    enableRemoteModule: false,
                    allowRunningInsecureContent: true,
                    webgl: true,
                    plugins: true,
                    experimentalFeatures: true
                }
            });

            // 配置User-Agent
            if (fingerprint.user_agent) {
                browserView.webContents.setUserAgent(fingerprint.user_agent);
            }

            // 存储标签信息
            this.environmentTabs.set(envId, {
                browserView: browserView,
                fingerprint: fingerprint,
                extensions: loadedExtensions, // 新增：存储扩展列表
                isActive: false,
                createdAt: Date.now(),
                title: fingerprint.name || `环境 ${envId}`
            });

            // 监听页面加载完成，注入指纹脚本
            browserView.webContents.on('dom-ready', () => {
                this.injectFingerprintScript(browserView.webContents, fingerprint);
            });

            // 监听页面标题变化
            browserView.webContents.on('page-title-updated', (event, title) => {
                const tabInfo = this.environmentTabs.get(envId);
                if (tabInfo) {
                    tabInfo.title = title;
                    // 通知前端更新标签标题
                    this.targetWindow.webContents.send('tab-title-updated', { envId, title });
                }
            });

            // 监听页面导航
            browserView.webContents.on('did-navigate', (event, url) => {
                console.log(`环境 ${envId} 导航到: ${url}`);
                // 通知前端更新标签状态
                this.targetWindow.webContents.send('tab-navigated', { envId, url });
            });

            // 错误处理
            browserView.webContents.on('crashed', (event, killed) => {
                console.error(`环境 ${envId} 页面崩溃`, { killed });
                this.targetWindow.webContents.send('tab-crashed', { envId, killed });
            });

            // 默认加载一个测试页面
            await browserView.webContents.loadURL('https://www.baidu.com');

            console.log(`环境标签 ${envId} 创建成功`);
            return { success: true, message: '标签创建成功', envId };

        } catch (error) {
            console.error(`创建环境标签 ${envId} 失败:`, error);
            return { success: false, message: error.message, envId };
        }
    }

    /**
     * 切换到指定标签
     * @param {string} envId 环境ID
     * @returns {boolean} 切换结果
     */
    async switchToTab(envId) {
        try {
            // 特殊处理：移除BrowserView的请求
            if (envId === '__REMOVE_BROWSER_VIEW__') {
                console.log('收到移除BrowserView的请求');
                this.targetWindow.setBrowserView(null);
                return true;
            }
            
            const tabInfo = this.environmentTabs.get(envId);
            if (!tabInfo) {
                console.error(`标签 ${envId} 不存在`);
                return false;
            }

            // 设置前一个标签为非活动状态
            if (this.activeEnvId) {
                const prevTab = this.environmentTabs.get(this.activeEnvId);
                if (prevTab) {
                    prevTab.isActive = false;
                }
            }

            // 切换主窗口内容
            this.targetWindow.setBrowserView(tabInfo.browserView);
            
            // 设置BrowserView的位置和大小，为UI界面留出空间
            const { width, height } = this.targetWindow.getBounds();
            const headerHeight = 60 + (this.chromeOffsetHeight || 0);  // 标题栏高度（含自定义栏）
            const navHeight = 50;     // 导航栏高度  
            const tabsHeight = 50;    // 页面内标签栏高度
            const topOffset = headerHeight + navHeight + tabsHeight;
            
            tabInfo.browserView.setBounds({ 
                x: 0, 
                y: topOffset, 
                width, 
                height: height - topOffset 
            });
            
            // 更新活动状态
            tabInfo.isActive = true;
            this.activeEnvId = envId;

            console.log(`已切换到标签: ${envId}`);
            return true;

        } catch (error) {
            console.error(`切换标签 ${envId} 失败:`, error);
            return false;
        }
    }

    /**
     * 关闭环境标签
     * @param {string} envId 环境ID
     * @returns {boolean} 关闭结果
     */
    closeTab(envId) {
        try {
            const tabInfo = this.environmentTabs.get(envId);
            if (!tabInfo) {
                console.error(`标签 ${envId} 不存在`);
                return false;
            }

            // 销毁browserView
            if (!tabInfo.browserView.webContents.isDestroyed()) {
                tabInfo.browserView.webContents.destroy();
            }

            // 从管理器中移除
            this.environmentTabs.delete(envId);

            // 如果关闭的是当前活动标签，需要切换到其他标签或显示主页
            if (this.activeEnvId === envId) {
                this.activeEnvId = null;
                
                // 尝试切换到第一个可用标签
                const availableTabs = Array.from(this.environmentTabs.keys());
                if (availableTabs.length > 0) {
                    this.switchToTab(availableTabs[0]);
                } else {
                    // 没有其他标签，显示主页内容
                    this.showMainContent();
                }
            }

            console.log(`标签 ${envId} 已关闭`);
            return true;

        } catch (error) {
            console.error(`关闭标签 ${envId} 失败:`, error);
            return false;
        }
    }

    /**
     * 导航到指定URL
     * @param {string} envId 环境ID
     * @param {string} url 目标URL
     * @returns {Promise<boolean>} 导航结果
     */
    async navigateToUrl(envId, url) {
        try {
            const tabInfo = this.environmentTabs.get(envId);
            if (!tabInfo) {
                console.error(`标签 ${envId} 不存在`);
                return false;
            }

            await tabInfo.browserView.webContents.loadURL(url);
            console.log(`环境 ${envId} 已导航到: ${url}`);
            return true;

        } catch (error) {
            console.error(`导航失败:`, error);
            return false;
        }
    }

    /**
     * 获取标签状态信息
     * @param {string} envId 环境ID
     * @returns {object|null} 标签状态
     */
    getTabStatus(envId) {
        const tabInfo = this.environmentTabs.get(envId);
        if (!tabInfo) {
            return null;
        }

        return {
            envId,
            title: tabInfo.title,
            isActive: tabInfo.isActive,
            createdAt: tabInfo.createdAt,
            extensions: tabInfo.extensions || [], // 返回扩展列表
            fingerprint: tabInfo.fingerprint || {},
            url: tabInfo.browserView.webContents.getURL(),
            isDestroyed: tabInfo.browserView.webContents.isDestroyed(),
            canGoBack: tabInfo.browserView.webContents.canGoBack(),
            canGoForward: tabInfo.browserView.webContents.canGoForward()
        };
    }

    /**
     * 获取所有标签列表
     * @returns {Array} 标签列表
     */
    getAllTabs() {
        const tabs = [];
        for (const [envId, tabInfo] of this.environmentTabs) {
            tabs.push({
                envId,
                title: tabInfo.title,
                envName: tabInfo.fingerprint.name || `环境 ${envId}`, // 添加环境名称
                isActive: tabInfo.isActive,
                extensions: tabInfo.extensions || [], // 添加扩展列表
                fingerprint: tabInfo.fingerprint || {},
                url: tabInfo.browserView.webContents.getURL(),
                createdAt: tabInfo.createdAt
            });
        }
        return tabs;
    }

    /**
     * 注入指纹脚本
     * @param {WebContents} webContentsInstance webContents实例
     * @param {object} fingerprint 指纹配置
     */
    async injectFingerprintScript(webContentsInstance, fingerprint) {
        try {
            const script = this.generateFingerprintScript(fingerprint);
            await webContentsInstance.executeJavaScript(script);
            console.log('指纹脚本注入成功');
        } catch (error) {
            console.error('指纹脚本注入失败:', error);
        }
    }

    /**
     * 生成指纹脚本
     * @param {object} fingerprint 指纹配置
     * @returns {string} JavaScript代码
     */
    generateFingerprintScript(fingerprint) {
        return `
            (function() {
                console.log('开始指纹伪造...');
                
                // 移除webdriver属性
                Object.defineProperty(navigator, 'webdriver', {
                    get: () => undefined,
                    configurable: true
                });
                
                // 修改平台信息
                if ('${fingerprint.platform}') {
                    Object.defineProperty(navigator, 'platform', {
                        get: () => '${fingerprint.platform || 'Win32'}',
                        configurable: true
                    });
                }
                
                // 修改硬件并发数
                if (${fingerprint.hardware_concurrency || 8}) {
                    Object.defineProperty(navigator, 'hardwareConcurrency', {
                        get: () => ${fingerprint.hardware_concurrency || 8},
                        configurable: true
                    });
                }
                
                // 修改内存信息
                if (${fingerprint.device_memory || 8}) {
                    Object.defineProperty(navigator, 'deviceMemory', {
                        get: () => ${fingerprint.device_memory || 8},
                        configurable: true
                    });
                }
                
                // 修改语言信息
                if ('${fingerprint.language}') {
                    Object.defineProperty(navigator, 'language', {
                        get: () => '${fingerprint.language || 'zh-CN'}',
                        configurable: true
                    });
                    
                    Object.defineProperty(navigator, 'languages', {
                        get: () => ${JSON.stringify(fingerprint.languages || ['zh-CN', 'zh', 'en'])},
                        configurable: true
                    });
                }
                
                // 修改屏幕信息
                if (${fingerprint.screen_width} && ${fingerprint.screen_height}) {
                    Object.defineProperty(screen, 'width', {
                        get: () => ${fingerprint.screen_width || 1920},
                        configurable: true
                    });
                    Object.defineProperty(screen, 'height', {
                        get: () => ${fingerprint.screen_height || 1080},
                        configurable: true
                    });
                    Object.defineProperty(screen, 'availWidth', {
                        get: () => ${fingerprint.screen_width || 1920},
                        configurable: true
                    });
                    Object.defineProperty(screen, 'availHeight', {
                        get: () => ${(fingerprint.screen_height || 1080) - 40},
                        configurable: true
                    });
                }
                
                // 伪造Chrome对象
                if (!window.chrome) {
                    window.chrome = {
                        runtime: {},
                        loadTimes: function() { return {}; },
                        csi: function() { return {}; },
                        app: {}
                    };
                }
                
                // 伪造插件信息
                Object.defineProperty(navigator, 'plugins', {
                    get: () => {
                        const plugins = [
                            {name: 'Chrome PDF Plugin', filename: 'internal-pdf-viewer'},
                            {name: 'Chromium PDF Plugin', filename: 'internal-pdf-viewer'},
                            {name: 'Microsoft Edge PDF Plugin', filename: 'internal-pdf-viewer'},
                            {name: 'PDF Viewer', filename: 'internal-pdf-viewer'},
                            {name: 'WebKit built-in PDF', filename: 'internal-pdf-viewer'}
                        ];
                        plugins.refresh = function() {};
                        return plugins;
                    },
                    configurable: true
                });
                
                // 修改时区
                if ('${fingerprint.timezone}') {
                    const originalGetTimezoneOffset = Date.prototype.getTimezoneOffset;
                    Date.prototype.getTimezoneOffset = function() {
                        // 根据时区计算偏移量
                        return ${fingerprint.timezone_offset || -480}; // 默认为北京时间
                    };
                }
                
                console.log('指纹伪造完成');
            })();
        `;
    }

    /**
     * 显示主内容（当没有活动标签时）
     */
    showMainContent() {
        try {
            // 检查主窗口是否还存在
            if (this.targetWindow && !this.targetWindow.isDestroyed()) {
                // 移除当前的BrowserView，恢复主界面
                this.targetWindow.setBrowserView(null);
                console.log('显示主页内容');
            }
        } catch (error) {
            // 忽略窗口已销毁的错误
            console.log('主窗口已销毁，跳过显示主内容');
        }
    }

    /**
     * 清理所有资源
     */
    cleanup() {
        console.log('清理窗口管理器资源...');
        
        try {
            // 关闭所有标签
            for (const envId of this.environmentTabs.keys()) {
                try {
                    const tabInfo = this.environmentTabs.get(envId);
                    if (tabInfo && tabInfo.browserView && !tabInfo.browserView.webContents.isDestroyed()) {
                        tabInfo.browserView.webContents.destroy();
                    }
                } catch (error) {
                    console.log(`清理标签 ${envId} 时出错，已忽略:`, error.message);
                }
            }
            
            this.environmentTabs.clear();
            this.activeEnvId = null;
            
        } catch (error) {
            console.log('清理过程中出现错误，已忽略:', error.message);
        }
        
        console.log('窗口管理器资源清理完成');
    }

    /**
     * 自动加载extensions目录下的所有扩展
     * @param {Session} envSession 环境专用session
     * @returns {Array} 已加载的扩展列表
     */
    async loadAllExtensions(envSession) {
        const loadedExtensions = [];
        
        try {
            const extensionsPath = path.join(__dirname, '../NewWebUI/FINGER_BROWSER_ELECTRON/extensions');
            
            if (!fs.existsSync(extensionsPath)) {
                console.log('扩展目录不存在:', extensionsPath);
                return loadedExtensions;
            }
            
            const extensionDirs = fs.readdirSync(extensionsPath, { withFileTypes: true })
                .filter(dirent => dirent.isDirectory())
                .map(dirent => dirent.name);
            
            console.log(`发现 ${extensionDirs.length} 个扩展目录:`, extensionDirs);
            
            for (const dirName of extensionDirs) {
                const extPath = path.join(extensionsPath, dirName);
                const manifestPath = path.join(extPath, 'manifest.json');
                
                if (fs.existsSync(manifestPath)) {
                    try {
                        // 读取manifest.json获取扩展信息
                        const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
                        
                        // 加载扩展到指定session
                        const extension = await envSession.loadExtension(extPath);
                        
                        loadedExtensions.push({
                            id: extension.id,
                            name: manifest.name || dirName,
                            version: manifest.version || '1.0.0',
                            description: manifest.description || ''
                        });
                        
                        console.log(`扩展加载成功: ${manifest.name} (${extension.id})`);
                    } catch (error) {
                        console.error(`加载扩展失败 ${dirName}:`, error.message);
                    }
                } else {
                    console.warn(`扩展目录 ${dirName} 缺少 manifest.json 文件`);
                }
            }
            
            console.log(`成功加载 ${loadedExtensions.length} 个扩展`);
        } catch (error) {
            console.error('读取扩展目录失败:', error);
        }
        
        return loadedExtensions;
    }
}

module.exports = WindowManager;
