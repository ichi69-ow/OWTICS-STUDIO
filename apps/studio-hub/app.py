import argparse,json,mimetypes,secrets,sys
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from urllib.parse import urlparse,parse_qs
from pathlib import Path
import core
TOKEN=secrets.token_hex(24)
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send(self,obj,status=200,mime='application/json; charset=utf-8'):
        raw=obj if isinstance(obj,bytes) else json.dumps(obj,ensure_ascii=False).encode()
        self.send_response(status);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(raw)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(raw)
    def allowed(self):return self.headers.get('Host') in {f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'}
    def do_GET(self):
        if not self.allowed():return self.send({'error':'잘못된 접속 주소'},403)
        u=urlparse(self.path)
        if u.path=='/':return self.send((Path(__file__).with_name('index.html').read_text('utf-8').replace('__TOKEN__',TOKEN)).encode(),mime='text/html; charset=utf-8')
        if u.path=='/api/state':return self.send(core.state(parse_qs(u.query).get('q',[''])[0]))
        if u.path=='/api/health':return self.send({'ok':True,'version':'0.1.0'})
        if u.path.startswith('/media/'):
            aid=u.path.split('/')[-1]
            with core.db() as c:paths=[r[0] for r in c.execute('SELECT path FROM locations WHERE asset=?',(aid,))]
            p=next((Path(s) for s in paths if Path(s).is_file()),None)
            if p is None:return self.send({'error':'원본 경로를 확인하세요.'},404)
            size=p.stat().st_size;start=0;end=size-1;partial=False
            rng=self.headers.get('Range')
            if rng:
                import re
                m=re.fullmatch(r'bytes=(\d*)-(\d*)',rng)
                if not m or not any(m.groups()):return self.send({'error':'범위 오류'},416)
                if m[1]:start=int(m[1]);end=min(end,int(m[2])) if m[2] else end
                else:start=max(0,size-int(m[2]))
                if start>end or start>=size:return self.send({'error':'범위 오류'},416)
                partial=True
            self.send_response(206 if partial else 200);self.send_header('Content-Type',mimetypes.guess_type(p.name)[0]or'application/octet-stream');self.send_header('Content-Length',str(end-start+1));self.send_header('Accept-Ranges','bytes');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Security-Policy',"sandbox; default-src 'none'")
            if partial:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
            self.end_headers()
            try:
                with p.open('rb') as f:
                    f.seek(start);left=end-start+1
                    while left:
                        b=f.read(min(left,1024*1024))
                        if not b:break
                        self.wfile.write(b);left-=len(b)
            except (BrokenPipeError,ConnectionResetError):pass
            return
        return self.send({'error':'없는 주소'},404)
    def do_POST(self):
        if not self.allowed() or self.headers.get('X-Studio-Hub')!=TOKEN:return self.send({'error':'화면을 새로 열어주세요.'},403)
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=2000000:raise ValueError('요청 크기가 올바르지 않습니다.')
            b=json.loads(self.rfile.read(n));route=urlparse(self.path).path
            if route=='/api/register':out={'id':core.register(b['path'],b.get('tags',''))}
            elif route=='/api/tags':
                with core.db() as c:c.execute('UPDATE assets SET tags=? WHERE id=?',(str(b['tags'])[:2000],b['id']))
                out={'ok':True}
            elif route=='/api/terms':core.save_terms(b['terms']);out={'ok':True}
            elif route=='/api/manifest':out=core.manifest(b['manifest'],b.get('confirmed')is True)
            elif route=='/api/evidence':
                if b['app'] not in {x[0] for x in core.APPS}:raise ValueError('앱을 선택하세요.')
                with core.db() as c:c.execute('INSERT INTO evidence VALUES(?,?,?,?,?)',(core.uuid.uuid4().hex,b['app'],str(b['stage'])[:100],str(b['note'])[:3000],core.time.time()))
                out={'ok':True}
            else:return self.send({'error':'없는 작업'},404)
            self.send(out)
        except (ValueError,KeyError,TypeError,FileNotFoundError) as e:self.send({'error':str(e)},400)
        except Exception:self.send({'error':'작업 처리 실패. 파일 경로와 실행 상태를 확인하세요.'},500)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=8770);a=p.parse_args()
    with core.db():pass
    print(f'OWTICS-STUDIO http://127.0.0.1:{a.port}',flush=True)
    ThreadingHTTPServer(('127.0.0.1',a.port),Handler).serve_forever()
