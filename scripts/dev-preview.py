#!/usr/bin/env python3
"""Auto-sync Knowledge Base markdown and reload the local blog preview."""
import json
import subprocess
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT.parent.parent / 'knowledge-base' / 'public' / 'post'
VERSION = {'number': 0}
RELOAD_SCRIPT = '''<script>(()=>{let previous=null;async function check(){try{const r=await fetch('/__dev_version',{cache:'no-store'});if(!r.ok)return;const v=(await r.json()).version;if(previous!==null&&previous!==v)location.reload();previous=v}catch(e){}}check();setInterval(check,1200)})();</script>'''


def snapshot():
    files = list(SOURCE.rglob('*.md')) + [ROOT / 'styles.css', ROOT / 'post.js', ROOT / 'app.js', ROOT / 'index.html']
    return {str(f): f.stat().st_mtime_ns for f in files if f.is_file()}


def watch():
    previous = snapshot()
    while True:
        time.sleep(0.8)
        current = snapshot()
        if current == previous:
            continue
        md_changed = any(p.endswith('.md') for p in set(previous) | set(current) if previous.get(p) != current.get(p))
        if md_changed:
            result = subprocess.run(['python3', str(ROOT / 'scripts/sync-posts.py')], cwd=ROOT, capture_output=True, text=True)
            if result.returncode:
                print('Sync failed:', result.stderr or result.stdout, flush=True)
                previous = current
                continue
            print(result.stdout.strip(), flush=True)
        VERSION['number'] += 1
        print('Changed: browser will reload', flush=True)
        previous = current


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        # Preview assets change independently of the cached HTML document.
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def do_GET(self):
        if self.path.split('?', 1)[0] == '/__dev_version':
            data = json.dumps({'version': VERSION['number']}).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        return super().do_GET()

    def send_head(self):
        target = Path(self.translate_path(self.path))
        if target.is_dir():
            target = target / 'index.html'
        if target.is_file() and target.suffix == '.html':
            content = target.read_text(encoding='utf-8').replace('</body>', RELOAD_SCRIPT + '\n</body>').encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(content)))
            self.end_headers()
            return BytesIO(content)
        return super().send_head()


if __name__ == '__main__':
    subprocess.run(['python3', str(ROOT / 'scripts/sync-posts.py')], cwd=ROOT, check=True)
    threading.Thread(target=watch, daemon=True).start()
    print('Live preview: http://localhost:8000/post/2026-week-41-agentic-hackathon/', flush=True)
    ThreadingHTTPServer(('0.0.0.0', 8000), Handler).serve_forever()
