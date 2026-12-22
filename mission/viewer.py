"""Local spectator for one native game. Never serve a directory or game commands."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import threading


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, mime, body=b''):
        self.send_response(code)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Frame-Options', 'DENY')
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        live = self.server.viewer
        if self.headers.get('Host') != live.host:
            return self.reply(403, 'text/plain')
        if self.path == live.path:
            return self.reply(200, 'text/html; charset=utf-8', live.page)
        if self.path == live.path + 'state':
            info = dict(live.info, frame=str(live.frame.stat().st_mtime_ns) if live.frame.exists() else '')
            return self.reply(200, 'application/json', json.dumps(info).encode())
        # The query identifies a frame to the browser. Always serve the newest
        # complete PNG; the client never supplies a filesystem path.
        if self.path.partition('?')[0] == live.path + 'frame.png' and live.frame.is_file():
            return self.reply(200, 'image/png', live.frame.read_bytes())
        self.reply(404, 'text/plain')

    def do_POST(self):
        live = self.server.viewer
        if (self.path != live.path + 'start' or self.headers.get('Host') != live.host or
                self.headers.get('Origin') != 'http://' + live.host):
            return self.reply(403, 'text/plain')
        live.start.set()
        self.reply(204, 'text/plain')


class Viewer:
    def __init__(self, folder):
        self.frame = folder / 'scratch/live.png'
        self.page = Path(__file__).with_name('watch.html').read_bytes()
        self.info = {'phase': 'loading', 'order': ''}
        self.start = threading.Event()
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.viewer = self
        self.host = f'127.0.0.1:{self.server.server_port}'
        self.path = '/' + secrets.token_urlsafe(16) + '/'
        self.url = 'http://' + self.host + self.path

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()

    def update(self, state):
        # Replace the previous screen's fields, retaining only playback status.
        info = {key: self.info[key] for key in ('phase', 'order')}
        if state.get('phase') == 'strategy':
            messages = state['messages']
            info.update(
                chapter=state['chapter'], turn=state['turn'], money=state['money'],
                income=state['income'], allocation=state['allocation'],
                selected=sum(company['selected'] for company in state['companies']),
                owned=sum(territory['owned'] for territory in state['territories']),
                lastBattle=state['lastBattle'], message=messages[-1] if messages else '')
        else:
            info.update(turn=state['turn'], objective=state['objectives']['next'],
                        known=len(state['tiles']), mission=state['mission'])
        self.info = info

    def wait_for_start(self):
        if not self.frame.is_file():
            raise RuntimeError('missing initial spectator frame')
        self.info = dict(self.info, phase='ready')
        print('Watch:', self.url, flush=True)
        if not self.start.wait(3600):
            raise TimeoutError('no spectator started the mission within an hour')

    def announce(self, order):
        self.info = dict(self.info, phase='live', order=order)

    def finish(self, result):
        self.info = dict(self.info, phase=result, order='')
        # Give the viewer time to inspect the last frame; the engine is closed.
        threading.Event().wait(600)
