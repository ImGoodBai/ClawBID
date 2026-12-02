import copy
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests


ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import config as config_module
from ai_service import AIService


class AiServiceRequestPolicyTests(unittest.TestCase):
    def setUp(self):
        self.original_config = copy.deepcopy(config_module.config._config_data)
        config_module.config._config_data.setdefault("ai", {}).update(
            {
                "provider": "openai",
                "api_key": "test-key",
                "api_base": "https://example.invalid/v1",
                "model": "test-model",
                "temperature": 0.6,
                "max_tokens": 2048,
                "connect_timeout_seconds": 10,
                "request_timeout_seconds": 180,
                "extract_timeout_seconds": 180,
                "outline_timeout_seconds": 240,
                "section_timeout_seconds": 240,
                "request_max_attempts": 3,
                "retry_backoff_seconds": 2,
            }
        )
        config_module.config._config_data.setdefault("prompts", {}).update(
            {
                "generate_outline": "PRIMARY OUTLINE PROMPT\n模板:{template}\n技术:{technical_specs}\n评分:{scoring_criteria}\n层级:{max_level}",
            }
        )

    def tearDown(self):
        config_module.config._config_data = self.original_config

    def test_make_api_request_retries_timeout_then_succeeds(self):
        success_response = Mock(status_code=200)
        success_response.json.return_value = {
            "choices": [{"message": {"content": "{\"ok\": true}"}}]
        }

        progress_messages = []

        with patch("ai_service.requests.post", side_effect=[requests.Timeout(), success_response]) as mock_post:
            with patch("ai_service.time.sleep") as mock_sleep:
                content = AIService()._make_api_request(
                    "ping",
                    operation="outline",
                    status_callback=progress_messages.append,
                )

        self.assertEqual(content, "{\"ok\": true}")
        self.assertEqual(mock_post.call_count, 2)
        self.assertEqual(mock_sleep.call_count, 1)
        self.assertIn("大模型响应较慢，正在重试（2/3）", progress_messages)
        self.assertEqual(mock_post.call_args.kwargs["timeout"], (10, 240))

    def test_generate_outline_switches_to_compact_prompt_after_invalid_json(self):
        valid_outline = {
            "outline": [
                {
                    "title": "项目概述",
                    "writing_guide": "说明项目背景、目标和交付范围。",
                    "depth": 1,
                    "children": [],
                }
            ]
        }
        progress_messages = []

        with patch.object(
            AIService,
            "_make_api_request",
            side_effect=[
                "not a json payload",
                json.dumps(valid_outline, ensure_ascii=False),
            ],
        ) as mock_request:
            content = AIService().generate_outline(
                technical_specs="技术指标内容",
                scoring_criteria="评分标准内容",
                max_level=3,
                template="标准模板",
                status_callback=progress_messages.append,
            )

        parsed = json.loads(content)
        self.assertEqual(parsed["outline"][0]["title"], "项目概述")
        self.assertEqual(mock_request.call_count, 2)

        first_prompt = mock_request.call_args_list[0].args[0]
        second_prompt = mock_request.call_args_list[1].args[0]
        self.assertIn("PRIMARY OUTLINE PROMPT", first_prompt)
        self.assertIn("只生成技术部分大纲", second_prompt)
        self.assertIn("首轮结构化结果无效，正在切换到稳定模式重试", progress_messages)


if __name__ == "__main__":
    unittest.main()
