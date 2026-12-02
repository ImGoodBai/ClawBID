"""Optional PyWebView shell around the same local application."""
import threading
import time
import urllib.request
import uvicorn
import webview
from app import app

if __name__ == '__main__':
    thread = threading.Thread(target=lambda: uvicorn.run(app, host='127.0.0.1', port=8000), daemon=True)
    thread.start()
    for _ in range(100):
        try:
            urllib.request.urlopen('http://127.0.0.1:8000', timeout=0.5)
            break
        except Exception:
            time.sleep(0.1)
    webview.create_window('ClawBID 古德标书', 'http://127.0.0.1:8000', width=1200, height=900)
    webview.start()
