import copy
import importlib
import json
import os
import sys
import tempfile
import time
import unittest
from io import BytesIO
from itertools import count
from pathlib import Path

from docx import Document


ROOT_DIR = Path(__file__).resolve().parents[2]
FIXTURE_PATH = ROOT_DIR / "tests" / "fixtures" / "agent_api_readiness.json"

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import config as config_module


def load_fixture() -> dict:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def _timestamp() -> str:
    return time.strftime("%Y-%m-%dT%H-%M-%S")


class ArtifactRecorder:
    def __init__(self, suite_name: str, case_name: str):
        base_dir = os.environ.get("TEST_ARTIFACT_DIR")
        if base_dir:
            root = Path(base_dir)
        else:
            root = ROOT_DIR / "artifacts" / "manual-runs" / _timestamp()

        self.case_dir = root / suite_name / case_name
        self.case_dir.mkdir(parents=True, exist_ok=True)
        self._counter = count(1)

    def _write_json(self, relative_name: str, payload: dict) -> Path:
        target = self.case_dir / relative_name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return target

    def request_response(self, name: str, method: str, path: str, request_data: dict, response) -> Path:
        sequence = next(self._counter)
        payload = {
            "name": name,
            "method": method,
            "path": path,
            "request": request_data,
            "response": {
                "status_code": response.status_code,
                "headers": dict(response.headers),
                "body": self._normalize_response_body(response),
            },
            "recorded_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        filename = f"{sequence:02d}-{name}.json"
        return self._write_json(filename, payload)

    def snapshot(self, name: str, payload: dict) -> Path:
        sequence = next(self._counter)
        filename = f"{sequence:02d}-{name}.json"
        return self._write_json(filename, payload)

    def export_file(self, name: str, content: bytes, suffix: str) -> Path:
        sequence = next(self._counter)
        target = self.case_dir / f"{sequence:02d}-{name}{suffix}"
        target.write_bytes(content)
        return target

    def _normalize_response_body(self, response):
        content_type = response.headers.get("content-type", "")
        if "application/json" in content_type:
            try:
                return response.json()
            except ValueError:
                return response.text[:4000]
        if content_type.startswith("text/"):
            return response.text[:4000]
        return {
            "content_type": content_type,
            "bytes": len(response.content),
        }


class AgentApiTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = load_fixture()
        cls.temp_dir = tempfile.TemporaryDirectory(prefix="aibid2-agent-api-")
        cls.agent_token = "agent-test-token"
        cls.original_config = copy.deepcopy(config_module.config._config_data)
        cls.original_save_config = config_module.config._save_config

        config_module.config._config_data["database"]["path"] = os.path.join(
            cls.temp_dir.name, "agent-api.db"
        )
        config_module.config._config_data["app"]["upload_folder"] = os.path.join(
            cls.temp_dir.name, "uploads"
        )
        config_module.config._config_data["ai"]["api_key"] = ""
        config_module.config._config_data["ai"]["api_base"] = ""
        config_module.config._config_data["ai"]["api_url"] = ""
        config_module.config._config_data["ai"]["model"] = ""
        config_module.config._config_data["agent"] = {"token": cls.agent_token}
        config_module.config._config_data["agent_access"] = {
            "token": cls.agent_token,
            "base_url": "http://127.0.0.1:8000/api/v1",
            "skill_url": "http://127.0.0.1:8000/api/v1/skill.md",
        }
        config_module.config._save_config = lambda: True

        database_module = importlib.import_module("database")
        cls.database = importlib.reload(database_module)
        cls.database.init_db()

        routes_module = importlib.import_module("routes")
        cls.routes = importlib.reload(routes_module)
        app_module = importlib.import_module("app")
        cls.app_module = importlib.reload(app_module)

        from fastapi.testclient import TestClient

        cls.client = TestClient(cls.app_module.app, raise_server_exceptions=False)

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        config_module.config._config_data = cls.original_config
        config_module.config._save_config = cls.original_save_config
        cls.temp_dir.cleanup()

    def setUp(self):
        self.recorder = ArtifactRecorder("agent-api", self._testMethodName)

    def agent_headers(self, token: str | None = None) -> dict:
        if token is None:
            token = self.agent_token
        return {"Authorization": f"Bearer {token}"}

    def api_call(self, name: str, method: str, path: str, *, expected_status=None, **kwargs):
        headers = dict(kwargs.pop("headers", {}) or {})
        headers.setdefault("Authorization", f"Bearer {self.agent_token}")
        kwargs["headers"] = headers
        request_data = self._normalize_request(kwargs)
        response = self.client.request(method, path, **kwargs)
        self.recorder.request_response(name, method, path, request_data, response)

        if expected_status is not None:
            if isinstance(expected_status, (set, tuple, list)):
                self.assertIn(
                    response.status_code,
                    expected_status,
                    msg=f"{method} {path} returned {response.status_code}: {response.text}",
                )
            else:
                self.assertEqual(
                    response.status_code,
                    expected_status,
                    msg=f"{method} {path} returned {response.status_code}: {response.text}",
                )

        return response

    def api_call_without_token(self, name: str, method: str, path: str, *, expected_status=None, **kwargs):
        request_data = self._normalize_request(kwargs)
        response = self.client.request(method, path, **kwargs)
        self.recorder.request_response(name, method, path, request_data, response)
        if expected_status is not None:
            if isinstance(expected_status, (set, tuple, list)):
                self.assertIn(
                    response.status_code,
                    expected_status,
                    msg=f"{method} {path} returned {response.status_code}: {response.text}",
                )
            else:
                self.assertEqual(
                    response.status_code,
                    expected_status,
                    msg=f"{method} {path} returned {response.status_code}: {response.text}",
                )
        return response

    def create_project(self, scenario: str, project_type: str = "normal") -> int:
        payload = {
            "name": f"{self.fixture['project_name_prefix']} - {scenario}",
            "type": project_type,
        }
        response = self.api_call(
            f"{scenario}-create-project",
            "POST",
            "/api/v1/projects",
            json=payload,
            expected_status=201,
        )
        data = response.json()
        self.assertIn("project_id", data)
        return data["project_id"]

    def seed_workspace_project(self, scenario: str) -> tuple[int, list]:
        project_id = self.create_project(scenario)
        self.api_call(
            f"{scenario}-put-specifications",
            "PUT",
            f"/api/v1/projects/{project_id}/specifications",
            json=self.fixture["specifications"],
            expected_status=200,
        )
        self.api_call(
            f"{scenario}-put-outline",
            "PUT",
            f"/api/v1/projects/{project_id}/outline",
            json={"outline": self.fixture["workspace_outline"]},
            expected_status=200,
        )
        sections = self.get_sections(project_id, scenario)
        return project_id, sections

    def get_sections(self, project_id: int, scenario: str) -> list[dict]:
        response = self.api_call(
            f"{scenario}-get-sections",
            "GET",
            f"/api/v1/projects/{project_id}/sections",
            expected_status=200,
        )
        payload = response.json()
        if isinstance(payload, list):
            sections = payload
        else:
            sections = payload.get("sections") or payload.get("items") or []
        self.assertGreater(len(sections), 0, msg=f"No sections returned for project {project_id}")
        return sections

    def get_section(self, project_id: int, section_id: str, scenario: str) -> dict:
        response = self.api_call(
            f"{scenario}-get-section-{section_id}",
            "GET",
            f"/api/v1/projects/{project_id}/sections/{section_id}",
            expected_status=200,
        )
        return response.json()

    def get_status_summary(self, project_id: int, scenario: str) -> dict:
        response = self.api_call(
            f"{scenario}-status-summary",
            "GET",
            f"/api/v1/projects/{project_id}/status-summary",
            expected_status=200,
        )
        payload = response.json()
        self.recorder.snapshot(f"{scenario}-status-summary-snapshot", payload)
        return payload

    def export_document(self, project_id: int, scenario: str) -> dict:
        response = self.api_call(
            f"{scenario}-export-document",
            "POST",
            f"/api/v1/projects/{project_id}/exports",
            json={"format": "markdown"},
            expected_status={200, 201, 202},
        )
        payload = response.json()
        export_id = payload.get("export_id") or payload.get("id")
        self.assertTrue(export_id, msg=f"Missing export_id in export response: {payload}")

        self.api_call(
            f"{scenario}-get-export-{export_id}",
            "GET",
            f"/api/v1/exports/{export_id}",
            expected_status=200,
        )
        download_path = payload.get("download_url") or f"/api/v1/exports/{export_id}/download"
        download = self.api_call(
            f"{scenario}-download-export-{export_id}",
            "GET",
            download_path,
            expected_status=200,
        )
        suffix = ".md"
        content_type = download.headers.get("content-type", "")
        if "officedocument" in content_type:
            suffix = ".docx"
        self.recorder.export_file(f"{scenario}-export", download.content, suffix)
        return payload

    def upload_source_document(
        self,
        project_id: int,
        scenario: str,
        *,
        filename: str = "agent-source.docx",
        content: bytes | None = None,
        content_type: str = "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ):
        payload = content if content is not None else self.build_docx_bytes(
            "纯 Agent 模式源文档",
            [
                "第一章 项目背景",
                "技术指标：系统应支持结构化写回、章节编排、校验与导出。",
                "评分标准：重点关注章节完整性、响应准确性和交付稳定性。",
            ],
        )
        return self.api_call(
            f"{scenario}-upload-source",
            "POST",
            f"/api/v1/projects/{project_id}/source-document",
            files={"file": (filename, BytesIO(payload), content_type)},
            expected_status={200, 201},
        )

    def build_docx_bytes(self, title: str, paragraphs: list[str]) -> bytes:
        document = Document()
        document.add_heading(title, level=1)
        for paragraph in paragraphs:
            document.add_paragraph(paragraph)
        buffer = BytesIO()
        document.save(buffer)
        return buffer.getvalue()

    def _normalize_request(self, kwargs: dict) -> dict:
        normalized = {}
        if "json" in kwargs:
            normalized["json"] = kwargs["json"]
        if "data" in kwargs:
            normalized["data"] = kwargs["data"]
        if "files" in kwargs:
            normalized["files"] = {
                key: {
                    "filename": value[0],
                    "content_type": value[2],
                    "size": len(value[1].getvalue()) if hasattr(value[1], "getvalue") else None,
                }
                for key, value in kwargs["files"].items()
            }
        return normalized
