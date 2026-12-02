/**
 * 导出配置模块
 * 负责导出页面的交互逻辑、配置管理和模板加载
 */

// ============= 全局变量 =============
let exportConfig = null;  // 存储配置数据
let currentTemplate = 'default';  // 当前选择的模板
let currentPreviewMode = 'formatted';  // 当前预览模式：'normal' 或 'formatted'

// ============= 初始化 =============
document.addEventListener('DOMContentLoaded', function() {
    // 仅在导出页面执行
    if (!document.getElementById('page-5')) return;

    initExportPage();
});

/**
 * 初始化导出页面
 */
async function initExportPage() {
    try {
        // 确保currentProjectId已设置（从main.js获取）
        if (typeof currentProjectId === 'undefined' || !currentProjectId) {
            // 如果未设置，尝试从URL获取
            const pathParts = window.location.pathname.split('/');
            if (pathParts.length >= 3 && pathParts[1] === 'project') {
                const projectId = parseInt(pathParts[2]);
                if (!isNaN(projectId)) {
                    window.currentProjectId = projectId;
                    console.log('export.js: 从URL获取项目ID:', projectId);
                }
            }
        }

        // 加载配置文件
        await loadExportConfig();

        // 绑定事件监听器
        bindEventListeners();

        // 初始化表单
        initializeForm();

        // 加载默认配置（标准格式）
        applyTemplate('标准格式');

        // 不自动加载预览，等待goToPage(5)时触发

    } catch (error) {
        console.error('导出页面初始化失败:', error);
        createToast('导出配置加载失败', 'error');
    }
}

/**
 * 加载导出配置文件
 */
async function loadExportConfig() {
    try {
        const response = await fetch('/static/config/config_export.json');
        if (!response.ok) {
            throw new Error('配置文件加载失败');
        }
        exportConfig = await response.json();
        console.log('导出配置已加载:', exportConfig);
    } catch (error) {
        console.error('加载配置失败:', error);
        throw error;
    }
}

/**
 * 绑定事件监听器
 */
function bindEventListeners() {
    // 预览模式切换
    const previewModeRadios = document.querySelectorAll('input[name="preview-mode"]');
    previewModeRadios.forEach(radio => {
        radio.addEventListener('change', function() {
            switchPreviewMode(this.value);
        });
    });

    // 快速模板按钮
    const templateBtns = document.querySelectorAll('.template-btn');
    templateBtns.forEach(btn => {
        btn.addEventListener('click', function() {
            const template = this.getAttribute('data-template');
            applyTemplate(template);
        });
    });

    // 刷新预览按钮（仅在格式化预览模式下工作）
    const refreshBtn = document.getElementById('btn-refresh-preview');
    if (refreshBtn) {
        refreshBtn.addEventListener('click', function() {
            if (currentPreviewMode === 'formatted') {
                refreshPreview();
            }
        });
    }

    // 保存配置按钮
    const saveBtn = document.getElementById('btn-save-export-config');
    if (saveBtn) {
        saveBtn.addEventListener('click', saveCurrentConfig);
    }

    // 重置配置按钮
    const resetBtn = document.getElementById('btn-reset-export-config');
    if (resetBtn) {
        resetBtn.addEventListener('click', resetExportConfig);
    }

    // 导出Word按钮
    const exportBtn = document.getElementById('btn-export-word');
    if (exportBtn) {
        exportBtn.addEventListener('click', exportWordWithConfig);
    }
}

/**
 * 初始化表单 - 填充下拉选项
 */
