const express = require('express');
const fs = require('fs');
const path = require('path');

class MermaidService {
    constructor(baseUrl = '') {
        this.app = express();
        this.port = 9999;
        this.server = null;
        this.isRendering = false;
        this.renderQueue = [];
        this.renderCounter = 0;
        this.baseUrl = baseUrl;
        this.browser = null;
        this.browserContext = null;
        this.browserPromise = null;
        this.rendererInitError = null;
        this.chromiumExecutablePath = null;
        this.mermaidScriptContent = null;
    }

    async start() {
        this.app.use((req, res, next) => {
            const host = (req.headers.host || '').split(':')[0];
            if (!['localhost', '127.0.0.1'].includes(host) || req.headers.origin || req.headers['sec-fetch-site'] === 'cross-site') {
                return res.status(403).json({error: 'Local renderer only'});
            }
            next();
        });
        this.app.use(express.json({ limit: '1mb' }));

        this.app.post('/render-mermaid', async (req, res) => {
            try {
                const { code } = req.body || {};

                if (!code) {
                    return res.status(400).json({ error: 'Missing mermaid code' });
                }

                console.log('[Mermaid Service] Received render request');
                const pngBuffer = await this.addToQueue(code);

                res.set('Content-Type', 'image/png');
                res.send(pngBuffer);
                console.log('[Mermaid Service] Render completed');
            } catch (error) {
                const normalizedError = this.normalizeError(error);
                console.error('[Mermaid Service] Render failed:', normalizedError);
                res.status(500).json({ error: normalizedError.message });
            }
        });

        this.app.get('/health', (req, res) => {
            res.json({
                status: this.rendererInitError ? 'degraded' : 'ok',
                ready: Boolean(this.browserContext) && !this.rendererInitError,
                chromiumExecutablePath: this.chromiumExecutablePath,
                error: this.rendererInitError ? this.rendererInitError.message : null
            });
        });

        this.server = this.app.listen(this.port, '127.0.0.1');
        await new Promise((resolve, reject) => {
            const onListening = () => {
                this.server.off('error', onError);
                console.log(`[Mermaid Service] Mermaid renderer listening on port ${this.port}`);
                resolve();
            };
            const onError = (error) => {
                this.server.off('listening', onListening);
                this.server = null;
                reject(error);
            };

            this.server.once('listening', onListening);
            this.server.once('error', onError);
        });

        this.warmRenderer().catch((error) => {
            const normalizedError = this.normalizeError(error);
            console.warn(
                `[Mermaid Service] Warm-up failed; first render will retry: ${normalizedError.message}`
            );
        });
    }

    getRepoRoot() {
        return path.resolve(__dirname, '..');
    }

    getPackagedBackendRoot() {
        if (!process.resourcesPath) {
            return null;
        }

        return path.join(process.resourcesPath, 'aibid2-backend');
    }

    getPackagedBackendInternalRoot() {
        const packagedBackendRoot = this.getPackagedBackendRoot();
        if (!packagedBackendRoot) {
            return null;
        }

        return path.join(packagedBackendRoot, '_internal');
    }

    getDefaultChromiumRelativePath() {
        return '';
    }

    getConfigFileCandidates() {
        const repoRoot = this.getRepoRoot();
        const packagedBackendRoot = this.getPackagedBackendRoot();
        const packagedBackendInternalRoot = this.getPackagedBackendInternalRoot();
        const candidates = [path.join(repoRoot, 'config', 'config.json')];

        if (packagedBackendRoot) {
            candidates.push(path.join(packagedBackendRoot, 'config', 'config.json'));
        }

        if (packagedBackendInternalRoot) {
            candidates.push(path.join(packagedBackendInternalRoot, 'config', 'config.json'));
        }

        return candidates;
    }

