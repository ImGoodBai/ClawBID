import copy
import hashlib
import json
import os
import secrets
import sys
from typing import Any, Dict, Optional

DEFAULT_CONFIG_PATH = os.path.join("config", "config.json")
MERMAID_RENDER_MIGRATION_FLAG = "_desktop_render_method_migrated"
LEGACY_OUTLINE_PROMPT_SHA256 = "80428fcdcbba6a4946c7d41f38b76fcbd8f159b285f657e66fdbc00a1b54dac7"


def _deep_merge_missing(target: Dict[str, Any], defaults: Dict[str, Any]) -> bool:
    changed = False
    for key, default_value in defaults.items():
        if key not in target:
            target[key] = copy.deepcopy(default_value)
            changed = True
            continue

        current_value = target[key]
        if isinstance(current_value, dict) and isinstance(default_value, dict):
            if _deep_merge_missing(current_value, default_value):
                changed = True
    return changed


def _migrate_desktop_mermaid_config(
    config_data: Dict[str, Any], bundled_config_data: Dict[str, Any]
) -> bool:
    current_mermaid = config_data.get("mermaid")
    bundled_mermaid = bundled_config_data.get("mermaid")

    if not isinstance(current_mermaid, dict) or not isinstance(bundled_mermaid, dict):
        return False

    current_render_method = (current_mermaid.get("render_method") or "").strip().lower()
    bundled_render_method = (bundled_mermaid.get("render_method") or "").strip().lower()
    if current_mermaid.get(MERMAID_RENDER_MIGRATION_FLAG):
        return False

    # Desktop packaged builds switched to the controlled Electron service path.
    # Older user-data configs may still pin `selenium`, which breaks upgraded installs.
    if current_render_method != "selenium" or bundled_render_method != "electron":
        return False

    current_mermaid["render_method"] = bundled_mermaid.get("render_method", "electron")
    if bundled_mermaid.get("electron_service_url"):
        current_mermaid["electron_service_url"] = bundled_mermaid["electron_service_url"]
    current_mermaid[MERMAID_RENDER_MIGRATION_FLAG] = True
    return True


def _migrate_outline_prompt_defaults(
    config_data: Dict[str, Any], bundled_config_data: Dict[str, Any]
) -> bool:
    current_prompts = config_data.get("prompts")
    bundled_prompts = bundled_config_data.get("prompts")
    if not isinstance(current_prompts, dict) or not isinstance(bundled_prompts, dict):
        return False

    current_outline_prompt = (current_prompts.get("generate_outline") or "").strip()
    bundled_outline_prompt = (bundled_prompts.get("generate_outline") or "").strip()
    if not current_outline_prompt or not bundled_outline_prompt:
        return False
    if current_outline_prompt == bundled_outline_prompt:
        return False

    current_hash = hashlib.sha256(current_outline_prompt.encode("utf-8")).hexdigest()
    if current_hash != LEGACY_OUTLINE_PROMPT_SHA256:
        return False

    current_prompts["generate_outline"] = bundled_outline_prompt
    return True


def _synchronize_user_config(user_config_path: str, bundled_config_path: str) -> None:
    with open(bundled_config_path, "r", encoding="utf-8") as src:
        bundled_config_data = json.load(src)

    with open(user_config_path, "r", encoding="utf-8") as src:
        user_config_data = json.load(src)

    changed = _deep_merge_missing(user_config_data, bundled_config_data)
    if _migrate_desktop_mermaid_config(user_config_data, bundled_config_data):
        changed = True
    if _migrate_outline_prompt_defaults(user_config_data, bundled_config_data):
        changed = True

    if not changed:
        return

    with open(user_config_path, "w", encoding="utf-8") as dst:
        json.dump(user_config_data, dst, ensure_ascii=False, indent=2)
        dst.write("\n")


def _resource_base_candidates() -> list[str]:
    candidates = []

    resources_path = os.environ.get("RESOURCES_PATH")
    if resources_path:
        candidates.append(resources_path)

    if hasattr(sys, "_MEIPASS"):
        candidates.append(sys._MEIPASS)

    if getattr(sys, "frozen", False):
        candidates.append(os.path.dirname(sys.executable))

    candidates.append(os.path.abspath("."))

    unique_candidates = []
    seen = set()
    for candidate in candidates:
        normalized = os.path.abspath(candidate)
        if normalized in seen:
            continue
        seen.add(normalized)
        unique_candidates.append(normalized)
    return unique_candidates


def get_resource_path(relative_path: str) -> str:
    """Resolve bundled resources across dev and packaged runtimes."""
    normalized_relative_path = relative_path.replace("/", os.sep) if relative_path else ""
    candidates = _resource_base_candidates()

    for base_path in candidates:
        candidate = os.path.join(base_path, normalized_relative_path)
        if not normalized_relative_path or os.path.exists(candidate):
            return candidate

    return os.path.join(candidates[0], normalized_relative_path)


