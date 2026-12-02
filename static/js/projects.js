// 项目列表页面脚本
document.addEventListener('DOMContentLoaded', function() {
    // 加载项目列表
    loadProjects();

    // 绑定新建项目按钮事件
    document.getElementById('btn-new-project').addEventListener('click', createNewProject);
});

// 加载项目列表
function loadProjects() {
    apiGet('/api/projects', false, true)
        .then(result => {
            const projectsBody = document.getElementById('projects-body');
            const noProjectsDiv = document.getElementById('no-projects');

            // 清空现有内容
            projectsBody.innerHTML = '';

            // 获取项目数组（从data中获取）
            const projects = result.data?.projects || [];

            if (projects.length === 0) {
                // 显示无项目提示
                noProjectsDiv.classList.remove('hidden');
            } else {
                // 隐藏无项目提示
                noProjectsDiv.classList.add('hidden');

                // 添加项目列表
                projects.forEach(project => {
                    const row = document.createElement('tr');

                    // 格式化日期（包含时分）
                    const createdDate = new Date(project.created_at);
                    const formattedDate = `${createdDate.getFullYear()}-${String(createdDate.getMonth() + 1).padStart(2, '0')}-${String(createdDate.getDate()).padStart(2, '0')} ${String(createdDate.getHours()).padStart(2, '0')}:${String(createdDate.getMinutes()).padStart(2, '0')}`;

                    // 项目名称，如果是模拟项目则添加标识
                    const projectName = project.type === 'mock'
                        ? `${escapeHTML(project.name)} <span class="mock-badge">模拟数据</span>`
                        : escapeHTML(project.name);

                    // 构建数据结果按钮
                    let dataResultsHtml = '<div class="data-results">';
                    if (project.has_specs) {
                        dataResultsHtml += `<a href="/project/${project.id}?page=2" class="btn-small btn-data">提取结果</a>`;
                    }
                    if (project.has_outline) {
                        dataResultsHtml += `<a href="/project/${project.id}?page=3" class="btn-small btn-data">大纲</a>`;
                    }
                    if (project.has_sections) {
                        dataResultsHtml += `<a href="/project/${project.id}?page=4" class="btn-small btn-data">全文</a>`;
                    }
                    if (project.has_final) {
                        dataResultsHtml += `<a href="/project/${project.id}?page=5" class="btn-small btn-data">导出</a>`;
                    }
                    if (!project.has_specs && !project.has_outline && !project.has_sections && !project.has_final) {
                        dataResultsHtml += '<span class="no-data">暂无数据</span>';
                    }
                    dataResultsHtml += '</div>';

                    // 设置行内容
                    row.innerHTML = `
                        <td>${project.id}</td>
                        <td>${projectName}</td>
                        <td>${formattedDate}</td>
                        <td>${getStatusText(project.status)}</td>
                        <td>${renderSectionsProgress(project)}</td>
                        <td>${renderTaskStatus(project)}</td>
                        <td>${dataResultsHtml}</td>
                        <td>
                            <div class="project-actions">
                                <button class="btn-view" data-id="${project.id}">查看</button>
                                <button class="btn-delete" data-id="${project.id}">删除</button>
                            </div>
                        </td>
                    `;

                    // 如果是模拟项目，添加特殊样式
                    if (project.type === 'mock') {
                        //row.classList.add('mock-project');
                    }

                    projectsBody.appendChild(row);
                });

                // 绑定按钮事件
                bindProjectActions();
            }
        })
        .catch(error => {
            console.error('加载项目列表失败:', error);
            // 错误已经由apiGet自动显示Toast
        });
}

// 获取状态文本
function getStatusText(status) {
    const statusMap = {
        'created': '已创建',
        'specs_extracted': '已提取指标',
        'outline_generated': '已生成大纲',
        'generating': '生成中',
        'completed': '已完成',
        'failed': '失败'
    };

    return statusMap[status] || status;
}

