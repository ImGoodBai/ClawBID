import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import puppeteer from 'puppeteer';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const rootDir = path.resolve(__dirname, '..');
const baseUrl = process.env.TEST_BASE_URL || 'http://127.0.0.1:8000';
const artifactDir =
  process.env.TEST_ARTIFACT_DIR || path.join(rootDir, 'artifacts', 'ui-smoke', 'current');

function assert(condition, message) {
  if (!condition) {
    throw new Error(message);
  }
}

async function fileExists(targetPath) {
  try {
    await fs.access(targetPath);
    return true;
  } catch {
    return false;
  }
}

async function resolveBrowserExecutable() {
  const envCandidates = [
    process.env.PUPPETEER_EXECUTABLE_PATH,
    process.env.CHROME_PATH,
  ].filter(Boolean);

  for (const candidate of envCandidates) {
    if (await fileExists(candidate)) {
      return candidate;
    }
  }

  try {
    const bundledPath = puppeteer.executablePath();
    if (bundledPath && (await fileExists(bundledPath))) {
      return bundledPath;
    }
  } catch {
    // Ignore and fall back to common local browser paths.
  }

  const candidatesByPlatform = {
    darwin: [
      '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
      '/Applications/Chromium.app/Contents/MacOS/Chromium',
      '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
    ],
    linux: [
      '/usr/bin/google-chrome',
      '/usr/bin/chromium-browser',
      '/usr/bin/chromium',
      '/snap/bin/chromium',
    ],
    win32: [
      'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
      'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
      'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
    ],
  };

  for (const candidate of candidatesByPlatform[process.platform] || []) {
    if (await fileExists(candidate)) {
      return candidate;
    }
  }

  throw new Error(
    'No Chromium-based browser was found. Set PUPPETEER_EXECUTABLE_PATH to a local Chrome/Chromium binary.'
  );
}

async function screenshot(page, filename) {
  await page.screenshot({
    path: path.join(artifactDir, filename),
    fullPage: true,
  });
}

async function downloadExport(projectId, format, filename) {
  const response = await fetch(`${baseUrl}/api/projects/${projectId}/document/${format}`);
  if (!response.ok) {
    throw new Error(`Failed to download ${format}: ${response.status} ${response.statusText}`);
  }

  const buffer = Buffer.from(await response.arrayBuffer());
  await fs.writeFile(path.join(artifactDir, filename), buffer);
}