def get_bundle_root() -> str:
    return get_resource_path("")


def get_user_data_dir() -> Optional[str]:
    user_data_dir = os.environ.get("AIBID_USER_DATA_DIR")
    if not user_data_dir:
        return None
    os.makedirs(user_data_dir, exist_ok=True)
    return user_data_dir


def resolve_app_data_path(path_value: str) -> str:
    """Map relative runtime files into the writable user-data directory."""
    if os.path.isabs(path_value):
        return path_value

    user_data_dir = get_user_data_dir()
    if user_data_dir:
        return os.path.join(user_data_dir, path_value)
    return os.path.abspath(path_value)


def get_config_file_path() -> str:
    bundled_config_path = get_resource_path(DEFAULT_CONFIG_PATH)
    user_data_dir = get_user_data_dir()
    if not user_data_dir:
        return bundled_config_path

    user_config_dir = os.path.join(user_data_dir, "config")
    user_config_path = os.path.join(user_config_dir, "config.json")
    if not os.path.exists(user_config_path):
        os.makedirs(user_config_dir, exist_ok=True)
        with open(bundled_config_path, "r", encoding="utf-8") as src:
            config_data = json.load(src)
        with open(user_config_path, "w", encoding="utf-8") as dst:
            json.dump(config_data, dst, ensure_ascii=False, indent=2)
            dst.write("\n")
        return user_config_path

    _synchronize_user_config(user_config_path, bundled_config_path)
    return user_config_path


class Config:
    _instance = None
    _config_data = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(Config, cls).__new__(cls)
            cls._instance._load_config()
        return cls._instance

    def _load_config(self):
        try:
            config_file = get_config_file_path()
            with open(config_file, "r", encoding="utf-8") as f:
                self._config_data = json.load(f)
        except Exception as e:
            print(f"加载配置文件出错: {str(e)}")
            self._config_data = {}

    def get(self, section: str = None, key: str = None, default: Any = None) -> Any:
        if not self._config_data:
            return default

        if section is None:
            return self._config_data

        if section not in self._config_data:
            return default

        if key is None:
            return self._config_data.get(section, default)

        return self._config_data.get(section, {}).get(key, default)

    def update(self, section: str, data: Any) -> bool:
        try:
            if section not in self._config_data:
                self._config_data[section] = {}

            if isinstance(data, list) and isinstance(self._config_data.get(section), list):
                self._config_data[section] = data
            elif isinstance(data, dict) and isinstance(self._config_data.get(section), dict):
                self._config_data[section].update(data)
            else:
                self._config_data[section] = data

            self._save_config()
            return True
        except Exception as e:
            print(f"更新配置失败: {str(e)}")
            return False

    def set(self, section: str, key: str, value: Any) -> bool:
        if not self._config_data:
            self._config_data = {}

        if section not in self._config_data:
            self._config_data[section] = {}

        self._config_data[section][key] = value
        return self._save_config()

    def _save_config(self) -> bool:
        try:
            config_file = get_config_file_path()
            with open(config_file, "w", encoding="utf-8") as f:
                json.dump(self._config_data, f, ensure_ascii=False, indent=2)
            return True
        except Exception as e:
            print(f"保存配置文件出错: {str(e)}")
            return False


config = Config()


def get_upload_folder() -> str:
    upload_folder = config.get("app", "upload_folder", "uploads")
    upload_folder = resolve_app_data_path(upload_folder)
    if not os.path.exists(upload_folder):
        os.makedirs(upload_folder)
    return upload_folder


def get_allowed_extensions() -> list:
    return config.get("app", "allowed_extensions", ["pdf", "doc", "docx"])


def get_ai_settings() -> Dict[str, Any]:
    return config.get("ai", default={})


def get_app_settings() -> Dict[str, Any]:
    return config.get("app", default={})


def get_database_settings() -> Dict[str, Any]:
    return config.get("database", default={})


def get_outline_templates() -> list:
    return config.get("outline_templates", default=[])


def get_timeout_settings() -> Dict[str, Any]:
    return config.get(
        "timeout",
        default={
            "uvicorn_keep_alive": 30,
            "uvicorn_graceful_shutdown": 30,
            "http_request": 300,
            "webdriver_script": 240,
            "webdriver_page_load": 240,
            "mermaid_render_total": 240,
            "mermaid_render_check_interval": 1,
            "api_request": 180,
        },
    )


def get_task_settings() -> Dict[str, Any]:
    return config.get("task", default={"concurrent_generation": 3})


def get_agent_settings() -> Dict[str, Any]:
    return config.get("agent", default={})


def ensure_agent_token() -> str:
    token = (config.get("agent", "token", "") or "").strip()
    if token:
        return token

    token = secrets.token_urlsafe(24)
    if not config.get("agent"):
        config.update("agent", {})
    config.set("agent", "token", token)
    return token
