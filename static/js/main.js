// 常量定义
const UUID_LENGTH = 8;  // UUID长度
const SORT_PATH_PAD = 3;  // sort_path补齐位数
const TITLE_MIN_LENGTH = 1;  // 章节标题最小长度
const TITLE_MAX_LENGTH = 200;  // 章节标题最大长度

// 全局变量
let currentPage = 1;
let currentProjectId = null;
let currentProjectName = null;
let generationTaskId = null;
let pollingInterval = null;
let currentViewMode = 'chapter'; // 'chapter' 或 'full'
let currentSectionId = null;
let projectDataStatus = {
    has_specs: false,
    has_outline: false,
    has_sections: false,
    has_final: false
};

// 页面加载完成后执行
document.addEventListener('DOMContentLoaded', function() {
    document.getElementById('open-scoring-responses').addEventListener('click', openScoringResponses);
    // 初始化页面
    initPages();
    
    // 初始化Mermaid
    initMermaid();
    
    // 检查URL中是否包含项目ID
    const projectIdFromUrl = getProjectIdFromUrl();
    if (projectIdFromUrl) {
        // 如果URL中包含项目ID，则加载该项目
        loadProjectById(projectIdFromUrl);
    } else {
        // 否则创建新项目
        createNewProject();
    }
});

function scoringElement(tag, text) {
    const element = document.createElement(tag);
    if (text !== undefined) element.textContent = text;
    return element;
}

async function openScoringResponses() {
    if (!currentProjectId) return;
    const dialog = document.getElementById('scoring-responses');
    const list = document.getElementById('scoring-responses-list');
    const status = document.getElementById('scoring-responses-status');
    list.replaceChildren();
    status.textContent = '正在读取招标文件…';
    if (!dialog.open) dialog.showModal();
    const url = `/api/projects/${currentProjectId}/scoring-responses`;
    try {
        const response = await fetch(url);
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail?.message || data.detail || '读取失败。');
        status.textContent = data.items.length
            ? `${data.filename} · ${data.items.length} 项`
            : '当前文件没有识别到带评分项和分值表头的 DOCX 表格。';
        list.replaceChildren(...data.items.map(item => scoringResponseForm(url, data, item)));
    } catch (error) {
        status.textContent = error.message;
    }
}

function scoringResponseForm(url, data, item) {
    const form = scoringElement('form');
    form.className = 'scoring-response';
    const source = scoringElement('details');
    source.append(scoringElement('summary', `原文 · 表 ${item.source.table} 第 ${item.source.row} 行`));
    const row = scoringElement('dl');
    item.source.cells.forEach((cell, index) => {
        if (!cell) return;
        row.append(
            scoringElement('dt', item.source.headers[index] || `第 ${index + 1} 列`),
            scoringElement('dd', cell)
        );
    });
    source.append(row);

    const section = scoringElement('select');
    section.setAttribute('aria-label', '响应章节');
    section.add(new Option('选择响应章节', ''));
    data.sections.forEach(entry => section.add(new Option(
        [entry.code, entry.title].filter(Boolean).join(' '), entry.section_id
    )));
    section.value = item.section_missing ? '' : item.section_id || '';
    const review = scoringElement('select');
    review.setAttribute('aria-label', '核对状态');
    review.add(new Option('待确认', 'pending'));
    review.add(new Option('已覆盖', 'covered'));
    review.add(new Option('缺证据', 'missing_evidence'));
    review.value = item.status;
    const evidence = scoringElement('textarea');
    evidence.setAttribute('aria-label', '证据或待补材料');
    evidence.placeholder = '证据或待补材料';
    evidence.maxLength = 4000;
    evidence.rows = 2;
    evidence.value = item.evidence;
    const save = scoringElement('button', '保存');
    save.className = 'btn-primary';
    const jump = scoringElement('button', '打开章节');
    jump.className = 'btn-secondary';
    jump.type = 'button';
    jump.disabled = !section.value;
    section.addEventListener('change', () => { jump.disabled = !section.value; });
    jump.addEventListener('click', () => {
        document.getElementById('scoring-responses').close();
        goToPage(4);
        loadSections();
        loadSectionContent(section.value);
    });

    const status = scoringElement('span', item.section_missing ? '原关联章节已删除，请重新选择。' : '');
    status.setAttribute('role', 'status');
    form.append(
        scoringElement('h3', `${item.title} · ${item.score}`),
        source, section, review, evidence, save, jump, status
    );
    form.addEventListener('submit', async event => {
        event.preventDefault();
        save.disabled = true;
        try {
            const response = await fetch(`${url}/${item.item_id}`, {
                method: 'PUT',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    document_id: data.document_id,
                    section_id: section.value || null,
                    status: review.value,
                    evidence: evidence.value,
                    revision: item.revision
                })
            });
            const result = await response.json();
            if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : '保存失败。');
            item.revision = result.revision;
            status.textContent = '已保存';
        } catch (error) {
            status.textContent = error.message;
        } finally {
            save.disabled = false;
        }
    });
    return form;
}

// 从URL中获取项目ID
function getProjectIdFromUrl() {
    const pathParts = window.location.pathname.split('/');
    if (pathParts.length >= 3 && pathParts[1] === 'project') {
        const projectId = parseInt(pathParts[2]);
        if (!isNaN(projectId)) {
            return projectId;
        }
    }
    return null;
}

// 从URL中获取页码参数
function getPageFromUrl() {
    const urlParams = new URLSearchParams(window.location.search);
    const page = urlParams.get('page');
    if (page) {
        const pageNum = parseInt(page);
        if (!isNaN(pageNum) && pageNum >= 1 && pageNum <= 5) {
            return pageNum;
        }
    }
    return null;
}

// 加载特定ID的项目
function loadProjectById(projectId) {
    apiGet(`/api/projects/${projectId}`, false, true)
        .then(result => {
            const data = result.data;
            currentProjectId = data.id;
            currentProjectName = data.name || '标书项目';
            console.log('加载项目成功，ID:', currentProjectId, '名称:', currentProjectName);

            // 存储数据状态
            projectDataStatus = {
                has_specs: data.has_specs || false,
                has_outline: data.has_outline || false,
                has_sections: data.has_sections || false,
                has_final: data.has_final || false
            };
            console.log('项目数据状态:', projectDataStatus);

            // 检查是否是模拟项目
            if (data.type === 'mock') {
                console.log('这是一个模拟项目');
                // 添加模拟项目标志
                addMockProjectBadge();
            }
            
            // 如果有规格信息，加载到页面
            if (data.specifications) {
                if (data.specifications.technical) {
                    document.getElementById('technical-specs').value = data.specifications.technical;
                }
                if (data.specifications.scoring) {
                    document.getElementById('scoring-criteria').value = data.specifications.scoring;
                }
                // 启用重新提取按钮
                //document.getElementById('btn-reextract').disabled = false;
            }
            
            // 如果有大纲，加载到页面
            if (data.outline && data.outline.content) {
                try {
                    const outlineContent = typeof data.outline.content === 'string'
                        ? JSON.parse(data.outline.content)
                        : data.outline.content;
                    document.getElementById('outline-json').textContent = JSON.stringify(outlineContent, null, 2);
                    // 渲染树形视图到第3页
                    renderSectionTree(outlineContent, 'outline-tree-view');
                    // 更新按钮文字
                    updateOutlineButtonText();
                } catch (e) {
                    console.error('解析大纲失败:', e);
                }
            }
            
            // 检查URL中是否指定了页码
            const targetPage = getPageFromUrl();
            
            if (targetPage) {
                // 如果URL中指定了页码，直接跳转到该页
                console.log('URL指定页码:', targetPage);
                goToPage(targetPage);
                
                // 根据页码加载对应数据
                if (targetPage === 4) {
                    loadSections();
                } else if (targetPage === 5) {
                    loadFinalDocument();
                }
            } else {
                // 否则根据项目状态智能跳转
                // 判断是否为新建项目（所有数据状态都为false，且非mock项目）
                const isNewProject = data.type !== 'mock' &&
                                    !projectDataStatus.has_specs &&
                                    !projectDataStatus.has_outline &&
                                    !projectDataStatus.has_sections &&
                                    !projectDataStatus.has_final;

                if (isNewProject) {
                    goToPage(1); // 新建项目，跳转到上传附件页面
                } else if (data.status === 'completed') {
                    goToPage(5); // 跳转到检验导出页面
                    loadFinalDocument();
                } else if (data.specifications && (data.specifications.technical || data.specifications.scoring)) {
                    goToPage(3); // 跳转到大纲生成页面
                } else if (data.outline) {
                    goToPage(4); // 跳转到文档生成页面
                    loadSections();
                } else {
                    goToPage(2); // 跳转到资料确认页面
                }
            }
        })
        .catch(error => {
            console.error('加载项目失败:', error);
            // 错误已经由apiGet自动显示Toast
            createNewProject();
        });
}