// Independent release regressions use synthetic hostile input, never cloud calls.
async function exerciseReleaseBoundary(page) {
  const payload = '<img src="/release-xss-missing" onerror="window.__releaseXss=1">' +
    '<svg onload="window.__releaseXss=1"></svg>' +
    '<a href="javascript:window.__releaseXss=1">release-security-marker</a>';
  await page.evaluate(async (value) => {
    window.__releaseXss = 0;
    const host = document.createElement('div');
    host.id = 'release-security-probe';
    host.innerHTML = renderMermaidInMarkdown(value).content;
    document.body.appendChild(host);
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    if (window.__releaseXss || host.querySelector('[onerror],[onload],script,a[href^="javascript:"]')) {
      throw new Error('Markdown renderer retained executable hostile markup');
    }
    host.remove();
    const originalFetch = window.fetch;
    const originalObjectURL = URL.createObjectURL;
    let created = false;
    window.fetch = async () => new Response(JSON.stringify({detail:'expired synthetic export'}),
      {status:200, headers:{'Content-Type':'application/json'}});
    URL.createObjectURL = () => { created = true; return 'blob:synthetic'; };
    try {
      await downloadWordTask('/synthetic-expired-export', null);
      if (created) throw new Error('JSON response was offered as Word download');
    } finally { window.fetch = originalFetch; URL.createObjectURL = originalObjectURL; }
  }, payload);

  // Persisted section title, guide and Markdown use their actual view renderers.
  await page.evaluate(async (value) => {
    const access = await (await fetch('/api/settings/agent/access-package')).json();
    const headers = {'Authorization': `Bearer ${access.agent_token}`, 'Content-Type':'application/json'};
    const sections = (await (await fetch(`/api/v1/projects/${currentProjectId}/sections`, {headers})).json()).sections;
    const section = sections[0];
    const response = await fetch(`/api/v1/projects/${currentProjectId}/sections/${section.section_id}`, {
      method:'PUT', headers, body:JSON.stringify({title:value, writing_guide:value, content:value, revision:section.revision})
    });
    if (!response.ok) throw new Error('Could not persist section XSS fixture');
    goToPage(4);
    loadSectionContent(section.section_id);
  }, payload);
  await page.waitForFunction(() => document.querySelector('#section-guide-content').textContent.includes('release-security-marker'));
  assert(await page.evaluate(() => !window.__releaseXss && !document.querySelector('#section-content-markdown [onerror],#section-content-markdown [onload]') && document.querySelector('#current-section-title').textContent.includes('<img')), 'Persisted section title/guide/content XSS');

  // A hostile persisted name must be text when the real project list renders.
  const hostileProjectId = await page.evaluate(async (name) => {
    const response = await fetch('/api/projects', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({name})});
    const data = await response.json();
    if (!response.ok || !data.id) throw new Error('Could not create XSS fixture');
    return data.id;
  }, payload);
  try {
    await page.goto(`${baseUrl}/projects`, {waitUntil:'networkidle2'});
    await page.waitForFunction(() => document.querySelector('#projects-body').textContent.includes('release-security-marker'));
    assert(await page.evaluate(() => !window.__releaseXss && !document.querySelector('#projects-body img[src="/release-xss-missing"]')), 'Project-name XSS executed or injected image markup');
  } finally {
    await page.evaluate(async (id) => { await fetch(`/api/projects/${id}`, {method:'DELETE'}); }, hostileProjectId);
  }

  await page.goto(`${baseUrl}/settings`, {waitUntil:'networkidle2'});
  await page.waitForSelector('#test-api');
  await page.evaluate(() => {
    window.__releaseXss = 0;
    document.querySelector('#api-key').value = 'synthetic-ui-only-key';
    document.querySelector('#api-base').value = 'https://provider.invalid/v1';
    document.querySelector('#ai-model').value = 'synthetic-model';
  });
  await page.setRequestInterception(true);
  const intercept = request => {
    if (request.url().endsWith('/api/settings/openai/test')) {
      return request.respond({status:200, contentType:'application/json', body:JSON.stringify({success:true,code:200,msg:'synthetic response',data:{model_response:payload}})});
    }
    return request.continue();
  };
  page.on('request', intercept);
  try {
    await page.click('#test-api');
    await page.waitForFunction(() => document.body.textContent.includes('release-security-marker'));
    assert(await page.evaluate(() => !window.__releaseXss && !document.querySelector('img[src="/release-xss-missing"]')), 'Connectivity response injected executable HTML');
  } finally {
    page.off('request', intercept);
    await page.setRequestInterception(false);
  }
  return {markdownXss:'PASS', persistedSectionTitleGuideContentXss:'PASS', persistedProjectNameXss:'PASS', connectivityResponseXss:'PASS', jsonRejectedAsWord:'PASS'};
}

