import json
import os
import re
import uuid
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional, Tuple

from fastapi import APIRouter, BackgroundTasks, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from zipfile import BadZipFile

import database
import document_processor
from ai_service import AIService
from config import get_ai_settings, get_allowed_extensions, get_upload_folder


router = APIRouter(prefix="/v1", tags=["agent-v1"])
UPLOAD_FOLDER = get_upload_folder()


class V1ProjectCreate(BaseModel):
    name: str = ""
    type: str = "normal"


class V1ProjectStatusPatch(BaseModel):
    status: str


class V1SpecificationsPut(BaseModel):
    technical: str
    scoring: str
    source_type: str = "agent"
    source_meta: Dict[str, Any] = Field(default_factory=dict)


class ScoringResponsePut(BaseModel):
    document_id: int
    section_id: Optional[str] = None
    status: Literal["pending", "covered", "missing_evidence"] = "pending"
    evidence: str = Field(default="", max_length=4000)
    revision: int = Field(ge=0)


class V1OutlinePut(BaseModel):
    outline: List[Dict[str, Any]]
    revision: Optional[int] = None
    max_level: int = 3
    template: str = "Agent V1"
    source_type: str = "agent"
    source_meta: Dict[str, Any] = Field(default_factory=dict)


class V1SectionPut(BaseModel):
    title: Optional[str] = None
    content: str = ""
    revision: int
    status: str = "written"
    writing_guide: Optional[str] = ""
    source_type: str = "agent"
    source_meta: Dict[str, Any] = Field(default_factory=dict)


class V1BulkSectionItem(BaseModel):
    section_id: str
    content: str = ""
    revision: int
    title: Optional[str] = None
    status: str = "written"
    writing_guide: Optional[str] = ""
    source_type: str = "agent"
    source_meta: Dict[str, Any] = Field(default_factory=dict)


class V1BulkSectionsPut(BaseModel):
    sections: List[V1BulkSectionItem]


class V1SectionGenerateOptions(BaseModel):
    enable_charts: bool = True
    enable_images: bool = True
    word_count: int = 2000


class V1DocumentGenerateOptions(BaseModel):
    enable_charts: bool = True
    enable_images: bool = False
    word_count_per_section: int = 2000


class V1SectionGenerateRequest(BaseModel):
    options: V1SectionGenerateOptions = Field(default_factory=V1SectionGenerateOptions)


class V1DocumentGenerateRequest(BaseModel):
    options: V1DocumentGenerateOptions = Field(default_factory=V1DocumentGenerateOptions)


class V1ExportCreate(BaseModel):
    format: str = "markdown"


class EngineNotConfiguredError(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=503,
            detail=_engine_not_configured_payload(),
        )


def _engine_not_configured_payload() -> Dict[str, Any]:
    return {
        "error_code": "engine_not_configured",
        "code": "engine_not_configured",
        "message": "内置 AI 引擎未配置，当前环境只支持纯 Agent 工作流。",
    }


def _engine_not_configured_response() -> JSONResponse:
    return JSONResponse(status_code=503, content=_engine_not_configured_payload())


def _engine_request_failed_payload(message: str, *, code: str = "engine_request_failed") -> Dict[str, Any]:
    return {
        "error_code": code,
        "code": code,
        "message": message,
    }


def _raise_engine_request_from_value_error(exc: ValueError) -> None:
    message = str(exc)
    if "不是有效的JSON格式" in message or "格式无效" in message:
        _raise_engine_request_failed(message, code="engine_response_invalid")
    _raise_engine_request_failed(message)


def _chart_level_from_flag(enabled: bool) -> str:
    return "少" if enabled else "无"


def _file_media_type(file_type: Optional[str] = None, filename: str = "") -> str:
    extension = (file_type or "").lower().lstrip(".")
    if not extension and filename:
        extension = document_processor.get_file_extension(filename)
    return {
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "doc": "application/msword",
        "pdf": "application/pdf",
        "md": "text/markdown",
        "markdown": "text/markdown",
        "txt": "text/plain; charset=utf-8",
    }.get(extension, "application/octet-stream")


def _raise_engine_request_failed(message: str, *, code: str = "engine_request_failed", status_code: int = 502) -> None:
    raise HTTPException(status_code=status_code, detail=_engine_request_failed_payload(message, code=code))


def _ensure_engine_response_text(response: Any) -> str:
    text = (response or "").strip() if isinstance(response, str) else ""
    if not text:
        _raise_engine_request_failed("内置 AI 引擎返回空结果。")
    if text.startswith("调用API时出错:") or text.startswith("API请求失败:"):
        _raise_engine_request_failed(text)
    return text


def _utcnow() -> str:
    return datetime.now().isoformat()


def _project_or_404(project_id: int) -> Dict[str, Any]:
    project = database.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    return project


def _get_latest_document(project_id: int) -> Dict[str, Any]:
    documents = database.get_project_documents(project_id)
    if not documents:
        raise HTTPException(status_code=404, detail="源文档不存在")
    return documents[0]


def _engine_capabilities() -> Dict[str, Any]:
    ai_settings = get_ai_settings() or {}
    api_key = (ai_settings.get("api_key") or "").strip()
    api_base = (ai_settings.get("api_base") or "").strip()
    model = (ai_settings.get("model") or "").strip()
    enabled = bool(api_key and api_base and model)
    return {
        "enabled": enabled,
        "provider": (ai_settings.get("provider") or "").strip() or None,
        "model": model or None,
    }


def _require_engine_configured() -> Dict[str, Any]:
    capabilities = _engine_capabilities()
    if not capabilities["enabled"]:
        raise EngineNotConfiguredError()
    return capabilities


def _document_parse_support(file_type: str) -> Dict[str, Any]:
    normalized = (file_type or "").lower()
    windows_only = normalized == "doc"
    supported = normalized in {"pdf", "docx"} or (normalized == "doc" and os.name == "nt")
    return {
        "format": normalized,
        "supported": supported,
        "platform_limited": windows_only,
        "platform": "windows" if windows_only else None,
    }


def _extract_document_text(project_id: int, document: Dict[str, Any]) -> Tuple[str, bool]:
    existing_content = document.get("content") or ""
    has_docx = document["file_type"].lower() == "docx"
    if existing_content.strip() and (not has_docx or document.get("docx_blocks")):
        return existing_content, False

    file_path = document.get("file_path") or ""
    if not file_path or not os.path.exists(file_path):
        if existing_content.strip():
            return existing_content, False
        raise HTTPException(status_code=404, detail="源文档文件不存在")

    file_type = document.get("file_type") or document_processor.get_file_extension(file_path)
    parse_support = _document_parse_support(file_type)
    if not parse_support["supported"]:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "parse_not_supported",
                "message": "当前环境不支持该文件类型解析",
                "file_type": file_type,
                "platform_limited": parse_support["platform_limited"],
                "platform": parse_support["platform"],
            },
        )

    blocks = None
    if has_docx:
        try:
            blocks = document_processor.read_docx_blocks(file_path)
        except (OSError, ValueError, KeyError, BadZipFile):
            raise HTTPException(status_code=422, detail="无法读取 DOCX，请检查文件格式。")
        text = document_processor.docx_blocks_text(blocks)
    else:
        text = document_processor.extract_text(file_path)
    if not text or not text.strip():
        raise HTTPException(status_code=422, detail={"code": "document_text_empty", "message": "文件无可提取文本，请检查文件或先执行OCR"})
    database.update_document_content(document["id"], text, docx_blocks=blocks)
    document["content"] = text
    if blocks is not None:
        document["docx_blocks"] = json.dumps(blocks, ensure_ascii=False)
    return text, True


