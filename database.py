import os
import sys
import json
import sqlite3
from datetime import datetime, timedelta
from contextlib import contextmanager

from config import config, resolve_app_data_path

# 数据库路径
DB_PATH = "aibid.db"

def get_db_path():
    """从配置文件获取数据库路径"""
    db_path = config.get('database', 'path', DB_PATH)
    return resolve_app_data_path(db_path)

@contextmanager
def get_db_connection():
    """获取数据库连接"""
    db_path = get_db_path()
    db_dir = os.path.dirname(db_path)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()

def init_db():
    """初始化数据库，创建所需表格"""
    db_path = get_db_path()
    
    # 检查数据库文件是否存在，如果存在则不重新创建表
    # Keep running the CREATE TABLE IF NOT EXISTS statements even when the
    # database file already exists, so partially initialized databases heal
    # themselves on the next startup.
    
    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        # 创建projects表
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            status TEXT DEFAULT 'draft',
            type TEXT NOT NULL
        )
        ''')
        
        # 创建documents表
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            filename TEXT NOT NULL,
            file_path TEXT NOT NULL,
            file_type TEXT NOT NULL,
            content TEXT,
            docx_blocks TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE
        )
        ''')

        cursor.execute('''
        CREATE TABLE IF NOT EXISTS scoring_responses (
            document_id INTEGER NOT NULL,
            item_id TEXT NOT NULL,
            section_id TEXT,
            status TEXT NOT NULL,
            evidence TEXT NOT NULL,
            revision INTEGER NOT NULL,
            PRIMARY KEY (document_id, item_id),
            FOREIGN KEY (document_id) REFERENCES documents (id) ON DELETE CASCADE
        )
        ''')
        
        # 创建specifications表
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS specifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            spec_type TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE
        )
        ''')
        
        # 创建outlines表
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS outlines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            max_level INTEGER DEFAULT 3,
            template TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE
        )
        ''')
        
        # 创建sections表
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS sections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            section_id TEXT NOT NULL,
            title TEXT NOT NULL,
            content TEXT,
            word_count INTEGER DEFAULT 0,
            status TEXT DEFAULT 'pending',
            writing_guide TEXT,
            display_id TEXT,
            sort_path TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE
        )
        ''')
        
        # 创建documents_final表
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS documents_final (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            word_count INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE
        )
        ''')
        
        # 创建tasks表
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS tasks (
            id TEXT PRIMARY KEY,
            project_id INTEGER NOT NULL,
            type TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'running',
            progress INTEGER NOT NULL DEFAULT 0,
            result TEXT,
            cancelled INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE
        )
        ''')
        
        conn.commit()

def upgrade_db():
    """数据库升级，添加新字段"""
    with get_db_connection() as conn:
        cursor = conn.cursor()

        columns = {column["name"] for column in cursor.execute("PRAGMA table_info(documents)")}
        if "docx_blocks" not in columns:
            cursor.execute("ALTER TABLE documents ADD COLUMN docx_blocks TEXT")
            conn.commit()

        # 检查sections表结构，补齐较新的章节排序字段
        cursor.execute("PRAGMA table_info(sections)")
        section_columns = [column[1] for column in cursor.fetchall()]

        if 'display_id' not in section_columns:
            try:
                cursor.execute("ALTER TABLE sections ADD COLUMN display_id TEXT")
                conn.commit()
                print("数据库升级成功：sections表添加display_id字段")
            except Exception as e:
                print(f"数据库升级失败：{str(e)}")

        if 'sort_path' not in section_columns:
            try:
                cursor.execute("ALTER TABLE sections ADD COLUMN sort_path TEXT")
                conn.commit()
                print("数据库升级成功：sections表添加sort_path字段")
            except Exception as e:
                print(f"数据库升级失败：{str(e)}")

        # 检查tasks表是否有cancelled字段，没有则添加
        cursor.execute("PRAGMA table_info(tasks)")
        columns = [column[1] for column in cursor.fetchall()]

        if 'cancelled' not in columns:
            try:
                cursor.execute("ALTER TABLE tasks ADD COLUMN cancelled INTEGER NOT NULL DEFAULT 0")
                conn.commit()
                print("数据库升级成功：tasks表添加cancelled字段")
            except Exception as e:
                print(f"数据库升级失败：{str(e)}")

# 项目相关操作
def create_project(name, type="normal"):
    """创建新项目，支持指定项目类型"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO projects (name, type) VALUES (?, ?)",
            (name, type)
        )
        conn.commit()
        return cursor.lastrowid

def get_projects():
    """获取所有项目"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, name, created_at, updated_at, status, type FROM projects ORDER BY created_at DESC")
        projects = [dict(row) for row in cursor.fetchall()]
        
        # 为每个项目添加数据状态判断
        for project in projects:
            project_id = project['id']
            
            # 判断是否有提取结果（specifications）
            cursor.execute("SELECT COUNT(*) as count FROM specifications WHERE project_id = ?", (project_id,))
            project['has_specs'] = cursor.fetchone()['count'] > 0
            
            # 判断是否有大纲
            cursor.execute("SELECT COUNT(*) as count FROM outlines WHERE project_id = ?", (project_id,))
            project['has_outline'] = cursor.fetchone()['count'] > 0
            
            # 判断是否有章节内容
            cursor.execute("SELECT COUNT(*) as count FROM sections WHERE project_id = ? AND content IS NOT NULL AND content != ''", (project_id,))
            project['has_sections'] = cursor.fetchone()['count'] > 0
            
            # 判断是否有最终文档
            cursor.execute("SELECT COUNT(*) as count FROM documents_final WHERE project_id = ?", (project_id,))
            project['has_final'] = cursor.fetchone()['count'] > 0

            # 查询最新的文档生成任务状态
            cursor.execute("""
                SELECT id, status, progress
                FROM tasks
                WHERE project_id = ? AND type = 'document_generation'
                ORDER BY created_at DESC
                LIMIT 1
            """, (project_id,))
            task = cursor.fetchone()
            if task:
                project['task'] = dict(task)
            else:
                project['task'] = None

            # 查询章节统计信息
            cursor.execute("SELECT COUNT(*) as count FROM sections WHERE project_id = ?", (project_id,))
            project['sections_total'] = cursor.fetchone()['count']

            cursor.execute("SELECT COUNT(*) as count FROM sections WHERE project_id = ? AND status = 'completed'", (project_id,))
            project['sections_completed'] = cursor.fetchone()['count']

        return projects

def get_project(project_id):
    """获取特定项目详情"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, name, created_at, updated_at, status, type FROM projects WHERE id = ?", (project_id,))
        project = cursor.fetchone()
        if project:
            project = dict(project)

            # 添加数据状态字段（与get_all_projects保持一致）
            cursor.execute("SELECT COUNT(*) as count FROM specifications WHERE project_id = ?", (project_id,))
            project['has_specs'] = cursor.fetchone()['count'] > 0

            cursor.execute("SELECT COUNT(*) as count FROM outlines WHERE project_id = ?", (project_id,))
            project['has_outline'] = cursor.fetchone()['count'] > 0

            cursor.execute("SELECT COUNT(*) as count FROM sections WHERE project_id = ? AND content IS NOT NULL AND content != ''", (project_id,))
            project['has_sections'] = cursor.fetchone()['count'] > 0

            cursor.execute("SELECT COUNT(*) as count FROM documents_final WHERE project_id = ?", (project_id,))
            project['has_final'] = cursor.fetchone()['count'] > 0

            return project
        return None

def update_project(project_id, status=None):
    """更新项目状态"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        if status:
            cursor.execute(
                "UPDATE projects SET status = ?, updated_at = ? WHERE id = ?",
                (status, datetime.now().isoformat(), project_id)
            )
        else:
            cursor.execute(
                "UPDATE projects SET updated_at = ? WHERE id = ?",
                (datetime.now().isoformat(), project_id)
            )
        conn.commit()
        return cursor.rowcount > 0

def delete_project(project_id):
    """删除项目"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM scoring_responses WHERE document_id IN (SELECT id FROM documents WHERE project_id = ?)",
            (project_id,),
        )
        cursor.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        conn.commit()
        return True

# 文档相关操作
def save_document(project_id, filename, file_path, file_type):
    """保存上传的文档信息"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO documents (project_id, filename, file_path, file_type) VALUES (?, ?, ?, ?)",
            (project_id, filename, file_path, file_type)
        )
        conn.commit()
        return cursor.lastrowid

def update_document_content(document_id, content, *, docx_blocks=None):
    """更新文档内容"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE documents SET content = ?, docx_blocks = COALESCE(?, docx_blocks) WHERE id = ?",
            (content, json.dumps(docx_blocks, ensure_ascii=False) if docx_blocks is not None else None, document_id)
        )
        conn.commit()
        return cursor.rowcount > 0

def get_project_documents(project_id):
    """获取项目的所有文档（按上传时间倒序排列）"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM documents WHERE project_id = ? ORDER BY id DESC", (project_id,))
        return [dict(row) for row in cursor.fetchall()]

# 规格相关操作
def save_specification(project_id, spec_type, content):
    """保存技术指标或评分标准"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        # 检查是否已存在
        cursor.execute(
            "SELECT id FROM specifications WHERE project_id = ? AND spec_type = ?",
            (project_id, spec_type)
        )
        existing = cursor.fetchone()
        
        if existing:
            # 更新现有记录
            cursor.execute(
                "UPDATE specifications SET content = ?, updated_at = ? WHERE id = ?",
                (content, datetime.now().isoformat(), existing['id'])
            )
            conn.commit()
            return existing['id']
        else:
            # 创建新记录
            cursor.execute(
                "INSERT INTO specifications (project_id, spec_type, content) VALUES (?, ?, ?)",
                (project_id, spec_type, content)
            )
            conn.commit()
            return cursor.lastrowid

def get_specifications(project_id):
    """获取项目的技术指标和评分标准"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM specifications WHERE project_id = ?",
            (project_id,)
        )
        specs = {}
        for row in cursor.fetchall():
            specs[row['spec_type']] = row['content']
        return specs

# 大纲相关操作
def save_outline(project_id, content, max_level, template):
    """保存大纲"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        # 检查是否已存在
        cursor.execute(
            "SELECT * FROM outlines WHERE project_id = ?",
            (project_id,)
        )
        existing = cursor.fetchone()
        
        if existing:
            # 更新现有记录
            changed = any(existing[key] != value for key, value in [('content', content), ('max_level', max_level), ('template', template)])
            revision_update = ", revision = COALESCE(revision, 0) + 1" if changed and 'revision' in existing.keys() else ""
            cursor.execute(
                f"UPDATE outlines SET content = ?, max_level = ?, template = ?, updated_at = ?{revision_update} WHERE id = ?",
                (content, max_level, template, datetime.now().isoformat(), existing['id'])
            )
            conn.commit()
            return existing['id']
        else:
            # 创建新记录
            cursor.execute(
                "INSERT INTO outlines (project_id, content, max_level, template) VALUES (?, ?, ?, ?)",
                (project_id, content, max_level, template)
            )
            conn.commit()
            return cursor.lastrowid

def get_outline(project_id):
    """获取项目大纲"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM outlines WHERE project_id = ?",
            (project_id,)
        )
        outline = cursor.fetchone()
        if outline:
            return dict(outline)
        return None

# 章节相关操作
def save_section(project_id, section_id, title, content=None, word_count=0, status='pending', writing_guide=None, display_id=None, sort_path=None):
    """保存章节内容
    
    Args:
        project_id: 项目ID
        section_id: 章节UUID
        title: 章节标题
        content: 章节内容
        word_count: 字数
        status: 状态
        writing_guide: 撰写要求
        display_id: 显示编号（如 "1.2.3"）
        sort_path: 排序路径（如 "001.002.003."）
    """
    with get_db_connection() as conn:
        cursor = conn.cursor()
        # 检查是否已存在
        cursor.execute(
            "SELECT * FROM sections WHERE project_id = ? AND section_id = ?",
            (project_id, section_id)
        )
        existing = cursor.fetchone()
        
        if existing:
            # 更新现有记录
            update_fields = ["title = ?", "content = ?", "word_count = ?", "status = ?", "writing_guide = ?", "updated_at = ?"]
            update_values = [title, content, word_count, status, writing_guide, datetime.now().isoformat()]
            
            # 如果提供了display_id和sort_path，也更新
            if display_id is not None:
                update_fields.append("display_id = ?")
                update_values.append(display_id)
            if sort_path is not None:
                update_fields.append("sort_path = ?")
                update_values.append(sort_path)
            
            # GUI writes participate in the existing Agent revision contract.
            # Legacy databases without that optional column remain supported.
            changed = any(existing[key] != value for key, value in [
                ('title', title), ('content', content), ('word_count', word_count),
                ('status', status), ('writing_guide', writing_guide),
            ])
            changed = changed or (display_id is not None and existing['display_id'] != display_id)
            changed = changed or (sort_path is not None and existing['sort_path'] != sort_path)
            if changed and 'revision' in existing.keys():
                update_fields.append("revision = COALESCE(revision, 0) + 1")

            update_values.append(existing['id'])
            
            cursor.execute(
                f"UPDATE sections SET {', '.join(update_fields)} WHERE id = ?",
                tuple(update_values)
            )
            conn.commit()
            return existing['id']
        else:
            # 创建新记录
            cursor.execute(
                "INSERT INTO sections (project_id, section_id, title, content, word_count, status, writing_guide, display_id, sort_path) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (project_id, section_id, title, content, word_count, status, writing_guide, display_id, sort_path)
            )
            conn.commit()
            return cursor.lastrowid

def _section_display_fields(row):
    """Adapt stable Agent IDs to the legacy GUI's display/sort fields."""
    section = dict(row)
    code = section.get('section_code') or ''
    parts = code.split('.')
    # Earlier V1 schema backfills used the opaque section ID as section_code.
    # Only a numeric hierarchy is authoritative for legacy display ordering.
    if code and all(part.isdigit() for part in parts):
        section['display_id'] = code
        section['sort_path'] = '.'.join(part.zfill(3) for part in parts) + '.'
    elif not section.get('sort_path'):
        display_parts = (section.get('display_id') or '').split('.')
        if all(part.isdigit() for part in display_parts):
            section['sort_path'] = '.'.join(part.zfill(3) for part in display_parts) + '.'
    return section


def get_sections(project_id):
    """获取项目的所有章节"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM sections WHERE project_id = ? ORDER BY sort_path",
            (project_id,)
        )
        sections = [_section_display_fields(row) for row in cursor.fetchall()]
        return sorted(sections, key=lambda section: section.get('sort_path') or '')

def get_section(project_id, section_id):
    """获取特定章节"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM sections WHERE project_id = ? AND section_id = ?",
            (project_id, section_id)
        )
        section = cursor.fetchone()
        if section:
            return _section_display_fields(section)
        return None

def sync_sections_to_outline(project_id):
    """将sections表的数据同步回outline表的JSON
    
    用于在增删改章节后更新大纲JSON，保持两边数据一致
    """
    import json
    
    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        # 获取所有章节
        sections = get_sections(project_id)
        
        # Empty projects must clear the persisted outline as well.
        
        # 根据sort_path重建树形结构
        def build_tree(sections_list):
            """根据sort_path重建树形结构"""
            tree = []
            section_map = {}
            
            # 按sort_path排序
            sorted_sections = sorted(sections_list, key=lambda x: x.get('sort_path', ''))
            
            for section in sorted_sections:
                node = {
                    'id': section['section_id'],
                    'section_id': section['section_id'],
                    'section_code': section.get('display_id') or section.get('section_code') or '',
                    'display_id': section.get('display_id', ''),
                    'sort_path': section.get('sort_path', ''),
                    'title': section['title'],
                    'writing_guide': section.get('writing_guide', ''),
                    'children': []
                }
                
                section_map[section['section_id']] = node
                
                # 判断是否为顶级节点（sort_path只有一个点）
                sort_path = section.get('sort_path', '')
                if sort_path.count('.') == 1:
                    tree.append(node)
                else:
                    # 找到父节点
                    parent_sort_path = '.'.join(sort_path.split('.')[:-2]) + '.'
                    for sid, snode in section_map.items():
                        if snode.get('sort_path') == parent_sort_path:
                            snode['children'].append(node)
                            break
            
            return tree
        
        # Keep Agent display codes aligned with legacy GUI mutations.
        if any(column['name'] == 'section_code' for column in conn.execute("PRAGMA table_info(sections)")):
            for section in sections:
                conn.execute("UPDATE sections SET section_code = ? WHERE project_id = ? AND section_id = ?",
                             (section.get('display_id') or section.get('section_code') or section['section_id'], project_id, section['section_id']))
            conn.commit()

        # 构建树形结构
        outline_tree = build_tree(sections)
        
        # 获取现有outline信息
        outline = get_outline(project_id)
        if outline:
            # 更新outline的JSON内容
            outline_json = json.dumps({'outline': outline_tree}, ensure_ascii=False)
            save_outline(
                project_id=project_id,
                content=outline_json,
                max_level=outline.get('max_level', 3),
                template=outline.get('template', '标准投标书模板')
            )

def refresh_final_document_from_sections(project_id):
    """Refresh an existing delivery snapshot after a GUI chapter edit."""
    import json
    snapshot = get_final_document(project_id)
    if not snapshot:
        return
    outline = get_outline(project_id)
    if not outline:
        return
    content = json.loads(outline['content'])
    items = content.get('outline', []) if isinstance(content, dict) else content
    sections = {section['section_id']: section for section in get_sections(project_id)}
    parts = []
    word_count = 0

    def append_nodes(nodes, depth=1):
        nonlocal word_count
        for node in nodes:
            section = sections.get(node.get('id') or node.get('section_id'))
            code = node.get('section_code') or node.get('display_id') or (section or {}).get('display_id') or ''
            title = node.get('title') or (section or {}).get('title') or ''
            numbered_title = f"{code} {title}".strip()
            parts.append(f"{'#' * min(depth, 6)} {numbered_title}\n")
            if section and (section.get('content') or '').strip():
                parts.append(section['content'] + '\n')
                word_count += section.get('word_count') or 0
            append_nodes(node.get('children') or [], depth + 1)

    append_nodes(items)
    with get_db_connection() as conn:
        conn.execute(
            "UPDATE documents_final SET content = ?, word_count = ?, updated_at = ? WHERE id = ? AND project_id = ?",
            ('\n'.join(parts), word_count, datetime.now().isoformat(), snapshot['id'], project_id),
        )
        conn.commit()


# 最终文档相关操作
def save_final_document(project_id, content, word_count=0):
    """保存最终文档"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        # 检查是否已存在
        cursor.execute(
            "SELECT id FROM documents_final WHERE project_id = ?",
            (project_id,)
        )
        existing = cursor.fetchone()
        
        if existing:
            # 更新现有记录
            cursor.execute(
                "UPDATE documents_final SET content = ?, word_count = ?, updated_at = ? WHERE id = ?",
                (content, word_count, datetime.now().isoformat(), existing['id'])
            )
            conn.commit()
            return existing['id']
        else:
            # 创建新记录
            cursor.execute(
                "INSERT INTO documents_final (project_id, content, word_count) VALUES (?, ?, ?)",
                (project_id, content, word_count)
            )
            conn.commit()
            return cursor.lastrowid

def get_final_document(project_id):
    """获取最终文档"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM documents_final WHERE project_id = ? ORDER BY created_at DESC LIMIT 1",
            (project_id,)
        )
        document = cursor.fetchone()
        if document:
            return dict(document)
        return None

# 任务相关操作
def save_task(task_id, project_id, task_type, status="running", progress=0, result=None):
    """保存任务状态"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT OR REPLACE INTO tasks (id, project_id, type, status, progress, result, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (task_id, project_id, task_type, status, progress, json.dumps(result) if result else None, datetime.now().isoformat(), datetime.now().isoformat())
        )
        conn.commit()
        return task_id

def update_task(task_id, status=None, progress=None, result=None):
    """更新任务状态"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        # 构建更新语句
        update_fields = []
        params = []
        
        if status is not None:
            update_fields.append("status = ?")
            params.append(status)
        
        if progress is not None:
            update_fields.append("progress = ?")
            params.append(progress)
        
        if result is not None:
            update_fields.append("result = ?")
            params.append(json.dumps(result) if result else None)
        
        update_fields.append("updated_at = ?")
        params.append(datetime.now().isoformat())
        
        # 添加任务ID
        params.append(task_id)
        
        # 执行更新
        cursor.execute(
            f"UPDATE tasks SET {', '.join(update_fields)} WHERE id = ?",
            params
        )
        conn.commit()
        return cursor.rowcount > 0

def get_task(task_id):
    """获取任务状态"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM tasks WHERE id = ?", (task_id,))
        task = cursor.fetchone()
        if task:
            task_dict = dict(task)
            # 解析JSON结果
            if task_dict.get("result"):
                try:
                    task_dict["result"] = json.loads(task_dict["result"])
                except:
                    pass
            return task_dict
        return None

def get_active_task(project_id, task_type, stale_after_seconds=1800):
    """Return the latest queued/running task for a project and task type."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        now = datetime.now()
        stale_cutoff = (now - timedelta(seconds=stale_after_seconds)).isoformat()
        cursor.execute(
            """
            UPDATE tasks
            SET status = ?,
                progress = ?,
                result = ?,
                updated_at = ?
            WHERE project_id = ?
              AND type = ?
              AND status IN ('queued', 'running')
              AND cancelled = 0
              AND COALESCE(updated_at, created_at) < ?
            """,
            (
                "failed",
                0,
                json.dumps({
                    "error_code": "task_stale",
                    "message": "Previous active task expired before completion",
                }),
                now.isoformat(),
                project_id,
                task_type,
                stale_cutoff,
            ),
        )
        conn.commit()
        cursor.execute(
            """
            SELECT * FROM tasks
            WHERE project_id = ?
              AND type = ?
              AND status IN ('queued', 'running')
              AND cancelled = 0
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (project_id, task_type),
        )
        task = cursor.fetchone()
        if task:
            task_dict = dict(task)
            if task_dict.get("result"):
                try:
                    task_dict["result"] = json.loads(task_dict["result"])
                except:
                    pass
            return task_dict
        return None

def cancel_task(task_id):
    """取消任务"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE tasks SET cancelled = 1, updated_at = ? WHERE id = ?",
            (datetime.now().isoformat(), task_id)
        )
        conn.commit()
        return cursor.rowcount > 0

def get_project_tasks(project_id):
    """获取项目的所有任务"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM tasks WHERE project_id = ? ORDER BY created_at DESC", (project_id,))
        tasks = [dict(row) for row in cursor.fetchall()]
        
        # 解析JSON结果
        for task in tasks:
            if task.get("result"):
                try:
                    task["result"] = json.loads(task["result"])
                except:
                    pass
        
        return tasks

# 初始化数据库
if __name__ == "__main__":
    init_db()
