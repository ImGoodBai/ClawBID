import copy
import importlib
import io
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch, Mock

import requests
from docx import Document


ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import config as config_module


class ApiSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory()
        cls.original_config = copy.deepcopy(config_module.config._config_data)
        cls.original_save_config = config_module.config._save_config

        config_module.config._config_data["database"]["path"] = os.path.join(
            cls.temp_dir.name, "test.db"
        )
        config_module.config._config_data["app"]["upload_folder"] = os.path.join(
            cls.temp_dir.name, "uploads"
        )
        config_module.config._config_data["app"]["download_url"] = "https://download.example.com/client"
        config_module.config._config_data["app"]["contact_url"] = "https://contact.example.com/demo"
        config_module.config._config_data["app"]["demo_url"] = "#product-flow"
        config_module.config._config_data["agent"] = {"token": "agent-test-token"}
        config_module.config._save_config = lambda: True

        cls.database = importlib.import_module("database")
        cls.database = importlib.reload(cls.database)
        cls.database.init_db()

        cls.routes = importlib.import_module("routes")
        cls.routes = importlib.reload(cls.routes)
        cls.app_module = importlib.import_module("app")
        cls.app_module = importlib.reload(cls.app_module)

        from fastapi.testclient import TestClient

        cls.client = TestClient(cls.app_module.app)
        cls.agent_headers = {"Authorization": "Bearer agent-test-token"}

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        config_module.config._config_data = cls.original_config
        config_module.config._save_config = cls.original_save_config
        cls.temp_dir.cleanup()

    def _build_docx_bytes(self, paragraphs):
        buffer = io.BytesIO()
        doc = Document()
        for paragraph in paragraphs:
            doc.add_paragraph(paragraph)
        doc.save(buffer)
        buffer.seek(0)
        return buffer

    def _wait_for_legacy_task(self, task_id, attempts=20):
        final_payload = None
        for _ in range(attempts):
            response = self.client.get(f"/api/tasks/{task_id}")
            self.assertEqual(response.status_code, 200)
            final_payload = response.json()["data"]
            if final_payload["status"] in {"completed", "failed", "cancelled"}:
                break
            time.sleep(0.1)
        self.assertIsNotNone(final_payload)
        self.assertEqual(final_payload["status"], "completed", final_payload)
        return final_payload["result"]

    def test_stale_active_tasks_expire_for_restart_recovery(self):
        project_id = self.database.create_project("stale-active-task")
        stale_task_id = "task_stale_active_smoke"
        self.database.save_task(stale_task_id, project_id, "specification_extraction", "running", 5)

        stale_time = (datetime.now() - timedelta(minutes=10)).isoformat()
        with self.database.get_db_connection() as conn:
            conn.execute("UPDATE tasks SET updated_at = ? WHERE id = ?", (stale_time, stale_task_id))
            conn.commit()

        active = self.database.get_active_task(
            project_id,
            "specification_extraction",
            stale_after_seconds=1,
        )
        self.assertIsNone(active)

        stale_task = self.database.get_task(stale_task_id)
        self.assertEqual(stale_task["status"], "failed")
        self.assertEqual(stale_task["result"]["error_code"], "task_stale")

        fresh_task_id = "task_fresh_active_smoke"
        self.database.save_task(fresh_task_id, project_id, "specification_extraction", "queued", 0)
        active = self.database.get_active_task(project_id, "specification_extraction")
        self.assertEqual(active["id"], fresh_task_id)

    def test_root_pages_render(self):
        cloud_home = self.client.get("/")
        self.assertEqual(cloud_home.status_code, 200)
        self.assertIn("ClawBID", cloud_home.text)
        self.assertIn("源码候选", cloud_home.text)
        self.assertIn("可编辑 Word", cloud_home.text)
        self.assertIn('href="#quickstart"', cloud_home.text)
        self.assertNotIn('href="/projects"', cloud_home.text)

        local_home = self.client.get("/?mode=client")
        self.assertEqual(local_home.status_code, 200)
        self.assertIn("本地工作台入口", local_home.text)
        self.assertIn("进入项目列表", local_home.text)
        self.assertIn("打开设置中心", local_home.text)
        self.assertIn('id="local-home-enter"', local_home.text)

        settings = self.client.get("/settings")
        self.assertEqual(settings.status_code, 200)
        self.assertIn("设置中心", settings.text)
        self.assertIn("Agent接入说明", settings.text)
        self.assertIn("复制给接入方的说明", settings.text)

    def test_settings_agent_access_package(self):
        response = self.client.get("/api/api/settings/agent/access-package")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("/api/v1", payload["base_url"])
        self.assertEqual(payload["agent_token"], "agent-test-token")
        self.assertIn("/agent/skill.md", payload["skill_url"])
        self.assertIn("/agent/openapi.json", payload["openapi_url"])
        self.assertIn("/capabilities", payload["capabilities_url"])
        self.assertIn("copy_text", payload)
        self.assertIn(payload["agent_token"], payload["copy_text"])
        self.assertIn(payload["base_url"], payload["copy_text"])
        self.assertIn(payload["skill_url"], payload["copy_text"])
        self.assertIn("Agent Token:", payload["copy_text"])
        self.assertIn("Base URL:", payload["copy_text"])
        self.assertIn("SKILL.md URL:", payload["copy_text"])
        self.assertIn("结构完整性校验", payload["copy_text"])
        self.assertNotIn("OpenAPI JSON URL", payload["copy_text"])
        self.assertNotIn("Capabilities URL", payload["copy_text"])
        skill = self.client.get(payload["skill_url"])
        self.assertEqual(skill.status_code, 200)
        self.assertIn("aibid-project-orchestrator", skill.text)
        self.assertIn("OpenAPI JSON URL", skill.text)

        openapi = self.client.get(payload["openapi_url"])
        self.assertEqual(openapi.status_code, 200)
        openapi_payload = openapi.json()
        self.assertEqual(openapi_payload["info"]["title"], "aibid2 Agent API")
        self.assertIn("/v1/projects", openapi_payload["paths"])
        self.assertEqual(openapi_payload["servers"][0]["url"], "/api")

    def test_legacy_section_edit_endpoints(self):
        create_mock = self.client.post("/api/api/projects/mock")
        self.assertEqual(create_mock.status_code, 200)
        project_id = create_mock.json()["project_id"]

        extract = self.client.post(f"/api/projects/{project_id}/documents/extract")
        self.assertEqual(extract.status_code, 200)
        self._wait_for_legacy_task(extract.json()["task_id"])

        outline = self.client.post(
            f"/api/projects/{project_id}/outline/generate",
            json={"max_level": 3, "template": "标准投标书模板"},
        )
        self.assertEqual(outline.status_code, 200)
        self._wait_for_legacy_task(outline.json()["task_id"])

        sections_response = self.client.get(f"/api/projects/{project_id}/sections")
        self.assertEqual(sections_response.status_code, 200)
        sections = sections_response.json()["data"]["sections"]
        self.assertGreater(len(sections), 0)
        target_section = sections[0]

        guide_text = "AJ补测：章节撰写要求更新"
        update_guide = self.client.put(
            f"/api/projects/{project_id}/sections/{target_section['section_id']}/guide",
            json={"writing_guide": guide_text},
        )
        self.assertEqual(update_guide.status_code, 200)

        section_after_guide = self.client.get(
            f"/api/projects/{project_id}/sections/{target_section['section_id']}"
        )
        self.assertEqual(section_after_guide.status_code, 200)
        self.assertEqual(section_after_guide.json()["data"]["writing_guide"], guide_text)

        content_text = "AJ补测：章节正文手工改写。"
        update_content = self.client.put(
            f"/api/projects/{project_id}/sections/{target_section['section_id']}/content",
            json={"content": content_text},
        )
        self.assertEqual(update_content.status_code, 200)
        self.assertEqual(update_content.json()["data"]["word_count"], len(content_text))

        section_after_content = self.client.get(
            f"/api/projects/{project_id}/sections/{target_section['section_id']}"
        )
        self.assertEqual(section_after_content.status_code, 200)
        self.assertEqual(section_after_content.json()["data"]["content"], content_text)
        self.assertEqual(section_after_content.json()["data"]["word_count"], len(content_text))

    def test_agent_v1_requires_token(self):
        no_token = self.client.get("/api/v1/capabilities")
        self.assertIn(no_token.status_code, {401, 403})

        invalid_token = self.client.get(
            "/api/v1/capabilities",
            headers={"Authorization": "Bearer invalid-token"},
        )
        self.assertIn(invalid_token.status_code, {401, 403})

        valid_token = self.client.get("/api/v1/capabilities", headers=self.agent_headers)
        self.assertEqual(valid_token.status_code, 200)

    def test_project_crud_and_upload_validation(self):
        response = self.client.post("/api/projects", json={"name": "API测试项目"})
        self.assertEqual(response.status_code, 201)
        project = response.json()
        self.assertIn("id", project)

        project_page = self.client.get(f"/project/{project['id']}")
        self.assertEqual(project_page.status_code, 200)
        self.assertIn("招标书附件上传", project_page.text)

        bad_upload = self.client.post(
            f"/api/projects/{project['id']}/documents",
            files={"file": ("not-allowed.txt", io.BytesIO(b"demo"), "text/plain")},
        )
        self.assertEqual(bad_upload.status_code, 400)
        self.assertIn("不支持的文件类型", bad_upload.text)

        delete_response = self.client.delete(f"/api/api/projects/{project['id']}")
        self.assertEqual(delete_response.status_code, 200)

    def test_mock_project_end_to_end_flow(self):
        create_mock = self.client.post("/api/api/projects/mock")
        self.assertEqual(create_mock.status_code, 200)
        mock_payload = create_mock.json()
        self.assertTrue(mock_payload["success"])
        project_id = mock_payload["project_id"]

        extract = self.client.post(f"/api/projects/{project_id}/documents/extract")
        self.assertEqual(extract.status_code, 200)
        extract_payload = extract.json()
        self.assertTrue(extract_payload["success"])
        extract_result = self._wait_for_legacy_task(extract_payload["task_id"])
        self.assertGreater(len(extract_result["technical"]), 50)
        self.assertGreater(len(extract_result["scoring"]), 50)

        specs = self.client.get(f"/api/projects/{project_id}/specifications")
        self.assertEqual(specs.status_code, 200)
        self.assertIn("technical", specs.json())

        outline = self.client.post(
            f"/api/projects/{project_id}/outline/generate",
            json={"max_level": 3, "template": "标准投标书模板"},
        )
        self.assertEqual(outline.status_code, 200)
        outline_payload = outline.json()
        self.assertTrue(outline_payload["success"])
        outline_result = self._wait_for_legacy_task(outline_payload["task_id"])
        self.assertIn("outline", outline_result)

        outline_get = self.client.get(f"/api/projects/{project_id}/outline")
        self.assertEqual(outline_get.status_code, 200)

        document = self.client.post(
            f"/api/projects/{project_id}/document/generate",
            json={
                "options": {
                    "enable_charts": False,
                    "enable_images": False,
                    "word_count_per_section": 500,
                }
            },
        )
        self.assertEqual(document.status_code, 200)
        task_id = document.json()["task_id"]

        final_task_status = None
        for _ in range(60):
            task_status = self.client.get(f"/api/tasks/{task_id}")
            self.assertEqual(task_status.status_code, 200)
            final_task_status = task_status.json()
            if final_task_status["status"] == "completed":
                break
            time.sleep(0.5)

        self.assertIsNotNone(final_task_status)
        self.assertEqual(final_task_status["status"], "completed")

        final_document = self.client.get(f"/api/projects/{project_id}/document/final")
        self.assertEqual(final_document.status_code, 200)
        final_payload = final_document.json()
        self.assertIn("content", final_payload)
        self.assertGreater(final_payload["word_count"], 1000)

        markdown_export = self.client.get(f"/api/projects/{project_id}/document/markdown")
        self.assertEqual(markdown_export.status_code, 200)
        self.assertIn("text/markdown", markdown_export.headers["content-type"])
        self.assertGreater(len(markdown_export.text), 100)

        word_export = self.client.get(f"/api/projects/{project_id}/document/word")
        self.assertEqual(word_export.status_code, 200)
        self.assertIn(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            word_export.headers["content-type"],
        )
        self.assertGreater(len(word_export.content), 100)

    def test_agent_v1_workspace_flow_with_revision_and_exports(self):
        create = self.client.post("/api/v1/projects", json={"name": "Agent V1 Workspace"}, headers=self.agent_headers)
        self.assertEqual(create.status_code, 201)
        project_id = create.json()["project_id"]

        specs = self.client.put(
            f"/api/v1/projects/{project_id}/specifications",
            json={"technical": "技术要求A", "scoring": "评分要求B"},
            headers=self.agent_headers,
        )
        self.assertEqual(specs.status_code, 200)

        initial_outline = [
            {"title": "执行方案", "children": [{"title": "实施步骤"}]},
            {"title": "保障体系"},
        ]
        outline_put = self.client.put(
            f"/api/v1/projects/{project_id}/outline",
            json={"outline": initial_outline, "max_level": 2, "template": "Agent V1"},
            headers=self.agent_headers,
        )
        self.assertEqual(outline_put.status_code, 200)
        first_outline = outline_put.json()
        self.assertEqual(first_outline["revision"], 1)

        outline_get = self.client.get(f"/api/v1/projects/{project_id}/outline", headers=self.agent_headers)
        self.assertEqual(outline_get.status_code, 200)
        outline_payload = outline_get.json()
        first_section = outline_payload["outline"][0]
        second_section = outline_payload["outline"][1]
        child_section = first_section["children"][0]

        reordered_outline = [
            {
                "section_id": second_section["section_id"],
                "title": second_section["title"],
            },
            {
                "section_id": first_section["section_id"],
                "title": first_section["title"],
                "children": [
                    {
                        "section_id": child_section["section_id"],
                        "title": child_section["title"],
                    }
                ],
            },
        ]
        reorder_resp = self.client.put(
            f"/api/v1/projects/{project_id}/outline",
            json={
                "outline": reordered_outline,
                "revision": outline_payload["revision"],
                "max_level": 2,
                "template": "Agent V1",
            },
            headers=self.agent_headers,
        )
        self.assertEqual(reorder_resp.status_code, 200)
        reordered = reorder_resp.json()["outline"]
        self.assertEqual(reordered[0]["section_id"], second_section["section_id"])
        self.assertEqual(reordered[0]["section_code"], "1")
        self.assertEqual(reordered[1]["section_id"], first_section["section_id"])
        self.assertEqual(reordered[1]["children"][0]["section_id"], child_section["section_id"])
        self.assertEqual(reordered[1]["children"][0]["section_code"], "2.1")

        sections_resp = self.client.get(f"/api/v1/projects/{project_id}/sections", headers=self.agent_headers)
        self.assertEqual(sections_resp.status_code, 200)
        sections = {item["section_id"]: item for item in sections_resp.json()["sections"]}

        conflict_bulk = self.client.post(
            f"/api/v1/projects/{project_id}/sections:bulk-upsert",
            json={
                "sections": [
                    {
                        "section_id": second_section["section_id"],
                        "revision": sections[second_section["section_id"]]["revision"],
                        "content": "保障体系内容",
                    },
                    {
                        "section_id": child_section["section_id"],
                        "revision": 999,
                        "content": "实施步骤内容",
                    },
                ]
            },
            headers=self.agent_headers,
        )
        self.assertEqual(conflict_bulk.status_code, 409)

        second_after_conflict = self.client.get(
            f"/api/v1/projects/{project_id}/sections/{second_section['section_id']}",
            headers=self.agent_headers,
        )
        self.assertEqual(second_after_conflict.status_code, 200)
        self.assertEqual(second_after_conflict.json()["content"], "")

        single_section = self.client.put(
            f"/api/v1/projects/{project_id}/sections/{second_section['section_id']}",
            json={
                "revision": sections[second_section["section_id"]]["revision"],
                "content": "保障体系内容",
                "status": "written",
            },
            headers=self.agent_headers,
        )
        self.assertEqual(single_section.status_code, 200)
        self.assertEqual(single_section.json()["revision"], sections[second_section["section_id"]]["revision"] + 1)

        stale_update = self.client.put(
            f"/api/v1/projects/{project_id}/sections/{second_section['section_id']}",
            json={
                "revision": sections[second_section["section_id"]]["revision"],
                "content": "旧 revision 写入",
                "status": "written",
            },
            headers=self.agent_headers,
        )
        self.assertEqual(stale_update.status_code, 409)

        refreshed_sections = self.client.get(f"/api/v1/projects/{project_id}/sections", headers=self.agent_headers).json()["sections"]
        refreshed_map = {item["section_id"]: item for item in refreshed_sections}
        bulk_ok = self.client.post(
            f"/api/v1/projects/{project_id}/sections:bulk-upsert",
            json={
                "sections": [
                    {
                        "section_id": first_section["section_id"],
                        "revision": refreshed_map[first_section["section_id"]]["revision"],
                        "content": "执行方案总述",
                    },
                    {
                        "section_id": child_section["section_id"],
                        "revision": refreshed_map[child_section["section_id"]]["revision"],
                        "content": "实施步骤内容",
                    },
                ]
            },
            headers=self.agent_headers,
        )
        self.assertEqual(bulk_ok.status_code, 200)

        validate_before_compile = self.client.post(f"/api/v1/projects/{project_id}/validate", headers=self.agent_headers)
        self.assertEqual(validate_before_compile.status_code, 200)
        self.assertTrue(validate_before_compile.json()["valid"])

        compile_resp = self.client.post(f"/api/v1/projects/{project_id}/document:compile", headers=self.agent_headers)
        self.assertEqual(compile_resp.status_code, 200)
        self.assertIn("1 保障体系", compile_resp.json()["content"])
        self.assertIn("2.1 实施步骤", compile_resp.json()["content"])

        status_summary = self.client.get(f"/api/v1/projects/{project_id}/status-summary", headers=self.agent_headers)
        self.assertEqual(status_summary.status_code, 200)
        self.assertTrue(status_summary.json()["can_compile"])
        self.assertTrue(status_summary.json()["document_available"])

        export_resp = self.client.post(
            f"/api/v1/projects/{project_id}/exports",
            json={"format": "markdown"},
            headers=self.agent_headers,
        )
        self.assertEqual(export_resp.status_code, 201)
        export_id = export_resp.json()["id"]
        export_meta = self.client.get(f"/api/v1/exports/{export_id}", headers=self.agent_headers)
        self.assertEqual(export_meta.status_code, 200)
        self.assertEqual(export_meta.json()["status"], "completed")
        download = self.client.get(export_meta.json()["download_url"], headers=self.agent_headers)
        self.assertEqual(download.status_code, 200)
        self.assertIn("text/markdown", download.headers["content-type"])
        self.assertIn("保障体系内容", download.text)

        events = self.client.get(f"/api/v1/projects/{project_id}/events", headers=self.agent_headers)
        self.assertEqual(events.status_code, 200)
        self.assertGreaterEqual(len(events.json()["events"]), 5)

    def test_agent_v1_engine_mode_happy_path(self):
        create = self.client.post("/api/v1/projects", json={"name": "Agent V1 Engine", "type": "mock"}, headers=self.agent_headers)
        self.assertEqual(create.status_code, 201)
        project_id = create.json()["project_id"]

        specs = self.client.post(f"/api/v1/projects/{project_id}/extract-specs", headers=self.agent_headers)
        self.assertEqual(specs.status_code, 200)
        self.assertGreater(len(specs.json()["technical"]), 50)

        outline = self.client.post(f"/api/v1/projects/{project_id}/outline:generate", headers=self.agent_headers)
        self.assertEqual(outline.status_code, 200)
        self.assertGreater(outline.json()["revision"], 0)

        document = self.client.post(
            f"/api/v1/projects/{project_id}/document:generate",
            json={
                "options": {
                    "enable_charts": False,
                    "enable_images": False,
                    "word_count_per_section": 300,
                }
            },
            headers=self.agent_headers,
        )
        self.assertEqual(document.status_code, 200)
        task_id = document.json()["task_id"]

        final_task_status = None
        for _ in range(60):
            task_status = self.client.get(f"/api/v1/tasks/{task_id}", headers=self.agent_headers)
            self.assertEqual(task_status.status_code, 200)
            final_task_status = task_status.json()
            if final_task_status["status"] == "completed":
                break
            time.sleep(0.2)

        self.assertIsNotNone(final_task_status)
        self.assertEqual(final_task_status["status"], "completed")

        validate = self.client.post(f"/api/v1/projects/{project_id}/validate", headers=self.agent_headers)
        self.assertEqual(validate.status_code, 200)
        self.assertTrue(validate.json()["valid"])

        document_get = self.client.get(f"/api/v1/projects/{project_id}/document", headers=self.agent_headers)
        self.assertEqual(document_get.status_code, 200)
        self.assertGreater(document_get.json()["word_count"], 1000)

    def test_agent_v1_source_document_download_and_text(self):
        create = self.client.post("/api/v1/projects", json={"name": "Agent V1 Source"}, headers=self.agent_headers)
        self.assertEqual(create.status_code, 201)
        project_id = create.json()["project_id"]

        upload = self.client.post(
            f"/api/v1/projects/{project_id}/source-document",
            files={
                "file": (
                    "source.docx",
                    self._build_docx_bytes(["第一段：招标项目概述", "第二段：技术规格说明"]),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            headers=self.agent_headers,
        )
        self.assertEqual(upload.status_code, 201)

        metadata = self.client.get(f"/api/v1/projects/{project_id}/source-document", headers=self.agent_headers)
        self.assertEqual(metadata.status_code, 200)
        self.assertTrue(metadata.json()["parse_support"]["supported"])

        download = self.client.get(f"/api/v1/projects/{project_id}/source-document/download", headers=self.agent_headers)
        self.assertEqual(download.status_code, 200)
        self.assertIn(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            download.headers["content-type"],
        )

        text = self.client.get(f"/api/v1/projects/{project_id}/source-document/text", headers=self.agent_headers)
        self.assertEqual(text.status_code, 200)
        payload = text.json()
        self.assertIn("招标项目概述", payload["text"])
        self.assertIn("技术规格说明", payload["text"])
        self.assertGreater(payload["text_length"], 10)

    def test_agent_v1_engine_endpoints_fail_fast_when_not_configured(self):
        original_ai = copy.deepcopy(config_module.config._config_data.get("ai", {}))
        config_module.config._config_data["ai"] = {
            **original_ai,
            "api_key": "",
            "api_base": "",
            "model": "",
        }
        try:
            capabilities = self.client.get("/api/v1/capabilities", headers=self.agent_headers)
            self.assertEqual(capabilities.status_code, 200)
            self.assertFalse(capabilities.json()["engine"]["enabled"])

            create = self.client.post("/api/v1/projects", json={"name": "Engine Disabled"}, headers=self.agent_headers)
            self.assertEqual(create.status_code, 201)
            project_id = create.json()["project_id"]

            upload = self.client.post(
                f"/api/v1/projects/{project_id}/source-document",
                files={
                    "file": (
                        "engine-disabled.docx",
                        self._build_docx_bytes(["需要 Agent 自己提取的文本"]),
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
                headers=self.agent_headers,
            )
            self.assertEqual(upload.status_code, 201)

            specs_put = self.client.put(
                f"/api/v1/projects/{project_id}/specifications",
                json={"technical": "T", "scoring": "S"},
                headers=self.agent_headers,
            )
            self.assertEqual(specs_put.status_code, 200)

            outline_put = self.client.put(
                f"/api/v1/projects/{project_id}/outline",
                json={"outline": [{"title": "章节一"}], "max_level": 1, "template": "manual"},
                headers=self.agent_headers,
            )
            self.assertEqual(outline_put.status_code, 200)
            section_id = outline_put.json()["outline"][0]["section_id"]

            for path, body in [
                (f"/api/v1/projects/{project_id}/extract-specs", None),
                (f"/api/v1/projects/{project_id}/outline:generate", None),
                (
                    f"/api/v1/projects/{project_id}/sections/{section_id}:generate",
                    {"options": {"enable_charts": False, "enable_images": False, "word_count": 200}},
                ),
                (
                    f"/api/v1/projects/{project_id}/document:generate",
                    {"options": {"enable_charts": False, "enable_images": False, "word_count_per_section": 200}},
                ),
            ]:
                if body is None:
                    response = self.client.post(path, headers=self.agent_headers)
                else:
                    response = self.client.post(path, json=body, headers=self.agent_headers)
                self.assertEqual(response.status_code, 503)
                payload = response.json()
                error_code = payload.get("error_code") or payload.get("detail", {}).get("code")
                self.assertEqual(error_code, "engine_not_configured")
        finally:
            config_module.config._config_data["ai"] = original_ai

    def test_agent_v1_extract_specs_surfaces_engine_request_failed(self):
        create = self.client.post(
            "/api/v1/projects",
            json={"name": "Engine Upstream Failure"},
            headers=self.agent_headers,
        )
        self.assertEqual(create.status_code, 201)
        project_id = create.json()["project_id"]

        upload = self.client.post(
            f"/api/v1/projects/{project_id}/source-document",
            files={
                "file": (
                    "engine-upstream-failure.docx",
                    self._build_docx_bytes(["招标项目概述", "技术指标要求"]),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            headers=self.agent_headers,
        )
        self.assertEqual(upload.status_code, 201)

        mocked_response = Mock()
        mocked_response.status_code = 404
        mocked_response.text = (
            '{"error":{"code":"InvalidEndpointOrModel.NotFound","message":"model missing"}}'
        )
        mocked_response.raise_for_status.side_effect = requests.HTTPError(response=mocked_response)

        original_ai = copy.deepcopy(config_module.config._config_data["ai"])
        config_module.config._config_data["ai"]["api_key"] = "test-key"
        config_module.config._config_data["ai"]["api_base"] = "https://example.invalid/v1"
        config_module.config._config_data["ai"]["model"] = "test-model"
        try:
            with patch("ai_service.requests.post", return_value=mocked_response):
                response = self.client.post(
                    f"/api/v1/projects/{project_id}/extract-specs",
                    headers=self.agent_headers,
                )
        finally:
            config_module.config._config_data["ai"] = original_ai

        self.assertEqual(response.status_code, 502)
        payload = response.json()["detail"]
        self.assertEqual(payload["code"], "engine_request_failed")
        self.assertIn("API 请求失败: 404", payload["message"])


if __name__ == "__main__":
    unittest.main()
