/**
 * 原生JavaScript模态框功能
 * 轻量级模态框实现，替代prompt/alert/confirm
 * 适配Electron环境和自定义标题栏
 */

// 全局默认配置
const modalDefaultConfig = {
    closeOnEscape: true,      // 按ESC关闭
    closeOnOutsideClick: true, // 点击外部关闭
    showCloseButton: true,    // 显示关闭按钮
    animation: true,          // 动画效果
    width: null,              // 自定义宽度（可选）
    maxWidth: '90%',          // 最大宽度
    maxHeight: '90%',         // 最大高度
    zIndex: 1050,            // z-index
    position: 'center',       // 位置：center, top, bottom
    autoClose: null,          // 自动关闭时间（毫秒），null表示不自动关闭
    className: ''             // 额外的CSS类名
};

// 激活的模态框列表
let activeModals = [];

// 保存原始的alert函数
window._originalAlert = window.alert;
window._originalConfirm = window.confirm;
window._originalPrompt = window.prompt;

/**
 * 打开现有模态框
 * @param {string} modalId - 模态框ID
 */
function openModal(modalId) {
    const modal = document.getElementById(modalId);
    if (modal) {
        // 添加到激活模态框列表
        if (!activeModals.includes(modalId)) {
            activeModals.push(modalId);
        }
        
        // 显示模态框
        modal.classList.add('show');
        document.body.style.overflow = 'hidden'; // 防止背景滚动
        
        // 触发打开事件
        const event = new CustomEvent('modal:opened', { detail: { modalId } });
        document.dispatchEvent(event);
    }
}

/**
 * 关闭模态框
 * @param {string} modalId - 模态框ID
 */
function closeModal(modalId) {
    const modal = document.getElementById(modalId);
    if (modal) {
        // 从激活列表中移除
        activeModals = activeModals.filter(id => id !== modalId);
        
        // 隐藏模态框
        modal.classList.remove('show');
        
        // 如果没有其他激活的模态框，恢复滚动
        if (activeModals.length === 0) {
            document.body.style.overflow = '';
        }
        
        // 触发关闭事件
        const event = new CustomEvent('modal:closed', { detail: { modalId } });
        document.dispatchEvent(event);
        
        // 延迟删除动态创建的模态框
        if (modal.dataset.dynamic === 'true') {
            setTimeout(() => {
                if (modal.parentNode) {
                    modal.parentNode.removeChild(modal);
                }
            }, 300);
        }
    }
}

/**
 * 创建并显示一个动态模态框
 * @param {object} options - 模态框选项
 * @returns {string} - 新创建的模态框ID
 */