// 初始化页面
function initPages() {
    // 第一页：附件上传
    document.getElementById('btn-upload').addEventListener('click', function() {
        document.getElementById('file-upload').click();
    });
    
    // 载入模拟数据按钮
    document.getElementById('load-mock-data').addEventListener('click', createMockProject);
    
    document.getElementById('file-upload').addEventListener('change', function(e) {
        if (e.target.files.length > 0) {
            uploadFile(e.target.files[0]);
        }
    });
    
    document.getElementById('upload-box').addEventListener('dragover', function(e) {
        e.preventDefault();
        e.stopPropagation();
        this.style.borderColor = '#4caf50';
    });
    
    document.getElementById('upload-box').addEventListener('dragleave', function(e) {
        e.preventDefault();
        e.stopPropagation();
        this.style.borderColor = '#ddd';
    });
    
    document.getElementById('upload-box').addEventListener('drop', function(e) {
        e.preventDefault();
        e.stopPropagation();
        this.style.borderColor = '#ddd';
        
        if (e.dataTransfer.files.length > 0) {
            uploadFile(e.dataTransfer.files[0]);
        }
    });
    
    document.getElementById('btn-extract').addEventListener('click', extractDocument);
    document.getElementById('btn-skip').addEventListener('click', function() {
        goToPage(2);
    });
    
    // 第二页：资料确认
    document.getElementById('btn-prev-2').addEventListener('click', function() {
        goToPage(1);
    });

    document.getElementById('btn-save-specs').addEventListener('click', saveSpecifications);
    //document.getElementById('btn-reextract').addEventListener('click', extractDocument);
    document.getElementById('btn-next-2').addEventListener('click', function() {
        goToPage(3);
    });

    // 保存并下一步按钮
    document.getElementById('btn-save-and-next-2').addEventListener('click', function() {
        if (!currentProjectId) {
            createToast('项目未创建，请刷新页面重试', { type: 'error' });
            return;
        }

        const technical = document.getElementById('technical-specs').value;
        const scoring = document.getElementById('scoring-criteria').value;

        if (!technical || !scoring) {
            createToast('请填写技术指标和评分标准', { type: 'warning' });
            return;
        }

        apiPost(`/api/projects/${currentProjectId}/specifications`, {
            technical: technical,
            scoring: scoring
        }, true, true)
        .then(result => {
            console.log('保存规格成功:', result);

            // 更新数据状态
            projectDataStatus.has_specs = true;

            // 保存成功后跳转到第3页
            goToPage(3);
        })
        .catch(error => {
            console.error('保存规格失败:', error);
            // 错误已经由apiPost自动显示Toast
        });
    });
    
    // 第三页：大纲生成
    document.getElementById('btn-prev-3').addEventListener('click', function() {
        goToPage(2);
    });

    document.getElementById('btn-generate-outline').addEventListener('click', generateOutline);
    document.getElementById('btn-save-outline').addEventListener('click', saveOutline);
    document.getElementById('btn-next-3').addEventListener('click', function() {
        goToPage(4);
        loadSections();
    });

    // 第三页：视图切换
    document.querySelectorAll('input[name="display-mode-page3"]').forEach(radio => {
        radio.addEventListener('change', function() {
            const mode = this.value;
            const treeView = document.getElementById('outline-tree-view');
            const jsonView = document.getElementById('outline-json');

            if (mode === 'tree') {
                treeView.style.display = 'block';
                jsonView.style.display = 'none';
            } else {
                treeView.style.display = 'none';
                jsonView.style.display = 'block';
            }
        });
    });

    // 第三页：全部展开/收起按钮
    const btnToggleAllPage3 = document.getElementById('btn-toggle-all-page3');
    if (btnToggleAllPage3) {
        btnToggleAllPage3.addEventListener('click', function() {
            const isExpanded = btnToggleAllPage3.dataset.expanded === 'true';
            if (isExpanded) {
                collapseAllSections();
                btnToggleAllPage3.textContent = '全部展开';
                btnToggleAllPage3.title = '展开所有章节';
                btnToggleAllPage3.dataset.expanded = 'false';
            } else {
                expandAllSections();
                btnToggleAllPage3.textContent = '全部收起';
                btnToggleAllPage3.title = '收起所有章节';
                btnToggleAllPage3.dataset.expanded = 'true';
            }
        });
    }
    
    // 第四页：文档生成
    document.getElementById('btn-prev-4').addEventListener('click', function() {
        goToPage(3);
    });
    
    document.getElementById('btn-generate-document').addEventListener('click', generateDocument);
    document.getElementById('btn-stop-generation').addEventListener('click', stopGeneration);
    document.getElementById('btn-next-4').addEventListener('click', function() {
        goToPage(5);
        loadFinalDocument();
    });
    
    // 第五页：检验导出
    document.getElementById('btn-prev-5').addEventListener('click', function() {
        goToPage(4);
    });
    
    document.getElementById('btn-export-markdown').addEventListener('click', exportMarkdown);
    // 注意：btn-export-word 的点击事件由 export.js 的 exportWordWithConfig 处理

    // 初始化文档生成页面
    initDocumentPage();

    // 绑定进度条点击事件
    bindProgressStepClick();
}

// 页面导航
function goToPage(pageNumber) {
    // 隐藏所有页面
    document.querySelectorAll('.page').forEach(function(page) {
        page.classList.remove('active');
    });

    // 显示目标页面
    document.getElementById(`page-${pageNumber}`).classList.add('active');

    // 更新进度条
    updateProgressSteps(pageNumber);

    // 更新当前页面
    currentPage = pageNumber;

    // 更新URL参数（保持项目ID，添加page参数）
    if (currentProjectId) {
        window.history.pushState({}, '', `/project/${currentProjectId}?page=${pageNumber}`);
    }

    // 如果跳转到第3页，更新大纲按钮文字
    if (pageNumber === 3) {
        updateOutlineButtonText();
    }

    // 如果跳转到第4页，检查是否有运行中的任务
    if (pageNumber === 4) {
        checkAndResumeTask();
        updatePage4ButtonsState();
    }

    // 如果跳转到第5页，触发预览加载
    if (pageNumber === 5) {
        // 延迟执行，确保export.js已初始化
        setTimeout(() => {
            // 自动填充项目名称到封面设置
            if (typeof fillProjectNameToCover === 'function') {
                fillProjectNameToCover();
            }

            if (typeof currentPreviewMode !== 'undefined') {
                if (currentPreviewMode === 'formatted') {
                    if (typeof refreshPreview === 'function') {
                        refreshPreview();
                    }
                } else {
                    if (typeof loadNormalPreview === 'function') {
                        loadNormalPreview();
                    }
                }
            } else {
                // 兜底：如果export.js未加载，调用原有的loadFinalDocument
                loadFinalDocument();
            }
            if (typeof loadWordExportTasks === 'function') {
                loadWordExportTasks();
            }
        }, 100);
    }
}

// 更新进度步骤
function updateProgressSteps(currentStep) {
    document.querySelectorAll('.progress-step').forEach(function(step) {
        const stepNumber = parseInt(step.getAttribute('data-step'));

        if (stepNumber < currentStep) {
            step.classList.add('completed');
            step.classList.remove('active');
        } else if (stepNumber === currentStep) {
            step.classList.add('active');
            step.classList.remove('completed');
        } else {
            step.classList.remove('active');
            step.classList.remove('completed');
        }

        // 更新可点击状态
        updateStepClickability(step, stepNumber);
    });
}

// 检查步骤是否有数据（可点击）
function canNavigateToStep(stepNumber) {
    switch(stepNumber) {
        case 1:
            // 第1步：附件上传，始终可访问
            return true;
        case 2:
            // 第2步：资料确认，检查后端数据状态
            return projectDataStatus.has_specs;
        case 3:
            // 第3步：大纲生成，检查后端数据状态
            return projectDataStatus.has_outline;
        case 4:
            // 第4步：文档生成，检查后端数据状态
            return projectDataStatus.has_sections;
        case 5:
            // 第5步：检验导出，检查后端数据状态
            return projectDataStatus.has_final;
        default:
            return false;
    }
}

// 更新步骤的可点击状态
function updateStepClickability(stepElement, stepNumber) {
    if (canNavigateToStep(stepNumber)) {
        stepElement.classList.add('clickable');
        stepElement.classList.remove('disabled');
    } else {
        stepElement.classList.remove('clickable');
        stepElement.classList.add('disabled');
    }
}

// 绑定进度条点击事件
function bindProgressStepClick() {
    document.querySelectorAll('.progress-step').forEach(function(step) {
        step.addEventListener('click', function() {
            const stepNumber = parseInt(this.getAttribute('data-step'));

            if (canNavigateToStep(stepNumber)) {
                goToPage(stepNumber);
            } else {
                createToast('该步骤暂无数据，请先完成前序步骤', { type: 'info' });
            }
        });
    });
}

// 创建新项目
function createNewProject() {
    apiPost('/api/projects', {
        name: '标书项目_' + new Date().toISOString().slice(0, 10)
    }, false, true)
    .then(result => {
        currentProjectId = result.data.id;
        currentProjectName = result.data.name || '标书项目_' + new Date().toISOString().slice(0, 10);
        console.log('创建项目成功，ID:', currentProjectId, '名称:', currentProjectName);
    })
    .catch(error => {
        console.error('创建项目失败:', error);
        // 错误已经由apiPost自动显示Toast
    });
}

// 上传文件
function uploadFile(file) {
    if (!currentProjectId) {
        createToast('项目未创建，请刷新页面重试', { type: 'error' });
        return;
    }

    console.log('开始上传文件:', file.name, '项目ID:', currentProjectId);

    const formData = new FormData();
    formData.append('file', file);

    apiUpload(`/api/projects/${currentProjectId}/documents`, formData, true, true)
    .then(result => {
        console.log('文件上传成功，完整结果:', result);
        console.log('result.data:', result.data);

        // 更新文件状态
        const statusText = document.getElementById('status-text');
        if (!statusText) {
            console.error('找不到 status-text 元素');
            return;
        }

        if (result.data && result.data.filename) {
            statusText.textContent = `已上传：${result.data.filename}`;
            document.getElementById('btn-extract').disabled = false;
            console.log('文件状态已更新');
        } else {
            console.error('返回数据格式错误，缺少 filename:', result);
            createToast('上传成功但数据格式异常', { type: 'warning' });
        }
    })
    .catch(error => {
        console.error('文件上传失败，详细错误:', error);
        console.error('错误堆栈:', error.stack);
        // 错误已经由apiUpload自动显示Toast
    });
}

// 提取文档内容
function normalizeTaskError(detail, fallbackMessage) {
    if (!detail) {
        return fallbackMessage;
    }
    if (typeof detail === 'string') {
        return detail;
    }
    if (detail.message || detail.msg || detail.detail || detail.error) {
        return detail.message || detail.msg || detail.detail || detail.error;
    }
    try {
        return JSON.stringify(detail);
    } catch (error) {
        return fallbackMessage;
    }
}

function notifyTaskError(error, fallbackMessage) {
    const message = normalizeTaskError(error, fallbackMessage);
    if (typeof createToast === 'function') {
        createToast(message, { type: 'error' });
        return;
    }
    if (typeof showMessage === 'function') {
        showMessage(message, 'error');
        return;
    }
    alert(message);
}

const TASK_POLL_INTERVAL_MS = 1000;
const TASK_POLL_MAX_ATTEMPTS = 1800;

function updateTaskOverlay(prefix, { title, message, progress } = {}) {
    const titleElement = document.getElementById(`loading-${prefix}-title`);
    const messageElement = document.getElementById(`loading-${prefix}-message`);
    const progressElement = document.getElementById(`loading-${prefix}-progress`);

    if (titleElement && title) {
        titleElement.textContent = title;
    }
    if (messageElement && message) {
        messageElement.textContent = message;
    }
    if (progressElement && Number.isFinite(progress)) {
        const bounded = Math.max(0, Math.min(100, progress));
        progressElement.style.width = `${bounded}%`;
    }
}

function resetTaskOverlay(prefix, title, message) {
    updateTaskOverlay(prefix, {
        title,
        message,
        progress: 8
    });
}

function bindTaskOverlayProgress(prefix, task, title) {
    const result = (task && typeof task.result === 'object' && task.result) ? task.result : {};
    const progress = Number.isFinite(Number(task?.progress)) ? Number(task.progress) : 8;
    updateTaskOverlay(prefix, {
        title,
        message: result.message || '任务正在处理中，请稍候...',
        progress
    });
}

