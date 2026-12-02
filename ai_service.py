import json
import os
import re
import time
from typing import Any, Callable, Dict, Optional

import requests
from dotenv import load_dotenv

import database
from config import config, get_resource_path


load_dotenv()


StatusCallback = Optional[Callable[[str], None]]


class AIService:
    """OpenAI-compatible provider wrapper used by the local app and Agent API."""

    RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503, 504}
    OUTLINE_CONTEXT_MAX_CHARS = 12000
    OUTLINE_TEMPLATE_MAX_CHARS = 3000

    def __init__(self):
        self.mock_data: Dict[str, Any] = {}
        self._load_mock_data()
        self.prompts = self._load_prompts()

        ai_settings = self._get_ai_settings()
        self.api_key = ai_settings.get("api_key", "")
        self.api_base = ai_settings.get("api_base", "http://api.100agent.co/v1")
        self.model = ai_settings.get("model", "doubao-1-5-pro-32k-250115")
        self.temperature = ai_settings.get("temperature", 0.7)
        self.max_tokens = ai_settings.get("max_tokens", 4000)

    def _load_mock_data(self) -> None:
        try:
            mock_file = get_resource_path("config/mock.json")
            if os.path.exists(mock_file):
                with open(mock_file, "r", encoding="utf-8") as handle:
                    self.mock_data = json.load(handle)
            else:
                print(f"Mock data file not found: {mock_file}")
        except Exception as exc:
            print(f"Failed to load mock data: {exc}")

    def _load_prompts(self) -> Dict[str, str]:
        return config.get("prompts", default={})

    def _get_ai_settings(self) -> Dict[str, Any]:
        return config.get("ai", default={})

    @staticmethod
    def _validate_section_response(content: str) -> str:
        normalized = (content or "").strip()
        invalid = ("it seems like your message might be incomplete", "please provide more details or clarify your question", "hello! how can i assist you today", "api请求失败:", "调用api时出错:")
        if not normalized or any(marker in normalized.lower() for marker in invalid):
            raise ValueError("AI未生成有效的章节正文，请重试")
        body = [line for line in normalized.splitlines() if not re.match(r'^\s*#{1,6}\s+', line)]
        if not "".join(body).strip():
            raise ValueError("AI只返回了章节标题，未生成正文")
        return normalized

    def _notify_status(self, callback: StatusCallback, message: str) -> None:
        if callable(callback):
            callback(message)

    def _get_request_policy(self, operation: str) -> Dict[str, Any]:
        ai_settings = self._get_ai_settings()
        connect_timeout = max(1, int(ai_settings.get("connect_timeout_seconds", 10)))
        default_read_timeout = max(10, int(ai_settings.get("request_timeout_seconds", 180)))
        timeout_key = {
            "extract": "extract_timeout_seconds",
            "outline": "outline_timeout_seconds",
            "section": "section_timeout_seconds",
        }.get(operation, "request_timeout_seconds")
        read_timeout = max(10, int(ai_settings.get(timeout_key, default_read_timeout)))
        max_attempts = max(1, int(ai_settings.get("request_max_attempts", 3)))
        retry_backoff_seconds = max(0.0, float(ai_settings.get("retry_backoff_seconds", 2)))
        return {
            "connect_timeout": connect_timeout,
            "read_timeout": read_timeout,
            "max_attempts": max_attempts,
            "retry_backoff_seconds": retry_backoff_seconds,
        }

    def _strip_reasoning_tags(self, content: str) -> str:
        if "<think>" not in content:
            return content
        content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL)
        return re.sub(r"\n\s*\n", "\n", content)

    def _extract_json_text(self, content: str) -> str:
        content = (content or "").strip()
        if content.startswith("```"):
            start_marker = content.find("{")
            end_marker = content.rfind("}")
            if start_marker >= 0 and end_marker >= 0:
                return content[start_marker:end_marker + 1]
        if not content.startswith("{"):
            start_idx = content.find("{")
            if start_idx >= 0:
                content = content[start_idx:]
        end_idx = content.rfind("}")
        if end_idx >= 0:
            content = content[:end_idx + 1]
        return content.strip()

    def _truncate_outline_text(self, text: str, max_chars: int) -> str:
        text = (text or "").strip()
        if len(text) <= max_chars:
            return text
        return text[:max_chars]

    def _format_http_error(self, response: requests.Response) -> str:
        status_messages = {
            401: "API 密钥无效或已过期",
            403: "无权限访问 API，请检查密钥权限",
            408: "API 请求超时",
            429: "请求频率过高或额度不足，请稍后重试",
            500: "API 服务异常",
            502: "API 网关错误",
            503: "API 服务暂时不可用",
            504: "API 请求超时",
        }
        friendly_msg = status_messages.get(response.status_code, "API 请求失败")
        friendly_msg += f": {response.status_code}"
        return friendly_msg

    def _make_api_request(
        self,
        prompt: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        operation: str = "default",
        status_callback: StatusCallback = None,
    ) -> str:
        ai_settings = self._get_ai_settings()
        api_key = (ai_settings.get("api_key") or "").strip()
        if not api_key:
            raise ValueError("API 密钥未配置，请前往设置中心配置密钥")

        policy = self._get_request_policy(operation)
        if temperature is None:
            temperature = ai_settings.get("temperature", 0.7)

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }
        data = {
            "model": ai_settings.get("model", "doubao-1-5-pro-32k-250115"),
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,
        }
        if max_tokens is not None:
            data["max_tokens"] = max_tokens

        api_base = (ai_settings.get("api_base") or "http://api.100agent.co/v1").rstrip("/")

        for attempt in range(1, policy["max_attempts"] + 1):
            try:
                response = requests.post(
                    f"{api_base}/chat/completions",
                    headers=headers,
                    json=data,
                    timeout=(policy["connect_timeout"], policy["read_timeout"]),
                )

                if response.status_code == 200:
                    result = response.json()
                    content = result["choices"][0]["message"]["content"]
                    content = self._strip_reasoning_tags(content)

                    return content

                error_message = self._format_http_error(response)
                if response.status_code in self.RETRYABLE_STATUS_CODES and attempt < policy["max_attempts"]:
                    next_attempt = attempt + 1
                    self._notify_status(
                        status_callback,
                        f"上游服务暂时不可用，正在重试（{next_attempt}/{policy['max_attempts']}）",
                    )
                    time.sleep(policy["retry_backoff_seconds"] * attempt)
                    continue

                print(f"API request failed: HTTP {response.status_code}")
                raise ValueError(error_message)

            except requests.Timeout:
                if attempt < policy["max_attempts"]:
                    next_attempt = attempt + 1
                    self._notify_status(
                        status_callback,
                        f"大模型响应较慢，正在重试（{next_attempt}/{policy['max_attempts']}）",
                    )
                    time.sleep(policy["retry_backoff_seconds"] * attempt)
                    continue
                raise ValueError(
                    f"AI 请求超时（读取超时 {policy['read_timeout']} 秒），请稍后重试或在设置中调大超时时间"
                )
            except requests.ConnectionError as exc:
                if attempt < policy["max_attempts"]:
                    next_attempt = attempt + 1
                    self._notify_status(
                        status_callback,
                        f"AI 服务连接异常，正在重试（{next_attempt}/{policy['max_attempts']}）",
                    )
                    time.sleep(policy["retry_backoff_seconds"] * attempt)
                    continue
                print("AI connection failed")
                raise ValueError("无法连接到 AI 服务，请检查网络和 API 地址配置")
            except ValueError:
                raise
            except Exception as exc:
                raise ValueError("AI 返回格式异常，请检查模型兼容性后重试") from None

        raise ValueError("AI 请求失败")

    def _request_json_payload(
        self,
        prompt: str,
        operation: str,
        validator: Callable[[Any], bool],
        status_callback: StatusCallback = None,
        fallback_prompt: Optional[str] = None,
        fallback_temperature: float = 0.2,
        max_tokens: Optional[int] = None,
    ) -> Any:
        last_error: Optional[ValueError] = None
        attempts = [
            (prompt, None, None),
            (
                fallback_prompt or prompt,
                fallback_temperature,
                "首轮结构化结果无效，正在切换到稳定模式重试",
            ),
        ]

        for index, (attempt_prompt, attempt_temperature, retry_message) in enumerate(attempts, start=1):
            if index > 1 and retry_message:
                self._notify_status(status_callback, retry_message)

            response = self._make_api_request(
                attempt_prompt,
                temperature=attempt_temperature,
                max_tokens=max_tokens,
                operation=operation,
                status_callback=status_callback,
            )
            cleaned = self._extract_json_text(response)
            try:
                parsed = json.loads(cleaned)
            except json.JSONDecodeError as exc:
                last_error = ValueError(
                    f"AI 返回内容不是有效的 JSON 格式: {exc}\n原始返回内容前 200 字符: {cleaned[:200]}"
                )
                continue

            if validator(parsed):
                return parsed

            last_error = ValueError("AI 返回的结构化结果不符合预期")

        raise last_error or ValueError("AI 返回的结构化结果无效")

    def _build_extract_prompt(self, document_content: str) -> str:
        prompt_template = (self.prompts.get("extract_specs") or "").strip()
        if prompt_template:
            return prompt_template.format(document_content=document_content)
        return (
            "请作为一个专业的标书分析专家，从以下招标文档中提取技术指标和评分标准。\n\n"
            "要求：\n"
            "1. 只返回合法 JSON。\n"
            '2. JSON 结构必须是 {"technical": "...", "scoring": "..."}。\n'
            "3. technical 字段提取技术指标和技术要求。\n"
            "4. scoring 字段提取评分标准和评分规则。\n"
            '5. 如果没有相关内容，对应字段填写"无明确说明"。\n\n'
            f"招标文档内容：\n{document_content}\n\n"
            "请直接返回 JSON。"
        )

    def _build_outline_prompt(
        self,
        technical_specs: str,
        scoring_criteria: str,
        max_level: int,
        template: str,
        compact: bool = False,
    ) -> str:
        template = self._truncate_outline_text(template, self.OUTLINE_TEMPLATE_MAX_CHARS)
        technical_specs = self._truncate_outline_text(technical_specs, self.OUTLINE_CONTEXT_MAX_CHARS)
        scoring_criteria = self._truncate_outline_text(scoring_criteria, self.OUTLINE_CONTEXT_MAX_CHARS)

        if not compact:
            prompt_template = (self.prompts.get("generate_outline") or "").strip()
            if prompt_template:
                try:
                    return prompt_template.format(
                        technical_specs=technical_specs,
                        scoring_criteria=scoring_criteria,
                        max_level=max_level,
                        template=template,
                    )
                except Exception:
                    pass

        return (
            "请作为专业的标书技术方案大纲生成器，根据参考模板、技术指标和评分标准，"
            "只生成技术部分大纲，并且只返回合法 JSON。\n\n"
            "要求：\n"
            '1. 顶级键必须是 "outline"，值必须是数组。\n'
            "2. 每个节点必须包含 title、writing_guide、depth。\n"
            "3. title 不能带编号。\n"
            "4. writing_guide 保持简洁，20 到 60 字。\n"
            f"5. 最大层级不能超过 {max_level}。\n"
            f"6. 所有叶子节点的 depth 必须等于 {max_level}；如果不够，请补 children。\n"
            "7. children 如果存在，必须是数组。\n"
            "8. 不要输出 markdown、解释、代码块、额外文本。\n\n"
            f"参考模板：\n{template}\n\n"
            f"技术指标：\n{technical_specs}\n\n"
            f"评分标准：\n{scoring_criteria}\n\n"
            '返回示例：{"outline":[{"title":"...", "writing_guide":"...", "depth":1, "children":[]}]}'
        )

    def extract_specifications(
        self,
        document_content: str,
        project_id: int = None,
        project_type: str = "normal",
        status_callback: StatusCallback = None,
    ) -> Dict[str, str]:
        if project_type == "mock" and self.mock_data and "extract_specs" in self.mock_data:
            print(f"Using mock extract specs for project {project_id}")
            return self.mock_data["extract_specs"]

        prompt = self._build_extract_prompt(document_content)
        parsed = self._request_json_payload(
            prompt=prompt,
            operation="extract",
            validator=lambda payload: isinstance(payload, dict)
            and ("technical" in payload or "scoring" in payload),
            status_callback=status_callback,
            fallback_temperature=0.2,
        )
        return {
            "technical": str(parsed.get("technical", "") or ""),
            "scoring": str(parsed.get("scoring", "") or ""),
        }

    def generate_outline(
        self,
        technical_specs: str,
        scoring_criteria: str,
        max_level: int = 3,
        template: str = "",
        project_id: int = None,
        project_type: str = "normal",
        status_callback: StatusCallback = None,
    ) -> str:
        if project_type == "mock" and self.mock_data and "outline" in self.mock_data:
            print(f"Using mock outline for project {project_id}")
            return self.mock_data["outline"]["content"]

        primary_prompt = self._build_outline_prompt(
            technical_specs=technical_specs,
            scoring_criteria=scoring_criteria,
            max_level=max_level,
            template=template,
            compact=False,
        )
        fallback_prompt = self._build_outline_prompt(
            technical_specs=technical_specs,
            scoring_criteria=scoring_criteria,
            max_level=max_level,
            template=template,
            compact=True,
        )
        parsed = self._request_json_payload(
            prompt=primary_prompt,
            operation="outline",
            validator=lambda payload: isinstance(payload, dict) and isinstance(payload.get("outline"), list),
            status_callback=status_callback,
            fallback_prompt=fallback_prompt,
            fallback_temperature=0.2,
        )
        return json.dumps(parsed, ensure_ascii=False)

    def generate_section(
        self,
        section_id: str,
        section_title: str,
        writing_guide: str,
        technical_specs: str,
        scoring_criteria: str,
        word_count: int = 2000,
        chart_level: str = "小",
        image_level: str = "无",
        table_level: str = "中等",
        project_id: int = None,
        project_type: str = "normal",
        status_callback: StatusCallback = None,
    ) -> str:
        if project_type == "mock":
            section_content = self.mock_data.get("section_content", {}).get(section_id)
            found_by_display_id = False

            if not section_content and project_id:
                section = database.get_section(project_id, section_id)
                if section and section.get("display_id"):
                    section_content = self.mock_data.get("section_content", {}).get(section["display_id"])
            if section_content:
                try:
                    return self._validate_section_response(section_content)
                except ValueError:
                    pass
            return (f"本节围绕《{section_title}》说明实施方案。{writing_guide or '明确实施措施、责任分工和验收标准。'}"
                    "根据项目技术要求和评分标准，逐项落实维护任务，保存巡检和故障处理记录，并由项目负责人复核交付成果。")

        suggested_chart_count = 0
        if chart_level == "小":
            suggested_chart_count = max(0, word_count // 6000)
        elif chart_level == "中等":
            suggested_chart_count = max(0, word_count // 4000)
        elif chart_level == "大":
            suggested_chart_count = max(1, word_count // 2000)

        chart_prompts = {
            "无": "",
            "小": (
                f"流程图要求：严格控制流程图数量，平均每6000字最多1张图。"
                f"对于本章节{word_count}字的内容，建议流程图数量为{suggested_chart_count}张。"
                "只在最关键、最复杂的流程环节使用 Mermaid 流程图。"
            ),
            "中等": (
                f"流程图要求：控制流程图密度，平均每4000字最多1张图。"
                f"对于本章节{word_count}字的内容，建议流程图数量为{suggested_chart_count}张。"
                "在重要流程环节适当使用 Mermaid 流程图展示逻辑关系。"
            ),
            "大": (
                f"流程图要求：适度使用流程图，平均每2000字最多1张图。"
                f"对于本章节{word_count}字的内容，建议流程图数量为{suggested_chart_count}张。"
                "可以使用 Mermaid 流程图展示关键流程，但避免过度使用。"
            ),
        }
        chart_requirement = chart_prompts.get(chart_level, "")

        image_requirement = ""

        table_prompts = {
            "无": "",
            "小": "适当添加1-2个表格展示关键信息。",
            "中等": "添加3-5个表格展示数据和对比信息。",
            "大": "充分使用表格展示结构化信息和数据对比。",
        }
        table_requirement = table_prompts.get(table_level, "")

        prompt_template = (self.prompts.get("generate_section") or "").strip()
        if prompt_template:
            prompt = prompt_template.format(
                section_id=section_id,
                section_title=section_title,
                writing_guide=writing_guide,
                technical_specs=technical_specs,
                scoring_criteria=scoring_criteria,
                word_count=word_count,
                chart_requirement=chart_requirement,
                image_requirement=image_requirement,
                table_requirement=table_requirement,
            )
        else:
            prompt = (
                f"请根据以下要求，撰写标书第{section_id}节《{section_title}》正文内容。\n\n"
                f"撰写要求：{writing_guide}\n\n"
                f"技术指标：\n{technical_specs}\n\n"
                f"评分标准：\n{scoring_criteria}\n\n"
                f"字数要求：{word_count}字左右。{chart_requirement}{image_requirement}{table_requirement}"
            )

        content = self._make_api_request(
            prompt,
            max_tokens=word_count * 2,
            operation="section",
            status_callback=status_callback,
        )

        return self._validate_section_response(content)

    def get_outline_templates(self) -> list:
        return config.get("outline_templates", [])
