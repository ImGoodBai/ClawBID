import copy
import importlib
import os
import sys
import tempfile
from pathlib import Path

import uvicorn


ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

os.chdir(ROOT_DIR)

import config as config_module


def main() -> int:
    host = os.environ.get("TEST_HOST", "127.0.0.1")
    port = int(os.environ.get("TEST_PORT", "8010"))

    temp_root = os.environ.get("TEST_WORKDIR")
    if not temp_root:
        temp_root = tempfile.mkdtemp(prefix="aibid2-test-")

    db_path = os.environ.get("TEST_DB_PATH", os.path.join(temp_root, "aibid-test.db"))
    upload_dir = os.environ.get("TEST_UPLOAD_DIR", os.path.join(temp_root, "uploads"))

    config_module.config._config_data = copy.deepcopy(config_module.config._config_data)
    config_module.config._config_data["database"]["path"] = db_path
    config_module.config._config_data["app"]["upload_folder"] = upload_dir
    config_module.config._save_config = lambda: True

    database_module = importlib.import_module("database")
    database_module = importlib.reload(database_module)
    database_module.init_db()

    routes_module = importlib.import_module("routes")
    routes_module = importlib.reload(routes_module)
    app_module = importlib.import_module("app")
    app_module = importlib.reload(app_module)

    print(f"[test-server] root={ROOT_DIR}")
    print(f"[test-server] db={db_path}")
    print(f"[test-server] uploads={upload_dir}")
    print(f"[test-server] listen=http://{host}:{port}")

    uvicorn.run(app_module.app, host=host, port=port, reload=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