async function main() {
  await fs.mkdir(artifactDir, { recursive: true });

  const executablePath = await resolveBrowserExecutable();
  const browser = await puppeteer.launch({
    executablePath,
    headless: true,
    defaultViewport: { width: 1440, height: 1080 },
    args: ['--no-sandbox', '--disable-dev-shm-usage'],
  });

  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(30000);

    await page.goto(baseUrl, { waitUntil: 'networkidle2' });
    assert((await page.title()).includes('本地工作台入口'), 'Local home title is unexpected.');
    await page.waitForFunction(
      () =>
        document.body &&
        document.body.textContent.includes('本地工作台入口') &&
        document.body.textContent.includes('进入项目列表') &&
        document.body.textContent.includes('打开设置中心'),
      { timeout: 30000 }
    );
    await page.waitForSelector('#local-home-enter');
    await screenshot(page, '00-welcome.png');

    await Promise.all([
      page.waitForNavigation({ waitUntil: 'networkidle2' }),
      page.$eval('#local-home-enter', (element) => element.click()),
    ]);
    assert((await page.title()).includes('项目列表'), 'Projects page title is unexpected.');
    await page.waitForSelector('#btn-new-project');
    await screenshot(page, '01-project-list.png');

    await page.goto(`${baseUrl}/settings`, { waitUntil: 'networkidle2' });
    assert((await page.title()).includes('设置中心'), 'Settings page title is unexpected.');
    await page.waitForSelector('[data-tab="agent-settings"]');
    await page.click('[data-tab="agent-settings"]');
    await page.waitForFunction(() => {
      const tab = document.querySelector('#agent-settings');
      return Boolean(tab && tab.classList.contains('active'));
    });
    await page.waitForFunction(
      () => {
        const token = document.querySelector('#agent-token');
        const accessPackage = document.querySelector('#agent-access-package');
        return Boolean(
          token &&
            token.value &&
            token.value.length > 10 &&
            accessPackage &&
            accessPackage.value &&
            accessPackage.value.includes('Agent Token:') &&
            accessPackage.value.includes('Base URL:') &&
            accessPackage.value.includes('SKILL.md URL:') &&
            accessPackage.value.includes('结构完整性校验') &&
            !accessPackage.value.includes('OpenAPI JSON URL') &&
            !accessPackage.value.includes('Capabilities URL')
        );
      },
      { timeout: 30000 }
    );
    await screenshot(page, '02-settings-agent.png');

    const initialToken = await page.$eval('#agent-token', (element) => element.value);
    await page.click('#reset-agent-token');
    await page.waitForFunction(
      (previousToken) => {
        const token = document.querySelector('#agent-token');
        const accessPackage = document.querySelector('#agent-access-package');
        if (!token || !accessPackage || !token.value || token.value === previousToken) {
          return false;
        }
        return accessPackage.value.includes(token.value);
      },
      { timeout: 30000 },
      initialToken
    );
    await screenshot(page, '03-settings-token-reset.png');

    await page.goto(`${baseUrl}/projects`, { waitUntil: 'networkidle2' });
    assert((await page.title()).includes('项目列表'), 'Projects page title is unexpected.');
    await page.waitForSelector('#btn-new-project');
    await screenshot(page, '04-project-list-return.png');

    await page.click('#btn-new-project');
    await page.waitForFunction(() => window.location.pathname.startsWith('/project/'));
    await page.waitForSelector('#page-1.active');
    assert(
      await page.$eval('#page-1.active h2', (element) => element.textContent.includes('附件上传')),
      'Project page did not reach upload step.'
    );
    await screenshot(page, '05-project-page.png');

    await page.click('#load-mock-data');
    await page.waitForFunction(
      () => {
        const technical = document.querySelector('#technical-specs');
        return Boolean(technical && technical.value && technical.value.length > 50);
      },
      { timeout: 60000 }
    );
    await screenshot(page, '06-specifications.png');

    await page.click('#btn-save-and-next-2');
    await page.waitForSelector('#page-3.active');
    await page.click('#btn-generate-outline');
    await page.waitForFunction(
      () => {
        const outline = document.querySelector('#outline-json');
        return Boolean(outline && outline.textContent && outline.textContent.length > 100);
      },
      { timeout: 60000 }
    );
    await screenshot(page, '07-outline.png');

    await page.click('#btn-next-3');
    await page.waitForSelector('#page-4.active');
    await page.select('#word-count', '500');
    await page.click('#btn-generate-document');
    await page.waitForFunction(
      () => {
        const progress = document.querySelector('#generation-progress-text');
        return Boolean(progress && progress.textContent.trim() === '100%');
      },
      { timeout: 180000 }
    );
    await screenshot(page, '08-document-generated.png');

    await page.waitForSelector('#section-tree .section-item .section-title');
    await page.click('#section-tree .section-item .section-title');
    await page.waitForFunction(() => {
      const title = document.querySelector('#current-section-title');
      return Boolean(title && title.textContent && title.textContent.trim() !== '-');
    });
    await page.click('#btn-edit-content');
    await page.waitForSelector('#section-content-editor', { visible: true });
    const smokeMarker = 'UI smoke edited paragraph.';
    const currentContent = await page.$eval('#section-content-editor', (element) => element.value || '');
    await page.$eval(
      '#section-content-editor',
      (element, value) => {
        element.value = value;
      },
      `${currentContent}\n\n${smokeMarker}`
    );
    await page.click('#btn-save-content');
    await page.waitForFunction(
      (marker) => {
        const editor = document.querySelector('#section-content-editor');
        const markdown = document.querySelector('#section-content-markdown');
        if (!editor || !markdown) {
          return false;
        }
        return (
          window.getComputedStyle(editor).display === 'none' &&
          markdown.textContent &&
          markdown.textContent.includes(marker)
        );
      },
      { timeout: 30000 },
      smokeMarker
    );
    await screenshot(page, '09-section-edit.png');

    await page.click('#btn-next-4');
    await page.waitForSelector('#page-5.active');
    await page.waitForFunction(
      () => {
        const preview = document.querySelector('#final-markdown');
        return Boolean(preview && preview.textContent && preview.textContent.length > 100);
      },
      { timeout: 30000 }
    );
    await screenshot(page, '10-final-preview.png');

    await page.click('input[name="preview-mode"][value="normal"]');
    await page.waitForFunction(
      () => {
        const normalContainer = document.querySelector('#normal-preview-container');
        const formattedContainer = document.querySelector('#formatted-preview-container');
        const normalPreview = document.querySelector('#normal-markdown');
        return Boolean(
          normalContainer &&
            formattedContainer &&
            normalPreview &&
            window.getComputedStyle(normalContainer).display !== 'none' &&
            window.getComputedStyle(formattedContainer).display === 'none' &&
            normalPreview.textContent &&
            normalPreview.textContent.length > 100
        );
      },
      { timeout: 30000 }
    );
    await screenshot(page, '11-normal-preview.png');

    await page.click('input[name="preview-mode"][value="formatted"]');
    await page.waitForFunction(
      () => {
        const formattedContainer = document.querySelector('#formatted-preview-container');
        const refreshButton = document.querySelector('#btn-refresh-preview');
        return Boolean(
          formattedContainer &&
            refreshButton &&
            window.getComputedStyle(formattedContainer).display !== 'none' &&
            window.getComputedStyle(refreshButton).display !== 'none'
        );
      },
      { timeout: 30000 }
    );
    await page.click('#btn-refresh-preview');
    await page.waitForFunction(
      () => {
        const preview = document.querySelector('#final-markdown');
        return Boolean(preview && preview.textContent && preview.textContent.length > 100);
      },
      { timeout: 30000 }
    );

    const projectId = await page.evaluate(() => {
      const parts = window.location.pathname.split('/');
      return parts[parts.length - 1];
    });
    assert(projectId, 'Could not resolve project id from current URL.');

    await downloadExport(projectId, 'markdown', `标书文档_${projectId}.md`);
    // Exercise the actual asynchronous formatted-export button and download.
    await page.click('#btn-export-word');
    await page.waitForFunction(() => {
      const status = document.querySelector('#word-export-status');
      return Boolean(status && status.textContent.includes('已生成') && status.querySelector('button'));
    }, {timeout:120000});
    const taskDownload = await page.evaluate(async () => {
      const response = await fetch(`/api/projects/${currentProjectId}/tasks`);
      const payload = await response.json();
      const task = (payload.data || []).find(item => item.type === 'word_export' && item.status === 'completed');
      if (!task) throw new Error('No completed Word task');
      const file = await fetch(`/api/tasks/${task.id}/download`);
      const bytes = new Uint8Array(await file.arrayBuffer());
      if (!file.ok || !file.headers.get('content-type').includes('officedocument') || bytes[0] !== 0x50 || bytes[1] !== 0x4b) throw new Error('Invalid async DOCX');
      return Array.from(bytes);
    });
    await fs.writeFile(path.join(artifactDir, `标书文档_${projectId}_async.docx`), Buffer.from(taskDownload));
    await screenshot(page, '12-async-word-ready.png');
    const releaseBoundary = await exerciseReleaseBoundary(page);

    const result = {
      status: 'PASS',
      releaseBoundary,
      baseUrl,
      artifactDir,
      screenshots: [
        '00-welcome.png',
        '01-project-list.png',
        '02-settings-agent.png',
        '03-settings-token-reset.png',
        '04-project-list-return.png',
        '05-project-page.png',
        '06-specifications.png',
        '07-outline.png',
        '08-document-generated.png',
        '09-section-edit.png',
        '10-final-preview.png',
        '11-normal-preview.png',
        '12-async-word-ready.png',
      ],
    };

    await fs.writeFile(
      path.join(artifactDir, 'summary.json'),
      JSON.stringify(result, null, 2),
      'utf-8'
    );

    console.log(JSON.stringify(result, null, 2));
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error('[ui-smoke] failed:', error);
  process.exitCode = 1;
});