    getChromiumRelativePathFromConfig() {
        for (const configPath of this.getConfigFileCandidates()) {
            try {
                if (!fs.existsSync(configPath)) {
                    continue;
                }

                const config = JSON.parse(fs.readFileSync(configPath, 'utf8'));
                const chromiumPath = config?.mermaid?.chromium?.binary_path;
                if (chromiumPath) {
                    return chromiumPath;
                }
            } catch (error) {
                console.warn(`[Mermaid Service] Failed to read Chromium config: ${configPath}`, error);
            }
        }

        return this.getDefaultChromiumRelativePath();
    }

    getMermaidScriptCandidates() {
        const repoRoot = this.getRepoRoot();
        const candidates = [path.join(repoRoot, 'static', 'js', 'mermaid.min.js')];

        if (process.resourcesPath) {
            candidates.push(path.join(process.resourcesPath, 'static', 'js', 'mermaid.min.js'));
        }

        return candidates;
    }

    resolveMermaidScriptPath() {
        const candidates = this.getMermaidScriptCandidates();

        for (const candidate of candidates) {
            if (candidate && fs.existsSync(candidate)) {
                return candidate;
            }
        }

        throw new Error(`Mermaid browser script not found. Checked: ${candidates.join(', ')}`);
    }

    resolveChromiumExecutablePath() {
        const envOverride = process.env.AIBID_MERMAID_CHROMIUM_PATH;
        if (envOverride && fs.existsSync(envOverride)) {
            return envOverride;
        }

        const chromiumRelativePath = this.getChromiumRelativePathFromConfig();
        if (!chromiumRelativePath) {
            throw new Error('Optional Mermaid rendering requires a current Chromium executable configured through AIBID_MERMAID_CHROMIUM_PATH or mermaid.chromium.binary_path');
        }
        const repoRoot = this.getRepoRoot();
        const packagedBackendRoot = this.getPackagedBackendRoot();
        const packagedBackendInternalRoot = this.getPackagedBackendInternalRoot();
        const candidates = [];

        if (path.isAbsolute(chromiumRelativePath)) {
            candidates.push(chromiumRelativePath);
        } else {
            candidates.push(path.join(repoRoot, chromiumRelativePath));

            if (packagedBackendRoot) {
                candidates.push(path.join(packagedBackendRoot, chromiumRelativePath));
            }

            if (packagedBackendInternalRoot) {
                candidates.push(path.join(packagedBackendInternalRoot, chromiumRelativePath));
            }

            if (process.resourcesPath) {
                candidates.push(path.join(process.resourcesPath, chromiumRelativePath));
            }
        }

        for (const candidate of candidates) {
            if (candidate && fs.existsSync(candidate)) {
                return candidate;
            }
        }

        throw new Error(`Chromium executable not found. Checked: ${candidates.join(', ')}`);
    }

    normalizeError(error) {
        if (error instanceof Error) {
            return error;
        }

        if (error && typeof error === 'object' && 'message' in error) {
            return new Error(String(error.message));
        }

        return new Error(String(error));
    }

    getMermaidScriptContent() {
        if (!this.mermaidScriptContent) {
            const mermaidScriptPath = this.resolveMermaidScriptPath();
            this.mermaidScriptContent = fs.readFileSync(mermaidScriptPath, 'utf8');
        }

        return this.mermaidScriptContent;
    }

