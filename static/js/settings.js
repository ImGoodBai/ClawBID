// 设置中心页面脚本
document.addEventListener('DOMContentLoaded', function() {
    // 加载设置数据
    loadSettings();

    // 监听协议导入事件（new-api一键配置）
    if (window.electronAPI && window.electronAPI.onProtocolImport) {
        window.electronAPI.onProtocolImport((params) => {
            // Protocol credentials are never logged.
            handleProtocolImport(params);
        });
    }
    loadAgentAccessPackage();
    
    // 绑定设置选项卡切换
    document.querySelectorAll('.settings-menu li').forEach(item => {
        item.addEventListener('click', function() {
            // 移除所有选项卡的active类
            document.querySelectorAll('.settings-menu li').forEach(tab => {
                tab.classList.remove('active');
            });
            
            // 移除所有内容区域的active类
            document.querySelectorAll('.settings-tab').forEach(content => {
                content.classList.remove('active');
            });
            
            // 添加当前选项卡的active类
            this.classList.add('active');
            
            // 显示对应的内容区域
            const tabId = this.getAttribute('data-tab');
            document.getElementById(tabId).classList.add('active');
        });
    });
    
    // 绑定API密钥显示/隐藏按钮
    document.getElementById('toggle-api-key').addEventListener('click', function() {
        const apiKeyInput = document.getElementById('api-key');
        if (apiKeyInput.type === 'password') {
            apiKeyInput.type = 'text';
            this.textContent = '隐藏';
        } else {
            apiKeyInput.type = 'password';
            this.textContent = '显示';
        }
    });

    document.getElementById('copy-agent-token').addEventListener('click', copyAgentToken);
    
    // 绑定测试API连接按钮
    document.getElementById('test-api').addEventListener('click', testApiConnection);
    
    // 绑定表单提交事件
    document.getElementById('ai-settings-form').addEventListener('submit', function(e) {
        e.preventDefault();
        saveAISettings();
    });
    
    document.getElementById('prompt-settings-form').addEventListener('submit', function(e) {
        e.preventDefault();
        savePromptSettings();
    });
    
    // 绑定添加模板按钮
    document.getElementById('add-template').addEventListener('click', addTemplate);
    
    // 绑定保存模板按钮
    document.getElementById('save-templates').addEventListener('click', saveTemplates);

    document.getElementById('reset-agent-token').addEventListener('click', resetAgentToken);
    document.getElementById('copy-agent-access-package').addEventListener('click', copyAgentAccessPackage);
});

// 加载设置数据
function loadSettings() {
    apiGet('/api/settings', false, true)
        .then(result => {
            const data = result.data;

            // 加载AI设置
            if (data.ai) {
                document.getElementById('ai-provider').value = data.ai.provider || 'openai';
                document.getElementById('api-key').value = '';
                document.getElementById('api-key').dataset.configured = data.ai.has_api_key ? 'true' : '';
                document.getElementById('api-key').placeholder = data.ai.has_api_key ? '已配置；留空保留原密钥' : '输入自己的模型密钥';
                document.getElementById('api-base').value = data.ai.api_base || '';
                document.getElementById('ai-model').value = data.ai.model || '';
                document.getElementById('temperature').value = data.ai.temperature ?? 0.7;
                document.getElementById('max-tokens').value = data.ai.max_tokens ?? 4000;
                document.getElementById('connect-timeout-seconds').value = data.ai.connect_timeout_seconds ?? 10;
                document.getElementById('request-timeout-seconds').value = data.ai.request_timeout_seconds ?? 180;
                document.getElementById('outline-timeout-seconds').value = data.ai.outline_timeout_seconds ?? 240;
                document.getElementById('request-max-attempts').value = data.ai.request_max_attempts ?? 3;
                document.getElementById('retry-backoff-seconds').value = data.ai.retry_backoff_seconds ?? 2;
            }

            // 加载提示词设置
            if (data.prompts) {
                document.getElementById('extract-specs-prompt').value = data.prompts.extract_specs || '';
                document.getElementById('generate-outline-prompt').value = data.prompts.generate_outline || '';
                document.getElementById('generate-section-prompt').value = data.prompts.generate_section || '';
            }

            // 加载大纲模板
            if (data.outline_templates) {
                loadTemplates(data.outline_templates);
            }

            if (data.agent) {
                document.getElementById('agent-token').value = data.agent.token || '';
            }
        })
        .catch(error => {
            console.error('加载设置失败:', error);
            // 错误已经由apiGet自动显示Toast
        });
}