function initializeForm() {
    if (!exportConfig) return;

    // 填充字体选项
    const fontSelects = document.querySelectorAll('select[id$="-font"], #body-font');
    fontSelects.forEach(select => {
        populateOptions(select, exportConfig.fontOptions);
    });

    // 填充字号选项（排除page-size）
    const fontSizeSelects = document.querySelectorAll('select[id^="h"][id$="-size"], #body-size');
    fontSizeSelects.forEach(select => {
        populateOptions(select, exportConfig.fontSizeOptions);
    });

    // 填充对齐方式选项
    const alignSelects = document.querySelectorAll('select[id$="-align"], #body-align');
    alignSelects.forEach(select => {
        populateOptions(select, exportConfig.alignOptions);
    });

    // 填充行距选项
    const lineSpacingSelects = document.querySelectorAll('select[id$="-linespacing"], #body-linespacing');
    lineSpacingSelects.forEach(select => {
        populateOptions(select, exportConfig.lineSpacingOptions);
    });
}

/**
 * 填充select选项
 */
function populateOptions(selectElement, options) {
    if (!selectElement || !options) return;

    selectElement.innerHTML = '';
    options.forEach(opt => {
        const option = document.createElement('option');
        option.value = opt.value;
        option.textContent = opt.label;
        selectElement.appendChild(option);
    });
}

/**
 * 切换设置面板显示/隐藏
 */
function toggleSettingsPanel() {
    const settingsPanel = document.getElementById('settings-panel');
    if (!settingsPanel) return;

    settingsPanel.classList.toggle('collapsed');
}

/**
 * 应用快速模板
 */
function applyTemplate(templateName) {
    if (!exportConfig) {
        createToast('配置未加载', 'error');
        return;
    }

    // 获取模板配置
    let templateData;
    if (templateName === 'default') {
        templateData = exportConfig.default;
    } else {
        templateData = exportConfig.templates[templateName];
        if (!templateData) {
            createToast('模板不存在', 'error');
            return;
        }
    }

    // 合并默认配置和模板配置
    const config = mergeConfig(exportConfig.default, templateData);

    // 应用到表单
    applyConfigToForm(config);

    currentTemplate = templateName;
    createToast(`已应用模板: ${templateName}`, 'success');
}

/**
 * 合并配置（模板配置覆盖默认配置）
 */
function mergeConfig(defaultConfig, templateConfig) {
    const merged = JSON.parse(JSON.stringify(defaultConfig));  // 深拷贝

    if (!templateConfig) return merged;

    // 递归合并
    function deepMerge(target, source) {
        for (const key in source) {
            if (source[key] && typeof source[key] === 'object' && !Array.isArray(source[key])) {
                if (!target[key]) target[key] = {};
                deepMerge(target[key], source[key]);
            } else {
                target[key] = source[key];
            }
        }
    }

    deepMerge(merged, templateConfig);
    return merged;
}

/**
 * 将配置应用到表单
 */
