/**
 * 统一API请求封装
 * 处理标准化的API响应格式：{"code": 200, "msg": "成功", "data": {...}}
 * 自动处理错误并显示Toast提示
 */

// API响应码定义
const API_CODE = {
    SUCCESS: 200,
    BAD_REQUEST: 400,
    NOT_FOUND: 404,
    SERVER_ERROR: 500
};

/**
 * 统一的fetch请求封装
 * @param {string} url - 请求URL
 * @param {object} options - fetch选项
 * @param {boolean} showSuccessToast - 是否显示成功提示（默认false）
 * @param {boolean} showErrorToast - 是否显示错误提示（默认true）
 * @returns {Promise} - 返回Promise
 */
async function apiRequest(url, options = {}, showSuccessToast = false, showErrorToast = true) {
    try {
        const response = await fetch(url, {
            headers: {
                'Content-Type': 'application/json',
                ...options.headers
            },
            ...options
        });

        // 处理HTTP层面的错误（非200状态码）
        if (!response.ok) {
            // 尝试解析错误信息
            let errorMsg = `HTTP错误: ${response.status}`;
            try {
                const errorData = await response.json();
                errorMsg = errorData.msg || errorData.message || errorMsg;
            } catch (e) {
                // 解析失败，使用默认错误信息
            }

            if (showErrorToast) {
                createToast(errorMsg, { type: 'error' });
            }
            throw new Error(errorMsg);
        }

        // 解析JSON响应
        const result = await response.json();

        // 检查业务状态码
        if (result.code !== API_CODE.SUCCESS) {
            // 业务错误
            const errorMsg = result.msg || '操作失败';

            if (showErrorToast) {
                createToast(errorMsg, { type: 'error' });
            }

            // 抛出业务错误，附带完整的result对象
            const error = new Error(errorMsg);
            error.code = result.code;
            error.data = result.data;
            throw error;
        }

        // 成功
        if (showSuccessToast && result.msg) {
            createToast(result.msg, { type: 'success' });
        }

        return result;

    } catch (error) {
        // 网络错误或其他异常
        if (error.message.includes('Failed to fetch')) {
            const msg = '网络连接失败，请检查网络';
            if (showErrorToast) {
                createToast(msg, { type: 'error' });
            }
            throw new Error(msg);
        }

        // 重新抛出错误供调用者处理
        throw error;
    }
}

/**
 * GET请求
 */
async function apiGet(url, showSuccessToast = false, showErrorToast = true) {
    return apiRequest(url, { method: 'GET' }, showSuccessToast, showErrorToast);
}

/**
 * POST请求
 */
async function apiPost(url, data = null, showSuccessToast = false, showErrorToast = true) {
    const options = {
        method: 'POST'
    };

    if (data !== null) {
        options.body = JSON.stringify(data);
    }

    return apiRequest(url, options, showSuccessToast, showErrorToast);
}

/**
 * PUT请求
 */
async function apiPut(url, data = null, showSuccessToast = false, showErrorToast = true) {
    const options = {
        method: 'PUT'
    };

    if (data !== null) {
        options.body = JSON.stringify(data);
    }

    return apiRequest(url, options, showSuccessToast, showErrorToast);
}

/**
 * DELETE请求
 */
async function apiDelete(url, showSuccessToast = false, showErrorToast = true) {
    return apiRequest(url, { method: 'DELETE' }, showSuccessToast, showErrorToast);
}

/**
 * 文件上传请求（不设置Content-Type，让浏览器自动设置）
 */
async function apiUpload(url, formData, showSuccessToast = false, showErrorToast = true) {
    try {
        const response = await fetch(url, {
            method: 'POST',
            body: formData
            // 注意：不要设置Content-Type，让浏览器自动处理multipart/form-data边界
        });

        if (!response.ok) {
            let errorMsg = `HTTP错误: ${response.status}`;
            try {
                const errorData = await response.json();
                errorMsg = errorData.msg || errorData.message || errorMsg;
            } catch (e) {
                // 解析失败
            }

            if (showErrorToast) {
                createToast(errorMsg, { type: 'error' });
            }
            throw new Error(errorMsg);
        }

        const result = await response.json();

        if (result.code !== API_CODE.SUCCESS) {
            const errorMsg = result.msg || '上传失败';
            if (showErrorToast) {
                createToast(errorMsg, { type: 'error' });
            }

            const error = new Error(errorMsg);
            error.code = result.code;
            error.data = result.data;
            throw error;
        }

        if (showSuccessToast && result.msg) {
            createToast(result.msg, { type: 'success' });
        }

        return result;

    } catch (error) {
        if (error.message.includes('Failed to fetch')) {
            const msg = '网络连接失败，请检查网络';
            if (showErrorToast) {
                createToast(msg, { type: 'error' });
            }
            throw new Error(msg);
        }
        throw error;
    }
}

// 导出到全局
window.apiRequest = apiRequest;
window.apiGet = apiGet;
window.apiPost = apiPost;
window.apiPut = apiPut;
window.apiDelete = apiDelete;
window.apiUpload = apiUpload;
window.API_CODE = API_CODE;