function loadAgentAccessPackage() {
    fetch('/api/settings/agent/access-package')
        .then(response => {
            if (!response.ok) {
                throw new Error('加载 Agent 接入信息失败');
            }
            return response.json();
        })
        .then(data => {
            document.getElementById('agent-token').value = data.agent_token || '';
            document.getElementById('agent-access-package').value = data.copy_text || '';
        })
        .catch(error => {
            console.error('加载 Agent 接入信息失败:', error);
            showMessage('加载接入说明失败，请刷新页面重试。', true);
        });
}

function resetAgentToken() {
    fetch('/api/settings/agent/token/reset', {
        method: 'POST'
    })
    .then(response => {
        if (!response.ok) {
            throw new Error('重置 Agent Token 失败');
        }
        return response.json();
    })
    .then(data => {
        document.getElementById('agent-token').value = data.agent_token || '';
        document.getElementById('agent-access-package').value = data.copy_text || '';
        showMessage('Agent Token 已重置', false);
    })
    .catch(error => {
        console.error('重置 Agent Token 失败:', error);
        showMessage('重置 Agent Token 失败，请重试。', true);
    });
}

function copyAgentAccessPackage() {
    const text = document.getElementById('agent-access-package').value;
    if (!text) {
        showMessage('没有可复制的接入说明', true);
        return;
    }

    if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text)
            .then(() => showMessage('接入说明已复制', false))
            .catch(error => {
                console.error('复制接入说明失败:', error);
                fallbackCopyText(text, '接入说明已复制');
            });
        return;
    }

    fallbackCopyText(text, '接入说明已复制');
}

function copyAgentToken() {
    const token = document.getElementById('agent-token').value;
    if (!token) {
        showMessage('没有可复制的 Agent Token', true);
        return;
    }

    if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(token)
            .then(() => showMessage('Agent Token 已复制', false))
            .catch(error => {
                console.error('复制 Agent Token 失败:', error);
                fallbackCopyText(token, 'Agent Token 已复制');
            });
        return;
    }

    fallbackCopyText(token, 'Agent Token 已复制');
}

function fallbackCopyText(text, successMessage = '接入说明已复制') {
    const textarea = document.createElement('textarea');
    textarea.value = text;
    textarea.setAttribute('readonly', '');
    textarea.style.position = 'absolute';
    textarea.style.left = '-9999px';
    document.body.appendChild(textarea);
    textarea.select();
    try {
        document.execCommand('copy');
        showMessage(successMessage, false);
    } catch (error) {
        console.error('复制接入说明失败:', error);
        showMessage('复制接入说明失败，请手工复制。', true);
    } finally {
        document.body.removeChild(textarea);
    }
}

// 加载大纲模板
function loadTemplates(templates) {
    const container = document.getElementById('templates-container');
    container.innerHTML = '';
    
    templates.forEach((template, index) => {
        const templateDiv = document.createElement('div');
        templateDiv.className = 'template-item';
        templateDiv.innerHTML = `
            <div class="form-group">
                <label for="template-name-${index}">模板名称：</label>
                <input type="text" id="template-name-${index}" value="${escapeHTML(template.name)}" class="template-name" readonly>
            </div>
            <div class="form-group">
                <label for="template-content-${index}">模板内容：</label>
                <textarea id="template-content-${index}" rows="6" class="template-content">${escapeHTML(template.template)}</textarea>
            </div>
            <button class="btn-delete-template" data-index="${index}">删除</button>
        `;
        
        container.appendChild(templateDiv);
    });
    
    // 绑定删除模板按钮
    document.querySelectorAll('.btn-delete-template').forEach(button => {
        button.addEventListener('click', function() {
            const index = this.getAttribute('data-index');
            this.parentElement.remove();
        });
    });
}