function applyConfigToForm(config) {
    // 封面设置
    if (config.cover) {
        setFormValue('cover-enabled', config.cover.enabled);
        setFormValue('cover-template', config.cover.template);
        setFormValue('cover-project-name', config.cover.projectName);
        setFormValue('cover-project-subtitle', config.cover.projectSubtitle);
        setFormValue('cover-company', config.cover.company);
        setFormValue('cover-logo', config.cover.logoPath);
        setFormValue('cover-doctype', config.cover.documentType);
        setFormValue('cover-date', config.cover.date);
        setFormValue('cover-version', config.cover.version);
        setFormValue('cover-security', config.cover.securityLevel);
        setFormValue('cover-author', config.cover.author);
        setFormValue('cover-reviewer', config.cover.reviewer);
        setFormValue('cover-approver', config.cover.approver);
    }

    // 页面设置
    if (config.page) {
        setFormValue('page-size', config.page.size);
        setFormValue('page-orientation', config.page.orientation);
        setFormValue('page-columns', config.page.columns);
        if (config.page.margins) {
            setFormValue('margin-top', config.page.margins.top);
            setFormValue('margin-bottom', config.page.margins.bottom);
            setFormValue('margin-left', config.page.margins.left);
            setFormValue('margin-right', config.page.margins.right);
        }
    }

    // 标题格式
    if (config.heading) {
        setFormValue('heading-number-format', config.heading.numberFormat);

        // H1-H6样式
        if (config.heading.styles) {
            ['h1', 'h2', 'h3', 'h4', 'h5', 'h6'].forEach(level => {
                const style = config.heading.styles[level];
                if (style) {
                    setFormValue(`${level}-font`, style.fontName);
                    setFormValue(`${level}-size`, style.fontSize);
                    setFormValue(`${level}-align`, style.align);
                    setFormValue(`${level}-linespacing`, style.lineSpacing);
                    setFormValue(`${level}-bold`, style.bold);
                }
            });
        }
    }

    // 正文格式
    if (config.body) {
        setFormValue('body-font', config.body.fontName);
        setFormValue('body-size', config.body.fontSize);
        setFormValue('body-align', config.body.align);
        setFormValue('body-indent', config.body.firstLineIndent);
        setFormValue('body-linespacing', config.body.lineSpacing);
        setFormValue('body-space-before', config.body.spaceBefore);
        setFormValue('body-space-after', config.body.spaceAfter);
    }

    // 页眉页脚
    if (config.header) {
        setFormValue('header-enabled', config.header.enabled);
        setFormValue('header-left', config.header.leftText);
        setFormValue('header-right', config.header.rightText);
        setFormValue('header-align', config.header.align);
    }

    if (config.footer) {
        setFormValue('footer-enabled', config.footer.enabled);
        setFormValue('footer-format', config.footer.format);
        setFormValue('footer-align', config.footer.align);
        setFormValue('footer-diff-first', config.footer.differentFirstPage);
        setFormValue('footer-diff-oddeven', config.footer.differentOddEven);
    }

    // 目录设置
    if (config.toc) {
        setFormValue('toc-enabled', config.toc.enabled);
        setFormValue('toc-depth', config.toc.depth);
        setFormValue('toc-page-numbers', config.toc.showPageNumbers);
        setFormValue('toc-leaders', config.toc.showLeaders);
    }

    // 标书专用
    if (config.bid) {
        if (config.bid.sealLine) {
            setFormValue('seal-enabled', config.bid.sealLine.enabled);
            setFormValue('seal-position', config.bid.sealLine.position);
            setFormValue('seal-text', config.bid.sealLine.text);
        }
        if (config.bid.perforationMark) {
            setFormValue('perforation-enabled', config.bid.perforationMark.enabled);
            setFormValue('perforation-position', config.bid.perforationMark.position);
        }
        if (config.bid.signatureArea) {
            setFormValue('signature-enabled', config.bid.signatureArea.enabled);
            setFormValue('signature-position', config.bid.signatureArea.position);
            setFormValue('signature-count', config.bid.signatureArea.count);
        }
    }
}

/**
 * 设置表单字段值
 */
function setFormValue(fieldId, value) {
    const field = document.getElementById(fieldId);
    if (!field) return;

    if (field.type === 'checkbox') {
        field.checked = value;
    } else if (field.type === 'radio') {
        const radio = document.querySelector(`input[name="${field.name}"][value="${value}"]`);
        if (radio) radio.checked = true;
    } else {
        // 处理日期字段的"auto"值
        if (field.type === 'date' && value === 'auto') {
            field.value = new Date().toISOString().split('T')[0];
        } else if (field.type === 'text' && fieldId === 'cover-date' && value === 'auto') {
            field.value = new Date().toISOString().split('T')[0];
        } else {
            field.value = value;
        }
    }
}

/**
 * 收集当前表单配置
 */
