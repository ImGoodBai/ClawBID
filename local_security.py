"""Browser boundary for the personal loopback app, not multi-user auth."""
from urllib.parse import urlsplit
from starlette.responses import JSONResponse

MAX_REQUEST_BYTES = 21 * 1024 * 1024


class LocalOnlyMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        headers = {k.decode('latin1').lower(): v.decode('latin1') for k, v in scope.get('headers', [])}
        host = headers.get('host', '')
        try:
            hostname = urlsplit('http://' + host).hostname
            test_client = (scope.get('client') or ('',))[0] == 'testclient'
            allowed = hostname in {'localhost', '127.0.0.1', '::1'} or (test_client and hostname == 'testserver')
            too_large = int(headers.get('content-length', '0')) > MAX_REQUEST_BYTES
        except ValueError:
            allowed, too_large = False, False
        expected = f"{scope.get('scheme', 'http')}://{host}"
        origin = headers.get('origin')
        if not allowed or (origin and origin != expected) or headers.get('sec-fetch-site') == 'cross-site':
            return await JSONResponse({'detail': '仅允许本机同源访问'}, status_code=403)(scope, receive, send)
        if too_large:
            return await JSONResponse({'detail': '请求超过21MB限制'}, status_code=413)(scope, receive, send)
        # Bound actual received data BEFORE multipart parsing/spooling. Headerless
        # or chunked requests cannot bypass the limit; at most21MB is buffered.
        chunks = []
        size = 0
        if scope.get('method') not in {'GET', 'HEAD'}:
            while True:
                message = await receive()
                if message['type'] == 'http.disconnect':
                    return
                body = message.get('body', b'')
                size += len(body)
                if size > MAX_REQUEST_BYTES:
                    return await JSONResponse({'detail': '请求超过21MB限制'}, status_code=413)(scope, receive, send)
                chunks.append(body)
                if not message.get('more_body', False):
                    break
        delivered = False
        async def limited_receive():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {'type': 'http.request', 'body': b''.join(chunks), 'more_body': False}
            return await receive()
        await self.app(scope, limited_receive if chunks else receive, send)