function pollTaskUntilDone(taskId, onProgress) {
    return new Promise((resolve, reject) => {
        let attempts = 0;

        const poll = () => {
            attempts += 1;
            apiGet(`/api/tasks/${taskId}`, false, false)
                .then(result => {
                    const data = result.data || result;
                    if (typeof onProgress === 'function') {
                        onProgress(data);
                    }

                    if (data.status === 'completed') {
                        resolve(data);
                        return;
                    }

                    if (data.status === 'failed' || data.status === 'cancelled') {
                        const detail = data.result || data.message || data.status;
                        reject(new Error(normalizeTaskError(detail, 'Task failed')));
                        return;
                    }

                    if (attempts >= TASK_POLL_MAX_ATTEMPTS) {
                        reject(new Error('任务处理时间超过预期，请稍后刷新任务状态，或在设置中心调整超时与重试参数'));
                        return;
                    }

                    setTimeout(poll, TASK_POLL_INTERVAL_MS);
                })
                .catch(reject);
        };

        poll();
    });
}

function extractDocument() {
    if (!currentProjectId) {
        createToast('项目未创建，请刷新页面重试', { type: 'error' });
        return;
    }

    // 显示加载遮罩
    resetTaskOverlay('extract', '正在提取文件内容...', '正在准备提取任务...');
    document.getElementById('loading-extract').style.display = 'flex';

    apiPost(`/api/projects/${currentProjectId}/documents/extract`, null, false, false)
    .then(result => {
        const payload = result.data || result;
        const taskId = payload?.task_id;
        if (!taskId) {
            throw new Error('Extraction task was not created');
        }
        if (payload.reused) {
            createToast('检测到已有进行中的提取任务，已恢复查看进度', { type: 'info' });
        }
        return pollTaskUntilDone(taskId, task => bindTaskOverlayProgress('extract', task, '正在提取文件内容...'));
    })
    .then(task => {
        console.log('Extraction completed:', task);
        updateTaskOverlay('extract', {
            title: '提取完成',
            message: '资料提取完成，正在刷新页面数据...',
            progress: 100
        });

        // 隐藏加载遮罩
        document.getElementById('loading-extract').style.display = 'none';

        // 获取提取的规格
        getSpecifications();

        // 跳转到第二页
        goToPage(2);
    })
    .catch(error => {
        notifyTaskError(error, '文档提取失败');
        console.error('文档提取失败:', error);
        // 错误已经由apiPost自动显示Toast

        // 隐藏加载遮罩
        document.getElementById('loading-extract').style.display = 'none';
    });
}

// 获取规格信息
function getSpecifications() {
    if (!currentProjectId) {
        return;
    }

    apiGet(`/api/projects/${currentProjectId}/specifications`, false, true)
    .then(result => {
        console.log('获取规格成功:', result);
        const data = result.data;

        // 更新技术指标和评分标准
        if (data.technical) {
            document.getElementById('technical-specs').value = data.technical;
        }

        if (data.scoring) {
            document.getElementById('scoring-criteria').value = data.scoring;
        }

        // 启用重新提取按钮
        //document.getElementById('btn-reextract').disabled = false;
    })
    .catch(error => {
        console.error('获取规格失败:', error);
    });
}

// 保存规格信息
function saveSpecifications() {
    if (!currentProjectId) {
        createToast('项目未创建，请刷新页面重试', { type: 'error' });
        return;
    }

    const technical = document.getElementById('technical-specs').value;
    const scoring = document.getElementById('scoring-criteria').value;

    if (!technical || !scoring) {
        createToast('请填写技术指标和评分标准', { type: 'warning' });
        return;
    }

    apiPost(`/api/projects/${currentProjectId}/specifications`, {
        technical: technical,
        scoring: scoring
    }, true, true)
    .then(result => {
        console.log('保存规格成功:', result);

        // 更新数据状态
        projectDataStatus.has_specs = true;
        updateProgressSteps(currentPage);

        // 显示成功消息
        const messageBox = document.getElementById('save-message');
        messageBox.style.display = 'block';

        // 3秒后隐藏消息
        setTimeout(function() {
            messageBox.style.display = 'none';
        }, 3000);
    })
    .catch(error => {
        console.error('保存规格失败:', error);
        // 错误已经由apiPost自动显示Toast
    });
}

// 生成大纲
function generateOutline() {
    if (!currentProjectId) {
        createToast('项目未创建，请刷新页面重试', { type: 'error' });
        return;
    }

    // 检查是否已有大纲数据
    const existingOutline = document.getElementById('outline-json').textContent.trim();
    if (existingOutline) {
        // 弹窗确认是否覆盖
        showConfirm(
            '检测到已存在大纲数据，是否覆盖？',
            function() {
                // 确认后执行生成
                doGenerateOutline();
            },
            null,
            '确认覆盖'
        );
        return;
    }

    // 直接生成
    doGenerateOutline();
}

// 执行大纲生成的实际逻辑
function doGenerateOutline() {
    const maxLevel = document.getElementById('max-level').value;
    const template = document.getElementById('outline-template').value;

    // 显示加载遮罩
    resetTaskOverlay('outline', '正在生成大纲...', '正在准备大纲任务...');
    document.getElementById('loading-outline').style.display = 'flex';

    apiPost(`/api/projects/${currentProjectId}/outline/generate`, {
        max_level: parseInt(maxLevel),
        template: template
    }, false, false)
    .then(result => {
        const payload = result.data || result;
        const taskId = payload?.task_id;
        if (!taskId) {
            throw new Error('Outline generation task was not created');
        }
        if (payload.reused) {
            createToast('检测到已有进行中的大纲任务，已恢复查看进度', { type: 'info' });
        }
        return pollTaskUntilDone(taskId, task => bindTaskOverlayProgress('outline', task, '正在生成大纲...'));
    })
    .then(task => {
        console.log('Outline generation completed:', task);
        const data = task.result || {};
        updateTaskOverlay('outline', {
            title: '大纲生成完成',
            message: '大纲已生成，正在刷新页面数据...',
            progress: 100
        });

        // 更新数据状态
        projectDataStatus.has_outline = true;
        updateProgressSteps(currentPage);

        // 隐藏加载遮罩
        document.getElementById('loading-outline').style.display = 'none';

        // 更新大纲预览
        if (data.outline) {
            // 先解析字符串为对象
            const outlineObj = JSON.parse(data.outline);
            // 再格式化输出到JSON视图
            const outlineJson = JSON.stringify(outlineObj, null, 2);
            document.getElementById('outline-json').textContent = outlineJson;
            // 渲染树形视图到第3页
            renderSectionTree(outlineObj, 'outline-tree-view');

            // 更新按钮文字
            updateOutlineButtonText();
        }
    })
    .catch(error => {
        notifyTaskError(error, '大纲生成失败');
        console.error('生成大纲失败:', error);
        // 错误已经由apiPost自动显示Toast

        // 隐藏加载遮罩
        document.getElementById('loading-outline').style.display = 'none';
    });
}

// 更新大纲按钮文字
function updateOutlineButtonText() {
    const btn = document.getElementById('btn-generate-outline');
    if (!btn) return;

    // 检查是否有大纲数据
    const existingOutline = document.getElementById('outline-json').textContent.trim();
    const btnNext = document.getElementById('btn-next-3');

    if (existingOutline) {
        btn.textContent = '重新生成';
        btn.classList.remove('btn-primary');
        btn.classList.add('btn-secondary');
        if (btnNext) btnNext.style.display = 'inline-block';
    } else {
        btn.textContent = '生成大纲';
        btn.classList.remove('btn-secondary');
        btn.classList.add('btn-primary');
        if (btnNext) btnNext.style.display = 'none';
    }
}

// 保存大纲
function saveOutline() {
    if (!currentProjectId) {
        createToast('项目未创建，请刷新页面重试', { type: 'error' });
        return;
    }

    const outlineText = document.getElementById('outline-json').textContent;

    if (!outlineText) {
        createToast('请先生成大纲', { type: 'warning' });
        return;
    }

    try {
        const outline = JSON.parse(outlineText);

        apiPut(`/api/projects/${currentProjectId}/outline`, {
            outline: outline
        }, true, true)
        .then(result => {
            console.log('保存大纲成功:', result);
            // 成功Toast已自动显示
        })
        .catch(error => {
            console.error('保存大纲失败:', error);
            // 错误Toast已自动显示
        });
    } catch (e) {
        createToast('大纲格式错误，请检查JSON格式', { type: 'error' });
    }
}

// 加载章节列表
function loadSections() {
    if (!currentProjectId) {
        return;
    }

    apiGet(`/api/projects/${currentProjectId}/outline`, false, true)
    .then(result => {
        const data = result.data;
        if (data.outline) {
            // 渲染章节树
            renderSectionTree(data.outline);

            // 计算并显示末梢章节数量
            const leafCount = countLeafSections(data.outline);
            document.getElementById('leaf-section-count').textContent = leafCount;

            // 更新预计总字数
            updateEstimatedWordCount();

            // 加载章节完成状态
            loadSectionStatus();
        }
    })
    .catch(error => {
        console.error('获取大纲失败:', error);
        // 错误已经由apiGet自动显示Toast
    });
}

// 重新加载大纲并同步到sections表
function reloadOutlineFromDB() {
    if (!currentProjectId) {
        return;
    }

    // 强制重新从数据库加载大纲
    apiGet(`/api/projects/${currentProjectId}/outline`, false, true)
    .then(result => {
        const data = result.data;
        if (data.outline) {
            // 渲染章节树
            renderSectionTree(data.outline);

            // 计算并显示末梢章节数量
            const leafCount = countLeafSections(data.outline);
            document.getElementById('leaf-section-count').textContent = leafCount;

            // 更新预计总字数
            updateEstimatedWordCount();
        }
    })
    .catch(error => {
        console.error('获取大纲失败:', error);
        // 错误已经由apiGet自动显示Toast
    });
}

