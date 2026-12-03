import os
import html
import sys
from pathlib import Path
import PyPDF2
from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
import json
import requests
from config import get_timeout_settings, config, get_resource_path

def get_chromium_paths():
    """获取独立Chromium和ChromeDriver的路径,兼容打包后运行"""
    # 从配置文件获取路径配置
    mermaid_config = config.get('mermaid', default={})
    chromium_config = mermaid_config.get('chromium', {})
    
    # 获取相对路径配置
    binary_relative = chromium_config.get('binary_path', '')
    driver_relative = chromium_config.get('driver_path', '')
    
    # 使用 get_resource_path 获取绝对路径,支持打包环境
    binary_path = get_resource_path(binary_relative)
    driver_path = get_resource_path(driver_relative)
    
    return binary_path, driver_path

def get_allowed_extensions():
    """从配置文件获取允许的文件扩展名"""
    try:
        config_path = get_resource_path('config/config.json')
        with open(config_path, 'r', encoding='utf-8') as f:
            cfg = json.load(f)
            return cfg.get('app', {}).get('allowed_extensions', ['pdf', 'doc', 'docx'])
    except Exception:
        return ['pdf', 'doc', 'docx']

def get_file_extension(filename):
    """获取文件扩展名"""
    return filename.rsplit('.', 1)[1].lower() if '.' in filename else ''

def is_allowed_file(filename):
    """检查文件是否允许上传"""
    allowed_extensions = get_allowed_extensions()
    return get_file_extension(filename) in allowed_extensions

def extract_text_from_pdf(file_path):
    """从PDF文件中提取文本"""
    text = ""
    try:
        with open(file_path, 'rb') as file:
            pdf_reader = PyPDF2.PdfReader(file)
            for page_num in range(len(pdf_reader.pages)):
                page = pdf_reader.pages[page_num]
                text += page.extract_text() + ""
    except Exception as e:
        print(f"提取PDF文本时出错: {str(e)}")
    return text

def read_docx_blocks(file_path):
    """Read paragraphs and table grids in their order in the main document."""
    return list(_read_docx_container(Document(file_path)))


def _read_docx_container(container):
    for block in container.iter_inner_content():
        if isinstance(block, Table):
            rows = []
            for row in block.rows:
                cells = [''] * row.grid_cols_before
                for cell in row.cells:
                    cells.append(docx_blocks_text(_read_docx_container(cell)))
                cells.extend([''] * row.grid_cols_after)
                rows.append(cells)
            yield {"type": "table", "rows": rows}
        elif block.text.strip():
            yield {"type": "paragraph", "text": block.text}


def docx_blocks_text(blocks):
    return "\n\n".join(
        block["text"] if block["type"] == "paragraph" else
        "\n".join("\t".join(" / ".join(cell.splitlines()) for cell in row) for row in block["rows"])
        for block in blocks
    )


def extract_text_from_docx(file_path):
    """从DOCX正文按顺序提取段落和表格。"""
    try:
        return docx_blocks_text(read_docx_blocks(file_path))
    except Exception as e:
        print(f"提取DOCX文本时出错: {str(e)}")
        return ""

def extract_text_from_doc(file_path):
    """从DOC文件中提取文本（使用pywin32，仅限Windows系统）"""
    text = ""
    try:
        import win32com.client
        import os
        # 获取文件的绝对路径
        abs_path = os.path.abspath(file_path)
        print(f"正在处理DOC文件: {abs_path}")
        
        # 初始化Word应用
        word = win32com.client.Dispatch("Word.Application")
        word.visible = False
        
        # 打开文档
        doc = word.Documents.Open(abs_path)
        
        # 提取文本
        text = doc.Content.Text
        
        # 关闭文档和应用
        doc.Close(SaveChanges=False)
        word.Quit()
        
        print(f"成功提取DOC文件文本，长度: {len(text)} 字符")
    except Exception as e:
        print(f"提取DOC文本时出错: {str(e)}")
        text = f"提取DOC文件内容失败: {str(e)}，请尝试转换为DOCX格式。"
    
    return text

def extract_text(file_path):
    """根据文件类型提取文本"""
    file_extension = get_file_extension(file_path)
    
    if file_extension == 'pdf':
        return extract_text_from_pdf(file_path)
    elif file_extension == 'docx':
        return extract_text_from_docx(file_path)
    elif file_extension == 'doc':
        return extract_text_from_doc(file_path)
    else:
        return "不支持的文件类型"

MAX_UPLOAD_BYTES = 20 * 1024 * 1024


def safe_upload_path(path, upload_folder):
    resolved = Path(path).resolve()
    if not resolved.is_relative_to(Path(upload_folder).resolve()):
        raise ValueError("文件路径不在上传目录内")
    return str(resolved)


def save_uploaded_file(file, upload_folder):
    """Store unique bounded uploads; never trust a client-supplied path."""
    import uuid
    import zipfile
    from fastapi import HTTPException
    name = file.filename or ""
    if not name or name in {".", ".."} or "/" in name or "\\" in name or "\x00" in name or len(name) > 240:
        raise HTTPException(400, "文件名无效")
    extension = get_file_extension(name)
    if not is_allowed_file(name):
        raise HTTPException(400, "不支持的文件类型")
    Path(upload_folder).mkdir(parents=True, exist_ok=True)
    path = Path(upload_folder) / f"{uuid.uuid4().hex}.{extension}"
    try:
        size = 0
        with path.open("xb") as output:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, "文件超过20MB限制")
                output.write(chunk)
        if size == 0:
            raise HTTPException(400, "文件为空")
        if extension == "docx":
            with zipfile.ZipFile(path) as archive:
                infos = archive.infolist()
                if len(infos) > 1000 or sum(i.file_size for i in infos) > 80 * 1024 * 1024 or "word/document.xml" not in archive.namelist():
                    raise ValueError("DOCX无效或解压后过大")
                Document(path)
        elif extension == "pdf":
            with path.open("rb") as source:
                PyPDF2.PdfReader(source)
        elif extension == "doc":
            if path.read_bytes()[:8] != bytes.fromhex("d0cf11e0a1b11ae1"):
                raise ValueError("DOC文件格式无效")
        return str(path)
    except Exception as exc:
        path.unlink(missing_ok=True)
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(400, "文件损坏或格式与扩展名不符") from None