function getExportConfig() {
    return {
        cover: {
            enabled: getFormValue('cover-enabled', 'boolean'),
            template: getFormValue('cover-template'),
            projectName: getFormValue('cover-project-name'),
            projectSubtitle: getFormValue('cover-project-subtitle'),
            company: getFormValue('cover-company'),
            logoPath: getFormValue('cover-logo'),
            documentType: getFormValue('cover-doctype'),
            date: getFormValue('cover-date'),
            version: getFormValue('cover-version'),
            securityLevel: getFormValue('cover-security'),
            author: getFormValue('cover-author'),
            reviewer: getFormValue('cover-reviewer'),
            approver: getFormValue('cover-approver')
        },
        page: {
            size: getFormValue('page-size'),
            orientation: getFormValue('page-orientation'),
            columns: getFormValue('page-columns', 'number'),
            margins: {
                top: getFormValue('margin-top', 'number'),
                bottom: getFormValue('margin-bottom', 'number'),
                left: getFormValue('margin-left', 'number'),
                right: getFormValue('margin-right', 'number')
            }
        },
        heading: {
            numbering: {
                enabled: getFormValue('heading-number') !== 'none',  // 如果不是'none'则启用编号
                formats: {
                    h1: getFormValue('heading-number'),  // 使用选择的编号格式
                    h2: getFormValue('heading-number'),  // 跟随h1统一风格
                    h3: getFormValue('heading-number'),
                    h4: getFormValue('heading-number')
                }
            },
            styles: {
                h1: {
                    fontSize: getFormValue('h1-size', 'number'),
                    fontName: getFormValue('h1-font'),
                    align: getFormValue('h1-align'),
                    lineSpacing: getFormValue('h1-linespacing'),
                    bold: getFormValue('h1-bold', 'boolean')
                },
                h2: {
                    fontSize: getFormValue('h2-size', 'number'),
                    fontName: getFormValue('h2-font'),
                    align: getFormValue('h2-align'),
                    lineSpacing: getFormValue('h2-linespacing'),
                    bold: getFormValue('h2-bold', 'boolean')
                },
                h3: {
                    fontSize: getFormValue('h3-size', 'number'),
                    fontName: getFormValue('h3-font'),
                    align: getFormValue('h3-align'),
                    lineSpacing: getFormValue('h3-linespacing'),
                    bold: getFormValue('h3-bold', 'boolean')
                },
                h4: {
                    fontSize: getFormValue('h4-size', 'number'),
                    fontName: getFormValue('h4-font'),
                    align: getFormValue('h4-align'),
                    lineSpacing: getFormValue('h4-linespacing'),
                    bold: getFormValue('h4-bold', 'boolean')
                },
                h5: {
                    fontSize: getFormValue('h5-size', 'number'),
                    fontName: getFormValue('h5-font'),
                    align: getFormValue('h5-align'),
                    lineSpacing: getFormValue('h5-linespacing'),
                    bold: getFormValue('h5-bold', 'boolean')
                },
                h6: {
                    fontSize: getFormValue('h6-size', 'number'),
                    fontName: getFormValue('h6-font'),
                    align: getFormValue('h6-align'),
                    lineSpacing: getFormValue('h6-linespacing'),
                    bold: getFormValue('h6-bold', 'boolean')
                }
            }
        },
        body: {
            fontName: getFormValue('body-font'),
            fontSize: getFormValue('body-size', 'number'),
            align: getFormValue('body-align'),
            firstLineIndent: getFormValue('body-indent', 'number'),
            lineSpacing: getFormValue('body-linespacing'),
            spaceBefore: getFormValue('body-space-before', 'number'),
            spaceAfter: getFormValue('body-space-after', 'number')
        },
        header: {
            enabled: getFormValue('header-enabled', 'boolean'),
            leftText: getFormValue('header-left'),
            rightText: getFormValue('header-right'),
            align: getFormValue('header-align')
        },
        footer: {
            enabled: getFormValue('footer-enabled', 'boolean'),
            format: getFormValue('footer-format'),
            align: getFormValue('footer-align'),
            differentFirstPage: getFormValue('footer-diff-first', 'boolean'),
            differentOddEven: getFormValue('footer-diff-oddeven', 'boolean')
        },
        toc: {
            enabled: getFormValue('toc-enabled', 'boolean'),
            depth: getFormValue('toc-depth', 'number'),
            showPageNumbers: getFormValue('toc-page-numbers', 'boolean'),
            showLeaders: getFormValue('toc-leaders', 'boolean')
        },
        bid: {
            sealLine: {
                enabled: getFormValue('seal-enabled', 'boolean'),
                position: getFormValue('seal-position'),
                text: getFormValue('seal-text')
            },
            perforationMark: {
                enabled: getFormValue('perforation-enabled', 'boolean'),
                position: getFormValue('perforation-position')
            },
            signatureArea: {
                enabled: getFormValue('signature-enabled', 'boolean'),
                position: getFormValue('signature-position'),
                count: getFormValue('signature-count', 'number')
            }
        }
    };
}