// 渲染章节树
function renderSectionTree(outline, containerId = 'section-tree') {
    const sectionTree = document.getElementById(containerId);
    if (!sectionTree) {
        console.error('容器元素不存在:', containerId);
        return;
    }
    sectionTree.innerHTML = '';
    
    // 检查outline数据结构
    if (!outline) {
        console.error('大纲数据为空');
        sectionTree.innerHTML = '<div class="error-message">大纲数据为空</div>';
        return;
    }
    
    // 适配不同的数据结构
    let outlineItems = [];
    
    // 检查是否有outline.outline结构
    if (outline.outline && Array.isArray(outline.outline)) {
        outlineItems = outline.outline;
    } 
    // 检查是否有outline.大纲结构
    else if (outline.大纲 && Array.isArray(outline.大纲)) {
        outlineItems = outline.大纲;
    } 
    // 尝试其他可能的结构
    else if (Array.isArray(outline)) {
        outlineItems = outline;
    }
    // 如果是对象，尝试转换为数组
    else if (typeof outline === 'object') {
        // 尝试找到数组类型的属性
        for (const key in outline) {
            if (Array.isArray(outline[key])) {
                outlineItems = outline[key];
                break;
            }
        }
    }
    
    if (outlineItems.length === 0) {
        console.error('大纲内容为空');
        sectionTree.innerHTML = '<div class="error-message">大纲内容为空</div>';
        return;
    }
    
    // 递归渲染章节
    function renderSections(items, container, level = 0, parentPath = '') {
        if (!Array.isArray(items)) {
            console.error('章节项不是数组:', items);
            return;
        }
        
        items.forEach((item, index) => {
            if (!item || typeof item !== 'object') {
                console.error('无效的章节项:', item);
                return;
            }
            
            // 获取章节ID（使用UUID）
            const sectionId = item.id || item.section_id || '';
            const displayId = item.display_id || item.section_code || item.id || '';  // 显示编号
            const sortPath = item.sort_path || '';  // 排序路径
            const writingGuide = item.writing_guide || '';  // 撰写要求
            
            // 获取标题和深度
            const title = item.title || item.标题 || '未命名章节';
            // 使用sort_path计算深度
            const depth = sortPath ? sortPath.split('.').filter(x => x).length : (level + 1);
            
            const sectionItem = document.createElement('div');
            sectionItem.className = 'section-item';
            sectionItem.dataset.id = sectionId;  // UUID
            sectionItem.dataset.displayId = displayId;  // 显示编号
            sectionItem.dataset.sortPath = sortPath;  // 排序路径
            sectionItem.dataset.depth = depth;
            sectionItem.dataset.parentId = parentPath || '';  // 保存父节点ID，用于新增同级节点
            sectionItem.dataset.writingGuide = writingGuide;  // 保存撰写要求
            
            // 创建章节内容容器
            const sectionContent = document.createElement('div');
            sectionContent.className = 'section-content';
            sectionContent.style.paddingLeft = ((depth - 1) * 15) + 'px';
            
            // 检查是否有子节点
            const hasChildren = item.children && item.children.length > 0;
            
            // 展开/收起符号（仅当有子节点时显示）
            if (hasChildren) {
                const toggleIcon = document.createElement('span');
                toggleIcon.className = 'toggle-icon';
                toggleIcon.dataset.expanded = 'true';
                
                // 点击切换展开/收起
                toggleIcon.addEventListener('click', function(e) {
                    e.stopPropagation();
                    const isExpanded = toggleIcon.dataset.expanded === 'true';
                    if (isExpanded) {
                        toggleIcon.classList.add('collapsed');
                    } else {
                        toggleIcon.classList.remove('collapsed');
                    }
                    toggleIcon.dataset.expanded = isExpanded ? 'false' : 'true';
                    
                    // 切换子节点显示/隐藏
                    toggleChildrenVisibility(sectionItem, !isExpanded);
                });
                
                sectionContent.appendChild(toggleIcon);
            }
            
            // 章节标题
            const sectionTitle = document.createElement('span');
            sectionTitle.className = 'section-title';
            sectionTitle.textContent = `${displayId} ${title}`;
            sectionTitle.style.flex = '1';
            sectionTitle.style.cursor = 'pointer';
            
            // 撰写要求列（仅在大纲视图显示）
            const guideColumn = document.createElement('div');
            guideColumn.className = 'section-guide-column';
            guideColumn.textContent = writingGuide || '无';
            guideColumn.title = writingGuide;  // 鼠标悬停显示完整内容
            
            // 操作按钮容器
            const actionsContainer = document.createElement('div');
            actionsContainer.className = 'section-actions';
            
            // 新增按钮
            const addBtn = document.createElement('button');
            addBtn.textContent = '新增';
            addBtn.className = 'btn-small';
            addBtn.title = '新增同级节点';
            addBtn.onclick = (e) => {
                e.stopPropagation();
                // 传入父节点ID，以便新增同级节点
                addSectionNode(parentPath);
            };
            
            // 编辑按钮
            const editBtn = document.createElement('button');
            editBtn.textContent = '编辑';
            editBtn.className = 'btn-small';
            editBtn.title = '编辑节点';
            editBtn.onclick = (e) => {
                e.stopPropagation();
                editSectionNode(sectionId, title, writingGuide);
            };
            
            // 删除按钮
            const deleteBtn = document.createElement('button');
            deleteBtn.textContent = '删除';
            deleteBtn.className = 'btn-small btn-danger';
            deleteBtn.title = '删除节点';
            deleteBtn.onclick = (e) => {
                e.stopPropagation();
                deleteSectionNode(sectionId, title);
            };
            
            actionsContainer.appendChild(addBtn);
            actionsContainer.appendChild(editBtn);
            actionsContainer.appendChild(deleteBtn);
            
            sectionContent.appendChild(sectionTitle);
            sectionContent.appendChild(guideColumn);
            sectionContent.appendChild(actionsContainer);
            sectionItem.appendChild(sectionContent);
            
            // 点击整个章节项加载内容（除了按钮区域）
            sectionItem.addEventListener('click', function(e) {
                // 如果点击的是按钮，不处理
                if (e.target.tagName === 'BUTTON') {
                    return;
                }
                
                // 移除所有章节的活动状态
                document.querySelectorAll('.section-item').forEach(item => {
                    item.classList.remove('active');
                });
                
                // 添加当前章节的活动状态
                sectionItem.classList.add('active');
                
                // 调用加载章节内容函数
                loadSectionContent(sectionId);
            });
            
            container.appendChild(sectionItem);
            
            // 处理子节点
            if (item.children && item.children.length > 0) {
                renderSections(item.children, container, level + 1, sectionId);
            }
        });
    }
    
    try {
        renderSections(outlineItems, sectionTree);
    } catch (error) {
        console.error('渲染章节树出错:', error);
        sectionTree.innerHTML = '<div class="error-message">渲染章节树出错</div>';
    }
}

// 切换子节点显示/隐藏
function toggleChildrenVisibility(parentElement, show) {
    const parentSortPath = parentElement.dataset.sortPath;
    const allSections = document.querySelectorAll('.section-item');
    
    allSections.forEach(section => {
        const sortPath = section.dataset.sortPath;
        // 检查是否是当前节点的子节点（sort_path以父节点的sort_path开头，且不是自己）
        if (sortPath && sortPath.startsWith(parentSortPath) && sortPath !== parentSortPath) {
            section.style.display = show ? 'block' : 'none';
            
            // 如果隐藏，也需要更新子节点的展开图标为默认状态
            if (!show) {
                const toggleIcon = section.querySelector('.toggle-icon');
                if (toggleIcon) {
                    toggleIcon.classList.add('collapsed');
                    toggleIcon.dataset.expanded = 'false';
                }
            }
        }
    });
}

// 全部展开
function expandAllSections() {
    const allToggleIcons = document.querySelectorAll('.toggle-icon');
    const allSections = document.querySelectorAll('.section-item');
    
    // 显示所有章节
    allSections.forEach(section => {
        section.style.display = 'block';
    });
    
    // 设置所有图标为展开状态
    allToggleIcons.forEach(icon => {
        icon.classList.remove('collapsed');
        icon.dataset.expanded = 'true';
    });
}

// 全部收起
function collapseAllSections() {
    const allSections = document.querySelectorAll('.section-item');
    
    allSections.forEach(section => {
        const depth = parseInt(section.dataset.depth);
        const toggleIcon = section.querySelector('.toggle-icon');
        
        // 只保留一级节点显示
        if (depth === 1) {
            section.style.display = 'block';
            // 设置一级节点的图标为收起状态
            if (toggleIcon) {
                toggleIcon.classList.add('collapsed');
                toggleIcon.dataset.expanded = 'false';
            }
        } else {
            // 隐藏所有非一级节点
            section.style.display = 'none';
            // 重置图标状态
            if (toggleIcon) {
                toggleIcon.classList.add('collapsed');
                toggleIcon.dataset.expanded = 'false';
            }
        }
    });
}

// 新增章节节点
function addSectionNode(parentId) {
    showSectionForm('create', { parent_id: parentId });
}

// 编辑章节节点
function editSectionNode(sectionId, currentTitle, currentGuide) {
    showSectionForm('edit', { 
        section_id: sectionId, 
        title: currentTitle,
        writing_guide: currentGuide || ''
    });
}

// 统一的章节表单（新增/编辑）
function showSectionForm(mode, data = {}) {
    const isEdit = mode === 'edit';
    const title = isEdit ? '编辑章节' : '新增章节';
    const formId = 'section-form-' + Math.random().toString(36).substr(2, 9);
    const titleInputId = formId + '-title';
    const guideInputId = formId + '-guide';
    
    const content = `
        <div style="display: flex; flex-direction: column; gap: 15px;">
            <div>
                <label for="${titleInputId}" style="display: block; margin-bottom: 5px; font-weight: bold;">章节标题：</label>
                <input type="text" id="${titleInputId}" class="form-control" 
                       value="${data.title || ''}" 
                       placeholder="请输入章节标题"
                       style="width: 100%; padding: 8px; border: 1px solid #ddd; border-radius: 4px;">
            </div>
            <div>
                <label for="${guideInputId}" style="display: block; margin-bottom: 5px; font-weight: bold;">撰写要求：</label>
                <textarea id="${guideInputId}" class="form-control" 
                          rows="4"
                          placeholder="请输入撰写要求（可选）"
                          style="width: 100%; padding: 8px; border: 1px solid #ddd; border-radius: 4px; resize: vertical;">${data.writing_guide || ''}</textarea>
            </div>
        </div>
    `;
    
    const modalId = createModal({
        title: title,
        content: content,
        buttons: [
            {
                text: '取消',
                className: 'btn-secondary',
                onClick: () => closeModal(modalId)
            },
            {
                text: '确定',
                className: 'btn-primary',
                onClick: () => {
                    const titleInput = document.getElementById(titleInputId);
                    const guideInput = document.getElementById(guideInputId);
                    const newTitle = titleInput.value.trim();
                    const newGuide = guideInput.value.trim();
                    
                    if (!newTitle) {
                        createToast('章节标题不能为空', { type: 'error' });
                        return;
                    }
                    
                    if (isEdit) {
                        // 编辑模式
                        if (newTitle === data.title && newGuide === data.writing_guide) {
                            closeModal(modalId);
                            return;
                        }
                        
                        apiPut(`/api/projects/${currentProjectId}/sections/${data.section_id}`, {
                            title: newTitle,
                            writing_guide: newGuide
                        }, true, true)
                        .then(result => {
                            closeModal(modalId);
                            setTimeout(() => {
                                window.location.reload();
                            }, 1000);
                        })
                        .catch(error => {
                            console.error('更新章节出错:', error);
                            // 错误已经由apiPut自动显示Toast
                        });
                    } else {
                        // 新增模式
                        apiPost(`/api/projects/${currentProjectId}/sections`, {
                            parent_id: data.parent_id,
                            title: newTitle,
                            writing_guide: newGuide
                        }, true, true)
                        .then(result => {
                            closeModal(modalId);
                            setTimeout(() => {
                                window.location.reload();
                            }, 1000);
                        })
                        .catch(error => {
                            console.error('添加章节出错:', error);
                            // 错误已经由apiPost自动显示Toast
                        });
                    }
                }
            }
        ]
    });
    
    // 聚焦到标题输入框
    setTimeout(() => {
        const titleInput = document.getElementById(titleInputId);
        if (titleInput) {
            titleInput.focus();
            titleInput.select();
        }
    }, 100);
}