// 添加新模板
function addTemplate() {
    const container = document.getElementById('templates-container');
    const index = container.children.length;
    
    const templateDiv = document.createElement('div');
    templateDiv.className = 'template-item';
    templateDiv.innerHTML = `
        <div class="form-group">
            <label for="template-name-${index}">模板名称：</label>
            <input type="text" id="template-name-${index}" value="新模板" class="template-name" >
        </div>
        <div class="form-group">
            <label for="template-content-${index}">模板内容：</label>
            <textarea id="template-content-${index}" rows="6" class="template-content">1. 章节一\n2. 章节二\n3. 章节三</textarea>
        </div>
        <button class="btn-delete-template" data-index="${index}">删除</button>
    `;
    
    container.appendChild(templateDiv);
    
    // 绑定删除模板按钮
    templateDiv.querySelector('.btn-delete-template').addEventListener('click', function() {
        templateDiv.remove();
    });
}

// 测试API连接
function testApiConnection() {
    // 获取API设置
    const provider = document.getElementById('ai-provider').value;
    const apiKey = document.getElementById('api-key').value;
    const apiBase = document.getElementById('api-base').value;
    const model = document.getElementById('ai-model').value;
    
    // 验证必填字段
    if (!apiKey && !document.getElementById('api-key').dataset.configured) {
        showMessage('请输入API密钥', true);
        return;
    }
    
    if (!apiBase) {
        showMessage('请输入API基础URL', true);
        return;
    }
    
    if (!model) {
        showMessage('请输入模型名称', true);
        return;
    }
    
    // 显示测试中状态
    const testButton = document.getElementById('test-api');
    const originalText = testButton.textContent;
    testButton.textContent = '测试中...';
    testButton.disabled = true;
    
    // 构建API测试请求数据
    const requestData = {
        provider: provider,
        api_key: apiKey,
        api_base: apiBase,
        model: model,
        temperature: parseFloat(document.getElementById('temperature').value || 0.7),
        max_tokens: parseInt(document.getElementById('max-tokens').value || 2000)
    };
    
    // 调用后端测试API
    apiPost('/api/settings/openai/test', requestData, false, false)
    .then(result => {
        // 测试成功
        const data = result.data || {};
        let successMessage = 'API连接测试成功！';
        if (data.model_response) {
            successMessage += `<br>模型回复: "${escapeHTML(data.model_response)}"`;
        }
        showMessage(successMessage, false);

        // 记录成功详情到控制台，方便调试
        // Do not log provider responses.
    })
    .catch(error => {
        // 测试失败
        let errorMessage = `API连接测试失败`;
        if (error.message) {
            // 检查错误字符串长度并适当格式化
            errorMessage = error.message.length > 100
                ? `API连接测试失败:<br>${error.message}`
                : `API连接测试失败: ${error.message}`;
        }
        showMessage(errorMessage, true);
        console.error('API测试错误:', error);
    })
    .finally(() => {
        // 恢复按钮状态
        testButton.textContent = originalText;
        testButton.disabled = false;
    });
}

