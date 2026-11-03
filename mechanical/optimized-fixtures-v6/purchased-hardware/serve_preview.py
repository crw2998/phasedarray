"""Serve only the selected hardware assembly previews."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import argparse

ROOT = Path(__file__).resolve().parent

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        route = urlsplit(self.path).path
        files = {'/': ('long-05/preview.html', 'text/html; charset=utf-8')}
        for layout in ('long-05', 'mass-04'):
            files['/'+layout] = (layout+'/preview.html', 'text/html; charset=utf-8')
        if route not in files:
            self.send_error(404)
            return
        path, mime = files[route]
        source = ROOT/path
        if not source.is_file():
            self.send_error(404, 'Layout not generated')
            return
        data = source.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--port', type=int, default=8340)
    a = p.parse_args()
    print(f'Purchased-hardware preview: {a.host}:{a.port}', flush=True)
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()