def markdown_to_word2(markdown_content, output_path):
    """将Markdown转换为Word文档"""
    try:
        # 这里使用简化的实现，实际项目中可能需要更复杂的转换逻辑
        from docx import Document
        
        doc = Document()
        doc.add_heading('标书文档', 0)

        # 简单处理Markdown格式
        lines = markdown_content.split('\n')
        for line in lines:
            line = line.strip()
            if not line:
                continue
                
            # 处理标题
            if line.startswith('# '):
                doc.add_heading(line[2:], 1)
            elif line.startswith('## '):
                doc.add_heading(line[3:], 2)
            elif line.startswith('### '):
                doc.add_heading(line[4:], 3)
            elif line.startswith('#### '):
                doc.add_heading(line[5:], 4)
            # 处理列表
            elif line.startswith('- ') or line.startswith('* '):
                doc.add_paragraph(line[2:], style='List Bullet')
            elif line.startswith('1. ') or line.startswith('1) '):
                doc.add_paragraph(line[3:], style='List Number')
            # 普通段落
            else:
                doc.add_paragraph(line)
        
        doc.save(output_path)
        return True
    except Exception as e:
        print(f"转换Word文档时出错: {str(e)}")
        return False

def render_mermaid_with_electron(mermaid_blocks, temp_dir):
    """使用Electron服务渲染Mermaid图表"""
    image_paths = []

    # 获取Electron服务URL
    mermaid_config = config.get('mermaid', default={})
    service_url = mermaid_config.get('electron_service_url', 'http://localhost:9999/render-mermaid')

    print(f"使用Electron服务渲染Mermaid图表，服务地址: {service_url}")

    try:
        for block in mermaid_blocks:
            print(f"正在渲染图表 {block['id']}...")

            # 发送HTTP请求到Electron服务
            response = requests.post(
                service_url,
                json={'code': block['code']},
                timeout=30
            )

            if response.status_code == 200:
                # 保存返回的PNG图片
                img_path = os.path.join(temp_dir, f"{block['id']}.png")
                with open(img_path, 'wb') as f:
                    f.write(response.content)

                image_paths.append({
                    'path': img_path,
                    'match': block['match']
                })
                print(f"图表已保存到 {img_path}")
            else:
                print(f"Electron服务返回错误: {response.status_code}")
                return None  # 返回None表示渲染失败

    except requests.exceptions.ConnectionError:
        print("无法连接到Electron服务")
        return None
    except Exception as e:
        print(f"Electron渲染失败: {str(e)}")
        return None

    return image_paths

