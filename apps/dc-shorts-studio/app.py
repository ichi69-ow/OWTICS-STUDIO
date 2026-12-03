import argparse
import json
import mimetypes
import os
import re
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from studio import store as S
from studio import media as M
from studio import jobs as J
from studio import batch as B
from studio import crawler as C
from studio import edits as E
from studio import youtube as Y
from studio import trash as T

from studio.archive import Archive
ARCHIVE=Archive(J.MANAGER)

TOKEN=secrets.token_urlsafe(32)


def state():
    cfg=S.settings()
    version=json.loads((S.ROOT/'version.json').read_text(encoding='utf-8')) if (S.ROOT/'version.json').exists() else {'version':'1.0.0'}
    return {'app_id':'dc-shorts-studio','api_version':2,'version':version['version'],'settings':cfg,'key_configured':bool(S.api_key(cfg)),
            'youtube':Y.info(),'topics':S.rows("SELECT topic,COUNT(*) count FROM posts WHERE kept=1 GROUP BY topic ORDER BY topic"),'archive':ARCHIVE.read(),'dashboard':B.dashboard(),
            'jobs':[B.job_view(j) for j in S.rows('SELECT id,kind,status,stage,total,done,current,error,created,updated FROM jobs ORDER BY id DESC LIMIT 20')],
            'lists':[B.job_view(j) for j in S.rows("SELECT id,kind,status,stage,total,done,current,error,created,updated FROM jobs WHERE kind='list' ORDER BY id DESC LIMIT 50")],
            'logs':S.rows('SELECT * FROM logs ORDER BY id DESC LIMIT 25'),
            'busy':J.MANAGER.busy(), 'output_folder':str(S.OUTPUT)}


def post_record(pid):
    rows=S.rows('SELECT * FROM posts WHERE id=?',(str(pid),))
    if not rows:raise ValueError('원본을 찾을 수 없습니다.')
    post=rows[0];cfg={**S.settings(),**json.loads(post.get('edit_overrides')or'{}')}
    post['edit_prompt']=post.get('edit_prompt')or E.template(post,cfg)
    from studio.historic import rewrite
    post['youtube_uploads']=S.rows('SELECT status,privacy,video_id,updated FROM youtube_uploads WHERE post_id=? ORDER BY updated DESC',(pid,))
    post['render_title']=rewrite(post['title']);post['tags']=[r['tag']for r in S.rows('SELECT tag FROM post_tags WHERE post_id=? ORDER BY tag',(pid,))]
    post['edit_history']=S.rows('SELECT id,prompt,notes,created FROM edit_history WHERE post_id=? ORDER BY id DESC LIMIT 10',(post['id'],))
    return post