// 删除章节节点
function deleteSectionNode(sectionId, title) {
    showConfirm(
        `确定要删除章节"${title}"吗？<br><br><strong>注意：该节点的所有子节点也将被删除！</strong>`,
        function() {
            // 用户确认删除
            apiDelete(`/api/projects/${currentProjectId}/sections/${sectionId}`, true, true)
            .then(result => {
                // 清空右侧内容区
                document.getElementById('current-section-title').textContent = '';
                document.getElementById('section-guide-content').innerHTML = '';
                document.getElementById('section-content-markdown').innerHTML = '';
                // 重新从数据库加载完整大纲
                setTimeout(() => {
                    window.location.reload();
                }, 1000);
            })
            .catch(error => {
                console.error('删除章节出错:', error);
                // 错误已经由apiDelete自动显示Toast
            });
        },
        null,
        '确认删除'
    );
}

// 加载章节内容
function loadSectionContent(sectionId) {
    currentSectionId = sectionId;
    
    if (!currentProjectId) {
        console.error('项目ID未设置');
        return;
    }
    
    // 调用API获取章节内容
    apiGet(`/api/projects/${currentProjectId}/sections/${sectionId}`, false, true)
        .then(result => {
            const data = result.data;
            // 更新当前章节显示（显示编号而非UUID）
            document.getElementById('current-section').textContent = data.display_id || '';
            // 更新当前章节标题
            document.getElementById('current-section-title').innerText = data.title || '未命名章节';

            // 保存原始数据到全局变量
            window.currentSectionData = {
                writing_guide: data.writing_guide || '',
                content: data.content || ''
            };

            // 更新章节要求内容
            document.getElementById('section-guide-content').textContent = data.writing_guide || '无章节要求';

            // 更新生成内容，处理可能的Mermaid图表
            if (data.content) {
                // 处理Markdown和Mermaid
                const processed = renderMermaidInMarkdown(data.content);
                // 直接使用处理后的HTML内容
                document.getElementById('section-content-markdown').innerHTML = processed.content;

                // 渲染Mermaid图表
                renderMermaidDiagrams(processed.mermaidBlocks);
            } else {
                document.getElementById('section-content-markdown').innerHTML = '<p>尚未生成内容</p>';
            }

            // 确保处于查看模式
            resetGuideEditMode();
            resetContentEditMode();

            // 绑定编辑按钮事件
            setupEditButtons();

            // 确保处于章节视图模式
            if (currentViewMode !== 'chapter') {
                toggleViewMode('chapter');
            }
        })
        .catch(error => {
            console.error('加载章节失败:', error);
            document.getElementById('section-content-markdown').innerHTML = `<div class="error">加载章节失败: ${escapeHTML(error.message)}</div>`;
            // 错误已经由apiGet自动显示Toast
        });
}

// 加载章节完成状态
function loadSectionStatus() {
    if (!currentProjectId) {
        return;
    }

    // 获取所有章节内容和状态
    apiGet(`/api/projects/${currentProjectId}/sections`, false, true)
    .then(result => {
        const data = result.data;
        if (data.sections && data.sections.length > 0) {
            // 更新章节状态
            updateSectionStatus(data.sections);
        }
    })
    .catch(error => {
        console.error('获取章节状态失败:', error);
        // 错误已经由apiGet自动显示Toast
    });
}

// 加载生成的章节内容
function loadGeneratedSections() {
    if (!currentProjectId) {
        return;
    }

    // 获取所有章节内容
    apiGet(`/api/projects/${currentProjectId}/sections`, false, true)
    .then(result => {
        const data = result.data;
        if (data.sections && data.sections.length > 0) {
            // 更新章节内容显示
            const sectionsWithContent = data.sections.filter(section => section.content);
            console.log(`获取到 ${sectionsWithContent.length} 个有内容的章节`);

            // 更新章节状态
            updateSectionStatus(data.sections);

            // 显示完整内容
            displayFullContent(data.sections);
        }
    })
    .catch(error => {
        console.error('获取章节内容失败:', error);
        // 错误已经由apiGet自动显示Toast
    });
}

// 更新章节状态
function updateSectionStatus(sections) {
    console.log('更新章节状态，共有章节：', sections.length);
    
    // 获取所有章节元素
    const sectionElements = document.querySelectorAll('.section-item');
    
    // 更新章节状态
    sections.forEach(section => {
        // section.section_id 是UUID，这是我们在DOM中保存的data-id
        // section.id 是数据库自增主键
        const sectionId = section.section_id;
        const status = section.status;
        const hasContent = !!section.content;
        
        console.log(`检查章节 ${sectionId}, status: ${status}, hasContent: ${hasContent}`);
        
        // 查找对应的DOM元素（使用UUID匹配，限定在第4页的section-tree容器中）
        const sectionElement = document.querySelector(`#section-tree .section-item[data-id="${sectionId}"]`);
        
        if (sectionElement) {
            // 获取 section-content 容器
            const sectionContent = sectionElement.querySelector('.section-content');
            
            if (sectionContent) {
                // 清除旧的状态图标
                const oldIcon = sectionContent.querySelector('.status-icon');
                if (oldIcon) {
                    oldIcon.remove();
                }
                
                // 添加状态类
                if (status === 'completed' && hasContent) {
                    sectionElement.classList.add('completed');
                    
                    // 添加完成标记
                    const statusIcon = document.createElement('span');
                    statusIcon.className = 'status-icon completed';
                    statusIcon.innerHTML = '✓';
                    statusIcon.style.marginLeft = '10px';
                    statusIcon.style.color = 'green';
                    statusIcon.style.fontWeight = 'bold';
                    statusIcon.style.fontSize = '16px';
                    sectionContent.appendChild(statusIcon);
                } else if (status === 'failed') {
                    sectionElement.classList.add('failed');
                    
                    // 添加失败标记
                    const statusIcon = document.createElement('span');
                    statusIcon.className = 'status-icon failed';
                    statusIcon.innerHTML = '✗';
                    statusIcon.style.marginLeft = '10px';
                    statusIcon.style.color = 'red';
                    statusIcon.style.fontWeight = 'bold';
                    statusIcon.style.fontSize = '16px';
                    sectionContent.appendChild(statusIcon);
                }
            } else {
                console.error(`未找到章节内容容器: ${sectionId}`);
            }
        } else {
            console.error(`未找到章节元素: ${sectionId}`);
        }
    });
    
    // 更新总字数统计
    const totalWordCount = sections.reduce((total, section) => {
        return total + (section.word_count || 0);
    }, 0);
    
    document.getElementById('total-word-count').textContent = totalWordCount;
}

// 显示完整内容
function displayFullContent(sections) {
    if (!sections || sections.length === 0) {
        document.getElementById('full-content-markdown').innerHTML = '<p>暂无内容</p>';
        return;
    }
    
    // 按章节顺序排序
    sections.sort((a, b) => {
        // 根据章节ID排序（假设格式为"1.1", "1.2"等）
        const aLevel = (a.section_code || a.display_id || a.section_id).split('.').map(Number);
        const bLevel = (b.section_code || b.display_id || b.section_id).split('.').map(Number);
        
        // 逐级比较
        for (let i = 0; i < Math.min(aLevel.length, bLevel.length); i++) {
            if (aLevel[i] !== bLevel[i]) {
                return aLevel[i] - bLevel[i];
            }
        }
        return aLevel.length - bLevel.length;
    });
    
    // 构建完整内容
    let fullContent = '';
    sections.forEach(section => {
        // 根据章节层级添加适当的标题级别
        const level = (section.section_code || section.display_id || section.section_id).split('.').length;
        const headingLevel = Math.min(level + 1, 6); // h1-h6
        fullContent += `<h${headingLevel}>${section.title}</h${headingLevel}>\n${section.content || ''}\n\n`;
    });
    
    // 处理Markdown和Mermaid
    const processed = renderMermaidInMarkdown(fullContent);
    
    // 直接使用处理后的HTML内容
    document.getElementById('full-content-markdown').innerHTML = processed.content;
    
    // 渲染Mermaid图表
    renderMermaidDiagrams(processed.mermaidBlocks);
}

// 生成文档
function generateDocument() {
    if (!currentProjectId) {
        createToast('项目未创建，请刷新页面重试', { type: 'error' });
        return;
    }

    // 获取多级参数值
    const chartLevel = document.querySelector('.level-buttons[data-group="chart-level"] .level-btn.active')?.dataset.value || '无';
    const imageLevel = document.querySelector('.level-buttons[data-group="image-level"] .level-btn.active')?.dataset.value || '无';
    const tableLevel = document.querySelector('.level-buttons[data-group="table-level"] .level-btn.active')?.dataset.value || '无';
    const wordCount = document.getElementById('word-count').value;
    
    // 展开所有章节
    expandAllSections();
    
    // 更新按钮状态和进度显示
    document.getElementById('btn-generate-document').style.display = 'none';
    document.getElementById('btn-stop-generation').style.display = 'inline-block';
    document.getElementById('generation-progress').style.width = '0%';
    document.getElementById('generation-progress-text').textContent = '0%';
    
    // 显示旋转图标
    document.getElementById('generation-spinner').style.display = 'inline-block';
    
    apiPost(`/api/projects/${currentProjectId}/document/generate`, {
        options: {
            chart_level: chartLevel,
            image_level: imageLevel,
            table_level: tableLevel,
            word_count_per_section: parseInt(wordCount)
        }
    }, false, true)
    .then(result => {
        // 保存任务ID
        const data = result.data;
        generationTaskId = data.task_id;

        // 开始轮询任务状态
        startPolling(generationTaskId);
    })
    .catch(error => {
        console.error('生成文档请求失败:', error);
        // 错误已经由apiPost自动显示Toast

        // 恢复按钮状态
        document.getElementById('btn-generate-document').style.display = 'inline-block';
        document.getElementById('btn-stop-generation').style.display = 'none';
    });
}