/**
 * 获取表单字段值
 */
function getFormValue(fieldId, type = 'string') {
    // 先尝试通过ID查找
    let field = document.getElementById(fieldId);
    
    // 如果找不到，尝试通过name查找（用于radio按钮）
    if (!field) {
        const radioField = document.querySelector(`input[name="${fieldId}"]`);
        if (radioField && radioField.type === 'radio') {
            const checked = document.querySelector(`input[name="${fieldId}"]:checked`);
            const value = checked ? checked.value : '';
            return type === 'number' ? (parseFloat(value) || 0) : value;
        }
        // 如果都找不到，返回默认值
        return type === 'boolean' ? false : (type === 'number' ? 0 : '');
    }

    let value;
    if (field.type === 'checkbox') {
        value = field.checked;
    } else if (field.type === 'radio') {
        const checked = document.querySelector(`input[name="${field.name}"]:checked`);
        value = checked ? checked.value : '';
    } else {
        value = field.value;
    }

    // 类型转换
    if (type === 'number') {
        return parseFloat(value) || 0;
    } else if (type === 'boolean') {
        return value === true || value === 'true';
    }

    return value;
}

/**
 * 保存当前配置
 */
function saveCurrentConfig() {
    const config = getExportConfig();

    // 保存到localStorage
    try {
        localStorage.setItem('export_config', JSON.stringify(config));
        createToast('配置已保存', 'success');
    } catch (error) {
        console.error('保存配置失败:', error);
        createToast('保存失败', 'error');
    }
}

/**
 * 重置配置
 */
function resetExportConfig() {
    if (!exportConfig) return;

    showConfirm('确定要重置为默认配置吗？', () => {
        applyTemplate('default');
        localStorage.removeItem('export_config');
        createToast('已重置为默认配置', 'success');
    });
}

/**
 * 生成封面HTML
 */
