from fastapi import FastAPI, File, UploadFile, Form, BackgroundTasks, HTTPException, Request, Body
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional, List, Dict, Any, Union
import os
import copy
from pathlib import Path
import json
import sys
import uuid
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
import secrets
from datetime import datetime
from fastapi.templating import Jinja2Templates

import database
from ai_service import AIService
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)
from agent_api import _extract_document_text, ensure_agent_v1_schema, get_scoring_responses, put_scoring_response
from agent_api import router as agent_v1_router
import document_processor
from config import config, get_resource_path, get_upload_folder, get_task_settings, ensure_agent_token
from utils.response import ApiResponse

# 常量定义
UUID_LENGTH = 8  # UUID长度
SORT_PATH_PAD = 3  # sort_path补齐位数
TITLE_MIN_LENGTH = 1  # 章节标题最小长度
TITLE_MAX_LENGTH = 200  # 章节标题最大长度

# 初始化数据库
database.init_db()
database.upgrade_db()
ensure_agent_v1_schema()

# 创建应用
app = FastAPI(title="标书文档生成器API", description="基于AI大模型的标书文档生成系统")
app.add_api_route("/projects/{project_id}/scoring-responses", get_scoring_responses, methods=["GET"])
app.add_api_route("/projects/{project_id}/scoring-responses/{item_id}", put_scoring_response, methods=["PUT"])

# Local UI is same-origin; Agent clients use bearer authentication, not CORS.
from local_security import LocalOnlyMiddleware
app.add_middleware(LocalOnlyMiddleware)

# 获取上传文件夹路径
UPLOAD_FOLDER = get_upload_folder()

# 创建AI服务实例
ai_service = AIService()


def _get_agent_token() -> str:
    return ensure_agent_token()


def _is_agent_request_authorized(request: Request) -> bool:
    expected_token = _get_agent_token()
    provided_token = request.headers.get("x-agent-token", "").strip()
    if not provided_token:
        authorization = request.headers.get("authorization", "").strip()
        if authorization.lower().startswith("bearer "):
            provided_token = authorization[7:].strip()
    return bool(provided_token) and provided_token == expected_token


@app.middleware("http")
async def enforce_agent_token(request: Request, call_next):
    if request.method == "OPTIONS":
        return await call_next(request)

    if request.url.path.startswith("/v1") or request.url.path.startswith("/api/v1"):
        if not _is_agent_request_authorized(request):
            return JSONResponse(
                status_code=401,
                content={
                    "error_code": "agent_token_invalid",
                    "message": "缺少有效的 Agent Token。",
                },
            )

    return await call_next(request)

# 模型定义
class ProjectCreate(BaseModel):
    name: str = ""

class ProjectUpdate(BaseModel):
    status: str

class SpecificationsSave(BaseModel):
    technical: str
    scoring: str

class OutlineGenerate(BaseModel):
    max_level: int = 3
    template: str = "标准投标书模板"

class OutlineUpdate(BaseModel):
    outline: List[Dict[str, Any]]

class SectionGenerateOptions(BaseModel):
    chart_level: str = "少"  # 可选值：无、少、中等、多
    image_level: str = "无"  # 可选值：无、少、中等、多
    table_level: str = "中等"  # 可选值：无、少、中等、多
    word_count: int = 2000

class SectionGenerate(BaseModel):
    section_id: str
    options: SectionGenerateOptions

class DocumentGenerateOptions(BaseModel):
    chart_level: str = "少"  # 可选值：无、少、中等、多
    image_level: str = "无"  # 可选值：无、少、中等、多
    table_level: str = "中等"  # 可选值：无、少、中等、多
    word_count_per_section: int = 2000

class DocumentGenerate(BaseModel):
    options: DocumentGenerateOptions

class OpenAISettingsRequest(BaseModel):
    """OpenAI设置请求模型"""
    provider: str
    api_key: str
    api_base: str
    model: str
    temperature: float = 0.7
    max_tokens: int = 2000

class OutlineTemplate(BaseModel):
    name: str
    template: str

# 新增：章节操作相关的数据模型
class SectionCreate(BaseModel):
    """创建新章节的请求模型"""
    parent_id: Optional[str] = None  # 父节点UUID，如果为None则为一级节点
    title: str
    writing_guide: Optional[str] = ""

class SectionUpdate(BaseModel):
    """更新章节的请求模型"""
    title: Optional[str] = None
    writing_guide: Optional[str] = None
    content: Optional[str] = None

# 辅助函数
def get_upload_path(filename):
    """获取上传文件的保存路径"""
    return os.path.join(UPLOAD_FOLDER, filename)

# 后台任务
def _task_response(task_id, reused=False):
    return {"task_id": task_id, "reused": reused}

def _active_or_new_task(project_id, task_type):
    active_task = database.get_active_task(project_id, task_type)
    if active_task:
        return active_task["id"], True
    task_id = f"task_{uuid.uuid4()}"
    database.save_task(task_id, project_id, task_type, "queued", 0)
    return task_id, False

def _set_task_stage(task_id, progress, message):
    database.update_task(task_id, "running", progress, {"message": message})


def _extract_project_specifications(project_id, status_callback=None):
    project = database.get_project(project_id)
    if not project:
        raise ValueError("Project not found")

    project_type = project.get("type", "normal")
    if project_type == "mock":
        specs = AIService().extract_specifications(
            "",
            project_id=project_id,
            project_type=project_type,
            status_callback=status_callback,
        )
    else:
        documents = database.get_project_documents(project_id)
        if not documents:
            raise ValueError("No project document found")

        if callable(status_callback):
            status_callback("正在读取招标文件内容")
        document_content, _ = _extract_document_text(project_id, documents[0])

        if callable(status_callback):
            status_callback("正在调用大模型提取技术指标和评分标准")
        specs = AIService().extract_specifications(
            document_content,
            project_id=project_id,
            project_type=project_type,
            status_callback=status_callback,
        )

    database.save_specification(project_id, "technical", specs.get("technical", ""))
    database.save_specification(project_id, "scoring", specs.get("scoring", ""))
    database.update_project(project_id)
    return {
        "technical": specs.get("technical", ""),
        "scoring": specs.get("scoring", "")
    }

def _generate_project_outline(project_id, max_level, template, status_callback=None):
    project = database.get_project(project_id)
    if not project:
        raise ValueError("Project not found")

    specs = database.get_specifications(project_id)
    if not specs:
        raise ValueError("Specifications not found")

    if callable(status_callback):
        status_callback("正在调用大模型生成大纲")
    outline_content = AIService().generate_outline(
        technical_specs=specs.get("technical", ""),
        scoring_criteria=specs.get("scoring", ""),
        max_level=max_level,
        template=template,
        project_id=project_id,
        project_type=project.get("type", "normal"),
        status_callback=status_callback,
    )
    outline_json = json.loads(outline_content)

    outline_items = []
    if "outline" in outline_json and isinstance(outline_json["outline"], list):
        outline_items = fix_outline_depth(outline_json["outline"])
        outline_json["outline"] = outline_items
    elif "大纲" in outline_json and isinstance(outline_json["大纲"], list):
        outline_items = fix_outline_depth(outline_json["大纲"])
        outline_json["大纲"] = outline_items

    is_valid, error_msg = validate_outline_depth(outline_items)
    if not is_valid:
        print(f"Outline depth warning after fix: {error_msg}")

    if "outline" in outline_json and isinstance(outline_json["outline"], list):
        if callable(status_callback):
            status_callback("正在校验并整理大纲结构")
        outline_json["outline"] = calculate_section_ids(outline_json["outline"])
        outline_content = json.dumps(outline_json, ensure_ascii=False)

    if callable(status_callback):
        status_callback("正在保存大纲和章节目录")
    database.save_outline(project_id, outline_content, max_level, template)
    outline_json = json.loads(outline_content)

    def create_sections(outline_items, project_id):
        for item in outline_items:
            database.save_section(
                project_id=project_id,
                section_id=item.get("id", ""),
                title=item.get("title", ""),
                writing_guide=item.get("writing_guide", ""),
                display_id=item.get("display_id", ""),
                sort_path=item.get("sort_path", "")
            )
            children = item.get("children", [])
            if children:
                create_sections(children, project_id)

    create_sections(outline_json.get("outline", []), project_id)
    database.update_project(project_id)
    return {"outline": outline_content}