// 保存AI设置
function saveAISettings() {
    const temperatureValue = document.getElementById('temperature').value;
    const maxTokensValue = document.getElementById('max-tokens').value;
    const connectTimeoutValue = document.getElementById('connect-timeout-seconds').value;
    const requestTimeoutValue = document.getElementById('request-timeout-seconds').value;
    const outlineTimeoutValue = document.getElementById('outline-timeout-seconds').value;
    const maxAttemptsValue = document.getElementById('request-max-attempts').value;
    const retryBackoffValue = document.getElementById('retry-backoff-seconds').value;

    const settings = {
        provider: document.getElementById('ai-provider').value,
        api_key: document.getElementById('api-key').value,
        clear_api_key: document.getElementById('clear-api-key').checked,
        api_base: document.getElementById('api-base').value,
        model: document.getElementById('ai-model').value,
        temperature: parseFloat(temperatureValue === '' ? 0.7 : temperatureValue),
        max_tokens: parseInt(maxTokensValue === '' ? 4000 : maxTokensValue),
        connect_timeout_seconds: parseInt(connectTimeoutValue === '' ? 10 : connectTimeoutValue),
        request_timeout_seconds: parseInt(requestTimeoutValue === '' ? 180 : requestTimeoutValue),
        outline_timeout_seconds: parseInt(outlineTimeoutValue === '' ? 240 : outlineTimeoutValue),
        request_max_attempts: parseInt(maxAttemptsValue === '' ? 3 : maxAttemptsValue),
        retry_backoff_seconds: parseFloat(retryBackoffValue === '' ? 2 : retryBackoffValue)
    };
    
    saveSettings('ai', settings);
}

// 保存提示词设置
function savePromptSettings() {
    const settings = {
        extract_specs: document.getElementById('extract-specs-prompt').value,
        generate_outline: document.getElementById('generate-outline-prompt').value,
        generate_section: document.getElementById('generate-section-prompt').value
    };
    
    saveSettings('prompts', settings);
}

// 保存大纲模板
function saveTemplates() {
    const templates = [];
    const templateItems = document.querySelectorAll('.template-item');
    
    templateItems.forEach(item => {
        const name = item.querySelector('.template-name').value;
        const template = item.querySelector('.template-content').value;
        
        templates.push({
            name: name,
            template: template
        });
    });
    
    saveSettings('outline_templates', templates);
}

// 保存设置通用函数
function saveSettings(section, data) {
    apiPut(`/api/settings/${section}`, data, true, true)
        .then(() => {
            // 成功，Toast已自动显示
        })
        .catch(error => {
            console.error('保存设置错误:', error);
            // 错误已经由apiPut自动显示Toast
        });
}