function generateCoverHTML(config) {
    if (!config.cover || !config.cover.enabled) {
        return '';
    }

    const cover = config.cover;
    const projectName = cover.projectName || '（请在右侧设置项目名称）';
    const subtitle = cover.projectSubtitle || '';
    const docType = cover.documentType || '投标文件';
    const company = cover.company || '投标单位（请填写）';
    const dateStr = cover.date === 'auto' || !cover.date ?
        new Date().toLocaleDateString('zh-CN', {year: 'numeric', month: '2-digit', day: '2-digit'}).replace(/\//g, '年').replace(/年(\d+)$/, '年$1日').replace(/(\d+)日/, '$1月') :
        cover.date;
    const version = cover.version || '';
    const author = cover.author || '';

    let html = '<div class="document-cover">';
    html += `<div class="cover-doc-type">${docType}</div>`;
    html += `<div class="cover-project-name">${projectName}</div>`;

    if (subtitle) {
        html += `<div class="cover-project-subtitle">${subtitle}</div>`;
    }

    html += `<div class="cover-company">${company}</div>`;
    html += `<div class="cover-date">${dateStr}</div>`;

    if (version || author) {
        html += '<div class="cover-meta">';
        if (version) html += `文档修订: ${version} `;
        if (author) html += `编制人: ${author}`;
        html += '</div>';
    }

    html += '</div>';
    return html;
}

/**
 * 生成样式CSS
 */
function generatePreviewStyles(config) {
    let styles = '';

    // 页边距
    if (config.page && config.page.margins) {
        const m = config.page.margins;
        styles += `.a4-paper { padding: ${m.top}cm ${m.right}cm ${m.bottom}cm ${m.left}cm; }\n`;
    }

    // 正文样式
    if (config.body) {
        const body = config.body;
        styles += `.document-content { `;
        if (body.fontName) styles += `font-family: "${body.fontName}", serif; `;
        if (body.fontSize) styles += `font-size: ${body.fontSize}pt; `;
        if (body.lineSpacing) styles += `line-height: ${body.lineSpacing}; `;
        if (body.align) {
            const alignMap = {left: 'left', center: 'center', right: 'right', justify: 'justify'};
            styles += `text-align: ${alignMap[body.align] || 'justify'}; `;
        }
        if (body.firstLineIndent) styles += `text-indent: ${body.firstLineIndent}em; `;
        styles += `}\n`;

        // 段落样式
        styles += `.document-content p { margin: 0; }\n`;
    }

    // 标题样式
    if (config.heading && config.heading.styles) {
        const headings = config.heading.styles;
        ['h1', 'h2', 'h3', 'h4', 'h5', 'h6'].forEach(level => {
            const style = headings[level];
            if (style) {
                styles += `.document-content ${level} { `;
                if (style.fontName) styles += `font-family: "${style.fontName}", sans-serif; `;
                if (style.fontSize) styles += `font-size: ${style.fontSize}pt; `;
                if (style.bold) styles += `font-weight: bold; `;
                if (style.align) {
                    const alignMap = {left: 'left', center: 'center', right: 'right'};
                    styles += `text-align: ${alignMap[style.align] || 'left'}; `;
                }
                if (style.lineSpacing) styles += `line-height: ${style.lineSpacing}; `;
                styles += `}\n`;
            }
        });
    }

    return styles;
}

/**
 * 刷新预览
 */
async function refreshPreview() {
    const previewDiv = document.getElementById('final-markdown');
    if (!previewDiv) return;

    try {
        // 获取当前项目内容
        if (!currentProjectId) {
            createToast('请先选择项目', 'error');
            return;
        }

        const result = await apiGet(`/api/projects/${currentProjectId}/document/final`, false, false);
        const data = result.data;

        // 获取当前配置
        const config = getExportConfig();

        // 清除旧样式
        const oldStyle = document.getElementById('preview-custom-style');
        if (oldStyle) oldStyle.remove();

        // 注入新样式
        const styleTag = document.createElement('style');
        styleTag.id = 'preview-custom-style';
        styleTag.textContent = generatePreviewStyles(config);
        document.head.appendChild(styleTag);

        // 生成封面HTML
        const coverHTML = generateCoverHTML(config);

        // 处理Markdown和Mermaid（复用main.js的函数）
        const processed = renderMermaidInMarkdown(data.content || '');

        // 生成密封线
        const sealLineHTML = (config.bid && config.bid.sealLine && config.bid.sealLine.enabled) ?
            `<div class="seal-line">${config.bid.sealLine.text || '━━━━━密━━封━━线━━━━━'}</div>` : '';

        // 组装完整HTML
        let fullHTML = '<div class="a4-paper">';
        fullHTML += sealLineHTML;
        fullHTML += coverHTML;
        fullHTML += '<div class="document-content">' + processed.content + '</div>';
        fullHTML += '</div>';

        previewDiv.innerHTML = DOMPurify.sanitize(fullHTML);

        // 渲染Mermaid图表
        renderMermaidDiagrams(processed.mermaidBlocks);

        // 处理图片加载错误
        handleImageErrors(previewDiv);

        createToast('预览已刷新', 'success');
    } catch (error) {
        console.error('刷新预览失败:', error);
        createToast('刷新失败', 'error');
    }
}

/**
 * 加载普通预览（类似page4的loadFinalDocument）
 */
async function loadNormalPreview() {
    const previewDiv = document.getElementById('normal-markdown');
    if (!previewDiv) return;

    try {
        if (!currentProjectId) {
            previewDiv.innerHTML = '<p>请先选择项目</p>';
            return;
        }

        const result = await apiGet(`/api/projects/${currentProjectId}/document/final`, false, false);
        const data = result.data;

        // 处理Markdown和Mermaid（复用main.js的函数）
        const processed = renderMermaidInMarkdown(data.content || '');
        previewDiv.innerHTML = processed.content;

        // 渲染Mermaid图表
        renderMermaidDiagrams(processed.mermaidBlocks);

        // 处理图片加载错误
        handleImageErrors(previewDiv);

        // 更新字数统计
        document.getElementById('final-word-count').textContent = data.word_count || 0;

    } catch (error) {
        console.error('加载普通预览失败:', error);
        // 404错误：文档不存在，显示友好提示
        if (error.code === 404) {
            previewDiv.innerHTML = '<div style="padding:40px;text-align:center;color:#999;"><p style="font-size:16px;">📄 暂无文档</p><p style="font-size:14px;margin-top:10px;">请先完成前面步骤生成文档</p></div>';
        } else {
            previewDiv.innerHTML = '<p>加载失败，请先生成文档</p>';
        }
        // 错误不自动显示Toast，因为404是正常情况
    }
}

/**
 * 切换预览模式
 */
function switchPreviewMode(mode) {
    currentPreviewMode = mode;

    const normalContainer = document.getElementById('normal-preview-container');
    const formattedContainer = document.getElementById('formatted-preview-container');
    const refreshBtn = document.getElementById('btn-refresh-preview');

    if (mode === 'normal') {
        // 显示普通预览
        normalContainer.style.display = 'block';
        formattedContainer.style.display = 'none';
        refreshBtn.style.display = 'none';

        // 加载普通预览
        loadNormalPreview();
    } else {
        // 显示格式化预览
        normalContainer.style.display = 'none';
        formattedContainer.style.display = 'block';
        refreshBtn.style.display = 'inline-block';

        // 加载格式化预览
        refreshPreview();
    }
}

/**
 * 导出Word（带配置）
 */
async function exportWordWithConfig() {
    if (!currentProjectId) {
        createToast('请先选择项目', 'error');
        return;
    }

    const exportBtn = document.getElementById('btn-export-word');

    // 禁用按钮，显示生成中
    setWordExportButtonState(exportBtn, 'running');

    // 显示导出提示
    createToast('正在导出Word文档，包含图表时可能需要较长时间，请耐心等待...', 'info');

    // 收集配置
    const config = getExportConfig();

    try {
        const response = await fetch(`/api/export/${currentProjectId}/word`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ formatConfig: config })
        });

        if (!response.ok || !(response.headers.get('content-type') || '').includes('application/json')) {
            throw new Error('导出任务响应无效，请刷新页面后重试');
        }
        const payload = await response.json();
        const taskId = payload.data?.task_id;
        if (!taskId) throw new Error('导出任务未返回任务ID');
        if (exportBtn) exportBtn.textContent = '导出处理中...';
        pollWordExportTask(taskId, exportBtn);
    } catch (error) {
        console.error('导出失败:', error);

        // 恢复按钮
        if (exportBtn) {
            exportBtn.disabled = false;
            exportBtn.textContent = '导出Word';
        }

        createToast('导出失败: ' + error.message, 'error');
    }
}