def _source_document_text_response(project_id: int) -> Dict[str, Any]:
    _project_or_404(project_id)
    document = _get_latest_document(project_id)
    text, parsed_now = _extract_document_text(project_id, document)
    with database.get_db_connection() as conn:
        _record_event(
            conn,
            project_id,
            "source_document",
            str(document["id"]),
            "source_document.text_read",
            {"cached": not parsed_now, "file_type": document["file_type"]},
        )
        conn.commit()
    return {
        "project_id": project_id,
        "document_id": document["id"],
        "filename": document["filename"],
        "file_type": document["file_type"],
        "text": text,
        "text_length": len(text),
    }


def _json_dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _parse_json(value: Optional[str], fallback: Any) -> Any:
    if not value:
        return fallback
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return fallback


def ensure_agent_v1_schema() -> None:
    # Fresh installs may import this module before routes.py initializes the
    # base schema, so bootstrap the shared tables here as well.
    database.init_db()
    database.upgrade_db()

    with database.get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("PRAGMA foreign_keys = ON")

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                payload TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS exports (
                id TEXT PRIMARY KEY,
                project_id INTEGER NOT NULL,
                export_format TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'completed',
                filename TEXT,
                file_path TEXT,
                error TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE
            )
            """
        )

        _ensure_column(cursor, "sections", "section_code", "TEXT")
        _ensure_column(cursor, "sections", "revision", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(cursor, "sections", "source_type", "TEXT")
        _ensure_column(cursor, "sections", "source_meta", "TEXT")
        _ensure_column(cursor, "outlines", "revision", "INTEGER NOT NULL DEFAULT 1")

        cursor.execute("UPDATE sections SET section_code = section_id WHERE section_code IS NULL OR section_code = ''")
        cursor.execute("UPDATE sections SET revision = 0 WHERE revision IS NULL OR revision < 0")
        cursor.execute("UPDATE outlines SET revision = 1 WHERE revision IS NULL OR revision < 1")
        conn.commit()


def _ensure_column(cursor, table: str, column: str, ddl: str) -> None:
    columns = {row["name"] for row in cursor.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in columns:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


def _record_event(
    conn,
    project_id: int,
    entity_type: str,
    entity_id: str,
    event_type: str,
    payload: Optional[Dict[str, Any]] = None,
) -> None:
    conn.execute(
        """
        INSERT INTO events (project_id, entity_type, entity_id, event_type, payload, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (project_id, entity_type, entity_id, event_type, _json_dump(payload or {}), _utcnow()),
    )


def _normalize_outline_tree(
    items: List[Dict[str, Any]],
    existing_by_id: Dict[str, Dict[str, Any]],
    existing_by_title: Dict[str, List[Dict[str, Any]]],
    parent_code: str = "",
) -> List[Dict[str, Any]]:
    normalized: List[Dict[str, Any]] = []
    for index, raw_item in enumerate(items, start=1):
        item = dict(raw_item)
        title = (item.get("title") or item.get("标题") or "").strip()
        if not title:
            raise HTTPException(status_code=400, detail="大纲节点缺少 title")

        section_code = f"{parent_code}.{index}" if parent_code else str(index)
        requested_section_id = item.get("section_id") or item.get("id")
        section_id = requested_section_id

        if not section_id and title in existing_by_title and existing_by_title[title]:
            section_id = existing_by_title[title].pop(0)["section_id"]
        if section_id and section_id in existing_by_id:
            section_id = existing_by_id[section_id]["section_id"]
        if not section_id:
            section_id = f"sec_{uuid.uuid4().hex[:12]}"

        children = item.get("children") or item.get("子节点") or []
        normalized_children = _normalize_outline_tree(
            children,
            existing_by_id=existing_by_id,
            existing_by_title=existing_by_title,
            parent_code=section_code,
        )
        normalized.append(
            {
                "section_id": section_id,
                "section_code": section_code,
                "title": title,
                "writing_guide": item.get("writing_guide") or item.get("撰写要求") or "",
                "children": normalized_children,
            }
        )
    return normalized