def render_mermaid_with_selenium(mermaid_blocks, temp_dir):
    """Legacy browser fallback is disabled; use the controlled desktop renderer."""
    return []
    """使用Selenium渲染Mermaid图表（使用独立Chromium）"""
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.chrome.service import Service
    import time

    image_paths = []

    # 创建HTML文件用于渲染
    html_path = os.path.join(temp_dir, "mermaid_render.html")
    local_mermaid_js = get_resource_path(os.path.join('static', 'js', 'mermaid.min.js'))
    mermaid_script_src = Path(local_mermaid_js).resolve().as_uri() if os.path.exists(local_mermaid_js) else "https://cdn.jsdelivr.net/npm/mermaid@10.6.1/dist/mermaid.min.js"
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <script src="{mermaid_script_src}"></script>
        <style>
            .mermaid {{
                text-align: center;
                padding: 10px;
            }}
        </style>
    </head>
    <body>
    """

    # 为每个Mermaid块创建一个div
    for block in mermaid_blocks:
        html_content += f"""
        <div class="mermaid" id="{block['id']}">
        {html.escape(block['code'])}
        </div>
        """

    html_content += """
    <script>
        mermaid.initialize({
            startOnLoad: true,
            theme: 'default',
            securityLevel: 'strict'
        });
    </script>
    </body>
    </html>
    """

    with open(html_path, 'w', encoding='utf-8') as f:
        f.write(html_content)

    # 获取独立 Chromium 路径
    chrome_binary_path, chromedriver_path = get_chromium_paths()
    
    # 检查文件是否存在
    if not os.path.exists(chrome_binary_path):
        print(f"警告: Chrome可执行文件不存在: {chrome_binary_path}")
        return None
    
    if not os.path.exists(chromedriver_path):
        print(f"警告: ChromeDriver不存在: {chromedriver_path}")
        return None

    # 使用Selenium渲染图表为图片
    chrome_options = Options()
    chrome_options.binary_location = chrome_binary_path  # 指定独立 Chrome 路径
    chrome_options.add_argument("--headless")
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--disable-dev-shm-usage")
    chrome_options.add_argument("--disable-gpu")
    chrome_options.add_argument("--window-size=1000,800")
    chrome_options.add_argument("--disable-software-rasterizer")
    chrome_options.add_argument("--disable-extensions")
    chrome_options.add_argument("--disable-logging")
    chrome_options.add_argument("--log-level=3")

    print(f"正在使用独立Chromium渲染Mermaid图表...")
    print(f"Chrome路径: {chrome_binary_path}")
    print(f"ChromeDriver路径: {chromedriver_path}")
    
    try:
        service = Service(chromedriver_path)
        driver = webdriver.Chrome(service=service, options=chrome_options)
    except Exception as e:
        print(f"初始化WebDriver失败: {str(e)}")
        return None

    try:
        driver.get(f"file://{html_path}")
        print("等待Mermaid图表渲染...")
        time.sleep(3)  # 给Mermaid一些时间来渲染图表

        # 截取每个图表
        for block in mermaid_blocks:
            print(f"正在截取图表 {block['id']}...")
            chart_element = driver.find_element("id", block['id'])
            img_path = os.path.join(temp_dir, f"{block['id']}.png")
            chart_element.screenshot(img_path)
            image_paths.append({
                'path': img_path,
                'match': block['match']
            })
            print(f"图表已保存到 {img_path}")
    except Exception as e:
        print(f"Selenium渲染失败: {str(e)}")
        return None
    finally:
        if driver:
            driver.quit()

    return image_paths

def markdown_to_word(markdown_content, output_path):
    """将Markdown转换为Word文档，并将Mermaid图表渲染为图片"""
    try:
        # 导入所需库
        from docx import Document
        import tempfile
        import os
        import re
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.chrome.service import Service
        from webdriver_manager.chrome import ChromeDriverManager
        import time

        # 获取超时配置
        timeout_settings = get_timeout_settings()
        webdriver_script_timeout = timeout_settings.get('webdriver_script', 240)
        webdriver_page_load_timeout = timeout_settings.get('webdriver_page_load', 240)
        mermaid_render_total = timeout_settings.get('mermaid_render_total', 240)
        mermaid_check_interval = timeout_settings.get('mermaid_render_check_interval', 1)

        # 创建临时目录存放图片
        temp_dir = tempfile.mkdtemp()
        
        # 提取Mermaid代码块并生成图片
        mermaid_blocks = []
        pattern = r'```mermaid([\s\S]*?)```'
        
        # 查找所有Mermaid代码块
        for i, match in enumerate(re.finditer(pattern, markdown_content)):
            mermaid_code = match.group(1).strip()
            mermaid_blocks.append({
                'id': f'mermaid-{i}',
                'code': mermaid_code,
                'match': match.group(0)
            })
        
        # 如果有Mermaid图表，则渲染为图片
        image_paths = []
        if mermaid_blocks:
            mermaid_config = config.get('mermaid', default={})
            render_method = mermaid_config.get('render_method', 'electron')
            fallback_to_selenium = mermaid_config.get('fallback_to_selenium', True)

            print(f"Mermaid渲染方式: {render_method}")
            if render_method == 'electron':
                image_paths = render_mermaid_with_electron(mermaid_blocks, temp_dir)
                if image_paths is None and fallback_to_selenium:
                    print("Electron渲染失败，降级使用Selenium...")
                    image_paths = render_mermaid_with_selenium(mermaid_blocks, temp_dir)
            else:
                image_paths = render_mermaid_with_selenium(mermaid_blocks, temp_dir)

            if image_paths is None:
                print("警告：Mermaid图表渲染失败，将跳过图表")
                image_paths = []
        
        # 替换Markdown中的Mermaid代码块为图片标记
        modified_markdown = markdown_content
        for img in image_paths:
            # 替换Mermaid代码块为图片标记
            modified_markdown = modified_markdown.replace(img['match'], f"![Mermaid图表]({img['path']})")
        
        # 创建Word文档
        doc = Document()
        doc.add_heading('标书文档', 0)
        
        # 处理表格 - 添加表格解析逻辑
        # 匹配Markdown表格
        table_pattern = r'(\|[^\n]+\|\n\|[-:| ]+\|\n(?:\|[^\n]+\|\n)+)'
        
        # 查找所有表格并替换为占位符
        table_placeholders = []
        def replace_table(match):
            table_id = f"table-{len(table_placeholders)}"
            table_content = match.group(1)
            table_placeholders.append({
                'id': table_id,
                'content': table_content
            })
            return f"[TABLE:{table_id}]"
        
        # 替换表格为占位符
        modified_markdown = re.sub(table_pattern, replace_table, modified_markdown)

        # 处理修改后的Markdown内容
        lines = modified_markdown.split('\n')
        i = 0
        while i < len(lines):
            line = lines[i].strip()
            if not line:
                i += 1
                continue
                
            # 处理表格占位符
            table_match = re.match(r'\[TABLE:(table-\d+)\]', line)
            if table_match:
                table_id = table_match.group(1)
                table_data = next((t for t in table_placeholders if t['id'] == table_id), None)
                
                if table_data:
                    # 解析表格内容
                    table_lines = table_data['content'].strip().split('\n')
                    
                    # 获取表头
                    header_line = table_lines[0].strip()
                    headers = [cell.strip() for cell in header_line.split('|')[1:-1]]
                    
                    # 跳过分隔行
                    rows = []
                    for row_line in table_lines[2:]:  # 跳过表头和分隔行
                        if row_line.strip():
                            cells = [cell.strip() for cell in row_line.split('|')[1:-1]]
                            rows.append(cells)
                    
                    # 创建Word表格
                    if headers and rows:
                        word_table = doc.add_table(rows=1, cols=len(headers))
                        word_table.style = 'Table Grid'
                        
                        # 添加表头
                        header_cells = word_table.rows[0].cells
                        for j, header in enumerate(headers):
                            header_cells[j].text = header
                        
                        # 添加数据行
                        for row_data in rows:
                            row_cells = word_table.add_row().cells
                            for j, cell in enumerate(row_data):
                                if j < len(row_cells):  # 确保不超出列数
                                    row_cells[j].text = cell
                        
                        # 添加空行
                        doc.add_paragraph()
                i += 1
                continue
                
            # 处理图片
            img_match = re.match(r'!\[(.*?)\]\((.*?)\)', line)
            if img_match:
                alt_text = img_match.group(1)
                img_path = img_match.group(2)
                try:
                    if not any(Path(img_path).resolve() == Path(item['path']).resolve() for item in image_paths):
                        raise ValueError("仅支持应用内部生成的图表图片")
                    _add_adaptive_image(
                        doc,
                        img_path,
                        crop_whitespace=(alt_text == "Mermaid图表"),
                    )
                    # 可选：添加图片说明
                    if alt_text and alt_text != "Mermaid图表":
                        doc.add_paragraph(alt_text, style='Caption')
                except Exception as e:
                    print(f"添加图片时出错: {str(e)}")
                    doc.add_paragraph(f"[图片: {alt_text}]")
                i += 1
                continue
                
            # 处理标题
            if line.startswith('# '):
                doc.add_heading(line[2:], 1)
            elif line.startswith('## '):
                doc.add_heading(line[3:], 2)
            elif line.startswith('### '):
                doc.add_heading(line[4:], 3)
            elif line.startswith('#### '):
                doc.add_heading(line[5:], 4)
            # 处理列表
            elif line.startswith('- ') or line.startswith('* '):
                doc.add_paragraph(line[2:], style='List Bullet')
            elif line.startswith('1. ') or line.startswith('1) '):
                doc.add_paragraph(line[3:], style='List Number')
            # 普通段落
            else:
                doc.add_paragraph(line)
            
            i += 1
        
        # 保存文档
        doc.save(output_path)
        print(f"Word文档已保存到: {output_path}")

        return True
    except Exception as e:
        print(f"转换Word文档时出错: {str(e)}")
        return False
    finally:
        # 清理临时目录
        if 'temp_dir' in locals() and os.path.exists(temp_dir):
            import shutil
            try:
                shutil.rmtree(temp_dir)
                print(f"已清理临时目录: {temp_dir}")
            except Exception as e:
                print(f"清理临时目录失败: {str(e)}")

def markdown_to_word_formatted(markdown_content, output_path, format_config=None, *, outline_headings=None):
    """
    将Markdown转换为格式化的Word文档
    
    Args:
        markdown_content: Markdown内容
        output_path: 输出文件路径
        format_config: 格式配置字典，包含页面设置、字体、样式等
    
    Returns:
        bool: 转换是否成功
    """
    try:
        from docx import Document
        from docx.shared import Pt, Inches, Cm, RGBColor
        from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
        from docx.enum.section import WD_SECTION, WD_ORIENT
        from docx.oxml.ns import qn
        from docx.oxml import OxmlElement
        import tempfile
        import os
        import re
        
        # 如果没有提供配置，使用默认值
        if format_config is None:
            format_config = {}
        
        # 创建文档
        doc = Document()
        
        # 应用页面设置
        _apply_page_setup(doc, format_config.get('page', {}))
        
        # 应用页眉页脚
        _apply_headers_footers(doc, format_config.get('header', {}), format_config.get('footer', {}))
        
        # 添加封面（如果启用）
        cover_config = format_config.get('cover', {})
        if cover_config.get('enabled', False):
            _add_cover_page(doc, cover_config, format_config)
        
        # 处理Mermaid图表
        temp_dir = tempfile.mkdtemp()
        mermaid_blocks = []
        pattern = r'```mermaid([\s\S]*?)```'
        
        for i, match in enumerate(re.finditer(pattern, markdown_content)):
            mermaid_code = match.group(1).strip()
            mermaid_blocks.append({
                'id': f'mermaid-{i}',
                'code': mermaid_code,
                'match': match.group(0)
            })
        
        # 处理Mermaid图表
        image_paths = []
        if mermaid_blocks:
            global_mermaid_config = config.get('mermaid', default={})
            mermaid_config = format_config.get('mermaid', {}) if isinstance(format_config, dict) else {}
            render_method = mermaid_config.get('render_method', global_mermaid_config.get('render_method', 'electron'))
            fallback_to_selenium = mermaid_config.get('fallback_to_selenium', global_mermaid_config.get('fallback_to_selenium', True))

            print(f"Mermaid渲染方式: {render_method}")
            if render_method == 'electron':
                image_paths = render_mermaid_with_electron(mermaid_blocks, temp_dir)
                if image_paths is None and fallback_to_selenium:
                    print("Electron渲染失败，降级使用Selenium...")
                    image_paths = render_mermaid_with_selenium(mermaid_blocks, temp_dir) or []
            else:
                image_paths = render_mermaid_with_selenium(mermaid_blocks, temp_dir) or []
        
        # 替换Mermaid代码块为图片标记
        modified_markdown = markdown_content
        print(f"[DEBUG] 待替换图片数量: {len(image_paths)}")
        for img in image_paths:
            print(f"[DEBUG] 图片路径: {img['path']}, 文件存在: {os.path.exists(img['path'])}")
            old_len = len(modified_markdown)
            modified_markdown = modified_markdown.replace(img['match'], f"![Mermaid图表]({img['path']})")
            new_len = len(modified_markdown)
            print(f"[DEBUG] 替换结果: {'成功' if old_len != new_len else '失败(未找到匹配)'}")
        
        # 处理表格
        table_pattern = r'(\|[^\n]+\|\n\|[-:| ]+\|\n(?:\|[^\n]+\|\n)+)'
        table_placeholders = []
        
        def replace_table(match):
            table_id = f"table-{len(table_placeholders)}"
            table_content = match.group(1)
            table_placeholders.append({'id': table_id, 'content': table_content})
            return f"[TABLE:{table_id}]"
        
        modified_markdown = re.sub(table_pattern, replace_table, modified_markdown)
        
        # 添加目录（如果启用）
        toc_config = format_config.get('toc', {})
        if toc_config.get('enabled', False):
            _add_table_of_contents(doc, toc_config)
        
        # 获取格式配置
        heading_config = format_config.get('heading', {})
        body_config = format_config.get('body', {})
        outline_headings = dict(outline_headings or {})
        
        # 初始化标题计数器
        counters = {'h1': 0, 'h2': 0, 'h3': 0, 'h4': 0, 'h5': 0, 'h6': 0}
        
        # 处理内容
        lines = modified_markdown.split('\n')
        i = 0
        
        while i < len(lines):
            line = lines[i].strip()
            if not line:
                i += 1
                continue
            
            # 处理标题
            if line.startswith('#'):
                level, title_text = _parse_heading(line)
                if level > 0:
                    if heading_config.get('numbering', {}).get('enabled', False):
                        title_text = outline_headings.pop((level, title_text), title_text)
                    # 更新计数器
                    counters[f'h{level}'] += 1
                    # 重置下级计数器
                    for sub_level in range(level + 1, 7):
                        counters[f'h{sub_level}'] = 0
                    
                    _add_formatted_heading(doc, title_text, level, heading_config, counters)
                    i += 1
                    continue
            
            # 处理表格占位符
            if line.startswith('[TABLE:'):
                table_id = line[7:-1]
                for tbl in table_placeholders:
                    if tbl['id'] == table_id:
                        _add_markdown_table(doc, tbl['content'])
                        break
                i += 1
                continue
            
            # 处理图片
            img_match = re.match(r'!\[(.*?)\]\((.*?)\)', line)
            if img_match:
                alt_text = img_match.group(1)
                img_path = img_match.group(2)
                if any(Path(img_path).resolve() == Path(item['path']).resolve() for item in image_paths):
                    try:
                        # 使用EMU单位（与原版一致），避免图片变小
                        _add_adaptive_image(
                            doc,
                            img_path,
                            crop_whitespace=(alt_text == "Mermaid图表"),
                        )
                    except:
                        doc.add_paragraph(f"[图片: {alt_text}]")
                i += 1
                continue
            
            # 处理无序列表
            if line.startswith('- ') or line.startswith('* '):
                _add_formatted_list(doc, line[2:], body_config, 'bullet')
                i += 1
                continue
            
            # 处理有序列表
            if re.match(r'^\d+[\.\)]\s', line):
                content = re.sub(r'^\d+[\.\)]\s+', '', line)
                _add_formatted_list(doc, content, body_config, 'number')
                i += 1
                continue
            
            # 处理普通段落
            if line:
                _add_formatted_paragraph(doc, line, body_config)
            
            i += 1
        
        # 保存文档
        doc.save(output_path)
        print(f"格式化Word文档已保存到: {output_path}")

        return True

    except Exception as e:
        print(f"转换格式化Word文档时出错: {str(e)}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        # 清理临时目录
        if 'temp_dir' in locals() and os.path.exists(temp_dir):
            import shutil
            try:
                shutil.rmtree(temp_dir)
                print(f"已清理临时目录: {temp_dir}")
            except Exception as e:
                print(f"清理临时目录失败: {str(e)}")


def _apply_page_setup(doc, page_config):
    """应用页面设置"""
    from docx.shared import Inches, Cm
    from docx.enum.section import WD_ORIENT
    
    section = doc.sections[0]
    
    # 页边距（厘米转英寸）
    margins = page_config.get('margins', {})
    if margins.get('top'):
        section.top_margin = Cm(margins['top'])
    if margins.get('bottom'):
        section.bottom_margin = Cm(margins['bottom'])
    if margins.get('left'):
        section.left_margin = Cm(margins['left'])
    if margins.get('right'):
        section.right_margin = Cm(margins['right'])
    
    # 纸张大小和方向
    paper_size = page_config.get('size', 'A4')
    orientation = page_config.get('orientation', 'portrait')
    
    if paper_size == 'A4':
        if orientation == 'portrait':
            section.page_width = Cm(21)
            section.page_height = Cm(29.7)
        else:
            section.page_width = Cm(29.7)
            section.page_height = Cm(21)
    elif paper_size == 'A3':
        if orientation == 'portrait':
            section.page_width = Cm(29.7)
            section.page_height = Cm(42)
        else:
            section.page_width = Cm(42)
            section.page_height = Cm(29.7)


def _apply_headers_footers(doc, header_config, footer_config):
    """应用页眉页脚"""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    
    section = doc.sections[0]
    
    # 页眉
    if header_config.get('enabled', False):
        header = section.header
        header_para = header.paragraphs[0] if header.paragraphs else header.add_paragraph()
        
        left_text = header_config.get('leftText', '')
        right_text = header_config.get('rightText', '')
        align = header_config.get('align', 'center')
        
        # 设置页眉内容
        if align == 'center':
            header_para.text = f"{left_text} {right_text}".strip()
            header_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif align == 'left':
            header_para.text = left_text
            header_para.alignment = WD_ALIGN_PARAGRAPH.LEFT
        elif align == 'right':
            header_para.text = right_text
            header_para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    
    # 页脚
    if footer_config.get('enabled', False):
        footer = section.footer
        footer_para = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
        
        footer_format = footer_config.get('format', '第 {page} 页 共 {pages} 页')
        align = footer_config.get('align', 'center')
        
        # 添加页码字段
        _add_page_number(footer_para, footer_format, align)


def _add_page_number(paragraph, format_text, align='center'):
    """添加页码（使用Word域代码）"""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    
    # 设置对齐方式
    if align == 'center':
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    elif align == 'left':
        paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    elif align == 'right':
        paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    
    # 解析格式文本，正确插入Word域代码
    parts = format_text.split('{page}')
    
    if len(parts) == 2:
        # 添加第一部分文本
        if parts[0]:
            paragraph.add_run(parts[0])
        
        # 添加 PAGE 域
        run = paragraph.add_run()
        fldChar1 = OxmlElement('w:fldChar')
        fldChar1.set(qn('w:fldCharType'), 'begin')
        
        instrText = OxmlElement('w:instrText')
        instrText.set(qn('xml:space'), 'preserve')
        instrText.text = 'PAGE'
        
        fldChar2 = OxmlElement('w:fldChar')
        fldChar2.set(qn('w:fldCharType'), 'end')
        
        run._r.append(fldChar1)
        run._r.append(instrText)
        run._r.append(fldChar2)
        
        # 处理第二部分（可能包含 {pages}）
        remaining = parts[1]
        parts2 = remaining.split('{pages}')
        
        if len(parts2) == 2:
            # 添加中间文本
            if parts2[0]:
                paragraph.add_run(parts2[0])
            
            # 添加 NUMPAGES 域
            run2 = paragraph.add_run()
            fldChar3 = OxmlElement('w:fldChar')
            fldChar3.set(qn('w:fldCharType'), 'begin')
            
            instrText2 = OxmlElement('w:instrText')
            instrText2.set(qn('xml:space'), 'preserve')
            instrText2.text = 'NUMPAGES'
            
            fldChar4 = OxmlElement('w:fldChar')
            fldChar4.set(qn('w:fldCharType'), 'end')
            
            run2._r.append(fldChar3)
            run2._r.append(instrText2)
            run2._r.append(fldChar4)
            
            # 添加最后部分文本
            if parts2[1]:
                paragraph.add_run(parts2[1])
        else:
            # 没有 {pages}，直接添加剩余文本
            if remaining:
                paragraph.add_run(remaining)
    else:
        # 格式不包含 {page}，直接添加文本
        paragraph.add_run(format_text)


def _add_cover_page(doc, cover_config, format_config):
    """添加封面页"""
    from docx.shared import Pt
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from datetime import datetime
    
    # 添加空段落作为上边距
    for _ in range(3):
        doc.add_paragraph()
    
    # 文档类型
    doc_type = doc.add_paragraph(cover_config.get('documentType', '投标文件'))
    doc_type.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc_type.runs[0].font.size = Pt(28)
    doc_type.runs[0].font.bold = True
    
    doc.add_paragraph()
    
    # 项目名称
    project_name = cover_config.get('projectName', '')
    if project_name:
        title = doc.add_paragraph(project_name)
        title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        title.runs[0].font.size = Pt(22)
        title.runs[0].font.bold = True
    
    # 项目副标题
    subtitle = cover_config.get('projectSubtitle', '')
    if subtitle:
        sub = doc.add_paragraph(subtitle)
        sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
        sub.runs[0].font.size = Pt(18)
    
    # 添加空段落
    for _ in range(3):
        doc.add_paragraph()
    
    # 公司信息
    company = doc.add_paragraph(cover_config.get('company', '投标单位（请填写）'))
    company.alignment = WD_ALIGN_PARAGRAPH.CENTER
    company.runs[0].font.size = Pt(16)
    
    # 日期
    date_str = cover_config.get('date', 'auto')
    if date_str == 'auto':
        date_str = datetime.now().strftime('%Y年%m月%d日')
    
    date_para = doc.add_paragraph(date_str)
    date_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    date_para.runs[0].font.size = Pt(14)
    
    # 版本和作者信息
    version = cover_config.get('version', '')
    if version:
        ver_para = doc.add_paragraph(f"版本: {version}")
        ver_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        ver_para.runs[0].font.size = Pt(12)
    
    author = cover_config.get('author', '')
    if author:
        author_para = doc.add_paragraph(f"编制人: {author}")
        author_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        author_para.runs[0].font.size = Pt(12)
    
    # 添加分页符
    doc.add_page_break()


def _add_table_of_contents(doc, toc_config):
    """添加目录（使用Word TOC域）"""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    
    # 获取目录标题文本
    title_text = toc_config.get('title', '目  录')
    title_size = toc_config.get('titleSize', 22)
    
    # 添加目录标题
    toc_title = doc.add_paragraph(title_text)
    toc_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    toc_title.runs[0].font.size = Pt(title_size)
    toc_title.runs[0].font.bold = True
    toc_title.runs[0].font.name = '黑体'
    toc_title.runs[0]._element.rPr.rFonts.set(qn('w:eastAsia'), '黑体')
    
    doc.add_paragraph()
    
    # 添加TOC域
    paragraph = doc.add_paragraph()
    run = paragraph.add_run()
    
    # 创建TOC域代码
    fldChar1 = OxmlElement('w:fldChar')
    fldChar1.set(qn('w:fldCharType'), 'begin')
    
    instrText = OxmlElement('w:instrText')
    instrText.set(qn('xml:space'), 'preserve')
    # TOC \o "1-3" 表示显示1-3级标题
    max_level = toc_config.get('maxLevel', 3)
    instrText.text = f'TOC \\o "1-{max_level}" \\h \\z \\u'
    
    fldChar2 = OxmlElement('w:fldChar')
    fldChar2.set(qn('w:fldCharType'), 'separate')
    
    fldChar3 = OxmlElement('w:fldChar')
    fldChar3.set(qn('w:fldCharType'), 'end')
    
    run._r.append(fldChar1)
    run._r.append(instrText)
    run._r.append(fldChar2)
    
    # 添加提示文本（会被TOC域替换）
    run._r.append(OxmlElement('w:t'))
    run._r[-1].text = '【右键点击此处，选择"更新域"生成目录】'
    
    run._r.append(fldChar3)
    
    # 添加分页符
    doc.add_page_break()


def _parse_heading(line):
    """解析标题行"""
    level = 0
    while level < len(line) and line[level] == '#':
        level += 1
    
    if level > 6:
        level = 6
    
    title_text = line[level:].strip()
    return level, title_text


def _add_formatted_heading(doc, text, level, heading_config, counters=None):
    """添加格式化标题（保留Word标题属性）"""
    from docx.shared import Pt, RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    
    # 获取该级别标题的样式配置
    styles = heading_config.get('styles', {})
    style_key = f'h{level}'
    style = styles.get(style_key, {})
    
    # 使用 add_heading 创建标题（保留Word标题属性，可生成目录）
    para = doc.add_heading(level=level)
    
    # 清空默认内容，添加自定义文本
    para.text = ''
    
    # 如果启用编号，在文本前添加编号前缀
    numbering = heading_config.get('numbering', {})
    if numbering.get('enabled', False) and counters is not None:
        text = _add_heading_number_prefix(text, level, counters, numbering)
    
    run = para.add_run(text)
    
    # 应用字体
    font_name = style.get('fontName', '黑体')
    font_size = style.get('fontSize', 16)
    run.font.name = font_name
    run.font.size = Pt(font_size)
    # 同时设置中文和西文字体
    run._element.rPr.rFonts.set(qn('w:eastAsia'), font_name)
    run._element.rPr.rFonts.set(qn('w:ascii'), font_name)
    run._element.rPr.rFonts.set(qn('w:hAnsi'), font_name)
    
    # ✅ 修复：设置字体颜色为黑色（覆盖Word内置样式的蓝色）
    run.font.color.rgb = RGBColor(0, 0, 0)
    
    # 应用加粗
    if style.get('bold', True):
        run.font.bold = True
    
    # 应用对齐方式
    align = style.get('align', 'left')
    if align == 'center':
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    elif align == 'right':
        para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    else:
        para.alignment = WD_ALIGN_PARAGRAPH.LEFT


def _add_heading_number_prefix(text, level, counters, numbering_config):
    """
    在标题文本前添加编号前缀
    
    Args:
        text: 标题文本
        level: 标题级别 (1-6)
        counters: 计数器字典 {'h1': 0, 'h2': 0, ...}
        numbering_config: 编号配置
    
    Returns:
        带编号前缀的标题文本
    """
    # 获取编号格式配置
    formats = numbering_config.get('formats', {})
    format_key = f'h{level}'
    number_format = formats.get(format_key, 'decimal')
    
    # 生成编号前缀
    prefix = ''
    
    if level == 1:
        if number_format == 'chinese':
            # 中文数字：第一章、第二章
            chinese_nums = ['', '一', '二', '三', '四', '五', '六', '七', '八', '九', '十',
                          '十一', '十二', '十三', '十四', '十五', '十六', '十七', '十八', '十九', '二十']
            num = counters['h1']
            num_text = chinese_nums[num] if num < len(chinese_nums) else str(num)
            prefix = f"第{num_text}章 "
        elif number_format == 'decimal':
            prefix = f"{counters['h1']}. "
        elif number_format == 'roman':
            # 罗马数字：I, II, III
            prefix = f"{_to_roman(counters['h1'])}. "
    
    elif level == 2:
        if number_format == 'decimal':
            # 如果没有一级标题，h2 直接用序号（1、2、3）
            if counters['h1'] == 0:
                prefix = f"{counters['h2']} "
            else:
                prefix = f"{counters['h1']}.{counters['h2']} "
        elif number_format == 'chinese':
            chinese_nums = ['', '一', '二', '三', '四', '五', '六', '七', '八', '九', '十']
            num_text = chinese_nums[counters['h2']] if counters['h2'] < len(chinese_nums) else str(counters['h2'])
            prefix = f"{num_text}、"
    
    elif level == 3:
        if number_format == 'decimal':
            # 如果没有一级标题，h3 格式为 1.1、1.2
            if counters['h1'] == 0:
                prefix = f"{counters['h2']}.{counters['h3']} "
            else:
                prefix = f"{counters['h1']}.{counters['h2']}.{counters['h3']} "
        elif number_format == 'paren':
            prefix = f"({counters['h3']}) "
    
    elif level == 4:
        if number_format == 'decimal':
            # 如果没有一级标题，h4 格式为 1.1.1、1.1.2
            if counters['h1'] == 0:
                prefix = f"{counters['h2']}.{counters['h3']}.{counters['h4']} "
            else:
                prefix = f"{counters['h1']}.{counters['h2']}.{counters['h3']}.{counters['h4']} "
        elif number_format == 'paren':
            prefix = f"({counters['h4']}) "
    
    elif level == 5:
        if number_format == 'decimal':
            prefix = f"{counters['h1']}.{counters['h2']}.{counters['h3']}.{counters['h4']}.{counters['h5']} "
    
    elif level == 6:
        if number_format == 'decimal':
            prefix = f"{counters['h1']}.{counters['h2']}.{counters['h3']}.{counters['h4']}.{counters['h5']}.{counters['h6']} "
    
    return prefix + text


def _to_roman(num):
    """将数字转换为罗马数字"""
    val = [1000, 900, 500, 400, 100, 90, 50, 40, 10, 9, 5, 4, 1]
    syms = ['M', 'CM', 'D', 'CD', 'C', 'XC', 'L', 'XL', 'X', 'IX', 'V', 'IV', 'I']
    roman_num = ''
    i = 0
    while num > 0:
        for _ in range(num // val[i]):
            roman_num += syms[i]
            num -= val[i]
        i += 1
    return roman_num


def _apply_heading_numbering(paragraph, level, numbering_config):
    """
    应用标题自动编号
    支持多级列表编号，如：第一章、1.1、1.1.1 等
    """
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    
    # 获取或创建段落属性
    pPr = paragraph._element.get_or_add_pPr()
    
    # 创建编号属性
    numPr = OxmlElement('w:numPr')
    
    # 设置编号级别（从0开始）
    ilvl = OxmlElement('w:ilvl')
    ilvl.set(qn('w:val'), str(level - 1))
    numPr.append(ilvl)
    
    # 设置编号ID（使用1作为默认编号列表）
    numId = OxmlElement('w:numId')
    numId.set(qn('w:val'), '1')
    numPr.append(numId)
    
    pPr.append(numPr)


def _parse_inline_bold(text):
    """解析加粗格式 **文本** (非贪婪匹配)"""
    import re
    segments = []
    pattern = r'\*\*(.+?)\*\*'  # 非贪婪匹配
    
    last_end = 0
    for match in re.finditer(pattern, text):
        # 前面的普通文本
        if match.start() > last_end:
            segments.append({'text': text[last_end:match.start()], 'bold': False})
        # 加粗文本
        segments.append({'text': match.group(1), 'bold': True})
        last_end = match.end()
    
    # 剩余文本
    if last_end < len(text):
        segments.append({'text': text[last_end:], 'bold': False})
    
    return segments if segments else [{'text': text, 'bold': False}]


def _add_formatted_paragraph(doc, text, body_config):
    """添加格式化段落（支持加粗格式）"""
    from docx.shared import Pt, Cm
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    
    # 解析加粗格式
    segments = _parse_inline_bold(text)
    
    # 创建段落
    para = doc.add_paragraph()
    
    # 应用字体配置
    font_name = body_config.get('fontName', '宋体')
    font_size = body_config.get('fontSize', 14)
    
    # 为每个片段添加run
    for segment in segments:
        run = para.add_run(segment['text'])
        run.font.name = font_name
        run.font.size = Pt(font_size)
        run._element.rPr.rFonts.set(qn('w:eastAsia'), font_name)
        run._element.rPr.rFonts.set(qn('w:ascii'), font_name)
        run._element.rPr.rFonts.set(qn('w:hAnsi'), font_name)
        
        # 应用加粗
        if segment['bold']:
            run.font.bold = True
    
    # 应用对齐方式
    align = body_config.get('align', 'justify')
    if align == 'center':
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    elif align == 'right':
        para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    elif align == 'justify':
        para.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    else:
        para.alignment = WD_ALIGN_PARAGRAPH.LEFT
    
    # 应用首行缩进
    first_line_indent = body_config.get('firstLineIndent', 2)
    if first_line_indent > 0:
        para.paragraph_format.first_line_indent = Cm(first_line_indent * 0.5)
    
    # 应用行距
    line_spacing = body_config.get('lineSpacing', 1.5)
    if isinstance(line_spacing, (int, float)):
        para.paragraph_format.line_spacing = line_spacing


def _add_formatted_list(doc, text, body_config, list_type='bullet'):
    """添加格式化列表（支持加粗格式）"""
    from docx.shared import Pt
    
    # 解析加粗格式
    segments = _parse_inline_bold(text)
    
    # 创建列表段落
    if list_type == 'bullet':
        para = doc.add_paragraph(style='List Bullet')
    else:
        para = doc.add_paragraph(style='List Number')
    
    # 清空默认内容
    para.text = ''
    
    # 应用字体配置
    font_name = body_config.get('fontName', '宋体')
    font_size = body_config.get('fontSize', 14)
    
    # 为每个片段添加run
    for segment in segments:
        run = para.add_run(segment['text'])
        run.font.name = font_name
        run.font.size = Pt(font_size)
        run._element.rPr.rFonts.set(qn('w:eastAsia'), font_name)
        run._element.rPr.rFonts.set(qn('w:ascii'), font_name)
        run._element.rPr.rFonts.set(qn('w:hAnsi'), font_name)
        
        # 应用加粗
        if segment['bold']:
            run.font.bold = True


def _crop_image_whitespace(image_path):
    """
    裁剪图片四周的空白区域
    解决 Mermaid 截图画布固定导致的左右和底部空白问题
    """
    try:
        from PIL import Image

        img = Image.open(image_path)

        if img.mode != 'RGBA':
            img = img.convert('RGBA')

        pixels = img.load()
        width, height = img.size

        left = width
        top = height
        right = -1
        bottom = -1

        for y in range(height):
            for x in range(width):
                r, g, b, a = pixels[x, y]
                if a > 10 and (r < 250 or g < 250 or b < 250):
                    left = min(left, x)
                    top = min(top, y)
                    right = max(right, x)
                    bottom = max(bottom, y)

        if right < 0 or bottom < 0:
            return False

        padding = 10
        crop_left = max(left - padding, 0)
        crop_top = max(top - padding, 0)
        crop_right = min(right + padding + 1, width)
        crop_bottom = min(bottom + padding + 1, height)

        if crop_left == 0 and crop_top == 0 and crop_right == width and crop_bottom == height:
            return False

        cropped = img.crop((crop_left, crop_top, crop_right, crop_bottom))
        cropped.save(image_path)

        removed_ratio = 1 - ((cropped.size[0] * cropped.size[1]) / (width * height))
        print(f"图片已裁剪，移除了 {removed_ratio*100:.1f}% 的空白边距")
        return True

        return False

    except Exception as e:
        print(f"裁剪图片时出错: {e}")
        return False


def _get_adaptive_image_width(doc, image_path):
    """
    根据图片原始像素宽度自适应缩放。
    复杂图保持接近页宽，简单图避免被强行放大到满宽。
    """
    from docx.shared import Inches
    from PIL import Image

    section = doc.sections[-1]
    available_width = int((section.page_width - section.left_margin - section.right_margin) * 0.92)
    min_width = int(available_width * 0.55)
    target_dpi = 120

    with Image.open(image_path) as img:
        width_px, _ = img.size

    if width_px <= 0:
        return available_width

    target_width = int(Inches(width_px / target_dpi))
    return max(min_width, min(available_width, target_width))


def _add_adaptive_image(doc, image_path, crop_whitespace=False):
    """按图片内容尺寸自适应插入图片，并居中显示。"""
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    if crop_whitespace and os.path.exists(image_path):
        _crop_image_whitespace(image_path)

    width = _get_adaptive_image_width(doc, image_path)
    doc.add_picture(image_path, width=width)

    if doc.paragraphs:
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER


def _add_markdown_table(doc, table_markdown):
    """添加Markdown表格到Word"""
    lines = [l.strip() for l in table_markdown.strip().split('\n') if l.strip()]
    
    if len(lines) < 2:
        return
    
    # 解析表头
    headers = [cell.strip() for cell in lines[0].split('|')[1:-1]]
    
    # 解析数据行
    data_rows = []
    for line in lines[2:]:  # 跳过表头和分隔行
        cells = [cell.strip() for cell in line.split('|')[1:-1]]
        data_rows.append(cells)
    
    # 创建表格
    if data_rows:
        table = doc.add_table(rows=1 + len(data_rows), cols=len(headers))
        table.style = 'Light Grid Accent 1'
        
        # 填充表头
        for i, header in enumerate(headers):
            table.rows[0].cells[i].text = header
        
        # 填充数据
        for row_idx, row_data in enumerate(data_rows):
            for col_idx, cell_data in enumerate(row_data):
                if col_idx < len(headers):
                    table.rows[row_idx + 1].cells[col_idx].text = cell_data