function renderWordExportStatus(message, downloadUrl) {
    const status = document.getElementById('word-export-status');
    if (!status) return;
    status.textContent = message;
    if (downloadUrl) {
        const button = document.createElement('button');
        button.className = 'btn-small btn-data';
        button.textContent = '下载Word';
        button.addEventListener('click', () => downloadWordTask(downloadUrl, button));
        status.appendChild(document.createTextNode(' '));
        status.appendChild(button);
    }
}

function setWordExportButtonState(button, state) {
    if (!button) return;
    if (state === 'running') {
        button.disabled = true;
        button.textContent = 'Word 生成中...';
    } else {
        button.disabled = false;
        button.textContent = '导出Word';
    }
}

async function downloadWordTask(downloadUrl, button) {
    if (button) { button.disabled = true; button.textContent = '下载中...'; }
    try {
        const response = await fetch(downloadUrl);
        const contentType = response.headers.get('content-type') || '';
        if (!response.ok || !contentType.includes('application/vnd.openxmlformats-officedocument.wordprocessingml.document')) {
            throw new Error('下载响应不是有效的 Word 文件');
        }
        const blob = await response.blob();
        const header = new Uint8Array(await blob.slice(0, 2).arrayBuffer());
        if (header[0] !== 0x50 || header[1] !== 0x4b) throw new Error('下载文件格式无效');
        const url = window.URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = `标书文档_${currentProjectId}_格式化.docx`;
        document.body.appendChild(link);
        link.click();
        link.remove();
        window.URL.revokeObjectURL(url);
    } catch (error) {
        createToast('下载失败: ' + error.message, 'error');
    } finally {
        if (button) { button.disabled = false; button.textContent = '下载Word'; }
    }
}

