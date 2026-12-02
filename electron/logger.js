// logger.js - 增强的Electron统一日志管理器
const fs = require('fs');
const path = require('path');
const { app } = require('electron');

class Logger {
    constructor(moduleName = 'electron') {
        this.moduleName = moduleName;
        // 判断是否为开发环境
        const isDev = process.argv.includes('--dev');
        
        // 开发环境使用项目根目录，生产环境使用用户数据目录
        if (isDev) {
            this.logDir = path.join(process.cwd(), 'logs');
        } else {
            const userDataPath = app ? app.getPath('userData') : process.cwd();
            this.logDir = path.join(userDataPath, 'logs');
        }
        
        this.logFile = path.join(this.logDir, 'app.log');
        this.errorLogFile = path.join(this.logDir, 'error.log');
        this.enableFileLogging = true; // 默认启用文件日志
        
        // 先保存日志路径信息，稍后输出（因为此时console还未被劫持）
        this.initMessage = `日志系统初始化 - 环境: ${isDev ? '开发' : '生产'}, 日志路径: ${this.logFile}`;
        //this.errorLogMessage = `错误日志路径: ${this.errorLogFile}`;
        this.maxLogSize = 10 * 1024 * 1024; // 10MB日志文件大小限制
        this.maxLogFiles = 5; // 保留最多5个日志文件
        this.originalConsole = {}; // 保存原始console方法
        this.logLevel = 'INFO'; // 默认日志级别
        
        // 确保日志目录存在
        this.ensureLogDirectory();
        
        // 清理旧日志文件
        this.cleanupOldLogs();
    }
    
    ensureLogDirectory() {
        if (this.enableFileLogging && !fs.existsSync(this.logDir)) {
            try {
                fs.mkdirSync(this.logDir, { recursive: true });
            } catch (error) {
                console.error('创建日志目录失败:', error);
                this.enableFileLogging = false;
            }
        }
    }
    
    formatTimestamp() {
        const now = new Date();
        const year = now.getFullYear();
        const month = String(now.getMonth() + 1).padStart(2, '0');
        const day = String(now.getDate()).padStart(2, '0');
        const hours = String(now.getHours()).padStart(2, '0');
        const minutes = String(now.getMinutes()).padStart(2, '0');
        const seconds = String(now.getSeconds()).padStart(2, '0');
        const milliseconds = String(now.getMilliseconds()).padStart(3, '0');
        
        return `${year}-${month}-${day} ${hours}:${minutes}:${seconds},${milliseconds}`;
    }
    
