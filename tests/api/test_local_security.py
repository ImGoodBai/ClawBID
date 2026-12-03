"""Release boundary regression; all fixtures and credentials are synthetic."""
import asyncio
import io
import json
import uuid
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from docx import Document
from tests.api import test_api_smoke as smoke
from local_security import LocalOnlyMiddleware, MAX_REQUEST_BYTES
import document_processor
from ai_service import AIService


class LocalSecurityTests(smoke.ApiSmokeTests):
    # Reuse isolated service setup, not inherited test execution.
    def test_host_origin_and_fetch_metadata(self):
        for headers in [{'Host':'attacker.example'}, {'Host':'[broken'}, {'Origin':'https://attacker.example'}, {'Origin':'null'}, {'Sec-Fetch-Site':'cross-site'}]:
            with self.subTest(headers=headers):
                self.assertEqual(self.client.get('/api/settings', headers=headers).status_code,403)
        self.assertEqual(self.client.get('/api/settings',headers={'Host':'127.0.0.1:8000','Origin':'http://127.0.0.1:8000'}).status_code,200)

    def test_settings_redact_and_preserve_key(self):
        from config import config
        original=dict(config.get('ai'))
        try:
            config._config_data['ai']['api_key']='synthetic-private-value'
            response=self.client.get('/api/settings').json()['data']['ai']
            self.assertEqual(response['api_key'],'')
            self.assertTrue(response['has_api_key'])
            self.assertEqual(config.get('ai','api_key'),'synthetic-private-value')
            self.client.put('/api/settings/ai',json={'api_key':'','model':'test-model'})
            self.assertEqual(config.get('ai','api_key'),'synthetic-private-value')
            self.client.put('/api/settings/ai',json={'clear_api_key':True})
            self.assertEqual(config.get('ai','api_key'),'')
            for section,data in [('database',{'path':'/tmp/forbidden.db'}),('app',{'upload_folder':'/tmp'}),('ai',{'unexpected':'value'})]:
                self.assertEqual(self.client.put('/api/settings/'+section,json=data).status_code,400)
        finally:
            config._config_data['ai']=original

    def test_upload_path_corruption_and_duplicate_names(self):
        project=self.database.create_project('synthetic-security')
        for name,content in [('../escape.docx',b'bad'),('bad.docx',b'not a zip'),('bad.pdf',b'%PDF-broken')]:
            with self.subTest(name=name):
                response=self.client.post(f'/api/v1/projects/{project}/source-document',files={'file':(name,io.BytesIO(content))},headers=self.agent_headers)
                self.assertEqual(response.status_code,400)
        paths=[]
        for _ in range(2):
            response=self.client.post(f'/api/v1/projects/{project}/source-document',files={'file':('same.docx',self._build_docx_bytes(['synthetic']))},headers=self.agent_headers)
            self.assertEqual(response.status_code,201)
            document_id = response.json()['document_id']
            documents = self.database.get_project_documents(project)
            self.assertEqual(documents[0]['id'], document_id)
            paths.append(documents[0]['file_path'])
        self.assertNotEqual(*paths)
        self.assertTrue(all(Path(path).resolve().is_relative_to(Path(__import__("agent_api").UPLOAD_FOLDER).resolve()) for path in paths))

    def test_mock_section_never_calls_paid_provider(self):
        service=AIService();service.mock_data={}
        with patch.object(service,'_make_api_request',side_effect=AssertionError('cloud call')):
            self.assertTrue(service.generate_section('unknown','合成章节','','','',project_type='mock'))
        for bad in ['', '# 只有标题', 'hello! how can i assist you today']:
            with self.assertRaises(ValueError):service._validate_section_response(bad)

    def test_word_does_not_read_arbitrary_local_images(self):
        with tempfile.TemporaryDirectory() as folder:
            from PIL import Image
            path=Path(folder)/'private.png';Image.new('RGB',(10,10),'red').save(path)
            for name,converter,args in [('normal',document_processor.markdown_to_word,()),('formatted',document_processor.markdown_to_word_formatted,({},))]:
                target=Path(folder)/(name+'.docx')
                self.assertTrue(converter(f'# 合成标题\n\n![private]({path})',str(target),*args))
                self.assertEqual(len(Document(target).inline_shapes),0)

    def test_parent_and_invalid_cached_content_are_regenerated(self):
        project = self.database.create_project('synthetic-parent-recovery', type='mock')
        outline = {'outline': [{'id': '1', 'title': '父章节', 'children': [
            {'id': '1.1', 'title': '子章节', 'writing_guide': '明确巡检措施'}]}]}
        self.database.save_outline(project, json.dumps(outline), 2, 'synthetic')
        self.database.save_section(project, '1', '父章节', content='# 只有标题')
        self.database.save_section(project, '1.1', '子章节')
        calls = []
        original = AIService.generate_section
        def generate(service, *args, **kwargs):
            calls.append((kwargs['section_id'], kwargs['word_count']))
            return original(service, *args, **kwargs)
        options = self.routes.DocumentGenerateOptions(word_count_per_section=500)
        with patch.object(AIService, '_make_api_request', side_effect=AssertionError('cloud call')), \
             patch.object(AIService, 'generate_section', autospec=True, side_effect=generate):
            task = 'task_' + str(uuid.uuid4())
            self.routes.generate_document_task(task, project, options)
            self.assertEqual(self.database.get_task(task)['status'], 'completed')
            self.assertCountEqual(calls, [('1', 400), ('1.1', 500)])
            parent = self.database.get_section(project, '1')['content']
            child = self.database.get_section(project, '1.1')['content']
            self.assertNotEqual(parent, '# 只有标题')
            compiled = self.database.get_final_document(project)['content']
            self.assertIn(parent, compiled)
            self.assertIn(child, compiled)
            calls.clear()
            self.routes.generate_document_task('task_' + str(uuid.uuid4()), project, options)
            self.assertEqual(calls, [], 'Valid cached parent and child should be reused')

    def test_failed_parent_blocks_document_compilation(self):
        project = self.database.create_project('synthetic-parent-failure', type='mock')
        self.database.save_outline(project, json.dumps({'outline': [
            {'id': 'parent', 'title': '父章节', 'children': [{'id': 'child', 'title': '子章节'}]}
        ]}), 2, 'synthetic')
        self.database.save_section(project, 'parent', '父章节')
        self.database.save_section(project, 'child', '子章节')
        def generate(service, **kwargs):
            if kwargs['section_id'] == 'parent':
                raise ValueError('synthetic provider failure')
            return '合成子章节正文。'
        task = 'task_' + str(uuid.uuid4())
        with patch.object(AIService, 'generate_section', autospec=True, side_effect=generate):
            self.routes.generate_document_task(task, project, self.routes.DocumentGenerateOptions())
        self.assertEqual(self.database.get_task(task)['status'], 'failed')
        self.assertIsNone(self.database.get_final_document(project))

    def test_async_download_rejects_outside_uploads_and_symlink(self):
        project = self.database.create_project('synthetic-export-containment')
        with tempfile.TemporaryDirectory() as folder:
            outside = Path(folder) / 'private.docx'
            outside.write_bytes(b'private synthetic bytes')
            target = Path(self.routes.UPLOAD_FOLDER) / ('escape-' + str(uuid.uuid4()) + '.docx')
            target.parent.mkdir(parents=True, exist_ok=True)
            target.symlink_to(outside)
            try:
                for path in [outside, target]:
                    task = 'task_' + str(uuid.uuid4())
                    self.database.save_task(task, project, 'word_export', 'completed', 100)
                    self.database.update_task(task, result={'path': str(path), 'filename': 'private.docx'})
                    response = self.client.get(f'/api/tasks/{task}/download')
                    self.assertEqual(response.status_code, 404)
                    self.assertNotIn(b'private synthetic bytes', response.content)
            finally:
                target.unlink()

    def test_async_word_task_and_expired_download(self):
        project=self.database.create_project('synthetic-word')
        self.database.save_final_document(project,'# 合成标题\n\n正文内容。',10)
        response=self.client.post(f'/api/export/{project}/word',json={'formatConfig':{}})
        self.assertEqual(response.status_code,200)
        task_id=response.json()['data']['task_id']
        self._wait_for_legacy_task(task_id)
        download=self.client.get(f'/api/tasks/{task_id}/download')
        self.assertEqual(download.status_code,200)
        self.assertTrue(download.content.startswith(b'PK'))
        task=self.database.get_task(task_id)
        Path(task['result']['path']).unlink()
        self.assertEqual(self.client.get(f'/api/tasks/{task_id}/download').status_code,404)


# Inherited smoke methods are already run by their owning suite.
for name in list(dir(LocalSecurityTests)):
    if name.startswith('test_') and name not in LocalSecurityTests.__dict__:
        setattr(LocalSecurityTests,name,None)


class RequestBodyLimitTests(unittest.TestCase):
    def test_chunked_no_content_length_is_bounded_before_parser(self):
        called=[];sent=[]
        async def downstream(scope,receive,send):called.append(True)
        chunks=[{'type':'http.request','body':b'x'*(1024*1024),'more_body':True} for _ in range(22)]
        async def receive():return chunks.pop(0)
        async def send(message):sent.append(message)
        scope={'type':'http','method':'POST','scheme':'http','headers':[(b'host',b'127.0.0.1')],'client':('127.0.0.1',123)}
        asyncio.run(LocalOnlyMiddleware(downstream)(scope,receive,send))
        self.assertFalse(called)
        self.assertEqual(sent[0]['status'],413)