function createModal(options = {}) {
    const config = { ...modalDefaultConfig, ...options };
    const modalId = config.id || 'modal-' + Math.random().toString(36).substr(2, 9);
    
    // 创建模态框DOM
    const modal = document.createElement('div');
    modal.id = modalId;
    modal.className = 'modal' + (config.animation ? ' modal-animated' : '') + 
        (config.className ? ' ' + config.className : '');
    modal.dataset.dynamic = 'true';
    
    // 设置样式
    modal.style.zIndex = config.zIndex;
    
    // 创建模态框内容
    const modalContent = document.createElement('div');
    modalContent.className = 'modal-content';
    if (config.width) modalContent.style.width = config.width;
    modalContent.style.maxWidth = config.maxWidth;
    modalContent.style.maxHeight = config.maxHeight;
    
    // 模态框头部
    if (config.title || config.showCloseButton) {
        const modalHeader = document.createElement('div');
        modalHeader.className = 'modal-header';
        
        if (config.title) {
            const modalTitle = document.createElement('h5');
            modalTitle.className = 'modal-title';
            modalTitle.textContent = config.title;
            modalHeader.appendChild(modalTitle);
        }
        
        if (config.showCloseButton) {
            const closeButton = document.createElement('button');
            closeButton.type = 'button';
            closeButton.className = 'btn-close';
            closeButton.setAttribute('aria-label', '关闭');
            closeButton.innerHTML = '&times;';
            closeButton.addEventListener('click', () => closeModal(modalId));
            modalHeader.appendChild(closeButton);
        }
        
        modalContent.appendChild(modalHeader);
    }
    
    // 模态框主体
    if (config.content) {
        const modalBody = document.createElement('div');
        modalBody.className = 'modal-body';
        
        if (typeof config.content === 'string') {
            modalBody.innerHTML = DOMPurify.sanitize(config.content);
        } else if (config.content instanceof HTMLElement) {
            modalBody.appendChild(config.content);
        }
        
        modalContent.appendChild(modalBody);
    }
    
    // 模态框底部
    if (config.buttons && config.buttons.length > 0) {
        const modalFooter = document.createElement('div');
        modalFooter.className = 'modal-footer';
        
        config.buttons.forEach(button => {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'btn ' + (button.primary ? 'btn-primary' : 'btn-secondary');
            btn.textContent = button.text;
            
            if (button.id) btn.id = button.id;
            if (button.className) btn.className += ' ' + button.className;
            
            btn.addEventListener('click', () => {
                if (button.onClick) button.onClick();
                if (button.close !== false) closeModal(modalId);
            });
            
            modalFooter.appendChild(btn);
        });
        
        modalContent.appendChild(modalFooter);
    }
    
    // 结合模态框
    modal.appendChild(modalContent);
    document.body.appendChild(modal);
    
    // 设置点击外部关闭
    if (config.closeOnOutsideClick) {
        modal.addEventListener('click', (event) => {
            if (event.target === modal) closeModal(modalId);
        });
    }
    
    // 打开模态框
    setTimeout(() => openModal(modalId), 10);
    
    return modalId;
}

/**
 * 创建并显示一个提示模态框（替代alert）
 * @param {string|object} message - 消息内容或配置对象
 * @param {string|object} [titleOrOptions] - 标题或配置选项
 * @returns {string} - 新创建的模态框ID
 */
function showAlert(message, titleOrOptions = '提示') {
    let options;
    
    if (typeof message === 'string') {
        // 如果第二个参数是对象，则视为选项
        if (typeof titleOrOptions === 'object') {
            options = {
                title: titleOrOptions.title || '提示',
                content: `<p>${message}</p>`,
                buttons: titleOrOptions.buttons || [{
                    text: '确定',
                    primary: true
                }],
                ...titleOrOptions
            };
        } else {
            // 否则视为标题
            options = {
                title: titleOrOptions,
                content: `<p>${message}</p>`,
                buttons: [{
                    text: '确定',
                    primary: true
                }]
            };
        }
    } else {
        options = { ...message };
        if (!options.buttons) {
            options.buttons = [{
                text: '确定',
                primary: true
            }];
        }
    }
    
    return createModal(options);
}

/**
 * 创建并显示一个确认模态框（替代confirm）
 * @param {string|object} message - 消息内容或配置对象
 * @param {function} [onConfirm] - 确认回调
 * @param {function} [onCancel] - 取消回调
 * @param {string} [title] - 标题
 * @returns {string} - 新创建的模态框ID
 */
function showConfirm(message, onConfirm, onCancel, title = '确认') {
    let options;
    
    if (typeof message === 'string') {
        options = {
            title: title,
            content: `<p>${message}</p>`,
            buttons: [
                {
                    text: '取消',
                    onClick: onCancel
                },
                {
                    text: '确定',
                    primary: true,
                    onClick: onConfirm
                }
            ]
        };
    } else {
        options = { ...message };
        if (!options.buttons) {
            options.buttons = [
                {
                    text: '取消',
                    onClick: options.onCancel || onCancel
                },
                {
                    text: '确定',
                    primary: true,
                    onClick: options.onConfirm || onConfirm
                }
            ];
        }
    }
    
    return createModal(options);
}

/**
 * 创建并显示一个输入模态框（替代prompt）
 * @param {string|object} message - 消息内容或配置对象
 * @param {function} [onConfirm] - 确认回调，接收输入值作为参数
 * @param {string} [defaultValue] - 默认值
 * @param {string} [title] - 标题
 * @returns {string} - 新创建的模态框ID
 */
