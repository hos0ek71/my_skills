"""Local-only demo, same business logic as MCP. Never opens live Drive."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json,os
from .entry import build_service,ROOT
if os.getenv('WORKOUT_MODE')=='drive': raise SystemExit('Local preview only supports demo mode')
s=build_service()
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path!='/': self.send_error(404); return
        b=(ROOT/'frontend/widget.html').read_bytes(); self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        if self.path!='/tool': self.send_error(404); return
        try:
            if int(self.headers.get('Content-Length','0'))>150000: raise ValueError('request too large')
            req=json.loads(self.rfile.read(int(self.headers['Content-Length']))); fn={'open_workout':s.open,'get_routine':s.routine,'get_draft':s.draft,'save_draft':s.save_draft,'prepare_save':s.prepare,'commit_save':s.commit}[req['name']]; result=fn(**req.get('arguments',{})); response={'structuredContent':result}
        except Exception as e: response={'isError':True,'content':[{'type':'text','text':str(e)}]}
        b=json.dumps(response,ensure_ascii=False).encode(); self.send_response(200); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(b)
if __name__=='__main__':
    print('Demo: http://127.0.0.1:8787',flush=True); ThreadingHTTPServer(('127.0.0.1',8787),Handler).serve_forever()