def _flatten_outline(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    nodes: List[Dict[str, Any]] = []
    for item in items:
        children = item.get("children", [])
        node = {
            "section_id": item["section_id"],
            "section_code": item["section_code"],
            "title": item["title"],
            "writing_guide": item.get("writing_guide", ""),
            "is_leaf": len(children) == 0,
        }
        nodes.append(node)
        nodes.extend(_flatten_outline(children))
    return nodes


def _get_outline_record(project_id: int) -> Optional[Dict[str, Any]]:
    outline = database.get_outline(project_id)
    if not outline:
        return None
    content = _parse_json(outline.get("content"), [])
    if isinstance(content, dict) and "outline" in content:
        content = content["outline"]
    return {
        **outline,
        "outline": content if isinstance(content, list) else [],
        "revision": outline.get("revision", 1) or 1,
    }


def _list_sections(project_id: int) -> List[Dict[str, Any]]:
    with database.get_db_connection() as conn:
        rows = conn.execute(
            """
            SELECT project_id, section_id, section_code, title, content, word_count, status,
                   writing_guide, created_at, updated_at, revision, source_type, source_meta
            FROM sections
            WHERE project_id = ?
            ORDER BY section_code, section_id
            """,
            (project_id,),
        ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["source_meta"] = _parse_json(item.get("source_meta"), {})
        result.append(item)
    return result


def _get_section(project_id: int, section_id: str) -> Optional[Dict[str, Any]]:
    with database.get_db_connection() as conn:
        row = conn.execute(
            """
            SELECT project_id, section_id, section_code, title, content, word_count, status,
                   writing_guide, created_at, updated_at, revision, source_type, source_meta
            FROM sections
            WHERE project_id = ? AND section_id = ?
            """,
            (project_id, section_id),
        ).fetchone()
    if not row:
        return None
    item = dict(row)
    item["source_meta"] = _parse_json(item.get("source_meta"), {})
    return item


def _upsert_section(
    conn,
    project_id: int,
    section_id: str,
    title: str,
    section_code: str,
    content: str,
    status: str,
    writing_guide: str,
    revision: int,
    source_type: str,
    source_meta: Dict[str, Any],
) -> Dict[str, Any]:
    word_count = len(content or "")
    existing = conn.execute(
        "SELECT revision, created_at FROM sections WHERE project_id = ? AND section_id = ?",
        (project_id, section_id),
    ).fetchone()
    now = _utcnow()
    if existing:
        next_revision = existing["revision"] + 1 if revision <= existing["revision"] else revision
        conn.execute(
            """
            UPDATE sections
            SET title = ?, section_code = ?, content = ?, word_count = ?, status = ?, writing_guide = ?,
                updated_at = ?, revision = ?, source_type = ?, source_meta = ?
            WHERE project_id = ? AND section_id = ?
            """,
            (
                title,
                section_code,
                content,
                word_count,
                status,
                writing_guide,
                now,
                next_revision,
                source_type,
                _json_dump(source_meta),
                project_id,
                section_id,
            ),
        )
        final_revision = next_revision
    else:
        conn.execute(
            """
            INSERT INTO sections (
                project_id, section_id, section_code, title, content, word_count, status,
                writing_guide, created_at, updated_at, revision, source_type, source_meta
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                section_id,
                section_code,
                title,
                content,
                word_count,
                status,
                writing_guide,
                now,
                now,
                max(revision, 0),
                source_type,
                _json_dump(source_meta),
            ),
        )
        final_revision = max(revision, 0)
    return {
        "project_id": project_id,
        "section_id": section_id,
        "section_code": section_code,
        "title": title,
        "content": content,
        "word_count": word_count,
        "status": status,
        "writing_guide": writing_guide,
        "created_at": existing["created_at"] if existing else now,
        "updated_at": now,
        "revision": final_revision,
        "source_type": source_type,
        "source_meta": source_meta,
    }


def _sync_outline(project_id: int, payload: V1OutlinePut) -> Dict[str, Any]:
    existing_outline = _get_outline_record(project_id)
    current_revision = existing_outline["revision"] if existing_outline else 0
    if existing_outline and payload.revision is None:
        raise HTTPException(status_code=400, detail="更新大纲时必须提供 revision")
    if existing_outline and payload.revision != current_revision:
        raise HTTPException(status_code=409, detail="大纲 revision 冲突")

    existing_nodes = _flatten_outline(existing_outline["outline"]) if existing_outline else []
    existing_by_id = {item["section_id"]: item for item in existing_nodes}
    existing_by_title: Dict[str, List[Dict[str, Any]]] = {}
    for item in existing_nodes:
        existing_by_title.setdefault(item["title"], []).append(item)

    normalized_outline = _normalize_outline_tree(payload.outline, existing_by_id, existing_by_title)
    flattened = _flatten_outline(normalized_outline)
    next_revision = current_revision + 1 if existing_outline else 1

    with database.get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("BEGIN")
        now = _utcnow()
        raw_content = _json_dump({"outline": normalized_outline})
        existing_row = conn.execute("SELECT id FROM outlines WHERE project_id = ?", (project_id,)).fetchone()
        if existing_row:
            conn.execute(
                """
                UPDATE outlines
                SET content = ?, max_level = ?, template = ?, updated_at = ?, revision = ?
                WHERE project_id = ?
                """,
                (raw_content, payload.max_level, payload.template, now, next_revision, project_id),
            )
        else:
            conn.execute(
                """
                INSERT INTO outlines (project_id, content, max_level, template, created_at, updated_at, revision)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (project_id, raw_content, payload.max_level, payload.template, now, now, 1),
            )

        keep_ids = set()
        for node in flattened:
            keep_ids.add(node["section_id"])
            previous = conn.execute(
                "SELECT content, status, revision, source_type, source_meta FROM sections WHERE project_id = ? AND section_id = ?",
                (project_id, node["section_id"]),
            ).fetchone()
            if previous:
                conn.execute(
                    """
                    UPDATE sections
                    SET title = ?, section_code = ?, writing_guide = ?, updated_at = ?
                    WHERE project_id = ? AND section_id = ?
                    """,
                    (
                        node["title"],
                        node["section_code"],
                        node["writing_guide"],
                        now,
                        project_id,
                        node["section_id"],
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO sections (
                        project_id, section_id, section_code, title, content, word_count, status,
                        writing_guide, created_at, updated_at, revision, source_type, source_meta
                    )
                    VALUES (?, ?, ?, ?, '', 0, 'pending', ?, ?, ?, 0, ?, ?)
                    """,
                    (
                        project_id,
                        node["section_id"],
                        node["section_code"],
                        node["title"],
                        node["writing_guide"],
                        now,
                        now,
                        payload.source_type,
                        _json_dump(payload.source_meta),
                    ),
                )

        if keep_ids:
            placeholders = ",".join(["?"] * len(keep_ids))
            conn.execute(
                f"DELETE FROM sections WHERE project_id = ? AND section_id NOT IN ({placeholders})",
                (project_id, *keep_ids),
            )
        else:
            conn.execute("DELETE FROM sections WHERE project_id = ?", (project_id,))

        conn.execute(
            "UPDATE projects SET status = ?, updated_at = ? WHERE id = ?",
            ("outline_ready", now, project_id),
        )
        _record_event(
            conn,
            project_id=project_id,
            entity_type="outline",
            entity_id=str(project_id),
            event_type="outline.saved",
            payload={
                "revision": next_revision,
                "section_count": len(flattened),
                "source_type": payload.source_type,
                "source_meta": payload.source_meta,
            },
        )
        conn.commit()

    return {
        "outline": normalized_outline,
        "revision": next_revision,
        "max_level": payload.max_level,
        "template": payload.template,
    }


def _status_summary(project_id: int) -> Dict[str, Any]:
    project = _project_or_404(project_id)
    outline = _get_outline_record(project_id)
    sections = _list_sections(project_id)
    section_map = {item["section_id"]: item for item in sections}
    outline_nodes = _flatten_outline(outline["outline"]) if outline else []
    leaf_nodes = [node for node in outline_nodes if node["is_leaf"]]
    leaf_sections = [section_map[node["section_id"]] for node in leaf_nodes if node["section_id"] in section_map]
    written_leaf_count = sum(1 for item in leaf_sections if (item.get("content") or "").strip())
    empty_leaf_ids = [
        node["section_id"]
        for node in leaf_nodes
        if not (section_map.get(node["section_id"], {}).get("content") or "").strip()
    ]
    document = database.get_final_document(project_id)
    return {
        "project_id": project_id,
        "project_status": project["status"],
        "outline_revision": outline["revision"] if outline else 0,
        "document_available": document is not None,
        "can_compile": outline is not None and len(empty_leaf_ids) == 0 and len(leaf_nodes) > 0,
        "can_export": document is not None and len(empty_leaf_ids) == 0,
        "sections": {
            "total": len(outline_nodes),
            "leaf_total": len(leaf_nodes),
            "written_leaf": written_leaf_count,
            "empty_leaf": len(empty_leaf_ids),
            "statuses": _count_by_status(sections),
        },
        "blocking_section_ids": empty_leaf_ids,
    }


def _count_by_status(sections: List[Dict[str, Any]]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for section in sections:
        status = section.get("status") or "unknown"
        counts[status] = counts.get(status, 0) + 1
    return counts


def _validate_project(project_id: int) -> Dict[str, Any]:
    outline = _get_outline_record(project_id)
    sections = _list_sections(project_id)
    section_map = {item["section_id"]: item for item in sections}
    issues: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    if not outline:
        issues.append({"code": "outline_missing", "message": "缺少大纲"})
    else:
        flattened = _flatten_outline(outline["outline"])
        expected_codes = [item["section_code"] for item in flattened]
        actual_codes = [section_map[item["section_id"]]["section_code"] for item in flattened if item["section_id"] in section_map]
        if expected_codes != actual_codes:
            issues.append({"code": "section_order_mismatch", "message": "章节顺序与大纲不一致"})

        for node in flattened:
            if node["section_id"] not in section_map:
                issues.append(
                    {
                        "code": "section_missing",
                        "section_id": node["section_id"],
                        "message": f"缺少章节 {node['section_code']} {node['title']}",
                    }
                )
                continue
            section = section_map[node["section_id"]]
            if node["is_leaf"] and not (section.get("content") or "").strip():
                issues.append(
                    {
                        "code": "section_empty",
                        "section_id": node["section_id"],
                        "message": f"章节内容为空: {node['section_code']} {node['title']}",
                    }
                )
            if section.get("section_code") != node["section_code"]:
                warnings.append(
                    {
                        "code": "section_code_sync_needed",
                        "section_id": node["section_id"],
                        "message": f"章节编号已漂移: {node['section_code']}",
                    }
                )

    export_ready = len(issues) == 0
    return {
        "project_id": project_id,
        "valid": export_ready,
        "issues": issues,
        "warnings": warnings,
        "export_ready": export_ready,
    }


def _compile_document(project_id: int, source_type: str, source_meta: Dict[str, Any]) -> Dict[str, Any]:
    validation = _validate_project(project_id)
    if not validation["valid"]:
        raise HTTPException(status_code=409, detail={"message": "项目未通过校验", "validation": validation})

    outline = _get_outline_record(project_id)
    if not outline:
        raise HTTPException(status_code=404, detail="大纲不存在")

    section_map = {item["section_id"]: item for item in _list_sections(project_id)}
    compiled_parts: List[str] = []
    total_word_count = 0
    for node in _flatten_outline(outline["outline"]):
        section = section_map[node["section_id"]]
        heading_level = node["section_code"].count(".") + 1
        compiled_parts.append(f"{'#' * heading_level} {node['section_code']} {node['title']}\n")
        content = (section.get("content") or "").strip()
        if content:
            compiled_parts.append(f"\n{content}\n")
            total_word_count += section.get("word_count") or len(content)
        else:
            compiled_parts.append("\n")

    compiled_content = "\n".join(compiled_parts).strip() + "\n"
    with database.get_db_connection() as conn:
        now = _utcnow()
        conn.execute(
            """
            INSERT INTO documents_final (project_id, content, word_count, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (project_id, compiled_content, total_word_count, now, now),
        )
        conn.execute(
            "UPDATE projects SET status = ?, updated_at = ? WHERE id = ?",
            ("document_ready", now, project_id),
        )
        _record_event(
            conn,
            project_id,
            "document",
            str(project_id),
            "document.compiled",
            {
                "word_count": total_word_count,
                "outline_revision": outline["revision"],
                "source_type": source_type,
                "source_meta": source_meta,
            },
        )
        conn.commit()

    return {
        "project_id": project_id,
        "word_count": total_word_count,
        "content": compiled_content,
        "outline_revision": outline["revision"],
    }


def _get_generation_nodes(project_id: int) -> List[Dict[str, Any]]:
    outline = _get_outline_record(project_id)
    if not outline:
        raise HTTPException(status_code=404, detail="大纲不存在")
    return _flatten_outline(outline["outline"])


def _generate_section_content(project_id: int, section_id: str, options: V1SectionGenerateOptions) -> Dict[str, Any]:
    project = _project_or_404(project_id)
    if project.get("type") != "mock":
        _require_engine_configured()
    section = _get_section(project_id, section_id)
    if not section:
        raise HTTPException(status_code=404, detail="章节不存在")

    specs = database.get_specifications(project_id)
    ai_service = AIService()
    try:
        content = _ensure_engine_response_text(
            ai_service.generate_section(
                section_id=section_id,
                section_title=section["title"],
                writing_guide=section.get("writing_guide") or "",
                technical_specs=specs.get("technical", ""),
                scoring_criteria=specs.get("scoring", ""),
                word_count=options.word_count,
                chart_level=_chart_level_from_flag(options.enable_charts),
                image_level=_chart_level_from_flag(options.enable_images),
                table_level="中等",
                project_id=project_id,
                project_type=project.get("type", "normal"),
            )
        )
    except HTTPException:
        raise
    except Exception as exc:
        _raise_engine_request_failed(f"内置 AI 引擎调用失败: {exc}")

    with database.get_db_connection() as conn:
        conn.execute("BEGIN")
        updated = _upsert_section(
            conn,
            project_id=project_id,
            section_id=section_id,
            title=section["title"],
            section_code=section["section_code"],
            content=content,
            status="generated",
            writing_guide=section.get("writing_guide") or "",
            revision=section["revision"] + 1,
            source_type="engine",
            source_meta={"mode": "section_generate"},
        )
        conn.execute(
            "UPDATE projects SET status = ?, updated_at = ? WHERE id = ?",
            ("writing", _utcnow(), project_id),
        )
        _record_event(
            conn,
            project_id,
            "section",
            section_id,
            "section.generated",
            {"revision": updated["revision"], "word_count": updated["word_count"]},
        )
        conn.commit()
    return updated


def _run_document_generate_task(task_id: str, project_id: int, options: V1DocumentGenerateOptions) -> None:
    try:
        database.save_task(task_id, project_id, "document_generation_v1", "running", 5)
        generation_nodes = _get_generation_nodes(project_id)
        total = len(generation_nodes)
        for index, node in enumerate(generation_nodes, start=1):
            _generate_section_content(
                project_id,
                node["section_id"],
                V1SectionGenerateOptions(
                    enable_charts=options.enable_charts,
                    enable_images=options.enable_images,
                    word_count=options.word_count_per_section if node["is_leaf"] else 400,
                ),
            )
            progress = 10 + int((index / max(total, 1)) * 75)
            database.update_task(task_id, "running", progress, {"last_section_id": node["section_id"]})

        compiled = _compile_document(project_id, "engine", {"mode": "document_generate"})
        database.update_task(task_id, "completed", 100, {"word_count": compiled["word_count"]})
    except HTTPException as exc:
        database.update_task(task_id, "failed", 0, exc.detail)
    except Exception as exc:
        database.update_task(task_id, "failed", 0, str(exc))


def _run_extract_specs_task(task_id: str, project_id: int) -> None:
    try:
        database.update_task(task_id, "running", 10, {"message": "正在准备提取资料"})
        project = _project_or_404(project_id)
        documents = database.get_project_documents(project_id)
        if project.get("type") != "mock" and not documents:
            raise HTTPException(status_code=404, detail="No project document found")

        ai_service = AIService()
        if project.get("type") == "mock":
            specs = ai_service.extract_specifications(
                "",
                project_id=project_id,
                project_type="mock",
                status_callback=lambda message: database.update_task(
                    task_id, "running", 45, {"message": message}
                ),
            )
        else:
            document_content, _ = _extract_document_text(project_id, documents[0])
            specs = ai_service.extract_specifications(
                document_content,
                project_id=project_id,
                project_type=project.get("type", "normal"),
                status_callback=lambda message: database.update_task(
                    task_id, "running", 45, {"message": message}
                ),
            )

        database.save_specification(project_id, "technical", specs.get("technical", ""))
        database.save_specification(project_id, "scoring", specs.get("scoring", ""))
        database.update_project(project_id, "specs_ready")
        with database.get_db_connection() as conn:
            _record_event(conn, project_id, "specifications", str(project_id), "specifications.extracted", {})
            conn.commit()
        database.update_task(
            task_id,
            "completed",
            100,
            {
                "project_id": project_id,
                "technical": specs.get("technical", ""),
                "scoring": specs.get("scoring", ""),
            },
        )
    except ValueError as exc:
        database.update_task(task_id, "failed", 0, _engine_request_failed_payload(str(exc)))
    except HTTPException as exc:
        database.update_task(task_id, "failed", 0, exc.detail)
    except Exception as exc:
        database.update_task(task_id, "failed", 0, str(exc))


def _run_outline_generate_task(task_id: str, project_id: int) -> None:
    try:
        database.update_task(task_id, "running", 10, {"message": "正在准备大纲生成"})
        project = _project_or_404(project_id)
        specs = database.get_specifications(project_id)
        if not specs:
            raise HTTPException(status_code=404, detail="Specifications not found")

        raw_outline = _ensure_engine_response_text(
            AIService().generate_outline(
                technical_specs=specs.get("technical", ""),
                scoring_criteria=specs.get("scoring", ""),
                max_level=3,
                template="Agent V1",
                project_id=project_id,
                project_type=project.get("type", "normal"),
                status_callback=lambda message: database.update_task(
                    task_id, "running", 55, {"message": message}
                ),
            )
        )
        parsed = _parse_json(raw_outline, {})
        outline_items = parsed.get("outline") if isinstance(parsed, dict) else None
        if not isinstance(outline_items, list):
            _raise_engine_request_failed("Generated outline format is invalid", code="engine_response_invalid")
        result = _sync_outline(
            project_id,
            V1OutlinePut(outline=outline_items, source_type="engine", source_meta={"mode": "outline_generate_async"}),
        )
        database.update_task(task_id, "completed", 100, {"project_id": project_id, **result})
    except ValueError as exc:
        database.update_task(task_id, "failed", 0, _engine_request_failed_payload(str(exc)))
    except HTTPException as exc:
        database.update_task(task_id, "failed", 0, exc.detail)
    except Exception as exc:
        database.update_task(task_id, "failed", 0, str(exc))


def _run_section_generate_task(task_id: str, project_id: int, section_id: str, options: V1SectionGenerateOptions) -> None:
    try:
        database.update_task(task_id, "running", 5)
        updated = _generate_section_content(project_id, section_id, options)
        database.update_task(task_id, "completed", 100, {"project_id": project_id, "section": updated})
    except HTTPException as exc:
        database.update_task(task_id, "failed", 0, exc.detail)
    except Exception as exc:
        database.update_task(task_id, "failed", 0, str(exc))


def _create_export(project_id: int, export_format: str) -> Dict[str, Any]:
    _project_or_404(project_id)
    if export_format not in {"markdown", "word"}:
        raise HTTPException(status_code=400, detail="仅支持 markdown 或 word")

    validation = _validate_project(project_id)
    if not validation["valid"]:
        raise HTTPException(status_code=409, detail={"message": "项目未通过校验", "validation": validation})

    document = database.get_final_document(project_id)
    if not document:
        compiled = _compile_document(project_id, "system", {"reason": "export_without_snapshot"})
        document = {
            "content": compiled["content"],
            "word_count": compiled["word_count"],
        }

    export_id = f"exp_{uuid.uuid4().hex[:12]}"
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    base_name = f"agent_v1_{project_id}_{export_id}"
    if export_format == "markdown":
        filename = f"{base_name}.md"
        file_path = os.path.join(UPLOAD_FOLDER, filename)
        with open(file_path, "w", encoding="utf-8") as handle:
            handle.write(document["content"])
    else:
        filename = f"{base_name}.docx"
        file_path = os.path.join(UPLOAD_FOLDER, filename)
        success = document_processor.markdown_to_word(document["content"], file_path)
        if not success:
            raise HTTPException(status_code=500, detail="转换 Word 失败")

    with database.get_db_connection() as conn:
        now = _utcnow()
        conn.execute(
            """
            INSERT INTO exports (id, project_id, export_format, status, filename, file_path, created_at, updated_at)
            VALUES (?, ?, ?, 'completed', ?, ?, ?, ?)
            """,
            (export_id, project_id, export_format, filename, file_path, now, now),
        )
        conn.execute(
            "UPDATE projects SET status = ?, updated_at = ? WHERE id = ?",
            ("completed", now, project_id),
        )
        _record_event(
            conn,
            project_id,
            "export",
            export_id,
            "export.created",
            {"format": export_format, "filename": filename},
        )
        conn.commit()
    return _get_export(export_id)


def _get_export(export_id: str) -> Dict[str, Any]:
    with database.get_db_connection() as conn:
        row = conn.execute("SELECT * FROM exports WHERE id = ?", (export_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="导出不存在")
    item = dict(row)
    item["download_url"] = f"/api/v1/exports/{export_id}/download"
    return item


@router.post("/projects", status_code=201)
async def create_project(payload: V1ProjectCreate):
    project_id = database.create_project(payload.name, type=payload.type)
    with database.get_db_connection() as conn:
        _record_event(conn, project_id, "project", str(project_id), "project.created", {"type": payload.type})
        conn.commit()
    project = _project_or_404(project_id)
    return {"project_id": project_id, **project}


@router.get("/projects/{project_id}")
async def get_project(project_id: int):
    project = _project_or_404(project_id)
    project["status_summary"] = _status_summary(project_id)
    return project


@router.patch("/projects/{project_id}/status")
async def patch_project_status(project_id: int, payload: V1ProjectStatusPatch):
    _project_or_404(project_id)
    database.update_project(project_id, payload.status)
    with database.get_db_connection() as conn:
        _record_event(conn, project_id, "project", str(project_id), "project.status_updated", {"status": payload.status})
        conn.commit()
    return {"project_id": project_id, "status": payload.status}


@router.get("/projects/{project_id}/status-summary")
async def get_project_status_summary(project_id: int):
    return _status_summary(project_id)


@router.get("/capabilities")
async def get_capabilities():
    engine = _engine_capabilities()
    allowed_formats = get_allowed_extensions()
    parse_support = []
    for file_type in allowed_formats:
        parse_support.append(_document_parse_support(file_type))
    supported_source_types = [item["format"] for item in parse_support if item["supported"]]
    return {
        "ai_enabled": engine["enabled"],
        "parse_enabled": True,
        "supported_source_types": supported_source_types,
        "engine": engine,
        "source_document": {
            "upload_enabled": True,
            "download_enabled": True,
            "text_read_enabled": True,
            "formats": parse_support,
        },
        "workspace_mode": {
            "supported": True,
            "outline_sections_authoritative": True,
        },
    }


@router.post("/projects/{project_id}/source-document", status_code=201)
async def upload_source_document(project_id: int, file: UploadFile = File(...)):
    _project_or_404(project_id)
    if not document_processor.is_allowed_file(file.filename):
        raise HTTPException(status_code=400, detail="不支持的文件类型")

    file_path = document_processor.save_uploaded_file(file, UPLOAD_FOLDER)
    file_type = document_processor.get_file_extension(file.filename)
    document_id = database.save_document(project_id, file.filename, file_path, file_type)
    database.update_project(project_id, "source_ready")
    with database.get_db_connection() as conn:
        _record_event(
            conn,
            project_id,
            "source_document",
            str(document_id),
            "source_document.uploaded",
            {"filename": file.filename, "file_type": file_type},
        )
        conn.commit()
    return {
        "document_id": document_id,
        "filename": file.filename,
        "file_type": file_type,
        "status": "source_ready",
    }


@router.get("/projects/{project_id}/source-document")
async def get_source_document(project_id: int):
    _project_or_404(project_id)
    document = _get_latest_document(project_id)
    parse_support = _document_parse_support(document["file_type"])
    return {
        "document_id": document["id"],
        "filename": document["filename"],
        "file_type": document["file_type"],
        "created_at": document["created_at"],
        "download_url": f"/api/v1/projects/{project_id}/source-document/download",
        "text_url": f"/api/v1/projects/{project_id}/source-document/text",
        "parse_support": parse_support,
    }


@router.get("/projects/{project_id}/source-document/download")
async def download_source_document(project_id: int):
    _project_or_404(project_id)
    document = _get_latest_document(project_id)
    file_path = document.get("file_path") or ""
    if not file_path or not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="源文档文件不存在")
    return FileResponse(
        path=file_path,
        filename=document["filename"],
        media_type=_file_media_type(document.get("file_type"), document["filename"]),
    )


@router.get("/projects/{project_id}/source-document/text")
async def get_source_document_text(project_id: int):
    return _source_document_text_response(project_id)


@router.post("/projects/{project_id}/source-document:parse")
async def parse_source_document(project_id: int):
    return _source_document_text_response(project_id)


def _source_scoring_items(document):
    items = {}
    blocks = json.loads(document.get("docx_blocks") or "[]")
    tables = (block["rows"] for block in blocks if block["type"] == "table")
    for table_number, rows in enumerate(tables, 1):
        columns = None
        for row_number, row in enumerate(rows, 1):
            headers = [re.sub(r"\s+", "", value).strip("：:") for value in row]
            name_column = next((i for i, value in enumerate(headers) if value in {
                "评分项", "评分项目", "评审项目", "评审因素", "评分因素", "评审内容", "评分内容", "评分要素",
            }), None)
            score_column = next((i for i, value in enumerate(headers) if value in {
                "分值", "满分", "评分分值", "最高分", "标准分", "分值（分）", "分值(分)",
            }), None)
            if name_column is not None and score_column is not None:
                columns = name_column, score_column, row
                continue
            if columns is None:
                continue
            name_column, score_column, header = columns
            if len(row) <= max(name_column, score_column):
                continue
            title, score = row[name_column].strip(), row[score_column].strip()
            if not title or not re.search(r"\d", score):
                continue
            item_id = f"t{table_number}-r{row_number}"
            items[item_id] = {
                "item_id": item_id,
                "title": title,
                "score": score,
                "source": {"table": table_number, "row": row_number, "headers": header, "cells": row},
            }
    return items


def _scoring_document(project_id):
    _project_or_404(project_id)
    documents = database.get_project_documents(project_id)
    if not documents or documents[0]["file_type"].lower() != "docx":
        return None, {}
    document = documents[0]
    _extract_document_text(project_id, document)
    return document, _source_scoring_items(document)


@router.get("/projects/{project_id}/scoring-responses")
def get_scoring_responses(project_id: int):
    document, items = _scoring_document(project_id)
    if document is None:
        return {"document_id": None, "filename": None, "items": [], "sections": []}
    with database.get_db_connection() as conn:
        saved = {
            row["item_id"]: dict(row)
            for row in conn.execute("SELECT * FROM scoring_responses WHERE document_id = ?", (document["id"],))
        }
    sections = [
        {"section_id": section["section_id"], "title": section["title"], "code": section.get("display_id")}
        for section in database.get_sections(project_id)
    ]
    section_ids = {section["section_id"] for section in sections}
    for item_id, item in items.items():
        fields = saved.get(item_id, {"section_id": None, "status": "pending", "evidence": "", "revision": 0})
        item.update({key: fields[key] for key in ("section_id", "status", "evidence", "revision")})
        item["section_missing"] = bool(item["section_id"] and item["section_id"] not in section_ids)
    return {"document_id": document["id"], "filename": document["filename"], "items": list(items.values()), "sections": sections}


@router.put("/projects/{project_id}/scoring-responses/{item_id}")
def put_scoring_response(project_id: int, item_id: str, payload: ScoringResponsePut):
    document, items = _scoring_document(project_id)
    if document is None or document["id"] != payload.document_id:
        raise HTTPException(409, "源文件已更换，请重新打开评分响应表。")
    if item_id not in items:
        raise HTTPException(404, "评分项不存在。")
    if payload.status == "covered" and not payload.section_id:
        raise HTTPException(422, "标记已覆盖前，请关联一个响应章节。")
    with database.get_db_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        latest = conn.execute("SELECT MAX(id) FROM documents WHERE project_id = ?", (project_id,)).fetchone()[0]
        project = conn.execute("SELECT id FROM projects WHERE id = ?", (project_id,)).fetchone()
        if project is None or latest != payload.document_id:
            raise HTTPException(409, "源文件已更换，请重新打开评分响应表。")
        if payload.section_id and not conn.execute(
            "SELECT 1 FROM sections WHERE project_id = ? AND section_id = ?", (project_id, payload.section_id)
        ).fetchone():
            raise HTTPException(422, "关联章节不存在，请重新选择。")
        saved = conn.execute(
            "SELECT revision FROM scoring_responses WHERE document_id = ? AND item_id = ?",
            (payload.document_id, item_id),
        ).fetchone()
        if payload.revision != (saved["revision"] if saved else 0):
            raise HTTPException(409, "评分项已更新，请重新打开评分响应表。")
        revision = payload.revision + 1
        conn.execute(
            """INSERT INTO scoring_responses (document_id, item_id, section_id, status, evidence, revision)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(document_id, item_id) DO UPDATE SET section_id=excluded.section_id,
                   status=excluded.status, evidence=excluded.evidence, revision=excluded.revision""",
            (payload.document_id, item_id, payload.section_id, payload.status, payload.evidence, revision),
        )
        conn.commit()
    return {**items[item_id], **payload.model_dump(), "revision": revision, "section_missing": False}


@router.post("/projects/{project_id}/extract-specs")
async def extract_specs(project_id: int):
    project = _project_or_404(project_id)
    if project.get("type") != "mock" and not _engine_capabilities()["enabled"]:
        return _engine_not_configured_response()
    documents = database.get_project_documents(project_id)
    if project.get("type") != "mock" and not documents:
        raise HTTPException(status_code=404, detail="未找到项目文档")
    ai_service = AIService()
    if project.get("type") == "mock":
        specs = ai_service.extract_specifications("", project_id=project_id, project_type="mock")
    else:
        document = documents[0]
        document_content, _ = _extract_document_text(project_id, document)
        try:
            specs = ai_service.extract_specifications(
                document_content,
                project_id=project_id,
                project_type=project.get("type", "normal"),
            )
        except ValueError as exc:
            _raise_engine_request_from_value_error(exc)
        except HTTPException:
            raise
        except Exception as exc:
            _raise_engine_request_failed(f"内置 AI 引擎调用失败: {exc}")

    database.save_specification(project_id, "technical", specs.get("technical", ""))
    database.save_specification(project_id, "scoring", specs.get("scoring", ""))
    database.update_project(project_id, "specs_ready")
    with database.get_db_connection() as conn:
        _record_event(conn, project_id, "specifications", str(project_id), "specifications.extracted", {})
        conn.commit()
    return {
        "project_id": project_id,
        "technical": specs.get("technical", ""),
        "scoring": specs.get("scoring", ""),
    }


@router.get("/projects/{project_id}/specifications")
async def get_specifications(project_id: int):
    _project_or_404(project_id)
    specs = database.get_specifications(project_id)
    return {
        "project_id": project_id,
        "technical": specs.get("technical", ""),
        "scoring": specs.get("scoring", ""),
    }


@router.put("/projects/{project_id}/specifications")
async def put_specifications(project_id: int, payload: V1SpecificationsPut):
    _project_or_404(project_id)
    database.save_specification(project_id, "technical", payload.technical)
    database.save_specification(project_id, "scoring", payload.scoring)
    database.update_project(project_id, "specs_ready")
    with database.get_db_connection() as conn:
        _record_event(
            conn,
            project_id,
            "specifications",
            str(project_id),
            "specifications.saved",
            {"source_type": payload.source_type, "source_meta": payload.source_meta},
        )
        conn.commit()
    return {
        "project_id": project_id,
        "technical": payload.technical,
        "scoring": payload.scoring,
    }


@router.post("/projects/{project_id}/outline:generate")
async def generate_outline(project_id: int):
    project = _project_or_404(project_id)
    if project.get("type") != "mock" and not _engine_capabilities()["enabled"]:
        return _engine_not_configured_response()
    specs = database.get_specifications(project_id)
    if not specs:
        raise HTTPException(status_code=404, detail="技术指标或评分标准未找到")
    ai_service = AIService()
    try:
        raw_outline = _ensure_engine_response_text(
            ai_service.generate_outline(
                technical_specs=specs.get("technical", ""),
                scoring_criteria=specs.get("scoring", ""),
                max_level=3,
                template="Agent V1",
                project_id=project_id,
                project_type=project.get("type", "normal"),
            )
        )
    except HTTPException:
        raise
    except Exception as exc:
        _raise_engine_request_failed(f"内置 AI 引擎调用失败: {exc}")
    parsed = _parse_json(raw_outline, {})
    outline_items = parsed.get("outline") if isinstance(parsed, dict) else None
    if not isinstance(outline_items, list):
        _raise_engine_request_failed("生成的大纲格式无效", code="engine_response_invalid")
    return _sync_outline(project_id, V1OutlinePut(outline=outline_items, source_type="engine", source_meta={"mode": "outline_generate"}))


@router.get("/projects/{project_id}/outline")
async def get_outline(project_id: int):
    _project_or_404(project_id)
    outline = _get_outline_record(project_id)
    if not outline:
        raise HTTPException(status_code=404, detail="大纲不存在")
    return {
        "project_id": project_id,
        "outline": outline["outline"],
        "revision": outline["revision"],
        "max_level": outline["max_level"],
        "template": outline["template"],
    }


@router.put("/projects/{project_id}/outline")
async def put_outline(project_id: int, payload: V1OutlinePut):
    _project_or_404(project_id)
    result = _sync_outline(project_id, payload)
    return {"project_id": project_id, **result}


@router.get("/projects/{project_id}/sections")
async def list_sections(project_id: int):
    _project_or_404(project_id)
    return {"project_id": project_id, "sections": _list_sections(project_id)}


@router.get("/projects/{project_id}/sections/{section_id}")
async def get_section(project_id: int, section_id: str):
    _project_or_404(project_id)
    section = _get_section(project_id, section_id)
    if not section:
        raise HTTPException(status_code=404, detail="章节不存在")
    return section


@router.put("/projects/{project_id}/sections/{section_id}")
async def put_section(project_id: int, section_id: str, payload: V1SectionPut):
    _project_or_404(project_id)
    existing = _get_section(project_id, section_id)
    if not existing:
        raise HTTPException(status_code=404, detail="章节不存在")
    if payload.revision != existing["revision"]:
        raise HTTPException(status_code=409, detail="章节 revision 冲突")

    with database.get_db_connection() as conn:
        conn.execute("BEGIN")
        updated = _upsert_section(
            conn,
            project_id=project_id,
            section_id=section_id,
            title=payload.title or existing["title"],
            section_code=existing["section_code"],
            content=payload.content,
            status=payload.status,
            writing_guide=payload.writing_guide if payload.writing_guide is not None else existing.get("writing_guide") or "",
            revision=existing["revision"] + 1,
            source_type=payload.source_type,
            source_meta=payload.source_meta,
        )
        conn.execute("UPDATE projects SET status = ?, updated_at = ? WHERE id = ?", ("writing", _utcnow(), project_id))
        _record_event(
            conn,
            project_id,
            "section",
            section_id,
            "section.updated",
            {"revision": updated["revision"], "source_type": payload.source_type, "source_meta": payload.source_meta},
        )
        conn.commit()
    return updated


@router.post("/projects/{project_id}/sections:bulk-upsert")
async def bulk_upsert_sections(project_id: int, payload: V1BulkSectionsPut):
    _project_or_404(project_id)
    existing_sections = {item["section_id"]: item for item in _list_sections(project_id)}
    missing_ids = [item.section_id for item in payload.sections if item.section_id not in existing_sections]
    if missing_ids:
        raise HTTPException(status_code=404, detail={"message": "存在未知章节", "section_ids": missing_ids})

    with database.get_db_connection() as conn:
        conn.execute("BEGIN")
        updated_sections = []
        for item in payload.sections:
            existing = existing_sections[item.section_id]
            if item.revision != existing["revision"]:
                conn.rollback()
                raise HTTPException(
                    status_code=409,
                    detail={"message": "章节 revision 冲突", "section_id": item.section_id},
                )
            updated = _upsert_section(
                conn,
                project_id=project_id,
                section_id=item.section_id,
                title=item.title or existing["title"],
                section_code=existing["section_code"],
                content=item.content,
                status=item.status,
                writing_guide=item.writing_guide if item.writing_guide is not None else existing.get("writing_guide") or "",
                revision=existing["revision"] + 1,
                source_type=item.source_type,
                source_meta=item.source_meta,
            )
            updated_sections.append(updated)
            _record_event(
                conn,
                project_id,
                "section",
                item.section_id,
                "section.bulk_upserted",
                {"revision": updated["revision"], "source_type": item.source_type},
            )
        conn.execute("UPDATE projects SET status = ?, updated_at = ? WHERE id = ?", ("writing", _utcnow(), project_id))
        conn.commit()
    return {"project_id": project_id, "sections": [_get_section(project_id, item.section_id) for item in payload.sections]}


@router.post("/projects/{project_id}/sections/{section_id}:generate")
async def generate_section(project_id: int, section_id: str, payload: V1SectionGenerateRequest):
    project = _project_or_404(project_id)
    if project.get("type") != "mock" and not _engine_capabilities()["enabled"]:
        return _engine_not_configured_response()
    updated = _generate_section_content(project_id, section_id, payload.options)
    return {"project_id": project_id, "section": updated}


@router.post("/projects/{project_id}/extract-specs:async")
async def extract_specs_async(project_id: int, background_tasks: BackgroundTasks):
    project = _project_or_404(project_id)
    if project.get("type") != "mock" and not _engine_capabilities()["enabled"]:
        return _engine_not_configured_response()
    if project.get("type") != "mock" and not database.get_project_documents(project_id):
        raise HTTPException(status_code=404, detail="No project document found")
    task_id = f"task_{uuid.uuid4().hex}"
    database.save_task(task_id, project_id, "specification_extraction_v1", "queued", 0)
    background_tasks.add_task(_run_extract_specs_task, task_id, project_id)
    return {"project_id": project_id, "task_id": task_id}


@router.post("/projects/{project_id}/outline:generate:async")
async def generate_outline_async(project_id: int, background_tasks: BackgroundTasks):
    project = _project_or_404(project_id)
    if project.get("type") != "mock" and not _engine_capabilities()["enabled"]:
        return _engine_not_configured_response()
    if not database.get_specifications(project_id):
        raise HTTPException(status_code=404, detail="Specifications not found")
    task_id = f"task_{uuid.uuid4().hex}"
    database.save_task(task_id, project_id, "outline_generation_v1", "queued", 0)
    background_tasks.add_task(_run_outline_generate_task, task_id, project_id)
    return {"project_id": project_id, "task_id": task_id}


@router.post("/projects/{project_id}/sections/{section_id}:generate:async")
async def generate_section_async(
    project_id: int,
    section_id: str,
    payload: V1SectionGenerateRequest,
    background_tasks: BackgroundTasks,
):
    project = _project_or_404(project_id)
    if project.get("type") != "mock" and not _engine_capabilities()["enabled"]:
        return _engine_not_configured_response()
    if not _get_section(project_id, section_id):
        raise HTTPException(status_code=404, detail="Section not found")
    task_id = f"task_{uuid.uuid4().hex}"
    database.save_task(task_id, project_id, "section_generation_v1", "queued", 0)
    background_tasks.add_task(_run_section_generate_task, task_id, project_id, section_id, payload.options)
    return {"project_id": project_id, "task_id": task_id}


@router.post("/projects/{project_id}/document:generate")
async def generate_document(project_id: int, payload: V1DocumentGenerateRequest, background_tasks: BackgroundTasks):
    project = _project_or_404(project_id)
    if project.get("type") != "mock" and not _engine_capabilities()["enabled"]:
        return _engine_not_configured_response()
    if not _get_outline_record(project_id):
        raise HTTPException(status_code=404, detail="大纲不存在")
    task_id = f"task_{uuid.uuid4().hex}"
    database.save_task(task_id, project_id, "document_generation_v1", "queued", 0)
    background_tasks.add_task(_run_document_generate_task, task_id, project_id, payload.options)
    return {"project_id": project_id, "task_id": task_id}


@router.post("/projects/{project_id}/document:compile")
async def compile_document(project_id: int):
    _project_or_404(project_id)
    return _compile_document(project_id, "agent", {"mode": "manual_compile"})


@router.get("/projects/{project_id}/document")
async def get_document(project_id: int):
    _project_or_404(project_id)
    document = database.get_final_document(project_id)
    if not document:
        raise HTTPException(status_code=404, detail="文档不存在")
    return {
        "project_id": project_id,
        "content": document["content"],
        "word_count": document["word_count"],
        "created_at": document["created_at"],
        "updated_at": document["updated_at"],
    }


@router.post("/projects/{project_id}/validate")
async def validate_project(project_id: int):
    _project_or_404(project_id)
    result = _validate_project(project_id)
    with database.get_db_connection() as conn:
        _record_event(conn, project_id, "project", str(project_id), "project.validated", {"valid": result["valid"]})
        conn.commit()
    return result


@router.get("/projects/{project_id}/events")
async def list_events(project_id: int):
    _project_or_404(project_id)
    with database.get_db_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM events WHERE project_id = ? ORDER BY id DESC LIMIT 100",
            (project_id,),
        ).fetchall()
    events = []
    for row in rows:
        item = dict(row)
        item["payload"] = _parse_json(item.get("payload"), {})
        events.append(item)
    return {"project_id": project_id, "events": events}


@router.post("/projects/{project_id}/exports", status_code=201)
async def create_export(project_id: int, payload: V1ExportCreate):
    return _create_export(project_id, payload.format)


@router.get("/exports/{export_id}")
async def get_export(export_id: str):
    return _get_export(export_id)


@router.get("/exports/{export_id}/download")
async def download_export(export_id: str):
    export = _get_export(export_id)
    if export.get("status") != "completed" or not export.get("file_path") or not os.path.exists(export["file_path"]):
        raise HTTPException(status_code=404, detail="导出文件不存在")
    return FileResponse(
        path=export["file_path"],
        filename=export["filename"],
        media_type=_file_media_type(export.get("export_format"), export["filename"]),
    )


@router.get("/tasks/{task_id}")
async def get_task(task_id: str):
    task = database.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    return {
        "task_id": task["id"],
        "status": task["status"],
        "progress": task["progress"],
        "result": task["result"],
    }


ensure_agent_v1_schema()