    formatMessage(message, level = 'INFO', module = null) {
        const timestamp = this.formatTimestamp();
        const moduleName = module || this.moduleName;
        
        // 如果消息已经包含了时间戳格式，直接返回
        if (message.match(/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3}/)) {
            return message;
        }
        return `${timestamp} - ${moduleName} - ${level} - ${message}`;
    }
    
    // 清理旧日志文件
    cleanupOldLogs() {
        if (!this.enableFileLogging) return;
        
        try {
            const files = fs.readdirSync(this.logDir);
            const logFiles = files.filter(file => file.match(/^app\.log\.\d+$/))
                .map(file => ({
                    name: file,
                    path: path.join(this.logDir, file),
                    stats: fs.statSync(path.join(this.logDir, file))
                }))
                .sort((a, b) => b.stats.mtime - a.stats.mtime);
            
            // 删除超出保留数量的日志文件
            if (logFiles.length > this.maxLogFiles - 1) {
                logFiles.slice(this.maxLogFiles - 1).forEach(file => {
                    fs.unlinkSync(file.path);
                });
            }
        } catch (error) {
            // 清理失败不影响程序运行
        }
    }
    
    // 日志轮转
    rotateLogFile(logFile) {
        if (!fs.existsSync(logFile)) return;
        
        try {
            const stats = fs.statSync(logFile);
            if (stats.size > this.maxLogSize) {
                const timestamp = new Date().toISOString().replace(/[:.-]/g, '').slice(0, 15);
                const rotatedFile = logFile + '.' + timestamp;
                fs.renameSync(logFile, rotatedFile);
            }
        } catch (error) {
            // 轮转失败不影响程序运行
        }
    }
    
    writeToFile(message, isError = false) {
        if (this.enableFileLogging) {
            try {
                const targetFile = isError ? this.errorLogFile : this.logFile;
                
                // 检查是否需要轮转
                this.rotateLogFile(targetFile);
                
                fs.appendFileSync(targetFile, message + '\n', 'utf8');
            } catch (error) {
                // 如果写入失败，降级为只输出到控制台，避免程序崩溃
                this.enableFileLogging = false;
                this.originalConsole.error('写入日志文件失败，禁用文件日志:', error.message);
            }
        }
    }
    
    // 检查日志级别
    shouldLog(level) {
        const levels = { DEBUG: 0, INFO: 1, WARN: 2, ERROR: 3 };
        return levels[level] >= levels[this.logLevel];
    }
    
    // 新增：专门处理Python进程输出的方法
    logPythonOutput(data, source = 'python') {
        // 检测是否为生产模式（PyInstaller exe会输出GBK）
        const isDev = process.argv.includes('--dev');
        let output;
        
        if (!isDev && process.platform === 'win32') {
            // 生产模式 + Windows：PyInstaller exe输出GBK编码
            // 需要使用iconv-lite转换
            try {
                const iconvLite = require('iconv-lite');
                output = iconvLite.decode(data, 'gbk').trim();
            } catch (e) {
                // 如果iconv-lite不可用，降级到UTF-8（会乱码）
                output = data.toString('utf8').trim();
            }
        } else {
            // 开发模式或非Windows：正常UTF-8
            output = data.toString('utf8').trim();
        }
        if (output) {
            // 如果Python输出已经包含时间戳，直接使用
            if (output.match(/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3}/)) {
                this.originalConsole.log(output);
                this.writeToFile(output);
            } else {
                // 否则添加格式化
                const formatted = this.formatMessage(output, 'INFO', source);
                this.originalConsole.log(formatted);
                this.writeToFile(formatted);
            }
        }
    }
    
    // 新增：处理不同来源的日志
    log(message, level = 'INFO', module = null) {
        if (!this.shouldLog(level)) return;
        
        const formatted = this.formatMessage(message, level, module || this.moduleName);
        this.originalConsole.log(formatted);
        this.writeToFile(formatted, level === 'ERROR');
    }
    
    info(message, module = null) {
        this.log(message, 'INFO', module);
    }
    
    warn(message, module = null) {
        this.log(message, 'WARN', module);
    }
    
    error(message, module = null) {
        this.log(message, 'ERROR', module);
    }
    
    debug(message, module = null) {
        this.log(message, 'DEBUG', module);
    }
    
    // 劫持console方法
    hijackConsole() {
        // 保存原始方法
        this.originalConsole.log = console.log;
        this.originalConsole.warn = console.warn;
        this.originalConsole.error = console.error;
        
        // 重写console方法
        console.log = (...args) => {
            const message = args.join(' ');
            const formatted = this.formatMessage(message, 'INFO');
            this.originalConsole.log(formatted);
            this.writeToFile(formatted);
        };
        
        console.warn = (...args) => {
            const message = args.join(' ');
            const formatted = this.formatMessage(message, 'WARN');
            this.originalConsole.warn(formatted);
            this.writeToFile(formatted);
        };
        
        console.error = (...args) => {
            const message = args.join(' ');
            const formatted = this.formatMessage(message, 'ERROR');
            this.originalConsole.error(formatted);
            this.writeToFile(formatted, true);
        };
        
        // 现在console已被劫持，输出日志路径信息
        if (this.initMessage) {
            console.log(this.initMessage);
            console.log(this.errorLogMessage);
        }
    }
    
    // 恢复原始console方法
    restoreConsole() {
        if (this.originalConsole.log) {
            console.log = this.originalConsole.log;
            console.warn = this.originalConsole.warn;
            console.error = this.originalConsole.error;
        }
    }
    
    // 启用文件日志
    enableFileLog() {
        this.enableFileLogging = true;
        this.ensureLogDirectory();
    }
    
    // 禁用文件日志
    disableFileLog() {
        this.enableFileLogging = false;
    }
}

// 创建默认日志实例并立即劫持console
const logger = new Logger('electron');
logger.hijackConsole();

module.exports = { Logger, logger };