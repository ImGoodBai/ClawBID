import io
import os
import sys

import uvicorn

# 修复Windows+PyInstaller打包环境下的stdout/stderr编码问题
# 必须在最开始设置环境变量和编码
os.environ['PYTHONIOENCODING'] = 'utf-8'

if sys.platform == 'win32':
    # Windows下强制使用UTF-8
    if sys.stdout:
        try:
            sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        except:
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    if sys.stderr:
        try:
            sys.stderr.reconfigure(encoding='utf-8', errors='replace')
        except:
            sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

from fastapi import FastAPI, Request
from fastapi.openapi.utils import get_openapi
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.routing import APIRoute
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from config import config, get_resource_path, get_timeout_settings, get_upload_folder

from routes import app as api_app

# 应用版本和日期常量
APP_VERSION = "1.1.0-rc.1"
APP_DATE = "20261202"
_AGENT_OPENAPI_SCHEMA = None

# 创建应用
app = FastAPI(title="标书文档生成器", description="基于AI大模型的标书文档生成系统")

from local_security import LocalOnlyMiddleware
app.add_middleware(LocalOnlyMiddleware)

# 挂载API路由
app.mount("/api", api_app)

# 挂载静态文件
app.mount("/static", StaticFiles(directory=get_resource_path("static")), name="static")
app.mount("/assets", StaticFiles(directory=get_resource_path("site/landing/assets")), name="landing-assets")

# 设置模板
templates = Jinja2Templates(directory=get_resource_path("templates"))
landing_templates = Jinja2Templates(directory=get_resource_path("site/landing"))


def _is_local_client_mode(request: Request) -> bool:
    mode_override = (request.query_params.get("mode") or "").strip().lower()
    hostname = (request.url.hostname or "").strip().lower()
    local_mode = hostname in {"127.0.0.1", "localhost"}
    if mode_override == "client":
        return True
    if mode_override == "site":
        return False
    return local_mode


def _build_app_context(request: Request) -> dict:
    app_name = config.get('app', 'name', '标书文档生成器') or '标书文档生成器'
    app_author = config.get('app', 'author', '古德白') or '古德白'
    app_website = config.get('app', 'website', 'http://100agent.cn') or 'http://100agent.cn'
    app_download_url = config.get('app', 'download_url', app_website) or app_website
    app_contact_url = config.get('app', 'contact_url', app_website) or app_website
    app_demo_url = config.get('app', 'demo_url', '#product-flow') or '#product-flow'

    show_local_client_entry = _is_local_client_mode(request)

    return {
        "request": request,
        "app_name": app_name,
        "app_version": APP_VERSION,
        "app_date": APP_DATE,
        "app_author": app_author,
        "app_website": app_website,
        "app_download_url": app_download_url,
        "app_contact_url": app_contact_url,
        "app_demo_url": app_demo_url,
        "show_local_client_entry": show_local_client_entry,
    }

# 前端路由
@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    """返回首页"""
    if _is_local_client_mode(request):
        return templates.TemplateResponse(
            request=request,
            name="welcome.html",
            context=_build_app_context(request),
        )
    return landing_templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"request": request},
    )

@app.get("/projects", response_class=HTMLResponse)
async def projects_page(request: Request):
    """返回项目列表页"""
    app_name = config.get('app', 'name', '标书文档生成器') or '标书文档生成器'
    app_author = config.get('app', 'author', '古德白') or '古德白'
    app_website = config.get('app', 'website', 'http://100agent.cn') or 'http://100agent.cn'

    return templates.TemplateResponse(
        request=request,
        name="projects.html",
        context={
            "request": request,
            "app_name": app_name,
            "app_version": APP_VERSION,
            "app_date": APP_DATE,
            "app_author": app_author,
            "app_website": app_website,
        },
    )

@app.get("/project/{project_id}", response_class=HTMLResponse)
async def load_project(request: Request, project_id: int):
    """加载特定项目"""
    app_name = config.get('app', 'name', '标书文档生成器') or '标书文档生成器'
    app_author = config.get('app', 'author', '古德白') or '古德白'
    app_website = config.get('app', 'website', 'http://100agent.cn') or 'http://100agent.cn'
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "request": request,
            "project_id": project_id,
            "app_name": app_name,
            "app_version": APP_VERSION,
            "app_date": APP_DATE,
            "app_author": app_author,
            "app_website": app_website,
        },
    )