def action(name,data):
    request_key=str(data.get('_request_id',''))[:128] or None
    if name=='settings':return S.save_settings(data)
    if name=='voices':return M.voices(S.settings())
    if name=='import':
        if J.MANAGER.busy():raise ValueError('진행 중인 작업이 끝난 뒤 원본을 불러오세요.')
        return {'count':S.import_sources(data['path'])}
    if name=='list':
        S.save_settings({'list_url':data['url'],'pages':data['pages']})
        return {'id':J.MANAGER.start('list',data,request_key=request_key)}
    if name in ('capture','render','merge'):
        return {'id':J.MANAGER.start(name,data,request_key=request_key)}
    if name=='archive':return ARCHIVE.configure(data.get('enabled',False),data.get('next_batch',False))
    if name=='edit':
        post_record(data['id']);E.save(str(data['id']),str(data.get('prompt','')),str(data.get('notes','')))
        if data.get('render'):return {'id':J.MANAGER.start('render',{'ids':[str(data['id'])],'force':True},request_key=request_key)}
        return {'ok':True}
    if name=='delete':T.delete(str(data['id']));return {'ok':True}
    if name=='restore':T.restore(str(data['id']));return {'ok':True}
    if name=='upload':
        post=post_record(data['id'])
        if not post['output'] or not Path(post['output']).is_file():raise ValueError('먼저 영상을 제작하세요.')
        return {'id':J.MANAGER.start('upload',{'ids':[post['id']],'privacy':data.get('privacy','private')},request_key=request_key)}
    if name=='keep':
        p=post_record(data['id']);topic=str(data.get('topic','')).strip()[:100];tags=list(dict.fromkeys(str(t).strip()[:60]for t in data.get('tags',[])if str(t).strip()))[:30]
        with S.db()as db:
            db.execute('UPDATE posts SET kept=?,topic=?,updated=? WHERE id=?',(int(bool(data.get('kept',True))),topic,S.now(),p['id']))
            db.execute('DELETE FROM post_tags WHERE post_id=?',(p['id'],));db.executemany('INSERT INTO post_tags(post_id,tag)VALUES(?,?)',[(p['id'],t)for t in tags])
        return {'ok':True}
    if name=='merge_topic':
        if not data.get('query',{}).get('topic')and not data.get('query',{}).get('tags'):raise ValueError('먼저 주제 또는 태그를 골라주세요.')
        where,args=B.filters('posts',{**data.get('query',{}),'status':'all','kept':'1'})
        ids=[r['id']for r in S.rows('SELECT p.id FROM posts p WHERE '+where+' ORDER BY CAST(p.source_no AS INTEGER)',args)]
        if not ids:raise ValueError('이 주제·태그에 킵한 영상이 없습니다.')
        return {'id':J.MANAGER.start('merge',{'ids':ids,'title':str(data.get('title','')).strip(),'last_comment':True},request_key=request_key)}
    if name=='review':
        post_record(data['id']);S.execute('UPDATE posts SET reviewed=?,updated=? WHERE id=?',(int(data.get('value',1)),S.now(),str(data['id'])));return {'ok':True}
    if name=='selection':return B.selection(data)
    if name=='resume_all':return {'ids':J.MANAGER.resume_all()}
    if name=='music':raise ValueError('브금은 모든 숏츠와 합본에서 사용하지 않습니다.')
    if name=='resume':return {'id':J.MANAGER.start(None,None,int(data['id']))}
    if name=='stop':
        ARCHIVE.write(enabled=False,message='사용자가 자동 보관을 멈췄습니다.');J.MANAGER.halt(data.get('id'),data.get('all',True));return {'ok':True}
    if name=='feedback':
        if J.MANAGER.busy():raise ValueError('진행 중인 작업이 끝난 뒤 평가를 반영하세요.')
        J.feedback();return {'ok':True}
    if name=='rate':
        p=post_record(data['id'])
        rating=data.get('rating');bgm=data.get('bgm_rating')
        for value in (rating,bgm):
            if value is not None and (not isinstance(value,int) or value not in range(1,6)):
                raise ValueError('점수는 1~5 사이로 입력하세요.')
        S.execute('UPDATE posts SET rating=?,bgm_rating=?,note=?,updated=? WHERE id=?',
                  (rating,bgm,str(data.get('note',''))[:2000],S.now(),p['id']))
        J.export_ratings();return {'ok':True}
    if name=='title':
        if J.MANAGER.busy():raise ValueError('진행 중인 작업이 끝난 뒤 제목을 바꾸세요.')
        p=post_record(data['id']);title=str(data['title']).strip()
        if not title:raise ValueError('제목을 입력하세요.')
        dest=p['output']
        if dest and Path(dest).is_file():
            dest=Path(dest).with_name(M.safe_name(p['id'])+'_'+M.safe_name(title)+'.mp4')
            if dest.exists() and dest!=Path(p['output']):raise ValueError('같은 이름의 파일이 있습니다.')
            Path(p['output']).rename(dest)
        S.execute('UPDATE posts SET title=?,output=?,updated=? WHERE id=?',(title,str(dest) if dest else None,S.now(),p['id']))
        return {'ok':True}
    if name=='pass':
        if J.MANAGER.busy():raise ValueError('진행 중인 작업이 끝난 뒤 이동하세요.')
        p=post_record(data['id'])
        if not p['output'] or not Path(p['output']).is_file():raise ValueError('먼저 영상을 제작하세요.')
        src=Path(p['output']);dest=S.ROOT/'.합격'/src.name
        if dest.exists() and dest!=src:raise ValueError('합격 폴더에 같은 파일명이 있습니다.')
        src.rename(dest)
        S.execute("UPDATE posts SET output=?,rating=5,bgm_rating=CASE WHEN bgm IS NOT NULL THEN 5 ELSE bgm_rating END WHERE id=?",(str(dest),p['id']))
        J.export_ratings();return {'ok':True}
    if name=='merge_folder':
        folder=(S.OUTPUT/str(data['folder'])).resolve()
        if not folder.is_relative_to(S.OUTPUT.resolve()) or not folder.is_dir():raise ValueError('output 안의 주제 폴더 이름을 입력하세요.')
        mapping={r['sha1']:r for r in S.rows('SELECT * FROM posts WHERE sha1 IS NOT NULL')}
        ids=[];trims={};missing=[]
        for f in sorted(folder.glob('*.mp4'),key=M.natural):
            p=mapping.get(M.sha(f))
            if not p:missing.append(f.name);continue
            ids.append(p['id']);front=back=0
            both=re.search(r'앞뒤\s*(\d+(?:\.\d+)?)\s*초',f.stem)
            if both:front=back=float(both[1])
            else:
                for token in re.finditer(r'(앞|뒤)\s*(\d+(?:\.\d+)?)\s*초',f.stem):
                    if token[1]=='앞':front=float(token[2])
                    else:back=float(token[2])
            trims[p['id']]=(front,back)
        if missing:raise ValueError(f'원본 매칭이 안 되는 영상 {len(missing)}개가 있습니다. 먼저 원본을 불러와 제작 기록을 연결하세요.')
        if not ids:raise ValueError('폴더에 합칠 MP4가 없습니다.')
        return {'id':J.MANAGER.start('merge',{'ids':ids,'title':folder.name,'trims':trims,'last_comment':data.get('last_comment',True)},request_key=request_key)}
    if name=='open':
        choices={'output':S.OUTPUT,'source':S.SOURCE,'pass':S.ROOT/'.합격'}
        if data.get('id'):
            p=post_record(data['id']);dest=Path(p['output']) if p['output'] else Path(p['folder'])
        else:dest=choices.get(data.get('target'))
        if not dest or not dest.exists():raise ValueError('열 파일을 찾을 수 없습니다.')
        os.startfile(dest);return {'ok':True}
    if name=='shutdown':
        if J.MANAGER.busy():raise ValueError('진행 중인 작업을 멈춘 뒤 종료하세요.')
        (S.DATA/'maintenance.flag').write_text('user shutdown',encoding='utf-8')
        ARCHIVE.stop.set()
        threading.Thread(target=SERVER.shutdown,daemon=True).start();return {'ok':True}
    raise ValueError('알 수 없는 동작입니다.')


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass

    def host_ok(self):
        return self.headers.get('Host','').split(':')[0] in ('127.0.0.1','localhost')

    def send_json(self,data,status=200):
        body=json.dumps(data,ensure_ascii=False).encode('utf-8')
        self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(body)))
        self.end_headers();self.wfile.write(body)

    def do_GET(self):
        if not self.host_ok():self.send_error(403);return
        p=urlparse(self.path)
        query={k:v[0] for k,v in parse_qs(p.query).items()}
        try:
            if p.path=='/review.js':self.send_file(S.ROOT/'web/review.js');return
            if p.path=='/api/neighbor':self.send_json(B.neighbor(str(query.get('id','')),query,int(query.get('direction',1))));return
            if p.path in ('/ui.css','/ui.js'):
                self.send_file(S.ROOT/'web'/('app.css' if p.path=='/ui.css' else 'app.js'));return
            if p.path=='/api/state':self.send_json(state());return
            if p.path=='/api/candidates':self.send_json(B.listing('candidates',query));return
            if p.path=='/api/posts':self.send_json(B.listing('posts',query));return
            if p.path=='/api/post':self.send_json(post_record(query.get('id','')));return
            if p.path=='/api/plan':
                C.validate(query.get('url',''));nums=C.pages(query.get('pages','1'))
                self.send_json({'count':len(nums),'first':nums[0],'last':nums[-1],
                    'description':f'{nums[0]}페이지 한 장' if len(nums)==1 else f'{nums[0]}~{nums[-1]}페이지 중 {len(nums):,}페이지'});return
            if p.path=='/api/job':
                jid=int(query.get('id',0));job=S.rows('SELECT * FROM jobs WHERE id=?',(jid,))
                if not job:raise ValueError('작업 기록이 없습니다.')
                view=B.job_view(job[0]);view.pop('payload',None);where='job_id=?';args=[jid]
                if query.get('stage'):where+=' AND stage=?';args.append(query['stage'])
                if query.get('status')=='remaining':where+=" AND status IN ('pending','active')"
                elif query.get('status') and query['status']!='all':where+=' AND status=?';args.append(query['status'])
                limit=max(1,min(200,int(query.get('limit',100))));offset=max(0,int(query.get('offset',0)))
                total=S.rows('SELECT COUNT(*) n FROM job_items WHERE '+where,args)[0]['n']
                items=S.rows('SELECT * FROM job_items WHERE '+where+' ORDER BY stage,page,key LIMIT ? OFFSET ?',[*args,limit,offset])
                self.send_json({'job':view,'items':items,'total':total,'offset':offset,'limit':limit});return
            if p.path=='/api/jobs':
                offset=max(0,int(query.get('offset',0)));limit=20
                where='status=?' if query.get('status','all')!='all' else '1=1';args=[query['status']] if where!='1=1' else []
                if query.get('kind'):where+=' AND kind=?';args.append(query['kind'])
                jobs=S.rows('SELECT * FROM jobs WHERE '+where+' ORDER BY id DESC LIMIT ? OFFSET ?',[*args,limit,offset])
                self.send_json({'items':[B.job_view(j) for j in jobs],'total':S.rows('SELECT COUNT(*) n FROM jobs WHERE '+where,args)[0]['n'],'offset':offset,'limit':limit});return
            if p.path=='/design-preview':
                self.send_file(S.ROOT/'assets/design/preview.png');return
            if p.path=='/comment-preview':
                self.send_file(S.ROOT/'assets/design/comments_preview.png');return
            if p.path=='/':
                page=(S.ROOT/'web/index.html').read_text(encoding='utf-8').replace('__TOKEN__',TOKEN).encode('utf-8')
                self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8')
                self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(page)))
                self.end_headers();self.wfile.write(page);return
            if p.path in ('/thumb','/video'):
                record=post_record(parse_qs(p.query).get('id',[''])[0])
                if p.path=='/video':
                    if not record['output']:raise ValueError('완성 영상이 없습니다.')
                    path=Path(record['output'])
                else:
                    imgs=sorted(Path(record['folder']).glob('02_body*.png'),key=M.natural)
                    if not imgs:imgs=list(Path(record['folder']).glob('*.png'))
                    if not imgs:self.send_error(404);return
                    path=imgs[0]
                self.send_file(path);return
            self.send_error(404)
        except (BrokenPipeError,ConnectionResetError):pass
        except Exception as e:self.send_json({'error':str(e)},400)

    def send_file(self,path):
        if not path.is_file():self.send_error(404);return
        size=path.stat().st_size;start=0;end=size-1
        range_header=self.headers.get('Range','')
        if range_header:
            m=re.fullmatch(r'bytes=(\d+)-(\d*)',range_header)
            if not m or int(m[1])>=size:self.send_error(416);return
            start=int(m[1]);end=min(end,int(m[2]) if m[2] else end)
            if end<start:self.send_error(416);return
        self.send_response(206 if range_header else 200)
        self.send_header('Content-Type',mimetypes.guess_type(path.name)[0] or 'application/octet-stream')
        self.send_header('Content-Length',str(end-start+1));self.send_header('Accept-Ranges','bytes')
        if range_header:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        self.end_headers()
        with path.open('rb') as f:
            f.seek(start);remaining=end-start+1
            while remaining:
                block=f.read(min(256*1024,remaining))
                if not block:break
                self.wfile.write(block);remaining-=len(block)

    def do_POST(self):
        if not self.host_ok() or not secrets.compare_digest(self.headers.get('X-Studio-Token',''),TOKEN):
            self.send_json({'error':'프로그램 화면을 새로 열어 주세요.'},403);return
        try:
            n=int(self.headers.get('Content-Length',0))
            if n>8*1024*1024:raise ValueError('요청이 너무 큽니다. 전체 선택 기능을 사용하세요.')
            data=json.loads(self.rfile.read(n) or b'{}')
            result=action(urlparse(self.path).path.removeprefix('/api/'),data)
            self.send_json({'result':result})
        except Exception as e:
            msg=str(e)
            for secret in S.load_secrets().values():
                if secret:msg=msg.replace(secret,'[숨김]')
            self.send_json({'error':msg},400)


def main():
    global SERVER
    parser=argparse.ArgumentParser();parser.add_argument('--no-browser',action='store_true')
    parser.add_argument('--port',type=int,default=8766);args=parser.parse_args()
    # Reuse a running Studio rather than resetting its persistent job state.
    try:
        import urllib.request
        with urllib.request.urlopen(f'http://127.0.0.1:{args.port}/api/state',timeout=1) as response:
            if response.status==200 and json.load(response).get('app_id')=='dc-shorts-studio':
                if not args.no_browser:webbrowser.open(f'http://127.0.0.1:{args.port}')
                print('이미 실행 중인 스튜디오를 열었습니다.');return
    except Exception:pass
    S.init()
    if not S.rows('SELECT id FROM posts LIMIT 1'):S.import_sources(S.SOURCE)
    SERVER=ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    ARCHIVE.start()
    print(f'숏츠생성기: http://127.0.0.1:{args.port}',flush=True)
    if not args.no_browser:threading.Timer(.5,lambda:webbrowser.open(f'http://127.0.0.1:{args.port}')).start()
    try:SERVER.serve_forever()
    except KeyboardInterrupt:J.MANAGER.stop.set()
    finally:SERVER.server_close()


if __name__=='__main__':main()
