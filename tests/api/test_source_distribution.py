"""Exercise the shipped source tree rather than only its file manifest."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class SourceDistributionTests(unittest.TestCase):
    def test_clean_export_imports_and_serves_without_private_tree(self):
        root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory(prefix='clawbid-distribution-') as folder:
            output = Path(folder) / 'source'
            exported = subprocess.run(
                [sys.executable, str(root / 'scripts/export_opensource.py'), '--output', str(output)],
                cwd=root, capture_output=True, text=True,
            )
            self.assertEqual(exported.returncode, 0, exported.stdout + exported.stderr)
            env = dict(os.environ, AIBID_USER_DATA_DIR=str(Path(folder) / 'user-data'))
            env.pop('PYTHONPATH', None)
            probe = subprocess.run([
                sys.executable, '-c',
                "from pathlib import Path; import json; "
                "c=json.loads(Path('config/config.json').read_text()); "
                "assert not c['ai']['api_key']; assert not c['agent']['token']; "
                "from fastapi.testclient import TestClient; from app import app; "
                "client=TestClient(app); "
                "assert client.get('/projects').status_code==200; "
                "assert client.get('/agent/skill.md').status_code==200; "
                "assert client.get('/api/settings').json()['data']['ai']['api_key']==''; "
                "assert not Path('.git').exists(); assert not Path('docs/missions').exists()",
            ], cwd=output, env=env, capture_output=True, text=True)
            self.assertEqual(probe.returncode, 0, probe.stdout + probe.stderr)