// 开始轮询任务状态
function startPolling(taskId) {
    // 清除现有轮询
    if (pollingInterval) {
        clearInterval(pollingInterval);
    }
    
    // 设置轮询间隔
    pollingInterval = setInterval(function() {
        apiGet(`/api/tasks/${taskId}`, false, false)
        .then(result => {
            const data = result.data;
            // 更新进度条和文本
            const progress = data.progress || 0;
            document.getElementById('generation-progress').style.width = progress + '%';
            document.getElementById('generation-progress-text').textContent = progress + '%';

            // 如果进度更新，尝试获取已生成的章节
            if (progress > 10 && data.status === 'running') {
                // 每隔5%的进度更新一次章节内容
                if (progress % 5 < 5) {
                    loadGeneratedSections();
                }
            }

            // 检查任务是否完成
            if (data.status === 'completed') {
                // 停止轮询
                clearInterval(pollingInterval);
                pollingInterval = null;

                // 更新UI
                document.getElementById('btn-generate-document').style.display = 'inline-block';
                document.getElementById('btn-stop-generation').style.display = 'none';
                document.getElementById('generation-progress').style.width = '100%';
                document.getElementById('generation-progress-text').textContent = '100%';

                // 隐藏旋转图标
                document.getElementById('generation-spinner').style.display = 'none';

                // 加载最终生成的章节
                loadGeneratedSections();

                // 更新数据状态
                projectDataStatus.has_sections = true;
                projectDataStatus.has_final = true; // 生成完成后通常也有最终文档
                updateProgressSteps(currentPage);

                // 显示完成消息
                showMessage('文档生成完成！', 'success');

                // 更新按钮状态（显示重新生成+下一步）
                updatePage4ButtonsState();
            } else if (data.status === 'cancelled') {
                // 停止轮询
                clearInterval(pollingInterval);
                pollingInterval = null;

                // 更新UI
                document.getElementById('btn-generate-document').style.display = 'inline-block';
                document.getElementById('btn-stop-generation').style.display = 'none';

                // 隐藏旋转图标
                document.getElementById('generation-spinner').style.display = 'none';

                // 显示取消消息
                showMessage('文档生成已取消', 'info');

                // 清空任务ID
                generationTaskId = null;
            } else if (data.status === 'failed') {
                // 停止轮询
                clearInterval(pollingInterval);
                pollingInterval = null;

                // 更新UI
                document.getElementById('btn-generate-document').style.display = 'inline-block';
                document.getElementById('btn-stop-generation').style.display = 'none';

                // 隐藏旋转图标
                document.getElementById('generation-spinner').style.display = 'none';

                // 显示错误消息
                showMessage('文档生成失败：' + (data.result || '未知错误'), 'error');
            }
        })
        .catch(error => {
            console.error('轮询任务状态失败:', error);
            // 错误不显示Toast，因为是后台轮询
        });
    }, 10000);
}

// 停止生成
function stopGeneration() {
    if (!generationTaskId) {
        createToast('没有正在运行的任务', { type: 'warning' });
        return;
    }

    // 调用取消任务API
    apiPost(`/api/tasks/${generationTaskId}/cancel`, {}, false, false)
    .then(() => {
        // 停止轮询
        if (pollingInterval) {
            clearInterval(pollingInterval);
            pollingInterval = null;
        }

        // 更新按钮状态
        document.getElementById('btn-generate-document').style.display = 'inline-block';
        document.getElementById('btn-stop-generation').style.display = 'none';

        // 隐藏旋转图标
        document.getElementById('generation-spinner').style.display = 'none';

        createToast('任务取消成功', { type: 'success' });

        // 清空任务ID
        generationTaskId = null;
    })
    .catch(error => {
        console.error('取消任务失败:', error);
        createToast('取消任务失败', { type: 'error' });
    });
}

// 检查并恢复运行中的任务
function checkAndResumeTask() {
    if (!currentProjectId) {
        return;
    }

    // 如果已有任务ID且正在轮询，不重复检查
    if (generationTaskId && pollingInterval) {
        return;
    }

    // 查询项目的任务列表
    apiGet(`/api/projects/${currentProjectId}/tasks`, false, false)
    .then(result => {
        const tasks = result.data || [];
        // 查找running状态的文档生成任务
        const runningTask = tasks.find(task =>
            task.type === 'document_generation' && task.status === 'running'
        );

        if (runningTask) {
            console.log('[调试] 检测到运行中的任务，恢复轮询:', runningTask.id);

            // 保存任务ID
            generationTaskId = runningTask.id;

            // 更新UI状态
            document.getElementById('btn-generate-document').style.display = 'none';
            document.getElementById('btn-stop-generation').style.display = 'inline-block';
            document.getElementById('generation-spinner').style.display = 'inline-block';

            // 设置初始进度
            const progress = runningTask.progress || 0;
            const progressBar = document.getElementById('generation-progress');
            const progressText = document.getElementById('generation-progress-text');

            if (progressBar) {
                progressBar.style.width = progress + '%';
            }
            if (progressText) {
                progressText.textContent = progress + '%';
            }

            // 显示进度条容器（如果被隐藏）
            const progressContainer = document.querySelector('.progress-bar-container');
            if (progressContainer) {
                progressContainer.style.display = 'block';
            }

            // 加载已生成的章节
            loadGeneratedSections();

            // 恢复轮询
            startPolling(runningTask.id);

            createToast('检测到运行中的任务，已恢复监控', { type: 'info' });
        }
    })
    .catch(error => {
        console.error('检查任务状态失败:', error);
    });
}

// 更新page4按钮状态
function updatePage4ButtonsState() {
    const btnGenerate = document.getElementById('btn-generate-document');
    const btnNext = document.getElementById('btn-next-4');

    // 如果有最终文档，说明已完成
    if (projectDataStatus.has_final) {
        // 生成按钮改为"重新生成"并设为灰色
        btnGenerate.textContent = '重新生成';
        btnGenerate.classList.remove('btn-primary');
        btnGenerate.classList.add('btn-secondary');

        // 显示下一步按钮
        btnNext.style.display = 'inline-block';
        btnNext.disabled = false;
    } else {
        // 生成按钮显示"生成全文"并设为主色调
        btnGenerate.textContent = '生成全文';
        btnGenerate.classList.remove('btn-secondary');
        btnGenerate.classList.add('btn-primary');

        // 隐藏下一步按钮
        btnNext.style.display = 'none';
    }
}