    async ensureBrowser() {
        if (this.browser && this.browserContext) {
            return {
                browser: this.browser,
                context: this.browserContext
            };
        }

        if (!this.browserPromise) {
            this.browserPromise = (async () => {
                const chromiumExecutablePath = this.resolveChromiumExecutablePath();
                const { chromium } = await import('playwright');

                this.chromiumExecutablePath = chromiumExecutablePath;
                console.log(
                    `[Mermaid Service] Using controlled Chromium: ${this.chromiumExecutablePath}`
                );

                const browser = await chromium.launch({
                    executablePath: chromiumExecutablePath,
                    headless: true
                });
                const context = await browser.newContext();
                await context.route('**/*', route => {
                    const url = route.request().url();
                    return url.startsWith('data:') || url === 'about:blank' ? route.continue() : route.abort();
                });

                this.rendererInitError = null;
                this.browser = browser;
                this.browserContext = context;
                return {
                    browser,
                    context
                };
            })().catch((error) => {
                const normalizedError = this.normalizeError(error);
                this.rendererInitError = normalizedError;
                this.browser = null;
                this.browserContext = null;
                this.chromiumExecutablePath = null;
                throw normalizedError;
            }).finally(() => {
                this.browserPromise = null;
            });
        }

        return this.browserPromise;
    }

    async warmRenderer() {
        await this.renderMermaid('graph TD\nA[Mermaid Service] --> B[Warm]');
    }

    addToQueue(code) {
        return new Promise((resolve, reject) => {
            this.renderQueue.push({ code, resolve, reject });
            this.processQueue();
        });
    }

    async processQueue() {
        if (this.isRendering || this.renderQueue.length === 0) {
            return;
        }

        this.isRendering = true;
        const { code, resolve, reject } = this.renderQueue.shift();

        try {
            const pngBuffer = await this.renderMermaid(code);
            resolve(pngBuffer);
        } catch (error) {
            reject(error);
        } finally {
            this.isRendering = false;
            this.processQueue();
        }
    }

    async renderMermaid(mermaidCode) {
        const { context } = await this.ensureBrowser();
        const mermaidScriptContent = this.getMermaidScriptContent();
        const renderId = `mermaid-${this.renderCounter++}`;
        const page = await context.newPage();

        try {
            await page.goto(
                'data:text/html;charset=utf-8,' +
                    encodeURIComponent(
                        '<!doctype html><html><head><meta charset="utf-8"></head><body></body></html>'
                    ),
                { waitUntil: 'load' }
            );
            await page.addStyleTag({
                content: [
                    'html,body{margin:0;padding:0;background:transparent;}',
                    'body{display:inline-block;}',
                    '#mermaid-root{display:inline-block;}',
                    '#mermaid-root svg{display:block;}'
                ].join('')
            });
            await page.addScriptTag({ content: mermaidScriptContent });

            await page.evaluate(async ({ code, id }) => {
                const container = document.createElement('div');
                container.id = 'mermaid-root';
                document.body.replaceChildren(container);

                mermaid.initialize({
                    securityLevel: 'strict',
                    theme: 'default',
                    fontFamily:
                        '"Microsoft YaHei","SimHei","PingFang SC","Hiragino Sans GB",Arial,sans-serif',
                    startOnLoad: false
                });

                const { svg } = await mermaid.render(id, code, container);
                container.innerHTML = svg;

                const svgElement = container.querySelector('svg');
                if (!svgElement) {
                    throw new Error('Mermaid renderer did not produce an SVG element');
                }

                svgElement.style.display = 'block';
                svgElement.style.maxWidth = 'none';
                svgElement.style.height = 'auto';
            }, {
                code: mermaidCode,
                id: renderId
            });

            const svgLocator = page.locator('#mermaid-root svg').first();
            await svgLocator.waitFor();
            return await svgLocator.screenshot({ omitBackground: true });
        } finally {
            await page.close();
        }
    }

    stop() {
        if (this.server) {
            this.server.close();
            this.server = null;
            console.log('[Mermaid Service] Mermaid renderer stopped');
        }

        if (this.browserContext) {
            this.browserContext.close().catch(() => {});
        }

        if (this.browser) {
            this.browser.close().catch(() => {});
        }

        this.browser = null;
        this.browserContext = null;
        this.browserPromise = null;
        this.rendererInitError = null;
        this.chromiumExecutablePath = null;
        this.mermaidScriptContent = null;
        this.renderQueue = [];
        this.isRendering = false;
    }
}

module.exports = MermaidService;
