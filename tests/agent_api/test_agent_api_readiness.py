import copy
import io
import time
from unittest.mock import patch

from tests.agent_api.support import AgentApiTestCase


class AgentApiReadinessTests(AgentApiTestCase):
    def wait_for_v1_task(self, task_id, name, attempts=60, interval=0.2):
        final_task = None
        for attempt in range(attempts):
            final_task = self.api_call(
                f"{name}-poll-{attempt + 1:02d}",
                "GET",
                f"/api/v1/tasks/{task_id}",
                expected_status=200,
            ).json()
            if final_task.get("status") in {"completed", "failed", "cancelled"}:
                break
            time.sleep(interval)
        self.assertIsNotNone(final_task)
        self.assertEqual(final_task.get("status"), "completed", final_task)
        return final_task

    def test_agent_api_requires_valid_token(self):
        for name, method, path, body in [
            ("capabilities", "GET", "/api/v1/capabilities", None),
            ("create-project", "POST", "/api/v1/projects", {"name": "Missing Auth"}),
        ]:
            unauthorized = self.api_call_without_token(
                f"agent-token-missing-{name}",
                method,
                path,
                json=body,
                expected_status={401, 403},
            ).json()
            missing_code = unauthorized.get("error_code") or unauthorized.get("detail", {}).get("code")
            self.assertIn(missing_code, {"agent_token_invalid", "agent_token_missing"})

            invalid = self.api_call(
                f"agent-token-invalid-{name}",
                method,
                path,
                headers={"Authorization": "Bearer invalid-token"},
                json=body,
                expected_status={401, 403},
            ).json()
            invalid_code = invalid.get("error_code") or invalid.get("detail", {}).get("code")
            self.assertEqual(invalid_code, "agent_token_invalid")

        valid = self.api_call(
            "agent-token-valid-capabilities",
            "GET",
            "/api/v1/capabilities",
            expected_status=200,
        ).json()
        self.assertIn("engine", valid)

    def test_public_agent_docs_exposed_and_consistent(self):
        access_package = self.api_call_without_token(
            "agent-access-package",
            "GET",
            "/api/api/settings/agent/access-package",
            expected_status=200,
        ).json()
        self.assertIn("/agent/skill.md", access_package.get("skill_url", ""))
        self.assertIn("/agent/openapi.json", access_package.get("openapi_url", ""))
        self.assertIn("/capabilities", access_package.get("capabilities_url", ""))
        self.assertIn("Agent Token:", access_package.get("copy_text", ""))
        self.assertIn("Base URL:", access_package.get("copy_text", ""))
        self.assertIn("SKILL.md URL:", access_package.get("copy_text", ""))
        self.assertIn("结构完整性校验", access_package.get("copy_text", ""))
        self.assertNotIn("OpenAPI JSON URL", access_package.get("copy_text", ""))
        self.assertNotIn("Capabilities URL", access_package.get("copy_text", ""))

        skill = self.api_call_without_token(
            "public-skill",
            "GET",
            access_package["skill_url"],
            expected_status=200,
        )
        self.assertIn("OpenAPI JSON URL", skill.text)

        openapi = self.api_call_without_token(
            "public-openapi",
            "GET",
            access_package["openapi_url"],
            expected_status=200,
        ).json()
        self.assertEqual(openapi["info"]["title"], "aibid2 Agent API")
        self.assertIn("/v1/projects", openapi["paths"])
        self.assertEqual(openapi["servers"][0]["url"], "/api")

    def test_pure_agent_mode_supports_source_document_access(self):
        project_id = self.create_project("source-document-access")
        upload = self.upload_source_document(project_id, "source-document-access").json()
        self.assertEqual(upload.get("status"), "source_ready")

        metadata = self.api_call(
            "source-document-access-get-metadata",
            "GET",
            f"/api/v1/projects/{project_id}/source-document",
            expected_status=200,
        ).json()
        self.assertEqual(metadata.get("filename"), "agent-source.docx")

        download = self.api_call(
            "source-document-access-download",
            "GET",
            f"/api/v1/projects/{project_id}/source-document/download",
            expected_status=200,
        )
        self.assertIn(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            download.headers.get("content-type", ""),
        )
        self.recorder.export_file("source-document-access-download", download.content, ".docx")

        parsed = self.api_call(
            "source-document-access-parse",
            "POST",
            f"/api/v1/projects/{project_id}/source-document:parse",
            json={},
            expected_status=200,
        ).json()
        self.assertIn("text", parsed)
        self.assertIn("技术指标", parsed["text"])

    def test_capabilities_disclose_parser_and_engine_state(self):
        response = self.api_call(
            "capabilities",
            "GET",
            "/api/v1/capabilities",
            expected_status=200,
        )
        payload = response.json()
        self.assertIn("ai_enabled", payload)
        self.assertFalse(payload["ai_enabled"])
        self.assertTrue(payload.get("parse_enabled"))
        self.assertIn("docx", payload.get("supported_source_types", []))

    def test_ai_generation_endpoints_fail_cleanly_when_engine_not_configured(self):
        project_id = self.create_project("engine-disabled")
        self.upload_source_document(project_id, "engine-disabled")

        specs = self.api_call(
            "engine-disabled-extract-specs",
            "POST",
            f"/api/v1/projects/{project_id}/extract-specs",
            json={},
            expected_status={400, 409, 503},
        ).json()
        self.assertEqual(specs.get("error_code"), "engine_not_configured")

        specs_async = self.api_call(
            "engine-disabled-extract-specs-async",
            "POST",
            f"/api/v1/projects/{project_id}/extract-specs:async",
            json={},
            expected_status={400, 409, 503},
        ).json()
        self.assertEqual(specs_async.get("error_code"), "engine_not_configured")

        self.api_call(
            "engine-disabled-put-specifications",
            "PUT",
            f"/api/v1/projects/{project_id}/specifications",
            json=self.fixture["specifications"],
            expected_status=200,
        )

        outline = self.api_call(
            "engine-disabled-outline-generate",
            "POST",
            f"/api/v1/projects/{project_id}/outline:generate",
            json=self.fixture["engine_outline_generate"],
            expected_status={400, 409, 503},
        ).json()
        self.assertEqual(outline.get("error_code"), "engine_not_configured")

        outline_async = self.api_call(
            "engine-disabled-outline-generate-async",
            "POST",
            f"/api/v1/projects/{project_id}/outline:generate:async",
            json=self.fixture["engine_outline_generate"],
            expected_status={400, 409, 503},
        ).json()
        self.assertEqual(outline_async.get("error_code"), "engine_not_configured")

        outline_put = self.api_call(
            "engine-disabled-put-outline",
            "PUT",
            f"/api/v1/projects/{project_id}/outline",
            json={"outline": self.fixture["workspace_outline"]},
            expected_status=200,
        ).json()
        section_id = outline_put["outline"][0]["section_id"]

        section_generate = self.api_call(
            "engine-disabled-section-generate",
            "POST",
            f"/api/v1/projects/{project_id}/sections/{section_id}:generate",
            json={"options": self.fixture["document_generate_options"]["options"]},
            expected_status={400, 409, 503},
        ).json()
        self.assertEqual(section_generate.get("error_code"), "engine_not_configured")

        section_generate_async = self.api_call(
            "engine-disabled-section-generate-async",
            "POST",
            f"/api/v1/projects/{project_id}/sections/{section_id}:generate:async",
            json={"options": self.fixture["document_generate_options"]["options"]},
            expected_status={400, 409, 503},
        ).json()
        self.assertEqual(section_generate_async.get("error_code"), "engine_not_configured")

        document_generate = self.api_call(
            "engine-disabled-document-generate",
            "POST",
            f"/api/v1/projects/{project_id}/document:generate",
            json=self.fixture["document_generate_options"],
            expected_status={400, 409, 503},
        ).json()
        self.assertEqual(document_generate.get("error_code"), "engine_not_configured")

    def test_workspace_mode_happy_path(self):
        project_id, sections = self.seed_workspace_project("workspace-happy-path")
        sections_by_title = {section["title"]: section for section in sections}

        first_section = sections_by_title["项目理解"]
        self.api_call(
            "workspace-happy-path-put-single-section",
            "PUT",
            f"/api/v1/projects/{project_id}/sections/{first_section['section_id']}",
            json={
                "title": first_section["title"],
                "content": self.fixture["workspace_section_content"]["项目理解"],
                "revision": first_section["revision"],
                "source": "workspace-mode-test",
            },
            expected_status=200,
        )

        bulk_items = []
        for title in ("工作分解结构", "质量保障"):
            section = sections_by_title[title]
            bulk_items.append(
                {
                    "section_id": section["section_id"],
                    "title": section["title"],
                    "content": self.fixture["workspace_section_content"][title],
                    "revision": section["revision"],
                    "source": "workspace-mode-test",
                }
            )

        self.api_call(
            "workspace-happy-path-bulk-upsert",
            "POST",
            f"/api/v1/projects/{project_id}/sections:bulk-upsert",
            json={"sections": bulk_items},
            expected_status=200,
        )

        self.api_call(
            "workspace-happy-path-compile",
            "POST",
            f"/api/v1/projects/{project_id}/document:compile",
            json={},
            expected_status=200,
        )

        validate = self.api_call(
            "workspace-happy-path-validate",
            "POST",
            f"/api/v1/projects/{project_id}/validate",
            json={},
            expected_status=200,
        ).json()
        self.assertTrue(validate.get("valid"))
        self.assertTrue(validate.get("export_ready"))

        document = self.api_call(
            "workspace-happy-path-get-document",
            "GET",
            f"/api/v1/projects/{project_id}/document",
            expected_status=200,
        ).json()
        self.assertTrue(document.get("content"))

        self.export_document(project_id, "workspace-happy-path")

        status = self.get_status_summary(project_id, "workspace-happy-path")
        self.assertIn(status.get("project_status"), {"document_ready", "completed"})
        self.assertTrue(status.get("can_export"))

    def test_sections_bulk_upsert_is_atomic(self):
        project_id, sections = self.seed_workspace_project("bulk-upsert-atomic")
        valid_section = next(section for section in sections if section["title"] == "项目理解")
        invalid_section = next(section for section in sections if section["title"] == "工作分解结构")

        self.api_call(
            "bulk-upsert-atomic-invalid-write",
            "POST",
            f"/api/v1/projects/{project_id}/sections:bulk-upsert",
            json={
                "sections": [
                    {
                        "section_id": valid_section["section_id"],
                        "title": valid_section["title"],
                        "content": "这条写入如果事务不完整，会留下脏数据。",
                        "revision": valid_section["revision"],
                    },
                    {
                        "section_id": invalid_section["section_id"],
                        "title": invalid_section["title"],
                        "content": "故意使用错误 revision，触发整批失败。",
                        "revision": invalid_section["revision"] + 99,
                    },
                ]
            },
            expected_status={400, 409},
        )

        reloaded_sections = self.get_sections(project_id, "bulk-upsert-atomic-after-failure")
        for section in reloaded_sections:
            self.assertEqual(section.get("revision"), 0)
            self.assertFalse(section.get("content"))
            self.assertIn(section.get("status"), {None, "pending", "outline_ready"})

    def test_revision_conflict_rejected(self):
        project_id, sections = self.seed_workspace_project("revision-conflict")
        target = next(section for section in sections if section["title"] == "项目理解")

        success = self.api_call(
            "revision-conflict-first-write",
            "PUT",
            f"/api/v1/projects/{project_id}/sections/{target['section_id']}",
            json={
                "title": target["title"],
                "content": "第一次写入应成功，并推进 revision。",
                "revision": target["revision"],
            },
            expected_status=200,
        ).json()
        self.assertGreaterEqual(success.get("revision", 1), 1)

        self.api_call(
            "revision-conflict-stale-write",
            "PUT",
            f"/api/v1/projects/{project_id}/sections/{target['section_id']}",
            json={
                "title": target["title"],
                "content": "这次写入应被拒绝，不能覆盖新版本。",
                "revision": target["revision"],
            },
            expected_status=409,
        )

        reloaded = self.get_section(project_id, target["section_id"], "revision-conflict-reload")
        self.assertEqual(reloaded.get("content"), "第一次写入应成功，并推进 revision。")

    def test_outline_reorder_preserves_section_identity(self):
        project_id, sections = self.seed_workspace_project("outline-reorder")
        baseline = {
            section["title"]: {
                "section_id": section["section_id"],
                "section_code": section["section_code"],
            }
            for section in sections
        }

        outline = self.api_call(
            "outline-reorder-get-outline",
            "GET",
            f"/api/v1/projects/{project_id}/outline",
            expected_status=200,
        ).json()
        outline_nodes = outline.get("outline") if isinstance(outline, dict) else outline
        reordered = copy.deepcopy(outline_nodes)
        reordered[1]["children"].reverse()
        reordered.reverse()

        self.api_call(
            "outline-reorder-put-outline",
            "PUT",
            f"/api/v1/projects/{project_id}/outline",
            json={"outline": reordered, "revision": outline["revision"]},
            expected_status=200,
        )

        current_sections = self.get_sections(project_id, "outline-reorder-after")
        current = {
            section["title"]: {
                "section_id": section["section_id"],
                "section_code": section["section_code"],
            }
            for section in current_sections
        }

        self.assertEqual(
            {title: values["section_id"] for title, values in current.items()},
            {title: values["section_id"] for title, values in baseline.items()},
        )
        self.assertTrue(
            any(current[title]["section_code"] != baseline[title]["section_code"] for title in baseline)
        )

    @patch("ai_service.requests.post", side_effect=AssertionError("mock must never call cloud"))
    def test_engine_mode_happy_path(self, provider_request):
        project_id = self.create_project("engine-happy-path", project_type="mock")
        source_document = self.fixture["source_document"]

        self.api_call(
            "engine-happy-path-upload-source",
            "POST",
            f"/api/v1/projects/{project_id}/source-document",
            files={
                "file": (
                    source_document["filename"],
                    io.BytesIO(source_document["content"].encode("utf-8")),
                    source_document["content_type"],
                )
            },
            expected_status={200, 201},
        )

        extract_async = self.api_call(
            "engine-happy-path-extract-specs-async",
            "POST",
            f"/api/v1/projects/{project_id}/extract-specs:async",
            json={},
            expected_status={200, 202},
        ).json()
        extract_task = extract_async.get("task_id")
        self.assertTrue(extract_task, msg=f"Missing task_id from extract-specs:async response: {extract_async}")
        self.wait_for_v1_task(extract_task, "engine-happy-path-extract-specs-async")

        outline_async = self.api_call(
            "engine-happy-path-outline-generate-async",
            "POST",
            f"/api/v1/projects/{project_id}/outline:generate:async",
            json=self.fixture["engine_outline_generate"],
            expected_status={200, 202},
        ).json()
        outline_task = outline_async.get("task_id")
        self.assertTrue(outline_task, msg=f"Missing task_id from outline:generate:async response: {outline_async}")
        self.wait_for_v1_task(outline_task, "engine-happy-path-outline-generate-async")

        sections = self.api_call(
            "engine-happy-path-list-sections-before-section-async",
            "GET",
            f"/api/v1/projects/{project_id}/sections",
            expected_status=200,
        ).json()["sections"]
        target_section = next(section for section in sections if section["section_id"] == "1.1")
        section_task_response = self.api_call(
            "engine-happy-path-section-generate-async",
            "POST",
            f"/api/v1/projects/{project_id}/sections/{target_section['section_id']}:generate:async",
            json={"options": self.fixture["document_generate_options"]["options"]},
            expected_status={200, 202},
        ).json()
        section_task = section_task_response.get("task_id")
        self.assertTrue(section_task, msg=f"Missing task_id from section generate async response: {section_task_response}")
        self.wait_for_v1_task(section_task, "engine-happy-path-section-generate-async")

        generate = self.api_call(
            "engine-happy-path-document-generate",
            "POST",
            f"/api/v1/projects/{project_id}/document:generate",
            json=self.fixture["document_generate_options"],
            expected_status={200, 202},
        ).json()
        task_id = generate.get("task_id")
        self.assertTrue(task_id, msg=f"Missing task_id from document:generate response: {generate}")

        final_task = None
        for _ in range(60):
            final_task = self.api_call(
                "engine-happy-path-task-poll",
                "GET",
                f"/api/v1/tasks/{task_id}",
                expected_status=200,
            ).json()
            if final_task.get("status") == "completed":
                break
            time.sleep(0.2)

        self.assertIsNotNone(final_task)
        self.assertEqual(final_task.get("status"), "completed")
        generated_sections = self.api_call(
            "engine-happy-path-all-generated-sections", "GET",
            f"/api/v1/projects/{project_id}/sections", expected_status=200,
        ).json()["sections"]
        expected_ids = {node["section_id"] for node in sections}
        self.assertEqual({node["section_id"] for node in generated_sections}, expected_ids)
        for section in generated_sections:
            self.assertTrue((section.get("content") or "").strip(), section)
        self.assertTrue(any(section["section_id"] == "1" for section in generated_sections))
        provider_request.assert_not_called()

        validate = self.api_call(
            "engine-happy-path-validate",
            "POST",
            f"/api/v1/projects/{project_id}/validate",
            json={},
            expected_status=200,
        ).json()
        self.assertTrue(validate.get("valid"))
        self.assertTrue(validate.get("export_ready"))

        self.export_document(project_id, "engine-happy-path")

        status = self.get_status_summary(project_id, "engine-happy-path")
        self.assertTrue(status.get("can_export"))
