"""Exercise the shared Workspace→GUI edit→Word boundary without a model call."""
import io
import unittest
from docx import Document
from tests.api import test_api_smoke as smoke


class WorkspaceGuiHandoffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        smoke.ApiSmokeTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        smoke.ApiSmokeTests.tearDownClass.__func__(cls)

    def test_gui_section_edit_reaches_v1_revision_and_exported_word(self):
        headers = self.agent_headers
        def api(method, path, body=None):
            result = self.client.request(method, path, headers=headers, json=body)
            self.assertIn(result.status_code, (200, 201), result.text)
            return result.json()
        project = api('POST', '/api/v1/projects', {'name': 'Synthetic Workspace GUI handoff'})
        pid = project.get('project_id') or project['id']
        base = f'/api/v1/projects/{pid}'
        api('PUT', base + '/specifications', {'technical': 'Synthetic maintenance requirement', 'scoring': 'Synthetic delivery plan'})
        api('PUT', base + '/outline', {'outline': [{'title': 'Synthetic maintenance plan', 'children': []}]})
        section = api('GET', base + '/sections')['sections'][0]
        path = base + '/sections/' + section['section_id']
        original = api('PUT', path, {'title': section['title'], 'content': 'Protocol draft before human review.', 'revision': section['revision']})
        api('POST', base + '/validate', {})
        api('POST', base + '/document:compile', {})
        api('POST', base + '/document:compile', {})
        with self.database.get_db_connection() as conn:
            snapshots_before = [dict(row) for row in conn.execute('SELECT * FROM documents_final WHERE project_id = ? ORDER BY created_at', (pid,))]
        legacy = self.client.get(f"/api/projects/{pid}/sections/{section['section_id']}").json()['data']
        self.assertEqual(legacy['display_id'], '1')
        self.assertEqual(legacy['sort_path'], '001.')
        marker = 'Human reviewer confirmed the maintenance checklist.'
        gui = self.client.put(f"/api/projects/{pid}/sections/{section['section_id']}/content", json={'content': marker})
        self.assertEqual(gui.status_code, 200, gui.text)
        current = api('GET', path)
        self.assertEqual(current['content'], marker)
        self.assertGreater(current['revision'], original['revision'])
        stale = self.client.put(path, headers=headers, json={'title': section['title'], 'content': 'Stale overwrite', 'revision': original['revision']})
        self.assertEqual(stale.status_code, 409, stale.text)
        # No test-side compile after GUI edit: this must exercise the real product path.
        exported = self.client.post(f'/api/export/{pid}/word', json={'formatConfig': {
            'heading': {'numbering': {'enabled': True, 'formats': {'h1': 'decimal'}}},
        }})
        self.assertEqual(exported.status_code, 200, exported.text)
        task_id = exported.json()['data']['task_id']
        downloaded = self.client.get(f'/api/tasks/{task_id}/download')
        self.assertEqual(downloaded.status_code, 200, downloaded.text)
        doc = Document(io.BytesIO(downloaded.content))
        text = '\n'.join(p.text for p in doc.paragraphs)
        headings = [p.text for p in doc.paragraphs if p.style.name == 'Heading 1']
        self.assertEqual(headings, ['1. Synthetic maintenance plan'])
        self.assertIn(marker, text)
        self.assertNotIn('Protocol draft before human review.', text)
        with self.database.get_db_connection() as conn:
            snapshots_after = [dict(row) for row in conn.execute('SELECT * FROM documents_final WHERE project_id = ? ORDER BY created_at', (pid,))]
        self.assertEqual(len(snapshots_after), len(snapshots_before))
        self.assertEqual(snapshots_after[0]['content'], snapshots_before[0]['content'])
        self.assertIn(marker, snapshots_after[-1]['content'])

    def test_docx_scoring_preserves_source_and_remaps_after_new_upload(self):
        project_id = self.database.create_project('Synthetic scoring table')
        base = f'/api/v1/projects/{project_id}'
        headers = self.agent_headers
        document = Document()
        document.add_paragraph('要求见表')
        table = document.add_table(rows=3, cols=3)
        table.cell(0, 0).merge(table.cell(0, 2)).text = '技术评分表'
        for row, values in zip(table.rows[1:], [
            ['评分项', '要求', '分值'], ['故障响应', '2 小时内响应', '20 分'],
        ]):
            for cell, value in zip(row.cells, values):
                cell.text = value
        document.add_paragraph('完')
        buffer = io.BytesIO()
        document.save(buffer)
        files = {'file': ('scoring.docx', buffer.getvalue())}
        first = self.client.post(base + '/source-document', files=files, headers=headers)
        self.assertEqual(first.status_code, 201, first.text)
        self.database.update_document_content(first.json()['document_id'], '要求见表完')
        parsed = self.client.post(base + '/source-document:parse', headers=headers).json()['text']
        self.assertIn('故障响应\t2 小时内响应\t20 分', parsed)
        self.assertTrue(parsed.endswith('完'))
        response = self.client.get(base + '/scoring-responses', headers=headers).json()
        item = response['items'][0]
        self.assertEqual(item['source']['row'], 3)
        self.assertEqual(item['source']['cells'][1], '2 小时内响应')
        target = base + '/scoring-responses/' + item['item_id']
        payload = {'document_id': response['document_id'], 'revision': 0, 'status': 'missing_evidence'}
        self.assertEqual(self.client.put(target, json=payload, headers=headers).status_code, 200)
        self.assertEqual(self.client.post(base + '/source-document', files=files, headers=headers).status_code, 201)
        self.assertEqual(self.client.put(target, json=payload, headers=headers).status_code, 409)
        newest = self.client.get(base + '/scoring-responses', headers=headers).json()
        self.assertEqual(newest['items'][0]['revision'], 0)

    def test_gui_metadata_and_outline_edits_preserve_workspace_identity(self):
        def api(method, path, body=None):
            response = self.client.request(method, path, headers=self.agent_headers, json=body)
            self.assertIn(response.status_code, (200, 201), response.text)
            return response.json()
        project = api('POST', '/api/v1/projects', {'name': 'Synthetic identity handoff'})
        pid = project.get('project_id') or project['id']
        base = f'/api/v1/projects/{pid}'
        api('PUT', base + '/outline', {'outline': [{'title': 'Original stable chapter', 'children': []}, {'title': 'Preserved peer chapter', 'children': []}]})
        sections = api('GET', base + '/sections')['sections']
        target, peer = sections
        section_path = base + '/sections/' + target['section_id']
        for endpoint, body in [('', {'title': 'Human reviewed chapter title'}), ('/guide', {'writing_guide': 'Human reviewed writing guidance'})]:
            before = api('GET', section_path)
            response = self.client.put(f"/api/projects/{pid}/sections/{target['section_id']}{endpoint}", json=body)
            self.assertEqual(response.json()['code'], 200, response.text)
            after = api('GET', section_path)
            self.assertGreater(after['revision'], before['revision'])
            stale = self.client.put(section_path, headers=self.agent_headers, json={'title': after['title'], 'content': 'Stale write', 'revision': before['revision']})
            self.assertEqual(stale.status_code, 409, stale.text)
            api('PUT', section_path, {'title': after['title'], 'content': 'Fresh reconciled write', 'revision': after['revision']})
        outline_before = api('GET', base + '/outline')
        added = self.client.post(f'/api/projects/{pid}/sections', json={'title': 'Temporary GUI chapter'})
        self.assertEqual(added.json()['code'], 200, added.text)
        extra = added.json()['data']['section_id']
        outline_after = api('GET', base + '/outline')
        self.assertGreater(outline_after['revision'], outline_before['revision'])
        stale = self.client.put(base + '/outline', headers=self.agent_headers, json={'outline': outline_before['outline'], 'revision': outline_before['revision']})
        self.assertEqual(stale.status_code, 409, stale.text)
        removed = self.client.delete(f'/api/projects/{pid}/sections/{extra}')
        self.assertEqual(removed.json()['code'], 200, removed.text)
        current = api('GET', base + '/sections')['sections']
        self.assertEqual({item['section_id'] for item in current}, {target['section_id'], peer['section_id']})
        self.assertTrue(api('POST', base + '/validate', {})['issues'])  # untouched peer remains empty

    def test_gui_refresh_preserves_empty_parent_heading_and_nested_order(self):
        def api(method, path, body=None):
            response = self.client.request(method, path, headers=self.agent_headers, json=body)
            self.assertIn(response.status_code, (200, 201), response.text)
            return response.json()
        project = api('POST', '/api/v1/projects', {'name': 'Synthetic nested handoff'})
        pid = project.get('project_id') or project['id']
        base = f'/api/v1/projects/{pid}'
        api('PUT', base + '/outline', {'outline': [{'title': 'Empty parent heading', 'children': [{'title': 'First child heading', 'children': []}, {'title': 'Second child heading', 'children': []}]}]})
        sections = api('GET', base + '/sections')['sections']
        for item in sections:
            if item['title'] != 'Empty parent heading':
                api('PUT', base + '/sections/' + item['section_id'], {'title': item['title'], 'content': 'Synthetic child content.', 'revision': item['revision']})
        api('POST', base + '/document:compile', {})
        target = next(s for s in sections if s['title'] == 'First child heading')
        response = self.client.put(f"/api/projects/{pid}/sections/{target['section_id']}/content", json={'content': 'Human-reviewed child content.'})
        self.assertEqual(response.json()['code'], 200)
        compiled = api('GET', base + '/document')['content']
        self.assertIn('Empty parent heading', compiled)
        self.assertLess(compiled.index('Empty parent heading'), compiled.index('First child heading'))
        self.assertLess(compiled.index('First child heading'), compiled.index('Second child heading'))
        self.assertIn('## ', compiled)
        self.assertIn('1 Empty parent heading', compiled)
        self.assertIn('1.1 First child heading', compiled)
        self.assertIn('1.2 Second child heading', compiled)

    def test_agent_reorder_survives_gui_rename_and_deleting_last_clears_delivery(self):
        def api(method, path, body=None):
            response = self.client.request(method, path, headers=self.agent_headers, json=body)
            self.assertIn(response.status_code, (200, 201), response.text)
            return response.json()
        project = api('POST', '/api/v1/projects', {'name': 'Synthetic reorder and last deletion'})
        pid = project.get('project_id') or project['id']
        base = f'/api/v1/projects/{pid}'
        outline = api('PUT', base + '/outline', {'outline': [{'title': 'First original', 'children': []}, {'title': 'Second original', 'children': []}]})
        original_ids = [node['section_id'] for node in outline['outline']]
        reordered = api('PUT', base + '/outline', {'outline': list(reversed(outline['outline'])), 'revision': outline['revision']})
        expected = list(reversed(original_ids))
        gui_sections = self.client.get(f'/api/projects/{pid}/sections').json()['data']['sections']
        self.assertEqual([item['section_id'] for item in gui_sections], expected)
        renamed = self.client.put(f'/api/projects/{pid}/sections/{expected[0]}', json={'title': 'Renamed reordered first'})
        self.assertEqual(renamed.json()['code'], 200, renamed.text)
        current = api('GET', base + '/outline')
        self.assertEqual([node['section_id'] for node in current['outline']], expected)
        for item in api('GET', base + '/sections')['sections']:
            api('PUT', base + '/sections/' + item['section_id'], {'title': item['title'], 'content': 'Synthetic disposable content.', 'revision': item['revision']})
        api('POST', base + '/document:compile', {})
        for sid in expected:
            response = self.client.delete(f'/api/projects/{pid}/sections/{sid}')
            self.assertEqual(response.json()['code'], 200, response.text)
        self.assertEqual(api('GET', base + '/sections')['sections'], [])
        self.assertEqual(api('GET', base + '/outline')['outline'], [])
        document = api('GET', base + '/document')
        self.assertFalse(document.get('content', '').strip())

    def test_legacy_uuid_section_code_keeps_legacy_display_and_sort(self):
        pid = self.database.create_project('Synthetic migrated legacy order')
        for sid, display, sort in [('a1b2c3d4', '1.2', '001.002.'), ('e5f6a7b8', '1.1', '001.001.')]:
            self.database.save_section(pid, sid, 'Legacy ' + display, content='Synthetic legacy content', display_id=display, sort_path=sort)
            with self.database.get_db_connection() as conn:
                conn.execute('UPDATE sections SET section_code = ? WHERE project_id = ? AND section_id = ?', (sid, pid, sid))
                conn.commit()
        sections = self.database.get_sections(pid)
        self.assertEqual([s['section_id'] for s in sections], ['e5f6a7b8', 'a1b2c3d4'])
        self.assertEqual([s['display_id'] for s in sections], ['1.1', '1.2'])
        self.assertEqual([s['sort_path'] for s in sections], ['001.001.', '001.002.'])
        self.assertEqual(self.database.get_section(pid, 'a1b2c3d4')['display_id'], '1.2')