// 渲染章节进度条
function renderSectionsProgress(project) {
    const sectionsTotal = project.sections_total || 0;
    const sectionsCompleted = project.sections_completed || 0;

    let html = '<div class="sections-progress" style="display: flex; align-items: center; gap: 4px; min-width: 120px;">';

    // 没有大纲（真正未开始）
    if (sectionsTotal === 0) {
        html += `<div style="flex: 1; background: #e0e0e0; border-radius: 4px; height: 24px; display: flex; align-items: center; justify-content: center; font-size: 12px; color: #999;">未开始</div>`;
    }
    // 已完成（全部完成）
    else if (sectionsCompleted === sectionsTotal) {
        html += `<div style="flex: 1; background: #4CAF50; border-radius: 4px; height: 24px; display: flex; align-items: center; justify-content: center; font-size: 12px; color: white; font-weight: bold;">${sectionsTotal}</div>`;
    }
    // 未开始生成或进行中
    else {
        const completedWidth = sectionsCompleted > 0 ? (sectionsCompleted / sectionsTotal) * 100 : 0;
        const remainingWidth = 100 - completedWidth;
        const remaining = sectionsTotal - sectionsCompleted;

        html += `<div style="flex: 1; display: flex; height: 24px; border-radius: 4px; overflow: hidden;">`;

        // 已完成部分（绿色）
        if (sectionsCompleted > 0) {
            html += `<div style="flex: ${completedWidth}; background: #4CAF50; display: flex; align-items: center; justify-content: center; font-size: 11px; color: white; font-weight: bold;">${sectionsCompleted}</div>`;
        } else {
            // 未开始但有大纲，显示0
            html += `<div style="min-width: 30px; background: #4CAF50; display: flex; align-items: center; justify-content: center; font-size: 11px; color: white; font-weight: bold;">0</div>`;
        }

        // 未完成部分（灰色）
        html += `<div style="flex: ${remainingWidth}; background: #e0e0e0; display: flex; align-items: center; justify-content: center; font-size: 11px; color: #666;">${remaining}</div>`;

        html += `</div>`;
    }

    html += '</div>';
    return html;
}

// 渲染生成任务状态
function renderTaskStatus(project) {
    const task = project.task;
    const sectionsTotal = project.sections_total || 0;
    const sectionsCompleted = project.sections_completed || 0;

    let html = '<div class="task-status-cell">';

    if (task) {
        const status = task.status;

        if (status === 'running') {
            html += `<div class="task-status running">`;
            html += `🔄 生成中 `;
            html += `<button class="btn-cancel-task btn-small" data-task-id="${task.id}" data-project-id="${project.id}">取消</button>`;
            html += `</div>`;
        } else if (status === 'completed') {
            html += `<div class="task-status completed">✅ 已完成</div>`;
        } else if (status === 'cancelled') {
            html += `<div class="task-status cancelled">⚠️ 已取消</div>`;
        } else if (status === 'failed') {
            html += `<div class="task-status failed">❌ 失败</div>`;
        }
    } else {
        if (sectionsTotal > 0 && sectionsCompleted === sectionsTotal) {
            html += `<div class="task-status">✅ 已完成</div>`;
        } else {
            html += `<div class="task-status">未开始</div>`;
        }
    }

    html += '</div>';
    return html;
}

// 绑定项目操作按钮事件
function bindProjectActions() {
    // 查看按钮
    document.querySelectorAll('.btn-view').forEach(button => {
        button.addEventListener('click', function() {
            const projectId = this.getAttribute('data-id');
            window.location.href = `/project/${projectId}`;
        });
    });

    // 删除按钮
    document.querySelectorAll('.btn-delete').forEach(button => {
        button.addEventListener('click', function() {
            const projectId = this.getAttribute('data-id');
            if (confirm('确定要删除此项目吗？此操作不可撤销。')) {
                deleteProject(projectId);
            }
        });
    });

    // 取消任务按钮
    document.querySelectorAll('.btn-cancel-task').forEach(button => {
        button.addEventListener('click', function() {
            const taskId = this.getAttribute('data-task-id');
            const projectId = this.getAttribute('data-project-id');
            if (confirm('确定要取消该任务吗？')) {
                cancelTask(taskId, this);
            }
        });
    });
}

// 取消任务
function cancelTask(taskId, buttonElement) {
    // 禁用按钮，显示取消中
    buttonElement.disabled = true;
    buttonElement.textContent = '取消中...';

    apiPost(`/api/tasks/${taskId}/cancel`, {}, false, true)
        .then(() => {
            // 3秒后刷新项目列表
            setTimeout(() => {
                loadProjects();
            }, 3000);
        })
        .catch(error => {
            console.error('取消任务失败:', error);
            // 恢复按钮状态
            buttonElement.disabled = false;
            buttonElement.textContent = '取消';
            // 错误已经由apiPost自动显示Toast
        });
}

// 删除项目
function deleteProject(projectId) {
    apiDelete(`/api/projects/${projectId}`, true, true)
        .then(() => {
            // 重新加载项目列表
            loadProjects();
        })
        .catch(error => {
            console.error('删除项目错误:', error);
            // 错误已经由apiDelete自动显示Toast
        });
}

// 创建新项目
function createNewProject() {
    // 使用当前日期作为默认项目名称
    const now = new Date();
    const defaultName = `项目_${now.getFullYear()}${String(now.getMonth() + 1).padStart(2, '0')}${String(now.getDate()).padStart(2, '0')}`;

    apiPost('/api/projects', { name: defaultName }, false, true)
        .then(result => {
            // 跳转到新创建的项目页面（从data中获取id）
            window.location.href = `/project/${result.data.id}`;
        })
        .catch(error => {
            console.error('创建项目失败:', error);
            // 错误已经由apiPost自动显示Toast
        });
}