def extract_document_task(task_id, project_id):
    try:
        _set_task_stage(task_id, 10, "正在准备提取资料")
        specs = _extract_project_specifications(
            project_id,
            status_callback=lambda message: _set_task_stage(task_id, 45, message),
        )
        database.update_task(task_id, "completed", 100, specs)
    except Exception as e:
        print(f"Extract specifications task failed: {str(e)}")
        database.update_task(task_id, "failed", 0, str(e))

def generate_outline_task(task_id, project_id, max_level, template):
    try:
        _set_task_stage(task_id, 10, "正在准备大纲生成")
        result = _generate_project_outline(
            project_id,
            max_level,
            template,
            status_callback=lambda message: _set_task_stage(task_id, 55, message),
        )
        database.update_task(task_id, "completed", 100, result)
    except Exception as e:
        print(f"Outline generation task failed: {str(e)}")
        database.update_task(task_id, "failed", 0, str(e))

def generate_section_task(task_id, project_id, section_id, options):
    """生成章节内容的后台任务"""
    try:
        # 更新任务状态
        database.save_task(task_id, project_id, "section_generation", "running", 5)
        
        # 获取项目信息
        project = database.get_project(project_id)
        if not project:
            database.update_task(task_id, "failed", 0, "项目不存在")
            return
        
        # 获取项目类型
        project_type = project.get("type", "normal")
        print(f"####### 生成章节 {section_id}，项目ID: {project_id}，project_type: {project_type}")
        
        # 获取章节信息
        section = database.get_section(project_id, section_id)
        if not section:
            database.update_task(task_id, "failed", 0, "章节不存在")
            return
        
        # 获取技术指标和评分标准
        specs = database.get_specifications(project_id)
        technical_specs = specs.get("technical", "")
        scoring_criteria = specs.get("scoring", "")
        
        # 获取大纲信息
        outline = database.get_outline(project_id)
        if not outline:
            database.update_task(task_id, "failed", 0, "大纲不存在")
            return
        
        # 解析大纲
        outline_content = json.loads(outline['content'])
        
        # 递归查找章节
        def find_section(items, target_id):
            for item in items:
                if (item.get("id") or item.get("section_id")) == target_id:
                    return item
                children = item.get("children", [])
                if children:
                    result = find_section(children, target_id)
                    if result:
                        return result
            return None
        
        section_info = find_section(outline_content.get("outline", []), section_id)
        if section_info:
            writing_guide = section_info.get("writing_guide", "")
        else:
            writing_guide = ""
        
        # 生成章节内容
        database.update_task(task_id, "running", 50)
        ai_service = AIService()

        try:
            content = ai_service.generate_section(
                section_id=section_id,
                section_title=section['title'],
                writing_guide=writing_guide,
                technical_specs=technical_specs,
                scoring_criteria=scoring_criteria,
                word_count=options.word_count,
                chart_level=options.chart_level,
                image_level=options.image_level,
                table_level=options.table_level,
                project_id=project_id,
                project_type=project_type
            )
        except ValueError as e:
            # API密钥未配置的友好提示
            database.update_task(task_id, "failed", 0, str(e))
            return
        
        # 计算字数
        word_count = len(content)
        
        # 保存章节内容
        database.save_section(
            project_id=project_id,
            section_id=section_id,
            title=section['title'],
            content=content,
            word_count=word_count,
            status="completed",
            writing_guide=writing_guide
        )
        
        # 更新项目状态
        database.update_project(project_id)
        
        # 完成任务
        database.update_task(task_id, "completed", 100, {"content": content, "word_count": word_count})
        
    except Exception as e:
        print(f"生成章节内容出错: {str(e)}")
        database.update_task(task_id, "failed", 0, str(e))

def generate_single_section(task_id, project_id, section, options, technical_specs, scoring_criteria, project_type, total_sections, section_index):
    """生成单个章节的内容（用于并发执行）"""
    try:
        # 检查任务是否被取消
        task = database.get_task(task_id)
        if task and task.get("cancelled") == 1:
            pass  # Do not log document content.
            return None

        section_id = section["section_id"]
        title = section["title"]
        writing_guide = section["writing_guide"]
        has_children = section.get("has_children", False)

        # 根据节点类型确定字数：骨干节点400字，叶子节点使用配置
        section_word_count = 400 if has_children else options.word_count_per_section
        node_type = "骨干节点" if has_children else "叶子节点"

        # 调试信息：开始生成章节
        pass  # Do not log document content.

        # 检查章节是否已生成
        existing_section = database.get_section(project_id, section_id)
        if existing_section and existing_section.get("content"):
            try:
                ai_service._validate_section_response(existing_section["content"])
                pass  # Do not log document content.
                return {
                    "section_id": section_id,
                    "skipped": True
                }
            except ValueError:
                pass  # Do not log document content.

        # 生成章节内容
        try:
            content = ai_service.generate_section(
                section_id=section_id,
                section_title=title,
                writing_guide=writing_guide,
                technical_specs=technical_specs,
                scoring_criteria=scoring_criteria,
                word_count=section_word_count,
                chart_level=options.chart_level,
                image_level=options.image_level,
                table_level=options.table_level,
                project_id=project_id,
                project_type=project_type
            )
        except ValueError as e:
            # API密钥未配置的友好提示
            return {
                "section_id": section_id,
                "error": str(e)
            }

        # 调试信息：章节内容长度
        content_preview = content[:50] + "..." if len(content) > 50 else content
        pass  # Do not log document content.

        # 计算字数
        word_count = len(content)

        # 保存章节内容
        database.save_section(
            project_id=project_id,
            section_id=section_id,
            title=title,
            content=content,
            word_count=word_count,
            status="completed",
            writing_guide=writing_guide
        )

        return {
            "section_id": section_id,
            "success": True,
            "word_count": word_count
        }
    except Exception as e:
        error_msg = str(e)[:50] + "..." if len(str(e)) > 50 else str(e)
        pass  # Do not log document content.
        return {
            "section_id": section["section_id"],
            "error": str(e)
        }

