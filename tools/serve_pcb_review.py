"""Read-only kicad-rs viewer for a frozen PCB review snapshot."""
import argparse
import base64
import hashlib
import json
import socket
import struct
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--board', type=Path, default=ROOT/'cad/kicad9-pcb/controller-E7/mic-controller.kicad_pcb')
parser.add_argument('--assets', type=Path, default=Path('/root/workspace/kicad-rs/web/dist'))
parser.add_argument('--host', default='127.0.0.1')
parser.add_argument('--port', type=int, default=8334)
parser.add_argument('--label', default='Controller E7 review')
parser.add_argument('--note', default='Fresh manufacturer impedance review pending')
parser.add_argument('--clean-view', action='store_true', help='Initially hide paste, fabrication, courtyard and user annotation layers')
parser.add_argument('--preview', action='append', default=[], metavar='NAME=FILE')
args = parser.parse_args()
DIST = args.assets.resolve()
BOARD = args.board.resolve()
DATA = BOARD.read_bytes()
SHA = hashlib.sha256(DATA).hexdigest()
EXTRA = {}
for entry in args.preview:
    name, file = entry.split('=', 1)
    if '/' in name or name in ('', '.', '..'):
        parser.error('Preview names must be single path components')
    EXTRA[name] = Path(file).resolve()

class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *args):
        # Log paths without query strings.
        print(self.command, urlsplit(self.path).path, flush=True)

    def respond(self, data, kind='application/json', status=200):
        self.send_response(status)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Connection', 'close')
        self.end_headers()
        self.wfile.write(data)
        self.close_connection = True

    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        if path == '/ws':
            origin = self.headers.get('Origin')
            if origin and urlsplit(origin).netloc != self.headers.get('Host'):
                self.respond(b'Cross-origin WebSocket denied', 'text/plain', 403)
                return
            self.websocket()
            return
        if path == '/':
            self.send_response(302)
            self.send_header('Location', '/app/index.html?follow=1&top=1')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        if path == '/api/state':
            self.respond(json.dumps({'board': str(BOARD), 'sha256': SHA, 'mode': args.label+' snapshot; '+args.note}).encode())
            return
        if path in ('/'+BOARD.parent.name+'.kicad_pcb', '/board.kicad_pcb'):
            self.respond(DATA, 'application/octet-stream')
            return
        if path.lstrip('/') in EXTRA:
            file = EXTRA[path.lstrip('/')]
        else:
            file = (DIST / path.lstrip('/')).resolve()
            if not file.is_relative_to(DIST):
                self.respond(b'Not found', 'text/plain', 404)
                return
        if not file.is_file():
            self.respond(b'Not found', 'text/plain', 404)
            return
        kind = {'.html':'text/html', '.js':'text/javascript', '.wasm':'application/wasm', '.png':'image/png'}.get(file.suffix, 'application/octet-stream')
        data = file.read_bytes()
        if path == '/app/app.js':
            # Review display only: start with F.Cu so internal plane overlays do
            # not visually fill the removed top copper. Layers stay selectable.
            original = b'    await applyRenderer(viewerHandle);'
            injected = b"    if (qs.get('top') === '1') { for (const l of await client.call('viewerLayers', [viewerHandle])) { if (['In1.Cu', 'In2.Cu', 'B.Cu'].includes(l.name)) await client.call('viewerSetLayerVisible', [viewerHandle, l.id, false]); } }\n"
            if args.clean_view:
                injected += b"    if (qs.get('top') === '1') { for (const l of await client.call('viewerLayers', [viewerHandle])) { if (/Paste|Fab|CrtYd|Adhes|Dwgs|Cmts|Eco|User|Margin/.test(l.name)) await client.call('viewerSetLayerVisible', [viewerHandle, l.id, false]); } }\n"
            assert data.count(original) >= 1
            data = data.replace(original, injected + original)
        self.respond(data, kind)

    def websocket(self):
        key = self.headers.get('Sec-WebSocket-Key')
        if not key:
            self.respond(b'Missing WebSocket key', 'text/plain', 400)
            return
        accept = base64.b64encode(hashlib.sha1((key + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode()).digest()).decode()
        self.send_response(101)
        self.send_header('Upgrade', 'websocket')
        self.send_header('Connection', 'Upgrade')
        self.send_header('Sec-WebSocket-Accept', accept)
        self.end_headers()
        self.wfile.flush()

        def send(op, payload):
            n = len(payload)
            head = bytes([0x80 | op, n]) if n < 126 else bytes([0x80 | op, 126]) + struct.pack('!H', n) if n < 65536 else bytes([0x80 | op, 127]) + struct.pack('!Q', n)
            self.connection.sendall(head + payload)

        def read(n):
            buf = bytearray()
            while len(buf) < n:
                part = self.rfile.read(n - len(buf))
                if not part:
                    raise EOFError
                buf.extend(part)
            return bytes(buf)

        def message(value):
            send(1, json.dumps(value).encode())

        try:
            send(2, DATA)
            message({'type':'board', 'name':args.label+' '+SHA[:12], 'sha':SHA, 'tag':args.label+' — '+args.note, 'ts':int(time.time()*1000), 'seq':1, 'bytes':len(DATA), 'tags':[]})
            while True:
                a, n = read(2)
                op = a & 15
                masked = n & 128
                n &= 127
                if n == 126: n = struct.unpack('!H', read(2))[0]
                elif n == 127: n = struct.unpack('!Q', read(8))[0]
                if n > 1024 * 1024: break
                mask = read(4) if masked else None
                payload = read(n)
                if mask: payload = bytes(v ^ mask[i % 4] for i,v in enumerate(payload))
                if op == 8:
                    send(8, payload)
                    break
                if op == 9: send(10, payload)
                if op == 1:
                    msg = json.loads(payload)
                    if msg.get('type') in ('drc','autodrc'):
                        message({'type':'drc','error':'This lightweight release viewer does not run DRC; use the release audit reports.', 'count':0,'errors':0,'warnings':0,'markers':[]})
                    elif msg.get('type') == 'cmd':
                        if msg.get('cmd') in ('board','fit'):
                            message({'type':'present','seq':1,'view':{'kind':'board'},'title':args.label,'target':{'kind':'fit'},'focus':None,'note':args.note})
                        else:
                            message({'type':'cmdResult','ok':False,'error':'Only board/fit commands are provided here. Pan, zoom and layers remain available.'})
        except (EOFError, BrokenPipeError, ConnectionResetError, ValueError, socket.timeout):
            pass
        self.close_connection = True

if __name__ == '__main__':
    print(f'Serving {args.label} on {args.host}:{args.port}; SHA256={SHA}', flush=True)
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()