// 加载最终文档
function loadFinalDocument() {
    if (!currentProjectId) {
        return;
    }

    apiGet(`/api/projects/${currentProjectId}/document/final`, false, false)
    .then(result => {
        const data = result.data;
        // 更新文档预览
        const finalMarkdown = document.getElementById('final-markdown');

        if (data.content) {
            // 处理Markdown和Mermaid
            const processed = renderMermaidInMarkdown(data.content);
            // 直接使用处理后的HTML内容
            finalMarkdown.innerHTML = processed.content;

            // 渲染Mermaid图表
            renderMermaidDiagrams(processed.mermaidBlocks);

            // 添加图片加载错误处理
            handleImageErrors(finalMarkdown);

            // 更新字数统计
            document.getElementById('final-word-count').textContent = data.word_count || 0;

            // 统计图表和图片数量
            const chartCount = (data.content.match(/```mermaid/g) || []).length;
            const imageCount = (data.content.match(/!\[/g) || []).length;

            document.getElementById('chart-count').textContent = chartCount;
            document.getElementById('image-count').textContent = imageCount;
        } else {
            finalMarkdown.innerHTML = '<p>尚未生成完整文档</p>';
        }
    })
    .catch(error => {
        console.error('获取最终文档失败:', error);
        document.getElementById('final-markdown').innerHTML = '<p>获取最终文档失败，请先生成文档</p>';
        // 不自动显示Toast，因为可能是404正常情况
    });
}

// 导出Markdown
function exportMarkdown() {
    if (!currentProjectId) {
        createToast('项目未创建，请刷新页面重试', { type: 'error' });
        return;
    }

    const exportBtn = document.getElementById('btn-export-markdown');

    // 禁用按钮，防止重复点击
    if (exportBtn) {
        exportBtn.disabled = true;
        exportBtn.textContent = '正在导出...';
    }

    // 显示导出提示
    createToast('正在导出Markdown文档...', { type: 'info' });
    
    // 显示加载遮罩
    document.getElementById('loading-export').style.display = 'flex';
    
    fetch(`/api/projects/${currentProjectId}/document/markdown`)
    .then(response => {
        const contentType = response.headers.get('content-type') || '';
        if (!response.ok || !contentType.includes('text/markdown')) {
            throw new Error('下载响应不是有效的 Markdown 文件');
        }
        return response.blob();
    })
    .then(blob => {
        const url = window.URL.createObjectURL(blob);
        const downloadLink = document.createElement('a');
        downloadLink.href = url;
        downloadLink.download = `标书文档_${currentProjectId}.md`;
        document.body.appendChild(downloadLink);
        downloadLink.click();
        downloadLink.remove();
        window.URL.revokeObjectURL(url);

        document.getElementById('loading-export').style.display = 'none';
        if (exportBtn) {
            exportBtn.disabled = false;
            exportBtn.textContent = '导出Markdown';
        }
        const messageBox = document.getElementById('export-message');
        document.getElementById('export-filename').textContent = `文件名：标书文档_${currentProjectId}.md`;
        messageBox.style.display = 'block';
        createToast('Markdown文档已导出', { type: 'success' });
        setTimeout(function() {
            messageBox.style.display = 'none';
        }, 10000);
    })
    .catch(error => {
        document.getElementById('loading-export').style.display = 'none';
        if (exportBtn) {
            exportBtn.disabled = false;
            exportBtn.textContent = '导出Markdown';
        }
        createToast('Markdown导出失败: ' + error.message, { type: 'error' });
    });
}

// ===== 已废弃的 exportWord() 函数 =====
// 现在统一使用 export.js 中的 exportWordWithConfig() 函数
// 该函数支持格式化配置，功能更强大
// 保留此注释以便追溯历史
/*
function exportWord() {
    if (!currentProjectId) {
        createToast('项目未创建，请刷新页面重试', { type: 'error' });
        return;
    }

    const exportBtn = document.getElementById('btn-export-word');

    // 禁用按钮，显示生成中
    if (exportBtn) {
        exportBtn.disabled = true;
        exportBtn.textContent = '正在生成文档...';
    }

    // 显示导出提示
    createToast('正在导出Word文档，包含图表时可能需要较长时间，请耐心等待...', { type: 'info' });

    // 显示加载遮罩
    document.getElementById('loading-export').style.display = 'flex';

    // 使用fetch下载文件
    fetch(`/api/projects/${currentProjectId}/document/word`)
        .then(response => {
            if (!response.ok) throw new Error('导出失败');

            // 显示下载中
            if (exportBtn) {
                exportBtn.textContent = '正在下载...';
            }

            return response.blob();
        })
        .then(blob => {
            // 创建下载链接
            const url = window.URL.createObjectURL(blob);
            const downloadLink = document.createElement('a');
            downloadLink.href = url;
            downloadLink.download = `标书文档_${currentProjectId}.docx`;

            document.body.appendChild(downloadLink);
            downloadLink.click();
            document.body.removeChild(downloadLink);
            window.URL.revokeObjectURL(url);

            // 隐藏加载遮罩
            document.getElementById('loading-export').style.display = 'none';

            // 显示成功消息
            const messageBox = document.getElementById('export-message');
            if (messageBox) {
                document.getElementById('export-filename').textContent = `文件名：标书文档_${currentProjectId}.docx`;
                messageBox.style.display = 'block';

                setTimeout(function() {
                    messageBox.style.display = 'none';
                }, 2000);
            }

            // 恢复按钮
            if (exportBtn) {
                exportBtn.disabled = false;
                exportBtn.textContent = '导出Word';
            }

            createToast('导出成功', { type: 'success' });
        })
        .catch(error => {
            console.error('导出Word失败:', error);
            document.getElementById('loading-export').style.display = 'none';

            // 恢复按钮
            if (exportBtn) {
                exportBtn.disabled = false;
                exportBtn.textContent = '导出Word';
            }

            createToast('导出失败: ' + error.message, { type: 'error' });
        });
}
*/


// 视图模式切换
function toggleViewMode(mode) {
    currentViewMode = mode;
    updateViewDisplay();
}

// 更新视图显示
function updateViewDisplay() {
    const chapterView = document.getElementById('chapter-view-container');
    const fullView = document.getElementById('full-view-container');
    
    if (currentViewMode === 'chapter') {
        chapterView.style.display = 'block';
        fullView.style.display = 'none';
    } else {
        chapterView.style.display = 'none';
        fullView.style.display = 'block';
    }
}

// 显示消息
function showMessage(message, type = 'info') {
    // 创建消息元素
    const messageDiv = document.createElement('div');
    messageDiv.className = `message ${type}`;
    messageDiv.textContent = message;
    
    // 添加到页面
    document.body.appendChild(messageDiv);
    
    // 显示消息
    setTimeout(() => {
        messageDiv.classList.add('show');
    }, 10);
    
    // 3秒后隐藏并移除消息
    setTimeout(() => {
        messageDiv.classList.remove('show');
        setTimeout(() => {
            document.body.removeChild(messageDiv);
        }, 300);
    }, 3000);
}

// 文档生成页面初始化
function initDocumentPage() {
    // 绑定视图切换事件
    const viewModeRadios = document.querySelectorAll('input[name="content-view-mode"]');
    
    viewModeRadios.forEach(radio => {
        radio.addEventListener('change', function() {
            toggleViewMode(this.value);
        });
    });
    
    // 初始化默认视图
    updateViewDisplay();
    
    // 初始化编辑按钮（即使没有加载章节内容，也要绑定事件处理器）
    setupEditButtons();

    // 绑定多级参数按钮组事件
    document.querySelectorAll('.level-buttons').forEach(group => {
        group.addEventListener('click', function(e) {
            if (e.target.classList.contains('level-btn')) {
                // 移除同组其他按钮的active状态
                group.querySelectorAll('.level-btn').forEach(btn => {
                    btn.classList.remove('active');
                });
                // 添加当前按钮的active状态
                e.target.classList.add('active');
            }
        });
    });
    
    // 绑定大纲/内容视图切换按钮 (改为单选按钮)
    const documentContainer = document.querySelector('.document-container');

    document.querySelectorAll('input[name="view-mode-page4"]').forEach(radio => {
        radio.addEventListener('change', function() {
            if (this.value === 'outline') {
                documentContainer.classList.add('outline-view-mode');
            } else {
                documentContainer.classList.remove('outline-view-mode');
            }
        });
    });
    
    // 绑定全部展开/收起切换按钮
    const btnToggleAll = document.getElementById('btn-toggle-all');
    
    if (btnToggleAll) {
        btnToggleAll.addEventListener('click', function() {
            const isExpanded = btnToggleAll.dataset.expanded === 'true';
            if (isExpanded) {
                // 当前是展开状态，点击后收起
                collapseAllSections();
                btnToggleAll.textContent = '全部展开';
                btnToggleAll.title = '展开所有章节';
                btnToggleAll.dataset.expanded = 'false';
            } else {
                // 当前是收起状态，点击后展开
                expandAllSections();
                btnToggleAll.textContent = '全部收起';
                btnToggleAll.title = '收起所有章节';
                btnToggleAll.dataset.expanded = 'true';
            }
        });
    }
}

// 初始化Mermaid
function initMermaid() {
    // 配置Mermaid
    mermaid.initialize({
        startOnLoad: false,  // 不自动加载，我们将手动触发渲染
        theme: 'default',
        securityLevel: 'strict',
        flowchart: {
            useMaxWidth: true,
            htmlLabels: false,
            curve: 'basis'
        }
    });
}

// 处理Markdown中的Mermaid图表
function renderMermaidInMarkdown(content) {
    if (!content) return { content: '', mermaidBlocks: [] };
    
    // 查找和提取mermaid代码块
    let mermaidBlocks = [];
    let processedContent = content;
    
    // 提取内容中的mermaid代码块，替换为占位符
    processedContent = processedContent.replace(/```mermaid\n([\s\S]*?)```/g, function(match, mermaidCode) {
        const id = 'mermaid-' + Math.random().toString(36).substring(2, 10);
        mermaidBlocks.push({id: id, code: mermaidCode.trim()});
        return `<div class="mermaid-placeholder" id="${id}">图表加载中...</div>`;
    });
    
    // 使用marked解析Markdown内容，包括表格等格式
    let parsedContent = marked.parse(processedContent);
    
    // 处理已解析内容中的<pre><code>mermaid格式
    parsedContent = parsedContent.replace(/<pre><code>mermaid\n([\s\S]*?)<\/code>(?:<p><code><\/code><\/p>)?<\/pre>/g, function(match, mermaidCode) {
        // 提取实际的图表代码，去除HTML标签
        const cleanCode = mermaidCode
            .replace(/<p>/g, '')
            .replace(/<\/p>/g, '\n')
            .replace(/&lt;/g, '<')
            .replace(/&gt;/g, '>')
            .replace(/&amp;/g, '&')
            .trim();
            
        const id = 'mermaid-' + Math.random().toString(36).substring(2, 10);
        mermaidBlocks.push({id: id, code: cleanCode});
        return `<div class="mermaid-placeholder" id="${id}">图表加载中...</div>`;
    });
    
    // 返回处理后的内容和mermaid块信息
    return {
        content: safeHTML(parsedContent),
        mermaidBlocks: mermaidBlocks
    };
}

// 渲染Mermaid图表
function renderMermaidDiagrams(mermaidBlocks) {
    if (!mermaidBlocks || mermaidBlocks.length === 0) return;

    // 对每个mermaid块进行渲染
    mermaidBlocks.forEach(block => {
        try {
            const element = document.getElementById(block.id);
            if (element) {
                // 清除之前的内容
                element.textContent = block.code;
                element.className = 'mermaid';

                // 渲染图表
                mermaid.render(block.id + '-svg', block.code)
                    .then(result => {
                        element.innerHTML = DOMPurify.sanitize(result.svg, {USE_PROFILES: {svg:true, svgFilters:true}});
                    })
                    .catch(error => {
                        console.error('[Mermaid渲染错误]', error);
                        element.innerHTML = `<div class="mermaid-error">⚠️ 图表渲染失败，语法错误，请点击对应章节重新生成</div>`;
                    });
            }
        } catch (error) {
            console.error('处理Mermaid块出错:', error);
        }
    });
}

// 处理图片加载错误
function handleImageErrors(container) {
    if (!container) return;

    const images = container.querySelectorAll('img');
    images.forEach(img => {
        img.onerror = function() {
            this.onerror = null; // 防止循环错误
            this.style.display = 'inline-block';
            this.style.width = '200px';
            this.style.height = '150px';
            this.style.border = '2px dashed #ddd';
            this.style.background = '#f9f9f9';
            this.style.lineHeight = '150px';
            this.style.textAlign = 'center';
            this.alt = '🖼️ 图片加载失败';
            this.removeAttribute('src');
        };
    });
}

// 创建模拟项目
function createMockProject() {
    apiPost('/api/projects/mock', {}, false, true)
    .then(result => {
        const data = result.data;
        console.log('模拟项目创建成功，ID:', data.project_id);
        currentProjectId = data.project_id;
        // 更新URL，不刷新页面
        window.history.pushState({}, '', `/project/${data.project_id}`);
        // 跳转到第二页
        goToPage(2);
        // 提取模拟数据
        extractDocument();
    })
    .catch(error => {
        console.error('创建模拟项目请求失败:', error);
        // 错误已经由apiPost自动显示Toast
    });
}

// 添加模拟项目标志
function addMockProjectBadge() {
    // 在header添加样式和标志
    const header = document.querySelector('header');
    if (header) {
        //header.classList.add('mock-project');
    }
    
    // 在项目名称后添加标志
    const backButton = document.querySelector('.back-button-container');
    if (backButton) {
        const mockBadge = document.createElement('span');
        mockBadge.className = 'mock-badge';
        mockBadge.textContent = '模拟数据';
        backButton.appendChild(mockBadge);
    }
}

// 计算末梢章节数量
function countLeafSections(outline) {
    let totalCount = 0;
    
    // 递归函数来计算所有章节（包含骨干节点）
    function countAllSections(items) {
        if (!Array.isArray(items)) {
            return;
        }
        
        items.forEach(item => {
            // 统计所有节点
            totalCount++;
            
            // 递归处理子节点
            if (item.children && item.children.length > 0) {
                countAllSections(item.children);
            }
        });
    }
    
    // 适配不同的数据结构
    let outlineItems = [];
    
    // 检查是否有outline.outline结构
    if (outline.outline && Array.isArray(outline.outline)) {
        outlineItems = outline.outline;
    } 
    // 检查是否有outline.大纲结构
    else if (outline.大纲 && Array.isArray(outline.大纲)) {
        outlineItems = outline.大纲;
    } 
    // 尝试其他可能的结构
    else if (Array.isArray(outline)) {
        outlineItems = outline;
    }
    // 如果是对象，尝试转换为数组
    else if (typeof outline === 'object') {
        // 尝试找到数组类型的属性
        for (const key in outline) {
            if (Array.isArray(outline[key])) {
                outlineItems = outline[key];
                break;
            }
        }
    }
    
    countAllSections(outlineItems);
    return totalCount;
}

// 更新预计总字数（骨干节点400字，叶子节点按配置）
function updateEstimatedWordCount() {
    if (!currentProjectId) {
        return;
    }
    
    // 获取大纲数据来统计骨干节点和叶子节点数量
    apiGet(`/api/projects/${currentProjectId}/outline`, false, false)
    .then(result => {
        const data = result.data;
        if (data.outline) {
            let backboneCount = 0;  // 骨干节点数
            let leafCount = 0;      // 叶子节点数

            function countNodes(items) {
                if (!Array.isArray(items)) return;

                items.forEach(item => {
                    if (item.children && item.children.length > 0) {
                        backboneCount++;
                        countNodes(item.children);
                    } else {
                        leafCount++;
                    }
                });
            }

            let outlineItems = [];
            if (data.outline.outline && Array.isArray(data.outline.outline)) {
                outlineItems = data.outline.outline;
            } else if (data.outline.大纲 && Array.isArray(data.outline.大纲)) {
                outlineItems = data.outline.大纲;
            } else if (Array.isArray(data.outline)) {
                outlineItems = data.outline;
            }

            countNodes(outlineItems);

            const wordCountPerSection = parseInt(document.getElementById('word-count').value) || 0;
            const estimatedTotal = (backboneCount * 400) + (leafCount * wordCountPerSection);

            document.getElementById('estimated-word-count').textContent = estimatedTotal.toLocaleString();
        }
    })
    .catch(error => {
        console.error('获取大纲失败:', error);
        // 降级方案：使用简单计算
        const totalCount = parseInt(document.getElementById('leaf-section-count').textContent) || 0;
        const wordCountPerSection = parseInt(document.getElementById('word-count').value) || 0;
        const estimatedTotal = totalCount * wordCountPerSection;
        document.getElementById('estimated-word-count').textContent = estimatedTotal.toLocaleString();
        // 不自动显示Toast，降级方案可以正常工作
    });
}

// 确保在页面加载完成后添加事件监听器
document.addEventListener('DOMContentLoaded', function() {
    // 为单节字数下拉框添加变更事件
    const wordCountSelect = document.getElementById('word-count');
    if (wordCountSelect) {
        wordCountSelect.addEventListener('change', updateEstimatedWordCount);
    }
});

// ========== 编辑功能相关函数 ==========

// 设置编辑按钮事件
function setupEditButtons() {
    // 撰写要求编辑按钮
    const btnEditGuide = document.getElementById('btn-edit-guide');
    const btnSaveGuide = document.getElementById('btn-save-guide');
    const btnCancelGuide = document.getElementById('btn-cancel-guide');
    
    if (btnEditGuide) {
        btnEditGuide.onclick = () => enterGuideEditMode();
    }
    if (btnSaveGuide) {
        btnSaveGuide.onclick = () => saveGuideEdit();
    }
    if (btnCancelGuide) {
        btnCancelGuide.onclick = () => resetGuideEditMode();
    }
    
    // 生成内容编辑按钮
    const btnEditContent = document.getElementById('btn-edit-content');
    const btnSaveContent = document.getElementById('btn-save-content');
    const btnCancelContent = document.getElementById('btn-cancel-content');
    const btnRegenerateContent = document.getElementById('btn-regenerate-content');
    
    if (btnEditContent) {
        btnEditContent.onclick = () => enterContentEditMode();
    }
    if (btnSaveContent) {
        btnSaveContent.onclick = () => saveContentEdit();
    }
    if (btnCancelContent) {
        btnCancelContent.onclick = () => resetContentEditMode();
    }
    if (btnRegenerateContent) {
        btnRegenerateContent.onclick = () => regenerateContent();
    }
}

// 撰写要求：进入编辑模式
function enterGuideEditMode() {
    const contentDiv = document.getElementById('section-guide-content');
    const editor = document.getElementById('section-guide-editor');
    const btnEdit = document.getElementById('btn-edit-guide');
    const btnSave = document.getElementById('btn-save-guide');
    const btnCancel = document.getElementById('btn-cancel-guide');
    
    // 获取当前内容（纯文本）
    const currentText = window.currentSectionData?.writing_guide || '';
    
    // 隐藏显示区，显示编辑器
    contentDiv.style.display = 'none';
    editor.style.display = 'block';
    editor.value = currentText;
    
    // 切换按钮
    btnEdit.style.display = 'none';
    btnSave.style.display = 'inline-block';
    btnCancel.style.display = 'inline-block';
    
    // 聚焦编辑器
    editor.focus();
}

// 撰写要求：保存编辑
function saveGuideEdit() {
    const editor = document.getElementById('section-guide-editor');
    const newGuide = editor.value;
    
    if (!currentSectionId || !currentProjectId) {
        createToast('错误：章节信息缺失', { type: 'error' });
        return;
    }
    
    // 调用API保存
    apiPut(`/api/projects/${currentProjectId}/sections/${currentSectionId}/guide`, {
        writing_guide: newGuide
    }, true, true)
    .then(result => {
        // 更新本地数据
        window.currentSectionData.writing_guide = newGuide;

        // 更新显示
        document.getElementById('section-guide-content').textContent = newGuide || '无章节要求';

        // 退出编辑模式
        resetGuideEditMode();
    })
    .catch(error => {
        console.error('保存撰写要求出错:', error);
        // 错误已经由apiPut自动显示Toast
    });
}

// 撰写要求：重置为查看模式
function resetGuideEditMode() {
    const contentDiv = document.getElementById('section-guide-content');
    const editor = document.getElementById('section-guide-editor');
    const btnEdit = document.getElementById('btn-edit-guide');
    const btnSave = document.getElementById('btn-save-guide');
    const btnCancel = document.getElementById('btn-cancel-guide');
    
    // 显示显示区，隐藏编辑器
    if (contentDiv) contentDiv.style.display = 'block';
    if (editor) editor.style.display = 'none';
    
    // 切换按钮
    if (btnEdit) btnEdit.style.display = 'inline-block';
    if (btnSave) btnSave.style.display = 'none';
    if (btnCancel) btnCancel.style.display = 'none';
}

// 生成内容：进入编辑模式
function enterContentEditMode() {
    const contentDiv = document.getElementById('section-content-markdown');
    const editor = document.getElementById('section-content-editor');
    const btnEdit = document.getElementById('btn-edit-content');
    const btnSave = document.getElementById('btn-save-content');
    const btnCancel = document.getElementById('btn-cancel-content');
    const btnRegenerate = document.getElementById('btn-regenerate-content');
    
    // 获取当前Markdown源码
    const currentMarkdown = window.currentSectionData?.content || '';
    
    // 隐藏预览区，显示编辑器
    contentDiv.style.display = 'none';
    editor.style.display = 'block';
    editor.value = currentMarkdown;
    
    // 切换按钮
    btnEdit.style.display = 'none';
    btnSave.style.display = 'inline-block';
    btnCancel.style.display = 'inline-block';
    btnRegenerate.style.display = 'none';
    
    // 聚焦编辑器
    editor.focus();
}

// 生成内容：保存编辑
function saveContentEdit() {
    const editor = document.getElementById('section-content-editor');
    const newContent = editor.value;
    
    if (!currentSectionId || !currentProjectId) {
        createToast('错误：章节信息缺失', { type: 'error' });
        return;
    }
    
    // 调用API保存
    apiPut(`/api/projects/${currentProjectId}/sections/${currentSectionId}/content`, {
        content: newContent
    }, true, true)
    .then(result => {
        // 更新本地数据
        window.currentSectionData.content = newContent;

        // 重新渲染Markdown预览
        if (newContent) {
            const processed = renderMermaidInMarkdown(newContent);
            document.getElementById('section-content-markdown').innerHTML = processed.content;
            renderMermaidDiagrams(processed.mermaidBlocks);
        } else {
            document.getElementById('section-content-markdown').innerHTML = '<p>尚未生成内容</p>';
        }

        // 退出编辑模式
        resetContentEditMode();
    })
    .catch(error => {
        console.error('保存内容出错:', error);
        // 错误已经由apiPut自动显示Toast
    });
}

// 生成内容：重置为查看模式
function resetContentEditMode() {
    const contentDiv = document.getElementById('section-content-markdown');
    const editor = document.getElementById('section-content-editor');
    const btnEdit = document.getElementById('btn-edit-content');
    const btnSave = document.getElementById('btn-save-content');
    const btnCancel = document.getElementById('btn-cancel-content');
    const btnRegenerate = document.getElementById('btn-regenerate-content');
    
    // 显示预览区，隐藏编辑器
    if (contentDiv) contentDiv.style.display = 'block';
    if (editor) editor.style.display = 'none';
    
    // 切换按钮
    if (btnEdit) btnEdit.style.display = 'inline-block';
    if (btnSave) btnSave.style.display = 'none';
    if (btnCancel) btnCancel.style.display = 'none';
    if (btnRegenerate) btnRegenerate.style.display = 'inline-block';
}

// 重新生成章节内容
function regenerateContent() {
    if (!currentSectionId || !currentProjectId) {
        createToast('错误：章节信息缺失', { type: 'error' });
        return;
    }
    
    if (!confirm('确定要重新生成该章节的内容吗？当前内容将被覆盖。')) {
        return;
    }
    
    // 显示加载状态
    const contentDiv = document.getElementById('section-content-markdown');
    contentDiv.innerHTML = '<p>正在生成内容，请稍候...</p>';
    
    // 调用生成API
    const wordCount = document.getElementById('word-count')?.value || 500;
    const chartLevel = document.querySelector('.level-buttons[data-group="chart-level"] .level-btn.active')?.dataset.value || '无';
    const imageLevel = document.querySelector('.level-buttons[data-group="image-level"] .level-btn.active')?.dataset.value || '无';
    const tableLevel = document.querySelector('.level-buttons[data-group="table-level"] .level-btn.active')?.dataset.value || '无';

    apiPost(`/api/projects/${currentProjectId}/sections/generate`, {
        section_id: currentSectionId,
        options: {
            word_count: parseInt(wordCount),
            chart_level: chartLevel,
            image_level: imageLevel,
            table_level: tableLevel
        }
    }, false, true)
    .then(result => {
        const data = result.data;
        if (data.task_id) {
            // 后台任务已启动，显示提示
            createToast('内容生成任务已启动，请稍候...', { type: 'info' });

            // 启动轮询检查任务状态
            pollSectionGenerationTask(data.task_id);
        } else {
            createToast('启动生成任务失败', { type: 'error' });
            contentDiv.innerHTML = '<p>启动失败</p>';
        }
    })
    .catch(error => {
        console.error('重新生成内容出错:', error);
        contentDiv.innerHTML = '<p>生成出错</p>';
        // 错误已经由apiPost自动显示Toast
    });
}

// 轮询章节生成任务状态
function pollSectionGenerationTask(taskId) {
    const pollInterval = setInterval(() => {
        apiGet(`/api/tasks/${taskId}`, false, false)
        .then(result => {
            const data = result.data;
            if (data.status === 'completed') {
                clearInterval(pollInterval);
                createToast('章节内容生成完成！', { type: 'success' });
                // 重新加载章节内容
                loadSectionContent(currentSectionId);
            } else if (data.status === 'failed') {
                clearInterval(pollInterval);
                createToast('生成失败: ' + (data.result || '未知错误'), { type: 'error' });
                document.getElementById('section-content-markdown').innerHTML = '<p>生成失败</p>';
            }
            // running状态继续轮询
        })
        .catch(error => {
            clearInterval(pollInterval);
            console.error('查询任务状态失败:', error);
            // 错误不自动显示Toast，因为是后台轮询
        });
    }, 2000); // 每2秒查询一次
}