@app.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request):
    """返回设置中心页"""
    app_name = config.get('app', 'name', '标书文档生成器') or '标书文档生成器'
    app_author = config.get('app', 'author', '古德白') or '古德白'
    app_website = config.get('app', 'website', 'http://100agent.cn') or 'http://100agent.cn'
    return templates.TemplateResponse(
        request=request,
        name="settings.html",
        context={
            "request": request,
            "app_name": app_name,
            "app_version": APP_VERSION,
            "app_date": APP_DATE,
            "app_author": app_author,
            "app_website": app_website,
        },
    )
@app.get("/agent/skill.md", response_class=PlainTextResponse)
async def get_agent_skill():
    """公开 Agent Skill 文档。"""
    candidates = [
        Path(get_resource_path("skills/aibid-project-orchestrator/SKILL.md")),
        Path(__file__).resolve().parent / "skills" / "aibid-project-orchestrator" / "SKILL.md",
    ]
    for candidate in candidates:
        if candidate.exists():
            return PlainTextResponse(candidate.read_text(encoding="utf-8"), media_type="text/markdown")
    return PlainTextResponse("SKILL.md not found", status_code=404)


def _build_agent_openapi_schema():
    global _AGENT_OPENAPI_SCHEMA
    if _AGENT_OPENAPI_SCHEMA is not None:
        return _AGENT_OPENAPI_SCHEMA

    agent_routes = [
        route
        for route in api_app.routes
        if isinstance(route, APIRoute) and route.path.startswith("/v1")
    ]
    schema = get_openapi(
        title="aibid2 Agent API",
        version=APP_VERSION,
        description="Public OpenAPI contract for the aibid2 Agent API V1.",
        routes=agent_routes,
    )
    schema["servers"] = [{"url": "/api", "description": "Mounted API base path"}]
    components = schema.setdefault("components", {})
    security_schemes = components.setdefault("securitySchemes", {})
    security_schemes["BearerAuth"] = {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "AgentToken",
    }
    security_schemes["AgentTokenHeader"] = {
        "type": "apiKey",
        "in": "header",
        "name": "X-Agent-Token",
    }
    schema["security"] = [{"BearerAuth": []}, {"AgentTokenHeader": []}]
    schema["externalDocs"] = {
        "description": "Public workflow guidance",
        "url": "/agent/skill.md",
    }
    _AGENT_OPENAPI_SCHEMA = schema
    return schema


@app.get("/agent/openapi.json", response_class=JSONResponse)
async def get_agent_openapi():
    """公开 Agent API OpenAPI JSON。"""
    return JSONResponse(_build_agent_openapi_schema())

# 所有其他路径都返回主页（用于前端路由）
@app.get("/{full_path:path}", response_class=HTMLResponse)
async def catch_all(request: Request, full_path: str):
    """捕获所有路径，返回主页"""
    app_name = config.get('app', 'name', '标书文档生成器') or '标书文档生成器'
    app_author = config.get('app', 'author', '古德白') or '古德白'
    app_website = config.get('app', 'website', 'http://100agent.cn') or 'http://100agent.cn'
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "request": request,
            "app_name": app_name,
            "app_version": APP_VERSION,
            "app_date": APP_DATE,
            "app_author": app_author,
            "app_website": app_website,
        },
    )

# 启动应用
if __name__ == "__main__":
    # 确保上传目录存在
    os.makedirs(get_upload_folder(), exist_ok=True)

    # 获取超时配置
    timeout_settings = get_timeout_settings()
    reload_enabled = not getattr(sys, "frozen", False) and os.environ.get("AIBID_HOT_RELOAD", "1") != "0"
    app_target = "app:app" if reload_enabled else app

    server_port = int(os.environ.get("AIBID_SERVER_PORT", "8000"))

    # 启动服务器
    uvicorn.run(
        app_target,
        host="127.0.0.1",
        port=server_port,
        reload=reload_enabled,
        timeout_keep_alive=timeout_settings.get('uvicorn_keep_alive', 30),
        timeout_graceful_shutdown=timeout_settings.get('uvicorn_graceful_shutdown', 30)
    )