function showPrompt(message, onConfirm, defaultValue = '', title = '输入') {
    let options;
    const inputId = 'prompt-input-' + Math.random().toString(36).substr(2, 9);
    
    if (typeof message === 'string') {
        options = {
            title: title,
            content: `
                <p style="margin-bottom: 15px;">${message}</p>
                <input type="text" id="${inputId}" class="form-control" value="${defaultValue}" 
                       style="width: 100%; padding: 8px; border: 1px solid #ddd; border-radius: 4px;">
            `,
            buttons: [
                {
                    text: '取消',
                    onClick: () => {}
                },
                {
                    text: '确定',
                    primary: true,
                    onClick: () => {
                        const input = document.getElementById(inputId);
                        if (input && onConfirm) {
                            onConfirm(input.value);
                        }
                    }
                }
            ]
        };
    } else {
        options = { ...message };
        const inputId2 = 'prompt-input-' + Math.random().toString(36).substr(2, 9);
        if (!options.content) {
            options.content = `
                <p style="margin-bottom: 15px;">${options.message || ''}</p>
                <input type="text" id="${inputId2}" class="form-control" value="${options.defaultValue || ''}" 
                       style="width: 100%; padding: 8px; border: 1px solid #ddd; border-radius: 4px;">
            `;
        }
        if (!options.buttons) {
            options.buttons = [
                {
                    text: '取消',
                    onClick: options.onCancel
                },
                {
                    text: '确定',
                    primary: true,
                    onClick: () => {
                        const input = document.getElementById(inputId2);
                        if (input && options.onConfirm) {
                            options.onConfirm(input.value);
                        }
                    }
                }
            ];
        }
    }
    
    const modalId = createModal(options);
    
    // 聚焦输入框并选中文本
    setTimeout(() => {
        const input = document.getElementById(inputId);
        if (input) {
            input.focus();
            input.select();
            
            // 支持回车确认
            input.addEventListener('keypress', (e) => {
                if (e.key === 'Enter') {
                    const modal = document.getElementById(modalId);
                    const confirmBtn = modal?.querySelector('.btn-primary');
                    if (confirmBtn) confirmBtn.click();
                }
            });
        }
    }, 100);
    
    return modalId;
}

/**
 * 初始化所有模态框
 */
function initModals() {
    // ESC键关闭模态框
    document.addEventListener('keydown', function(event) {
        if (event.key === 'Escape' && activeModals.length > 0) {
            closeModal(activeModals[activeModals.length - 1]);
        }
    });
}

// Toast通知容器管理
let toastContainer = null;
let toastCounter = 0;

// 创建Toast通知容器（修复自定义标题栏遮挡问题）
function createToastContainer() {
    if (!toastContainer) {
        // 获取自定义标题栏的高度
        const titlebarHeight = getTitlebarHeight();
        
        toastContainer = document.createElement('div');
        toastContainer.id = 'toast-container';
        toastContainer.style.cssText = `
            position: fixed;
            top: ${titlebarHeight + 20}px;
            right: 20px;
            z-index: 9999;
            pointer-events: none;
        `;
        document.body.appendChild(toastContainer);
    }
    return toastContainer;
}

// 获取标题栏高度（处理Electron自定义标题栏）
function getTitlebarHeight() {
    // 检查是否在Electron环境中
    const isElectron = navigator.userAgent.toLowerCase().includes('electron');
    
    if (!isElectron) {
        return 0;
    }
    
    // 尝试从CSS变量获取
    const cssHeight = getComputedStyle(document.documentElement).getPropertyValue('--titlebar-height');
    if (cssHeight) {
        return parseInt(cssHeight) || 0;
    }
    
    // 检查自定义标题栏元素
    const titlebar = document.querySelector('.titlebar') || 
                     document.querySelector('.custom-titlebar') ||
                     document.querySelector('#titlebar');
    
    if (titlebar) {
        return titlebar.offsetHeight || 40;
    }
    
    // 默认返回40px（Electron常用高度）
    return 40;
}