// 显示消息提示
function showMessage(message, isError = false) {
    // 清除现有消息
    document.querySelectorAll('.message').forEach(el => {
        el.remove();
    });
    
    // 创建消息元素
    const messageElement = document.createElement('div');
    messageElement.className = isError ? 'message error' : 'message success';
    
    // 添加图标
    const icon = isError 
        ? '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="currentColor" viewBox="0 0 16 16"><path d="M16 8A8 8 0 1 1 0 8a8 8 0 0 1 16 0zM5.354 4.646a.5.5 0 1 0-.708.708L7.293 8l-2.647 2.646a.5.5 0 0 0 .708.708L8 8.707l2.646 2.647a.5.5 0 0 0 .708-.708L8.707 8l2.647-2.646a.5.5 0 0 0-.708-.708L8 7.293 5.354 4.646z"/></svg>'
        : '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="currentColor" viewBox="0 0 16 16"><path d="M16 8A8 8 0 1 1 0 8a8 8 0 0 1 16 0zm-3.97-3.03a.75.75 0 0 0-1.08.022L7.477 9.417 5.384 7.323a.75.75 0 0 0-1.06 1.06L6.97 11.03a.75.75 0 0 0 1.079-.02l3.992-4.99a.75.75 0 0 0-.01-1.05z"/></svg>';
    
    // 格式化错误消息
    let formattedMessage = message;
    
    // 如果是错误消息且较长，尝试格式化显示
    if (isError && message.length > 50) {
        // 如果包含常见API错误格式，添加换行和格式化
        formattedMessage = message.replace(/(API错误|请求异常|未知错误): (.+)/, (match, prefix, content) => {
            return `<strong>${prefix}:</strong><br>${content}`;
        });
    }
    
    // 设置消息内容
    messageElement.innerHTML = `
        <div style="display: flex; align-items: flex-start; gap: 8px;">
            <div style="margin-top: 3px;">${icon}</div>
            <div style="flex: 1;">${safeHTML(formattedMessage)}</div>
            <div class="close-btn" style="cursor: pointer; margin-left: 5px; opacity: 0.7;">
                <svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="currentColor" viewBox="0 0 16 16">
                    <path d="M4.646 4.646a.5.5 0 0 1 .708 0L8 7.293l2.646-2.647a.5.5 0 0 1 .708.708L8.707 8l2.647 2.646a.5.5 0 0 1-.708.708L8 8.707l-2.646 2.647a.5.5 0 0 1-.708-.708L7.293 8 4.646 5.354a.5.5 0 0 1 0-.708z"/>
                </svg>
            </div>
        </div>
    `;
    
    // 添加到页面
    document.body.appendChild(messageElement);
    
    // 添加关闭按钮事件
    const closeBtn = messageElement.querySelector('.close-btn');
    closeBtn.addEventListener('click', () => {
        messageElement.classList.remove('show');
        setTimeout(() => {
            if (document.body.contains(messageElement)) {
                document.body.removeChild(messageElement);
            }
        }, 300);
    });
    
    // 显示动画
    setTimeout(() => {
        messageElement.classList.add('show');
    }, 10);
    
    // 自动消失（错误消息显示更长时间）
    const displayTime = isError ? 8000 : 5000;
    setTimeout(() => {
        if (document.body.contains(messageElement)) {
            messageElement.classList.remove('show');
            setTimeout(() => {
                if (document.body.contains(messageElement)) {
                    document.body.removeChild(messageElement);
                }
            }, 300);
        }
    }, displayTime);
}

// 处理协议导入参数（new-api一键配置）
function handleProtocolImport(params) {
    console.log('开始处理协议导入参数:', params);

    // 填充API密钥
    if (params.api_key) {
        const apiKeyInput = document.getElementById('api-key');
        if (apiKeyInput) {
            apiKeyInput.value = params.api_key;
            // 设置为密码类型以遮蔽显示
            apiKeyInput.type = 'password';
            // 更新显示/隐藏按钮文本
            const toggleBtn = document.getElementById('toggle-api-key');
            if (toggleBtn) {
                toggleBtn.textContent = '显示';
            }
        }
    }

    // 填充API基础URL
    if (params.api_base) {
        const apiBaseInput = document.getElementById('api-base');
        if (apiBaseInput) {
            // 如果URL不以/v1结尾，自动添加
            let baseUrl = params.api_base;
            if (!baseUrl.endsWith('/v1') && !baseUrl.endsWith('/v1/')) {
                baseUrl = baseUrl.replace(/\/$/, '') + '/v1';
            }
            apiBaseInput.value = baseUrl;
        }
    }

    // 填充模型（如果提供）
    if (params.model) {
        const modelInput = document.getElementById('ai-model');
        if (modelInput) {
            modelInput.value = params.model;
        }
    }

    // 显示导入成功提示
    showMessage('配置已从一键导入成功加载！\n\n请点击下方"测试API连接"验证配置，测试成功后再点击"保存设置"。', false);

    // 高亮测试按钮，提示用户下一步操作
    const testBtn = document.getElementById('test-api');
    if (testBtn) {
        // 添加闪烁动画效果
        testBtn.style.animation = 'pulse 1.5s ease-in-out 3';
        testBtn.style.boxShadow = '0 0 10px rgba(76, 175, 80, 0.5)';
        setTimeout(() => {
            testBtn.style.animation = '';
            testBtn.style.boxShadow = '';
        }, 4500);
    }
}
