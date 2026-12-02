"""
统一API响应工具类
提供标准化的接口返回格式：{"code": 200, "msg": "成功", "data": {...}}
"""

from fastapi.responses import JSONResponse
from typing import Any, Optional


class ApiResponse:
    """API响应工具类"""

    # 业务状态码定义
    CODE_SUCCESS = 200
    CODE_BAD_REQUEST = 400
    CODE_NOT_FOUND = 404
    CODE_SERVER_ERROR = 500

    @staticmethod
    def success(
        data: Any = None,
        msg: str = "操作成功",
        code: int = CODE_SUCCESS,
        http_status: int = 200,
    ) -> JSONResponse:
        """
        成功响应

        Args:
            data: 返回的数据
            msg: 提示信息
            code: 业务状态码

        Returns:
            JSONResponse
        """
        response_data = {
            "code": code,
            "msg": msg,
            "success": code == ApiResponse.CODE_SUCCESS,
        }

        if data is not None:
            response_data["data"] = data
            if isinstance(data, dict):
                for key, value in data.items():
                    response_data.setdefault(key, value)

        return JSONResponse(content=response_data, status_code=http_status)

    @staticmethod
    def error(msg: str = "操作失败", code: int = CODE_SERVER_ERROR, data: Any = None) -> JSONResponse:
        """
        错误响应

        Args:
            msg: 错误信息
            code: 业务状态码
            data: 附加数据

        Returns:
            JSONResponse
        """
        response_data = {
            "code": code,
            "msg": msg,
            "success": False,
        }

        if data is not None:
            response_data["data"] = data

        http_status = code if code in {400, 404, 500} else 400

        return JSONResponse(content=response_data, status_code=http_status)

    @staticmethod
    def not_found(msg: str = "资源不存在", data: Any = None) -> JSONResponse:
        """404 资源不存在"""
        return ApiResponse.error(msg=msg, code=ApiResponse.CODE_NOT_FOUND, data=data)

    @staticmethod
    def bad_request(msg: str = "请求参数错误", data: Any = None) -> JSONResponse:
        """400 参数错误"""
        return ApiResponse.error(msg=msg, code=ApiResponse.CODE_BAD_REQUEST, data=data)

    @staticmethod
    def server_error(msg: str = "服务器内部错误", data: Any = None) -> JSONResponse:
        """500 服务器错误"""
        return ApiResponse.error(msg=msg, code=ApiResponse.CODE_SERVER_ERROR, data=data)