def generate_document_task(task_id, project_id, options):
    """生成完整文档的后台任务（支持并发）"""
    try:
        # 调试信息：记录任务开始和参数
        pass  # Do not log document content.
        pass  # Do not log document content.
        
        # 更新任务状态
        database.save_task(task_id, project_id, "document_generation", "running", 5)
        
        # 获取项目信息，获取项目类型
        project = database.get_project(project_id)
        if not project:
            pass  # Do not log document content.
            database.update_task(task_id, "failed", 0, "项目不存在")
            return
            
        # 获取项目类型
        project_type = project.get("type", "normal")
        pass  # Do not log document content.
        
        # 获取大纲信息
        outline = database.get_outline(project_id)
        if not outline:
            pass  # Do not log document content.
            database.update_task(task_id, "failed", 0, "大纲不存在")
            return
        
        # 解析大纲
        #print(f"[调试] 大纲内容: {outline['content'][:200]}...")
        outline_content = json.loads(outline['content'])
        
        # 获取所有章节
        all_sections = []
        
        # 处理大纲项，确保节点有ID
        def process_outline_items(items, parent_prefix=""):
            result = []
            for i, item in enumerate(items):
                # 创建新项处理
                new_item = item.copy()
                
                # 生成当前节点ID
                current_id = f"{parent_prefix}{i+1}" if parent_prefix else f"{i+1}"
                
                # 处理中文键名或新格式
                if "标题" in new_item:
                    new_item["title"] = new_item.pop("标题", "")
                if "撰写要求" in new_item:
                    new_item["writing_guide"] = new_item.pop("撰写要求", "")
                if "层级" in new_item:
                    new_item["depth"] = new_item.pop("层级", 1)
                
                # 添加ID
                new_item["id"] = current_id
                
                # 处理子节点
                children = None
                if "子节点" in new_item:
                    children = new_item.pop("子节点")
                    next_parent_id = f"{current_id}."
                    new_item["children"] = process_outline_items(children, next_parent_id)
                elif "children" in new_item and new_item["children"]:
                    next_parent_id = f"{current_id}."
                    new_item["children"] = process_outline_items(new_item["children"], next_parent_id)
                
                result.append(new_item)
            return result
        
        # 递归获取所有章节
        def collect_sections(items, sections):
            for item in items:
                section_id = item.get("id") or item.get("section_id")
                title = item.get("title")
                children = item.get("children", [])
                has_children = len(children) > 0
                
                # 调试信息：记录章节结构
                node_type = "骨干节点" if has_children else "叶子节点"
                pass  # Do not log document content.
                
                # 收集所有节点（骨干节点 + 叶子节点）
                sections.append({
                    "section_id": section_id,
                    "title": title,
                    "writing_guide": item.get("writing_guide", ""),
                    "has_children": has_children
                })
                
                # 递归处理子节点
                if has_children:
                    collect_sections(children, sections)
        
        # 调试信息：检查大纲结构
        #print(f"[调试] 大纲结构: {json.dumps(outline_content, ensure_ascii=False)[:500]}...")
        
        # 尝试适配不同的大纲结构
        outline_items = []
        if "outline" in outline_content and isinstance(outline_content["outline"], list):
            outline_items = outline_content["outline"]
            
            # 确保每个节点都有ID
            if any("id" not in item for item in outline_items):
                outline_items = process_outline_items(outline_items)
                # 更新大纲内容
                outline_content["outline"] = outline_items
        elif "大纲" in outline_content and isinstance(outline_content["大纲"], list):
            outline_items = outline_content["大纲"]
            
            # 转换中文键为英文键并添加ID
            outline_items = process_outline_items(outline_items)
            
            # 更新大纲内容
            outline_content["outline"] = outline_items
            
        collect_sections(outline_items, all_sections)
        
        # 调试信息：收集到的章节
        pass  # Do not log document content.
        for section in all_sections[:3]:  # 只打印前3个章节
            pass  # Do not log document content.
        
        # 获取技术指标和评分标准
        specs = database.get_specifications(project_id)
        technical_specs = specs.get("technical", "")
        scoring_criteria = specs.get("scoring", "")
        
        # 调试信息：技术指标和评分标准
        tech_preview = technical_specs[:50] + "..." if len(technical_specs) > 50 else technical_specs
        score_preview = scoring_criteria[:50] + "..." if len(scoring_criteria) > 50 else scoring_criteria
        #print(f"[调试] 技术指标长度: {len(technical_specs)}, 预览: {tech_preview}")
        #print(f"[调试] 评分标准长度: {len(scoring_criteria)}, 预览: {score_preview}")
        
        # 计算每个章节的进度比例
        total_sections = len(all_sections)
        progress_per_section = 90 / total_sections if total_sections > 0 else 0
        
        # 调试信息：章节数量和进度比例
        pass  # Do not log document content.

        # 获取并发数配置
        task_settings = get_task_settings()
        max_workers = task_settings.get('concurrent_generation', 3)
        pass  # Do not log document content.

        # 线程安全的进度计数器
        completed_count = [0]  # 使用列表以便在闭包中修改
        progress_lock = threading.Lock()

        def update_progress():
            """线程安全地更新进度"""
            with progress_lock:
                completed_count[0] += 1
                current_progress = 5 + int((completed_count[0] / total_sections) * 90)
                database.update_task(task_id, "running", current_progress)
                pass  # Do not log document content.

        # 使用ThreadPoolExecutor并发生成章节
        failed_sections = []
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            # 提交所有任务
            future_to_section = {}
            for i, section in enumerate(all_sections):
                future = executor.submit(
                    generate_single_section,
                    task_id, project_id, section, options,
                    technical_specs, scoring_criteria, project_type,
                    total_sections, i
                )
                future_to_section[future] = section

            # 等待任务完成
            for future in as_completed(future_to_section):
                section = future_to_section[future]
                try:
                    result = future.result()
                    if result is None:
                        # 任务被取消
                        pass  # Do not log document content.
                        executor.shutdown(wait=False)
                        database.update_task(task_id, "cancelled", completed_count[0] * 100 // total_sections)
                        return
                    elif result.get("skipped"):
                        pass  # Do not log document content.
                    elif result.get("success"):
                        pass  # Do not log document content.
                    elif result.get("error"):
                        pass  # Do not log document content.
                        failed_sections.append(result)

                    # 更新进度
                    update_progress()
                except Exception as e:
                    pass  # Do not log document content.
                    failed_sections.append({"section_id": section["section_id"], "error": str(e)})
                    update_progress()

        if failed_sections:
            failed_ids = ", ".join(item["section_id"] for item in failed_sections)
            raise ValueError(f"以下章节生成失败，未合并文档: {failed_ids}")
        
        # 合并所有章节内容
        database.update_task(task_id, "running", 95)
        
        # 获取大纲和所有章节内容
        outline = database.get_outline(project_id)
        outline_content = json.loads(outline["content"])
        outline_items = outline_content.get("outline", [])
        
        # 获取所有章节内容，建立ID到内容的映射
        sections = database.get_sections(project_id)
        section_map = {s["section_id"]: s for s in sections}
        
        # 调试信息：获取到的章节数量
        pass  # Do not log document content.
        
        # 递归合并内容
        full_content = ""
        total_word_count = 0
        
        def merge_outline_content(items, level=1):
            nonlocal full_content, total_word_count
            for item in items:
                section_id = item.get("id") or item.get("section_id")
                title = item.get("title")
                children = item.get("children", [])
                
                # 获取章节内容
                section = section_map.get(section_id)
                if section and section.get("content"):
                    # 添加标题
                    heading_prefix = "#" * level
                    full_content += f"{heading_prefix} {title}\n\n"
                    # 添加内容
                    full_content += section["content"] + "\n\n"
                    total_word_count += section.get("word_count", 0)
                
                # 递归处理子章节
                if children:
                    merge_outline_content(children, level + 1)
        
        merge_outline_content(outline_items)
        
        # 调试信息：最终文档信息
        full_content_preview = full_content[:50] + "..." if len(full_content) > 50 else full_content
        pass  # Do not log document content.
        
        # 保存最终文档
        database.save_final_document(
            project_id=project_id,
            content=full_content,
            word_count=total_word_count
        )
        
        # 更新项目状态
        database.update_project(project_id, status="completed")
        
        # 完成任务
        database.update_task(task_id, "completed", 100, {"word_count": total_word_count})
        
        # 调试信息：任务完成
        pass  # Do not log document content.
        
    except Exception as e:
        error_msg = str(e)[:50] + "..." if len(str(e)) > 50 else str(e)
        pass  # Do not log document content.
        import traceback
        pass  # Do not log document content.
        database.update_task(task_id, "failed", 0, str(e))


def _compiled_outline_headings(project_id):
    outline = database.get_outline(project_id)
    if not outline:
        return {}
    headings = {}
    content = json.loads(outline["content"])

    def collect(nodes, depth):
        for node in nodes:
            code = node.get("section_code") or node.get("display_id") or ""
            title = node.get("title") or ""
            if code and title:
                headings[min(depth, 6), f"{code} {title}"] = title
            collect(node.get("children") or [], depth + 1)

    collect(content.get("outline", []) if isinstance(content, dict) else content, 1)
    return headings


def export_word_task(task_id, project_id, format_config):
    """后台生成 Word 文件，避免图表渲染阻塞导出请求。"""
    output_path = None
    try:
        database.save_task(task_id, project_id, "word_export", "running", 5)
        document = database.get_final_document(project_id)
        if not document:
            raise ValueError("文档不存在，请先生成完整文档")

        filename = f"标书文档_{project_id}_{uuid.uuid4().hex}.docx"
        output_path = os.path.join(UPLOAD_FOLDER, filename)
        os.makedirs(UPLOAD_FOLDER, exist_ok=True)
        database.update_task(task_id, progress=10)

        success = document_processor.markdown_to_word_formatted(
            document["content"], output_path, format_config or {},
            outline_headings=_compiled_outline_headings(project_id),
        )
        if not success or not os.path.isfile(output_path):
            raise RuntimeError("转换Word文档失败")

        database.update_task(
            task_id,
            status="completed",
            progress=100,
            result={"filename": filename, "path": output_path},
        )
    except Exception as e:
        print(f"异步Word导出失败: {str(e)}")
        database.update_task(task_id, "failed", 0, str(e))

# API路由
@app.get("/")
async def root():
    """API根路径"""
    return {"message": "标书文档生成器API服务正在运行"}

# 项目管理
@app.get("/projects")
async def get_projects():
    """获取所有项目列表"""
    try:
        projects = database.get_projects()
        return ApiResponse.success(data={"projects": projects}, msg="获取项目列表成功")
    except Exception as e:
        print(f"获取项目列表失败: {str(e)}")
        return ApiResponse.server_error(msg=f"获取项目列表失败: {str(e)}")

@app.post("/projects", status_code=201)
async def create_project(project: ProjectCreate):
    """创建新项目"""
    try:
        project_id = database.create_project(project.name)
        new_project = database.get_project(project_id)
        if not new_project:
            return ApiResponse.server_error(msg="创建项目失败")
        payload = {
            **new_project,
            "code": ApiResponse.CODE_SUCCESS,
            "msg": "项目创建成功",
            "success": True,
            "data": new_project,
        }
        return JSONResponse(content=payload, status_code=201)
    except Exception as e:
        print(f"创建项目失败: {str(e)}")
        return ApiResponse.server_error(msg=f"创建项目失败: {str(e)}")

@app.get("/projects/{project_id}")
async def get_project(project_id: int):
    """获取特定项目详情"""
    try:
        project = database.get_project(project_id)
        if not project:
            return ApiResponse.not_found(msg="项目不存在")

        # 获取项目相关信息
        documents = database.get_project_documents(project_id)
        specifications = database.get_specifications(project_id)
        outline = database.get_outline(project_id)

        # 构建响应
        response = dict(project)
        response["documents"] = [
            {key: value for key, value in document.items() if key != "docx_blocks"}
            for document in documents
        ]
        response["specifications"] = specifications
        response["outline"] = outline

        return ApiResponse.success(data=response, msg="获取项目详情成功")
    except Exception as e:
        print(f"获取项目详情失败: {str(e)}")
        return ApiResponse.server_error(msg=f"获取项目详情失败: {str(e)}")

@app.put("/projects/{project_id}")
async def update_project(project_id: int, project: ProjectUpdate):
    """更新项目状态"""
    try:
        success = database.update_project(project_id, project.status)
        if not success:
            return ApiResponse.not_found(msg="项目不存在")
        return ApiResponse.success(msg="项目状态已更新")
    except Exception as e:
        print(f"更新项目状态失败: {str(e)}")
        return ApiResponse.server_error(msg=f"更新项目状态失败: {str(e)}")

# 文档上传与提取
@app.post("/projects/{project_id}/documents", status_code=201)
async def upload_document(project_id: int, file: UploadFile = File(...)):
    """上传招标文档"""
    try:
        # 检查项目是否存在
        project = database.get_project(project_id)
        if not project:
            return ApiResponse.not_found(msg="项目不存在")

        # 检查文件类型
        if not document_processor.is_allowed_file(file.filename):
            return ApiResponse.bad_request(msg="不支持的文件类型")

        # 保存文件
        file_path = document_processor.save_uploaded_file(file, UPLOAD_FOLDER)
        file_type = document_processor.get_file_extension(file.filename)

        # 保存文档信息到数据库
        document_id = database.save_document(project_id, file.filename, file_path, file_type)

        return ApiResponse.success(
            data={
                "id": document_id,
                "filename": file.filename,
                "file_type": file_type,
                "created_at": datetime.now().isoformat()
            },
            msg="文档上传成功",
            http_status=201,
        )
    except (ValueError, HTTPException) as e:
        return ApiResponse.bad_request(msg=str(e.detail if isinstance(e, HTTPException) else e))
    except Exception as e:
        print(f"上传文档失败: {str(e)}")
        return ApiResponse.server_error(msg=f"上传文档失败: {str(e)}")

@app.post("/projects/{project_id}/documents/extract")
async def extract_document(project_id: int, background_tasks: BackgroundTasks):
    """从上传的文档中提取技术指标和评分标准"""
    try:
        project = database.get_project(project_id)
        if not project:
            return ApiResponse.not_found(msg="项目不存在")

        project_type = project.get("type", "normal")
        if project_type != "mock" and not database.get_project_documents(project_id):
            return ApiResponse.not_found(msg="未找到项目文档")

        task_id, reused = _active_or_new_task(project_id, "specification_extraction")
        if not reused:
            background_tasks.add_task(extract_document_task, task_id, project_id)
        return ApiResponse.success(
            data=_task_response(task_id, reused),
            msg="文档提取任务已启动"
        )
    except Exception as e:
        print(f"提取文档规格出错: {str(e)}")
        return ApiResponse.server_error(msg=f"提取文档规格出错: {str(e)}")

# 技术指标和评分标准
@app.get("/projects/{project_id}/specifications")
async def get_specifications(project_id: int):
    """获取项目的技术指标和评分标准"""
    try:
        # 检查项目是否存在
        project = database.get_project(project_id)
        if not project:
            return ApiResponse.not_found(msg="项目不存在")

        # 获取规格
        specs = database.get_specifications(project_id)

        return ApiResponse.success(data=specs, msg="获取规格成功")
    except Exception as e:
        print(f"获取规格失败: {str(e)}")
        return ApiResponse.server_error(msg=f"获取规格失败: {str(e)}")

@app.post("/projects/{project_id}/specifications")
async def save_specifications(project_id: int, specs: SpecificationsSave):
    """保存技术指标和评分标准"""
    try:
        # 检查项目是否存在
        project = database.get_project(project_id)
        if not project:
            return ApiResponse.not_found(msg="项目不存在")

        # 保存规格
        database.save_specification(project_id, "technical", specs.technical)
        database.save_specification(project_id, "scoring", specs.scoring)

        return ApiResponse.success(msg="规格信息保存成功")
    except Exception as e:
        print(f"保存规格失败: {str(e)}")
        return ApiResponse.server_error(msg=f"保存规格失败: {str(e)}")

# 大纲生成
@app.post("/projects/{project_id}/outline/generate")
async def generate_outline(project_id: int, params: OutlineGenerate, background_tasks: BackgroundTasks):
    """启动异步大纲生成任务"""
    try:
        project = database.get_project(project_id)
        if not project:
            return ApiResponse.not_found(msg="项目不存在")

        if not database.get_specifications(project_id):
            return ApiResponse.not_found(msg="请先提取资料后再生成大纲")

        task_id, reused = _active_or_new_task(project_id, "outline_generation")
        if not reused:
            background_tasks.add_task(
                generate_outline_task,
                task_id,
                project_id,
                params.max_level,
                params.template,
            )
        return ApiResponse.success(
            data=_task_response(task_id, reused),
            msg="大纲生成任务已启动",
        )
    except Exception as e:
        print(f"启动大纲生成任务失败: {str(e)}")
        return ApiResponse.server_error(msg=f"启动大纲生成任务失败: {str(e)}")

@app.get("/projects/{project_id}/outline")
async def get_outline(project_id: int):
    """获取已生成的大纲"""
    try:
        # 检查项目是否存在
        project = database.get_project(project_id)
        if not project:
            return ApiResponse.not_found(msg="项目不存在")

        # 获取大纲
        outline = database.get_outline(project_id)
        if not outline:
            return ApiResponse.not_found(msg="大纲不存在")

        # 尝试解析大纲JSON
        try:
            outline_content = json.loads(outline['content'])
            data = {
                "outline": outline_content,
                "max_level": outline["max_level"],
                "template": outline["template"]
            }
        except json.JSONDecodeError:
            # 如果解析失败，返回原始文本
            data = {
                "outline": outline["content"],
                "max_level": outline["max_level"],
                "template": outline["template"]
            }

        return ApiResponse.success(data=data, msg="获取大纲成功")
    except Exception as e:
        print(f"获取大纲失败: {str(e)}")
        return ApiResponse.server_error(msg=f"获取大纲失败: {str(e)}")

@app.put("/projects/{project_id}/outline")
async def update_outline(project_id: int, outline_data: OutlineUpdate):
    """更新大纲内容"""
    try:
        # 检查项目是否存在
        project = database.get_project(project_id)
        if not project:
            return ApiResponse.not_found(msg="项目不存在")

        # 获取现有大纲
        existing_outline = database.get_outline(project_id)
        if not existing_outline:
            return ApiResponse.not_found(msg="大纲不存在")

        # 修复大纲深度
        fixed_outline = fix_outline_depth(outline_data.outline)

        # 更新大纲
        outline_json = json.dumps(fixed_outline, ensure_ascii=False)
        database.save_outline(
            project_id=project_id,
            content=outline_json,
            max_level=existing_outline["max_level"],
            template=existing_outline["template"]
        )

        return ApiResponse.success(msg="大纲更新成功")
    except Exception as e:
        print(f"更新大纲失败: {str(e)}")
        return ApiResponse.server_error(msg=f"更新大纲失败: {str(e)}")

# 文档生成
@app.post("/projects/{project_id}/sections/generate")
async def generate_section(project_id: int, params: SectionGenerate, background_tasks: BackgroundTasks):
    """生成特定章节内容"""
    try:
        # 检查项目是否存在
        project = database.get_project(project_id)
        if not project:
            return ApiResponse.not_found(msg="项目不存在")

        # 检查章节是否存在
        section = database.get_section(project_id, params.section_id)
        if not section:
            return ApiResponse.not_found(msg="章节不存在")

        # 更新章节状态
        database.save_section(
            project_id=project_id,
            section_id=params.section_id,
            title=section["title"],
            status="generating",
            writing_guide=section.get("writing_guide", "")
        )

        # 创建任务ID
        task_id = f"task_{uuid.uuid4()}"

        # 启动后台任务
        background_tasks.add_task(
            generate_section_task,
            task_id,
            project_id,
            params.section_id,
            params.options
        )

        return ApiResponse.success(data={"task_id": task_id}, msg="章节生成任务已开始")
    except Exception as e:
        print(f"启动章节生成任务失败: {str(e)}")
        return ApiResponse.server_error(msg=f"启动章节生成任务失败: {str(e)}")

@app.post("/projects/{project_id}/document/generate")
async def generate_document(project_id: int, params: DocumentGenerate, background_tasks: BackgroundTasks):
    """生成完整标书文档"""
    try:
        # 检查项目是否存在
        project = database.get_project(project_id)
        if not project:
            return ApiResponse.not_found(msg="项目不存在")

        # 检查大纲是否存在
        outline = database.get_outline(project_id)
        if not outline:
            return ApiResponse.not_found(msg="大纲不存在")

        # 创建任务ID
        task_id = f"task_{uuid.uuid4()}"

        # 启动后台任务
        background_tasks.add_task(
            generate_document_task,
            task_id,
            project_id,
            params.options
        )

        return ApiResponse.success(data={"task_id": task_id}, msg="文档生成任务已开始")
    except Exception as e:
        print(f"启动文档生成任务失败: {str(e)}")
        return ApiResponse.server_error(msg=f"启动文档生成任务失败: {str(e)}")

@app.get("/tasks/{task_id}")
async def get_task_status(task_id: str):
    """获取生成任务状态"""
    try:
        task = database.get_task(task_id)
        if not task:
            return ApiResponse.not_found(msg="任务不存在")

        return ApiResponse.success(
            data={
                "status": task["status"],
                "progress": task["progress"],
                "result": task["result"]
            },
            msg="获取任务状态成功"
        )
    except Exception as e:
        print(f"获取任务状态失败: {str(e)}")
        return ApiResponse.server_error(msg=f"获取任务状态失败: {str(e)}")

@app.post("/tasks/{task_id}/cancel")
async def cancel_task(task_id: str):
    """取消任务"""
    try:
        task = database.get_task(task_id)
        if not task:
            return ApiResponse.not_found(msg="任务不存在")

        # 如果任务已完成或已失败，不能取消
        if task["status"] in ["completed", "failed", "cancelled"]:
            return ApiResponse.error(msg=f"任务已{task['status']}，无法取消")

        # 标记任务为已取消
        success = database.cancel_task(task_id)
        if success:
            return ApiResponse.success(msg="任务取消成功")
        else:
            return ApiResponse.server_error(msg="取消任务失败")
    except Exception as e:
        print(f"取消任务失败: {str(e)}")
        return ApiResponse.server_error(msg=f"取消任务失败: {str(e)}")

@app.get("/projects/{project_id}/tasks")
async def get_project_tasks(project_id: int):
    """获取项目的所有任务"""
    try:
        tasks = database.get_project_tasks(project_id)
        return ApiResponse.success(data=tasks, msg="获取任务列表成功")
    except Exception as e:
        print(f"获取任务列表失败: {str(e)}")
        return ApiResponse.server_error(msg=f"获取任务列表失败: {str(e)}")

# 文档导出
@app.get("/projects/{project_id}/document/markdown")
async def export_markdown(project_id: int):
    """导出Markdown格式文档"""
    # 检查项目是否存在
    project = database.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    
    # 获取最终文档
    document = database.get_final_document(project_id)
    if not document:
        raise HTTPException(status_code=404, detail="文档不存在")
    
    # 创建临时文件，使用时间戳避免文件占用问题
    import time
    timestamp = uuid.uuid4().hex
    filename = f"标书文档_{project_id}_{timestamp}.md"
    file_path = os.path.join(UPLOAD_FOLDER, filename)
    
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(document["content"])
    
    return FileResponse(
        path=file_path,
        filename=filename,
        media_type="text/markdown"
    )

@app.get("/projects/{project_id}/document/word")
async def export_word(project_id: int):
    """导出Word格式文档"""
    # 检查项目是否存在
    project = database.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    # 获取最终文档
    document = database.get_final_document(project_id)
    if not document:
        raise HTTPException(status_code=404, detail="文档不存在")

    # 创建临时文件，使用时间戳避免文件占用问题
    import time
    timestamp = uuid.uuid4().hex
    md_filename = f"标书文档_{project_id}_{timestamp}.md"
    md_file_path = os.path.join(UPLOAD_FOLDER, md_filename)

    docx_filename = f"标书文档_{project_id}_{timestamp}.docx"
    docx_file_path = os.path.join(UPLOAD_FOLDER, docx_filename)

    # 保存Markdown文件
    with open(md_file_path, "w", encoding="utf-8") as f:
        f.write(document["content"])

    # 转换为Word
    success = document_processor.markdown_to_word(document["content"], docx_file_path)
    if not success:
        raise HTTPException(status_code=500, detail="转换Word文档失败")

    return FileResponse(
        path=docx_file_path,
        filename=docx_filename,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )

@app.post("/export/{project_id}/word")
async def export_word_with_format(
    project_id: int,
    request: Dict[str, Any] = Body(...),
    background_tasks: BackgroundTasks = None,
):
    """启动格式化Word后台导出任务。"""
    # 检查项目是否存在
    project = database.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    # 获取最终文档
    document = database.get_final_document(project_id)
    if not document:
        raise HTTPException(status_code=404, detail="文档不存在")

    format_config = request.get('formatConfig', {})
    task_id = f"task_{uuid.uuid4()}"
    database.save_task(task_id, project_id, "word_export", "queued", 0)
    (background_tasks or BackgroundTasks()).add_task(
        export_word_task, task_id, project_id, format_config
    )
    return ApiResponse.success(data={"task_id": task_id}, msg="Word导出任务已开始")


@app.get("/tasks/{task_id}/download")
async def download_export_task(task_id: str):
    """下载已完成的异步导出任务文件。"""
    task = database.get_task(task_id)
    if not task:
        return ApiResponse.not_found(msg="导出任务不存在")
    if task.get("type") != "word_export":
        return ApiResponse.error(msg="任务不是Word导出任务")
    if task.get("status") != "completed":
        return ApiResponse.error(msg=f"导出任务尚未完成，当前状态：{task.get('status')}")

    result = task.get("result") or {}
    path = result.get("path")
    filename = result.get("filename")
    if not path or not filename or not os.path.isfile(path) or not Path(path).resolve().is_relative_to(Path(UPLOAD_FOLDER).resolve()):
        return ApiResponse.not_found(msg="导出文件不存在或已过期")
    return FileResponse(
        path=path,
        filename=filename,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )

@app.get("/projects/{project_id}/document/final")
async def get_final_document(project_id: int):
    """获取最终生成的文档"""
    try:
        # 检查项目是否存在
        project = database.get_project(project_id)
        if not project:
            return ApiResponse.not_found(msg="项目不存在")

        # 获取最终文档
        document = database.get_final_document(project_id)
        if not document:
            return ApiResponse.not_found(msg="文档不存在，请先生成文档")

        return ApiResponse.success(
            data={
                "content": document["content"],
                "word_count": document["word_count"],
                "created_at": document["created_at"],
                "updated_at": document["updated_at"]
            },
            msg="获取文档成功"
        )
    except Exception as e:
        print(f"获取最终文档失败: {str(e)}")
        return ApiResponse.server_error(msg=f"获取最终文档失败: {str(e)}")

# 获取所有章节
@app.get("/projects/{project_id}/sections")
async def get_project_sections(project_id: int):
    """获取项目的所有章节"""
    try:
        # 检查项目是否存在
        project = database.get_project(project_id)
        if not project:
            return ApiResponse.not_found(msg="项目不存在")

        # 获取所有章节
        sections = database.get_sections(project_id)

        return ApiResponse.success(data={"sections": sections}, msg="获取章节列表成功")
    except Exception as e:
        print(f"获取章节列表失败: {str(e)}")
        return ApiResponse.server_error(msg=f"获取章节列表失败: {str(e)}")

# 获取特定章节
@app.get("/projects/{project_id}/sections/{section_id}")
async def get_project_section(project_id: int, section_id: str):
    """获取项目的特定章节"""
    try:
        # 检查项目是否存在
        project = database.get_project(project_id)
        if not project:
            return ApiResponse.not_found(msg="项目不存在")

        # 获取章节
        section = database.get_section(project_id, section_id)
        if not section:
            return ApiResponse.not_found(msg="章节不存在")

        return ApiResponse.success(data=section, msg="获取章节成功")
    except Exception as e:
        print(f"获取章节失败: {str(e)}")
        return ApiResponse.server_error(msg=f"获取章节失败: {str(e)}")

@app.delete("/projects/{project_id}")
@app.delete("/api/projects/{project_id}")
async def delete_project(project_id: int):
    """删除项目"""
    try:
        # 检查项目是否存在
        project = database.get_project(project_id)
        if not project:
            return ApiResponse.not_found(msg="项目不存在")

        database.delete_project(project_id)
        return ApiResponse.success(msg="项目删除成功")
    except Exception as e:
        print(f"删除项目失败: {str(e)}")
        return ApiResponse.server_error(msg=f"删除项目失败: {str(e)}")

@app.get("/settings")
async def get_settings():
    """获取所有设置"""
    try:
        settings = copy.deepcopy(config.get())
        settings.setdefault("ai", {})
        settings["ai"]["has_api_key"] = bool(settings["ai"].get("api_key"))
        settings["ai"]["api_key"] = ""
        settings.setdefault("agent", {})
        settings["agent"]["token"] = _get_agent_token()
        return ApiResponse.success(data=settings, msg="获取设置成功")
    except Exception as e:
        print(f"获取设置失败: {str(e)}")
        return ApiResponse.server_error(msg=f"获取设置失败: {str(e)}")


def build_agent_access_package(request: Request) -> dict:
    origin = str(request.base_url).rstrip("/")
    token = _get_agent_token()
    base_url = f"{origin}/api/v1"
    skill_url = f"{origin}/agent/skill.md"
    openapi_url = f"{origin}/agent/openapi.json"
    capabilities_url = f"{base_url}/capabilities"
    copy_text = (
        "把下面三项转给接入方即可：\n"
        f"Agent Token: {token}\n"
        f"Base URL: {base_url}\n"
        f"SKILL.md URL: {skill_url}\n"
        "接入后，Agent 可直接完成项目创建、资料解析、大纲与章节写作、结构完整性校验和导出等完整标书操作。\n"
        "字段级联调细节继续看 SKILL.md、OpenAPI 和 capabilities。"
    )
    return {
        "base_url": base_url,
        "agent_token": token,
        "skill_url": skill_url,
        "openapi_url": openapi_url,
        "capabilities_url": capabilities_url,
        "copy_text": copy_text,
    }


@app.get("/settings/agent/access-package")
@app.get("/api/settings/agent/access-package")
async def get_agent_access_package(request: Request):
    """获取 Agent 接入包。"""
    return build_agent_access_package(request)


@app.post("/settings/agent/token/reset")
@app.post("/api/settings/agent/token/reset")
async def reset_agent_token(request: Request):
    """重置 Agent Token。"""
    new_token = secrets.token_urlsafe(24)
    if not config.get("agent"):
        config.update("agent", {})
    config.set("agent", "token", new_token)
    return build_agent_access_package(request)

@app.put("/settings/{section}")
async def update_settings(section: str, data: Any = Body(...)):
    """更新设置"""
    try:
        allowed = {
            "ai": {"provider", "api_key", "clear_api_key", "api_base", "model", "temperature", "max_tokens", "connect_timeout_seconds", "request_timeout_seconds", "extract_timeout_seconds", "outline_timeout_seconds", "section_timeout_seconds", "request_max_attempts", "retry_backoff_seconds"},
            "prompts": {"extract_specs", "generate_outline", "generate_section"},
        }
        if section != "outline_templates":
            if section not in allowed or not isinstance(data, dict) or set(data) - allowed[section]:
                return ApiResponse.bad_request(msg="不允许修改此设置项")
            data = dict(data)
            if section == "ai":
                clear_key = data.pop("clear_api_key", False)
                if not clear_key and not data.get("api_key"):
                    data.pop("api_key", None)
                if clear_key:
                    data["api_key"] = ""
                if "api_base" in data:
                    from urllib.parse import urlsplit
                    url = urlsplit(data["api_base"])
                    if url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password:
                        return ApiResponse.bad_request(msg="API 地址必须是无内嵌凭据的 HTTP(S) 地址")
        # 特殊处理 outline_templates 部分
        if section == "outline_templates":
            # 验证输入是列表类型
            if not isinstance(data, list):
                return ApiResponse.bad_request(msg="outline_templates must be a list")

            # 使用Pydantic模型验证每个模板
            templates = []
            for item in data:
                try:
                    template = OutlineTemplate(**item)
                    templates.append({"name": template.name, "template": template.template})
                except Exception as e:
                    return ApiResponse.bad_request(msg=f"Invalid template data: {str(e)}")

            success = config.update(section, templates)
        else:
            success = config.update(section, data)

        if success:
            return ApiResponse.success(msg="设置已更新")
        else:
            return ApiResponse.server_error(msg="更新设置失败")
    except Exception as e:
        print(f"更新设置失败: {str(e)}")
        return ApiResponse.server_error(msg=f"更新设置失败: {str(e)}")

@app.post("/settings/openai/test")
async def test_openai_connection_route(request: OpenAISettingsRequest):
    """测试OpenAI API连接"""
    try:
        settings = {
            "provider": request.provider,
            "api_key": request.api_key or config.get("ai", "api_key", ""),
            "api_base": request.api_base,
            "model": request.model,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens
        }

        # 测试连接
        result = test_openai_connection(settings)

        # 检查测试结果
        if result.get("success"):
            return ApiResponse.success(
                data={"model_response": result.get("model_response")},
                msg=result.get("message", "连接测试成功")
            )
        else:
            return ApiResponse.error(
                msg=result.get("error", "连接测试失败"),
                code=ApiResponse.CODE_BAD_REQUEST
            )
    except Exception as e:
        print(f"测试连接失败: {str(e)}")
        return ApiResponse.server_error(msg=f"测试连接失败: {str(e)}")

def test_openai_connection(settings: dict):
    """测试OpenAI API连接"""
    try:
        import requests
        
        api_base = settings.get('api_base')
        api_key = settings.get('api_key')
        model = settings.get('model')
        
        if not api_base or not api_key or not model:
            return {
                'success': False,
                'error': '缺少必要的API配置参数'
            }
        
        # 格式化API基础URL
        if not api_base.endswith('/'):
            api_base = api_base + '/'
            
        # 构建完整的API URL
        api_url = f"{api_base}chat/completions"
        
        # 构建请求头
        headers = {
            'Content-Type': 'application/json',
            'Authorization': f"Bearer {api_key}"
        }
        
        # 构建请求体
        data = {
            'model': model,
            'messages': [
                {
                    'role': 'system',
                    'content': '你是一个有用的助手'
                },
                {
                    'role': 'user',
                    'content': '测试连接，请回复"连接成功"'
                }
            ],
            'max_tokens': 20,
            'temperature': 0.7
        }
        
        # 发送请求
        response = requests.post(api_url, headers=headers, json=data, timeout=10)
        
        # 检查响应并提取有用信息
        if response.status_code == 200:
            response_data = response.json()
            model_answer = "未获取到响应内容"
            
            # 尝试提取模型回复内容
            if response_data and 'choices' in response_data and len(response_data['choices']) > 0:
                if 'message' in response_data['choices'][0]:
                    model_answer = response_data['choices'][0]['message'].get('content', '未获取到响应内容')
                
            return {
                'success': True,
                'message': '连接成功',
                'model_response': model_answer
            }
        else:
            return {'success': False, 'error': f'模型服务返回 HTTP {response.status_code}，请检查密钥、权限和额度'}
    except requests.Timeout:
        return {
            'success': False,
            'error': 'API请求超时'
        }
    except requests.RequestException as e:
        return {
            'success': False,
            'error': '无法连接模型服务，请检查地址和网络'
        }
    except Exception as e:
        return {
            'success': False,
            'error': '模型响应格式异常，请检查兼容性'
        }

# 添加创建模拟项目的路由
@app.post("/projects/mock")
@app.post("/api/projects/mock")
async def create_mock_project():
    """创建一个使用模拟数据的项目"""
    try:
        name = f"模拟项目-{datetime.now().strftime('%Y%m%d%H%M%S')}"
        project_id = database.create_project(name, type="mock")

        payload = {
            "code": ApiResponse.CODE_SUCCESS,
            "msg": "模拟项目创建成功",
            "success": True,
            "project_id": project_id,
            "data": {"project_id": project_id},
        }
        return JSONResponse(content=payload, status_code=200)
    except Exception as e:
        print(f"创建模拟项目失败: {str(e)}")
        return ApiResponse.server_error(msg=f"创建模拟项目失败: {str(e)}")

@app.get("/projects/{project_id}/type")
async def get_project_type(project_id: int):
    """获取项目类型，用于前端判断是否是模拟项目"""
    try:
        project = database.get_project(project_id)
        if not project:
            return ApiResponse.not_found(msg="项目不存在")

        return ApiResponse.success(data={"type": project.get("type", "normal")}, msg="获取项目类型成功")
    except Exception as e:
        print(f"获取项目类型失败: {str(e)}")
        return ApiResponse.server_error(msg=f"获取项目类型失败: {str(e)}")

def calculate_section_ids(outline_items, parent_prefix="", parent_sort=""):
    """递归计算大纲节点ID（UUID机制）
    
    Args:
        outline_items: 大纲项列表
        parent_prefix: 父节点的display_id前缀（如 "1."）
        parent_sort: 父节点的sort_path前缀（如 "001."）
    
    Returns:
        处理后的outline_items，每项包含：
        - id: UUID（8位，如 "a3f4c8d2"）
        - display_id: 显示编号（如 "1.2.3"）
        - sort_path: 排序路径（如 "001.002.003."）
    """
    import uuid
    
    for i, item in enumerate(outline_items):
        # 生成UUID作为永久标识
        item["id"] = str(uuid.uuid4())[:UUID_LENGTH]

        # 生成display_id用于显示
        item["display_id"] = f"{parent_prefix}{i+1}" if parent_prefix else f"{i+1}"

        # 生成sort_path用于排序和层级计算
        sort_num = str(i+1).zfill(SORT_PATH_PAD)  # 补齐指定位数
        item["sort_path"] = f"{parent_sort}{sort_num}." if parent_sort else f"{sort_num}."
        
        # 递归处理子节点
        if "children" in item and item["children"]:
            calculate_section_ids(
                item["children"], 
                f"{item['display_id']}.",
                item["sort_path"]
            )

    return outline_items

def validate_outline_depth(items, parent_depth=0):
    """验证大纲深度结构
    Args:
        items: 大纲项列表
        parent_depth: 父节点深度
    Returns:
        (bool, str): (是否有效, 错误信息)
    """
    if not items:
        return True, ""
        
    expected_depth = parent_depth + 1
    
    # 获取第一个节点的深度作为基准
    base_depth = items[0].get('depth', 1)
    
    # 第一层节点必须深度为1
    if parent_depth == 0 and base_depth != 1:
        return False, f"顶层章节深度必须为1，而不是 {base_depth}"
    
    # 检查所有节点
    for item in items:
        current_depth = item.get('depth', 1)
        
        # 检查同级节点深度是否一致
        if current_depth != base_depth:
            return False, f"同级章节深度不一致: 期望 {base_depth}，实际 {current_depth}"
            
        # 检查与父节点的深度关系
        if current_depth != expected_depth:
            return False, f"章节深度跳跃: 父节点深度 {parent_depth}，子节点深度 {current_depth}"
            
        # 递归检查子节点
        children = item.get('children', [])
        if children:
            is_valid, error_msg = validate_outline_depth(children, current_depth)
            if not is_valid:
                return False, error_msg
                
    return True, ""

def fix_outline_depth(items, parent_depth=0):
    """自动修复大纲深度结构
    
    递归遍历大纲树，根据节点在树中的实际位置设置正确的深度值。
    顶层节点深度为1，每一级子节点深度+1。
    
    Args:
        items: 大纲项列表
        parent_depth: 父节点深度
        
    Returns:
        list: 修复后的大纲项列表
    """
    if not items:
        return []
        
    # 当前层级的深度应该是父节点深度+1
    current_depth = parent_depth + 1
    
    # 修复当前层级所有节点的深度
    for item in items:
        # 设置正确的深度值
        item['depth'] = current_depth
        
        # 递归处理子节点
        if 'children' in item and item['children']:
            item['children'] = fix_outline_depth(item['children'], current_depth)
            
    return items


# ============================================
# 新增：章节增删改和编辑功能 API
# ============================================

@app.post("/projects/{project_id}/sections")
async def create_section_api(project_id: int, section_data: SectionCreate):
    """新增章节节点

    在指定父节点下新增同级节点，自动计算display_id和sort_path
    """
    try:
        # 检查项目是否存在
        project = database.get_project(project_id)
        if not project:
            return ApiResponse.not_found(msg="项目不存在")

        # 验证标题
        if not section_data.title or len(section_data.title.strip()) < TITLE_MIN_LENGTH:
            return ApiResponse.bad_request(msg="章节标题不能为空")
        if len(section_data.title) > TITLE_MAX_LENGTH:
            return ApiResponse.bad_request(msg=f"章节标题不能超过{TITLE_MAX_LENGTH}个字符")

        # 生成UUID
        section_id = str(uuid.uuid4())[:UUID_LENGTH]
        
        # 获取所有章节以计算新节点的位置
        sections = database.get_sections(project_id)
        
        if section_data.parent_id:
            # 有父节点：查找父节点和其所有子节点
            parent = next((s for s in sections if s["section_id"] == section_data.parent_id), None)
            if not parent:
                raise HTTPException(status_code=404, detail="父节点不存在")
            
            parent_display_id = parent.get("display_id", "")
            parent_sort_path = parent.get("sort_path", "")
            
            # 查找同级节点数量
            siblings = [s for s in sections if s.get("sort_path", "").startswith(parent_sort_path) and s.get("sort_path", "").count(".") == parent_sort_path.count(".") + 1]
            sibling_count = len(siblings)
            
            # 计算新节点的display_id和sort_path
            display_id = f"{parent_display_id}.{sibling_count + 1}" if parent_display_id else f"{sibling_count + 1}"
            sort_num = str(sibling_count + 1).zfill(3)
            sort_path = f"{parent_sort_path}{sort_num}."
        else:
            # 无父节点：一级节点
            # 查找一级节点数量
            top_level_sections = [s for s in sections if s.get("sort_path", "").count(".") == 1]
            top_count = len(top_level_sections)
            
            display_id = f"{top_count + 1}"
            sort_path = f"{str(top_count + 1).zfill(3)}."
        
        # 保存新章节
        database.save_section(
            project_id=project_id,
            section_id=section_id,
            title=section_data.title,
            writing_guide=section_data.writing_guide or "",
            display_id=display_id,
            sort_path=sort_path,
            status="pending"
        )
        
        # 同步到outline表
        database.sync_sections_to_outline(project_id)

        return ApiResponse.success(
            data={
                "section_id": section_id,
                "display_id": display_id,
                "title": section_data.title
            },
            msg="章节创建成功"
        )

    except Exception as e:
        print(f"创建章节失败: {str(e)}")
        return ApiResponse.server_error(msg=f"创建章节失败: {str(e)}")


@app.put("/projects/{project_id}/sections/{section_id}")
async def update_section_api(project_id: int, section_id: str, section_data: SectionUpdate):
    """更新章节信息

    可更新标题、撰写要求、内容等字段
    """
    try:
        # 检查章节是否存在
        section = database.get_section(project_id, section_id)
        if not section:
            return ApiResponse.not_found(msg="章节不存在")

        # 验证标题（如果提供了）
        if section_data.title is not None:
            if len(section_data.title.strip()) < TITLE_MIN_LENGTH:
                return ApiResponse.bad_request(msg="章节标题不能为空")
            if len(section_data.title) > TITLE_MAX_LENGTH:
                return ApiResponse.bad_request(msg=f"章节标题不能超过{TITLE_MAX_LENGTH}个字符")

        # 准备更新数据
        title = section_data.title if section_data.title is not None else section["title"]
        writing_guide = section_data.writing_guide if section_data.writing_guide is not None else section.get("writing_guide", "")
        content = section_data.content if section_data.content is not None else section.get("content", "")
        
        # 计算字数（如果更新了内容）
        word_count = len(content) if content else section.get("word_count", 0)
        
        # 更新章节
        database.save_section(
            project_id=project_id,
            section_id=section_id,
            title=title,
            writing_guide=writing_guide,
            content=content,
            word_count=word_count,
            status=section.get("status", "pending"),
            display_id=section.get("display_id"),
            sort_path=section.get("sort_path")
        )
        
        # 同步到outline表
        database.sync_sections_to_outline(project_id)
        database.refresh_final_document_from_sections(project_id)

        return ApiResponse.success(msg="章节更新成功")

    except Exception as e:
        print(f"更新章节失败: {str(e)}")
        return ApiResponse.server_error(msg=f"更新章节失败: {str(e)}")


@app.delete("/projects/{project_id}/sections/{section_id}")
async def delete_section_api(project_id: int, section_id: str):
    """删除章节节点

    递归删除该节点及其所有子节点
    """
    try:
        # 检查章节是否存在
        section = database.get_section(project_id, section_id)
        if not section:
            return ApiResponse.not_found(msg="章节不存在")
        
        # 获取所有章节
        sections = database.get_sections(project_id)
        
        # 查找要删除的节点的sort_path
        target_sort_path = section.get("sort_path", "")
        
        # 找到所有需要删除的节点（包括自身和所有子节点）
        sections_to_delete = []
        for s in sections:
            s_sort_path = s.get("sort_path", "")
            # 如果是目标节点或其子节点（sort_path以目标sort_path开头）
            if s_sort_path == target_sort_path or s_sort_path.startswith(target_sort_path):
                sections_to_delete.append(s["section_id"])
        
        # 执行删除（使用事务保护）
        try:
            with database.get_db_connection() as conn:
                cursor = conn.cursor()
                # 开始事务
                cursor.execute("BEGIN")

                # 删除所有目标节点
                for sid in sections_to_delete:
                    cursor.execute(
                        "DELETE FROM sections WHERE project_id = ? AND section_id = ?",
                        (project_id, sid)
                    )

                # 提交事务
                conn.commit()

            # 同步到outline表（在事务外，避免数据库连接冲突）
            database.sync_sections_to_outline(project_id)
            database.refresh_final_document_from_sections(project_id)

        except Exception as e:
            # 发生错误时返回错误响应
            print(f"删除操作失败: {str(e)}")
            return ApiResponse.server_error(msg=f"删除操作失败: {str(e)}")

        return ApiResponse.success(
            data={"deleted_count": len(sections_to_delete)},
            msg=f"已删除{len(sections_to_delete)}个节点"
        )

    except Exception as e:
        print(f"删除章节失败: {str(e)}")
        return ApiResponse.server_error(msg=f"删除章节失败: {str(e)}")


@app.put("/projects/{project_id}/sections/{section_id}/guide")
async def update_section_guide(project_id: int, section_id: str, data: Dict[str, str] = Body(...)):
    """更新章节的撰写要求"""
    try:
        section = database.get_section(project_id, section_id)
        if not section:
            return ApiResponse.not_found(msg="章节不存在")

        writing_guide = data.get("writing_guide", "")

        database.save_section(
            project_id=project_id,
            section_id=section_id,
            title=section["title"],
            writing_guide=writing_guide,
            content=section.get("content"),
            word_count=section.get("word_count", 0),
            status=section.get("status", "pending"),
            display_id=section.get("display_id"),
            sort_path=section.get("sort_path")
        )

        return ApiResponse.success(msg="撰写要求已更新")

    except Exception as e:
        print(f"更新撰写要求失败: {str(e)}")
        return ApiResponse.server_error(msg=f"更新撰写要求失败: {str(e)}")


@app.put("/projects/{project_id}/sections/{section_id}/content")
async def update_section_content(project_id: int, section_id: str, data: Dict[str, str] = Body(...)):
    """更新章节的生成内容"""
    try:
        section = database.get_section(project_id, section_id)
        if not section:
            return ApiResponse.not_found(msg="章节不存在")

        content = data.get("content", "")
        word_count = len(content)

        database.save_section(
            project_id=project_id,
            section_id=section_id,
            title=section["title"],
            writing_guide=section.get("writing_guide", ""),
            content=content,
            word_count=word_count,
            status="completed" if content else section.get("status", "pending"),
            display_id=section.get("display_id"),
            sort_path=section.get("sort_path")
        )

        # Existing exports read the compiled snapshot. Keep it aligned after a
        # GUI edit without calling the generation engine or changing Agent revisions.
        database.refresh_final_document_from_sections(project_id)
        return ApiResponse.success(data={"word_count": word_count}, msg="内容已更新")

    except Exception as e:
        print(f"更新内容失败: {str(e)}")
        return ApiResponse.server_error(msg=f"更新内容失败: {str(e)}")


app.include_router(agent_v1_router)