// 创建Toast通知
function createToast(message, options = {}) {
    const container = createToastContainer();
    const toastId = `toast-${++toastCounter}`;
    
    // 默认配置
    const config = {
        type: options.type || 'info', // info, success, warning, error
        duration: options.duration || 3000, // 3秒自动消失
        title: options.title || '',
        showCloseButton: options.showCloseButton !== false,
        ...options
    };
    
    // 创建Toast元素
    const toast = document.createElement('div');
    toast.id = toastId;
    toast.className = `toast toast-${config.type}`;
    toast.style.cssText = `
        background: white;
        border-radius: 8px;
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15);
        margin-bottom: 10px;
        padding: 16px;
        min-width: 300px;
        max-width: 400px;
        pointer-events: auto;
        transform: translateX(100%);
        transition: all 0.3s ease;
        border-left: 4px solid ${getToastColor(config.type)};
        position: relative;
    `;
    
    // Toast内容
    let content = '';
    if (config.title) {
        content += `<div style="font-weight: bold; margin-bottom: 8px; color: #333;">${escapeHTML(config.title)}</div>`;
    }
    content += `<div style="color: #666; line-height: 1.4;">${safeHTML(message)}</div>`;
    
    // 关闭按钮
    if (config.showCloseButton) {
        content += `<button onclick="closeToast('${toastId}')" style="
            position: absolute;
            top: 8px;
            right: 8px;
            background: none;
            border: none;
            font-size: 18px;
            color: #999;
            cursor: pointer;
            padding: 0;
            width: 20px;
            height: 20px;
            display: flex;
            align-items: center;
            justify-content: center;
        ">×</button>`;
    }
    
    toast.innerHTML = content;
    container.appendChild(toast);
    
    // 显示动画
    setTimeout(() => {
        toast.style.transform = 'translateX(0)';
    }, 10);
    
    // 自动关闭
    if (config.duration > 0) {
        setTimeout(() => {
            closeToast(toastId);
        }, config.duration);
    }
    
    return toastId;
}

// 获取Toast颜色
function getToastColor(type) {
    const colors = {
        info: '#2196F3',
        success: '#4CAF50',
        warning: '#FF9800',
        error: '#F44336'
    };
    return colors[type] || colors.info;
}

// 关闭Toast
function closeToast(toastId) {
    const toast = document.getElementById(toastId);
    if (toast) {
        toast.style.transform = 'translateX(100%)';
        toast.style.opacity = '0';
        setTimeout(() => {
            if (toast.parentNode) {
                toast.parentNode.removeChild(toast);
            }
            // 如果容器为空，移除容器
            if (toastContainer && toastContainer.children.length === 0) {
                toastContainer.parentNode.removeChild(toastContainer);
                toastContainer = null;
            }
        }, 300);
    }
}

// 全局函数导出
window.openModal = openModal;
window.closeModal = closeModal;
window.createModal = createModal;
window.showAlert = showAlert;
window.showConfirm = showConfirm;
window.showPrompt = showPrompt;
window.closeToast = closeToast;
window.createToast = createToast;

// 立即重写alert/confirm/prompt函数
(function() {
    // 重写alert函数为Toast通知
    window.alert = function(message, options = {}) {
        // 如果第二个参数是字符串，则视为标题
        if (typeof options === 'string') {
            options = { title: options };
        }
        
        // 默认配置
        const config = {
            type: 'info',
            duration: 3000,
            title: options.title || '提示',
            showCloseButton: true,
            ...options
        };
        
        return createToast(message, config);
    };
    
    // 重写confirm函数
    window.confirm = function(message, onConfirm, onCancel) {
        return showConfirm(message, onConfirm, onCancel);
    };
    
    // 重写prompt函数
    window.prompt = function(message, defaultValue, onConfirm) {
        return showPrompt(message, onConfirm, defaultValue);
    };
})();

// 当DOM加载完成时初始化
document.addEventListener('DOMContentLoaded', initModals);