let wordExportPollGeneration = 0;
function pollWordExportTask(taskId, exportBtn) {
    const generation = ++wordExportPollGeneration;
    const projectId = currentProjectId;
    const started = Date.now();
    setWordExportButtonState(exportBtn, 'running');
    renderWordExportStatus('Word 正在生成，请勿重复提交...');
    const poll = async () => {
        if (generation !== wordExportPollGeneration || projectId !== currentProjectId) return;
        if (Date.now() - started > 15 * 60 * 1000) {
            setWordExportButtonState(exportBtn, 'ready');
            renderWordExportStatus('等待超时；稍后重新进入导出页查看任务状态');
            return;
        }
        try {
            const response = await fetch(`/api/tasks/${taskId}`);
            const payload = await response.json();
            const task = payload.data || {};
            if (generation !== wordExportPollGeneration || projectId !== currentProjectId) return;
            if (!response.ok || payload.success === false) throw new Error('无法读取任务');
            if (task.status === 'completed') {
                setWordExportButtonState(exportBtn, 'ready');
                renderWordExportStatus('Word 已生成：', `/api/tasks/${taskId}/download`);
                createToast('Word文档已生成，请点击下载', 'success');
                return;
            }
            if (task.status === 'failed') {
                setWordExportButtonState(exportBtn, 'ready');
                renderWordExportStatus(`Word 导出失败：${task.result || '未知错误'}`);
                createToast('Word导出失败', 'error');
                return;
            }
            setTimeout(poll, 2000);
        } catch (error) {
            setTimeout(poll, 5000);
        }
    };
    poll();
}

async function loadWordExportTasks() {
    if (!currentProjectId) return;
    try {
        const response = await fetch(`/api/projects/${currentProjectId}/tasks`);
        const payload = await response.json();
        const task = (payload.data || []).find(item => item.type === 'word_export' && ['queued', 'running', 'completed'].includes(item.status));
        if (!task) return;
        if (task.status === 'completed') {
            setWordExportButtonState(document.getElementById('btn-export-word'), 'ready');
            renderWordExportStatus('最近一次 Word 已生成：', `/api/tasks/${task.id}/download`);
        }
        else pollWordExportTask(task.id, document.getElementById('btn-export-word'));
    } catch (error) {
        console.error('加载Word导出记录失败:', error);
    }
}

/**
 * 自动填充项目名称到封面设置
 */
function fillProjectNameToCover() {
    const projectNameInput = document.getElementById('cover-project-name');
    if (projectNameInput && typeof currentProjectName !== 'undefined' && currentProjectName) {
        // 只在输入框为空时自动填充
        if (!projectNameInput.value) {
            projectNameInput.value = currentProjectName;
        }
    }
}
