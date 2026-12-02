"""Create and verify a clean full-source candidate without copying Git history."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import zipfile
from prepare_release_config import sanitize_api_keys

ROOT = Path(__file__).resolve().parents[1]
FILES = '''README.md LICENSE NOTICE CONTRIBUTING.md SECURITY.md .gitignore package.json package-lock.json requirements.txt requirements-desktop.txt constraints.txt app.py appui.py local_security.py routes.py agent_api.py ai_service.py config.py database.py document_processor.py init_db.py schema.sql aibid2-backend.spec favicon-256.ico run_ele.ps1 build.bat build-step1-backend.bat build-step2-electron.bat'''.split()
TREES = ['templates', 'static/css', 'static/js', 'static/config', 'static/demo-data', 'utils', 'skills', 'docs/public', 'third_party', 'examples', 'site/landing/assets']
EXTRA = ['config/config.json', 'config/mock.json', 'electron/config.json', 'electron/main.js', 'electron/preload.js', 'electron/logger.js', 'electron/mermaid-service.js', 'electron/window-manager.js', 'electron/error.html', 'electron/error.css', 'electron/loading.html', 'electron/loading.css', 'electron/splash.html', 'electron/splash.css', 'tools/build-windows.ps1', 'scripts/prepare_release_config.py', 'scripts/export_opensource.py', 'scripts/run_test_server.py', 'scripts/run-local-regression.sh', 'scripts/run-ui-smoke.mjs', 'scripts/verify.sh', 'tests/__init__.py', 'tests/run_api_smoke.py', 'tests/run_agent_api_readiness.py', 'site/landing/index.html', 'site/landing/README.md', '.github/workflows/pages.yml', '.github/workflows/source-check.yml', '.github/workflows/build-windows.yml', '.github/ISSUE_TEMPLATE/bug_report.md']
TEST_TREES = ['tests/api', 'tests/agent_api', 'tests/fixtures']
BLOCKED_SUFFIXES = {'.pyc', '.db', '.sqlite', '.sqlite3', '.log'}
SECRET_PATTERN = re.compile(rb'(?:sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})')


def scan(root):
    if not root.is_dir():
        raise ValueError('scan expects a source directory, not a file or archive')
    findings = []
    for p in sorted(root.rglob('*')):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        raw = p.read_bytes()
        if p.is_symlink() or p.suffix in BLOCKED_SUFFIXES or any(x in p.relative_to(root).parts for x in ['.git', '.venv', 'node_modules', 'uploads', '__pycache__']):
            findings.append({'file': rel, 'reason': 'forbidden asset'})
        if SECRET_PATTERN.search(raw) or b'/Users/' + b'good/' in raw or b'C:' + bytes([92]) + b'Users' + bytes([92]) in raw:
            findings.append({'file': rel, 'reason': 'credential-like value or local path'})
        if p.suffix == '.json' and ('config' in p.parts):
            try:
                obj = json.loads(raw)
            except ValueError:
                findings.append({'file': rel, 'reason': 'invalid config json'})
                continue
            def inspect(value):
                if isinstance(value, dict):
                    for key, child in value.items():
                        if key.lower() in {'api_key','token','access_token','refresh_token','client_secret','password'} and child:
                            findings.append({'file': rel, 'reason': 'nonempty credential field'})
                        inspect(child)
                elif isinstance(value, list):
                    for child in value: inspect(child)
            inspect(obj)
    return findings


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path)
    parser.add_argument('--scan', type=Path)
    args = parser.parse_args()
    if args.scan:
        findings = scan(args.scan.resolve())
        print(json.dumps({'status': 'FAIL' if findings else 'PASS', 'findings': findings}, ensure_ascii=False, indent=2))
        return 1 if findings else 0
    if not args.output:
        parser.error('--output or --scan required')
    output = args.output.expanduser().resolve()
    if output.exists() or output == ROOT or ROOT.is_relative_to(output):
        parser.error('output must be a new directory outside source parents')
    paths = set(FILES + EXTRA)
    for tree in TREES + TEST_TREES:
        for p in (ROOT / tree).rglob('*'):
            if p.is_file() and not p.is_symlink() and '__pycache__' not in p.parts and p.suffix not in BLOCKED_SUFFIXES:
                paths.add(p.relative_to(ROOT).as_posix())
    output.mkdir(parents=True)
    for relative in sorted(paths):
        source = ROOT / relative
        if not source.is_file() or source.is_symlink():
            raise RuntimeError(f'Missing or unsafe source: {relative}')
        target = output / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    config = output / 'config/config.json'
    data = sanitize_api_keys(json.loads(config.read_text(encoding='utf-8')))
    config.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    findings = scan(output)
    if findings:
        print(json.dumps({'status': 'FAIL','findings':findings}, ensure_ascii=False, indent=2))
        return 1
    manifest = {'version':'1.1.0-rc.1','files':[{'path':p.relative_to(output).as_posix(),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size} for p in sorted(output.rglob('*')) if p.is_file()]}
    (output/'SOURCE-MANIFEST.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    archive = output.parent / (output.name + '.zip')
    if archive.exists():
        raise RuntimeError('Refusing to overwrite archive')
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(output.rglob('*')):
            if p.is_file():
                info = zipfile.ZipInfo(output.name+'/'+p.relative_to(output).as_posix(), date_time=(2026,12,2,0,0,0))
                info.compress_type=zipfile.ZIP_DEFLATED
                zf.writestr(info,p.read_bytes())
    with zipfile.ZipFile(archive) as zf:
        for name in zf.namelist():
            if SECRET_PATTERN.search(zf.read(name)):
                raise RuntimeError('Archive credential-like content')
    checksum=hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.parent.joinpath(archive.name + '.sha256').write_text(f'{checksum}  {archive.name}\n')
    print(json.dumps({'status':'PASS','files':len(manifest['files']),'directory':str(output),'archive':str(archive),'sha256':checksum},ensure_ascii=False,indent=2))
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
