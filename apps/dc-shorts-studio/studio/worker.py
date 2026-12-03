import json
import os
import random
import shutil
import tempfile
import threading
from pathlib import Path
from . import store as S, batch as B, media as M, crawler as C


class Manager:
    def __init__(self):
        self.lock=threading.RLock();self.stop=threading.Event();self.thread=None;self.current_id=None

    def busy(self):
        return self.thread is not None and self.thread.is_alive()

    def update(self,jid,**values):
        values['updated']=S.now()
        S.execute('UPDATE jobs SET '+','.join(k+'=?' for k in values)+' WHERE id=?',(*values.values(),jid))

    def start(self,kind,payload,job_id=None,request_key=None):
        with self.lock:
            if request_key:
                existing=S.rows('SELECT id FROM jobs WHERE request_key=?',(request_key,))
                if existing:return existing[0]['id']
            if job_id:
                record=S.rows('SELECT * FROM jobs WHERE id=?',(int(job_id),))
                if not record:raise ValueError('작업 기록을 찾을 수 없습니다.')
                if record[0]['status'] in ('running','queued'):return int(job_id)
                kind=record[0]['kind'];payload=json.loads(record[0]['payload']);jid=int(job_id)
                S.execute("UPDATE job_items SET status='pending',error='' WHERE job_id=? AND status IN ('failed','active')",(jid,))
                if kind=='merge':S.execute("UPDATE job_items SET status='pending' WHERE job_id=?",(jid,))
                self.update(jid,status='queued',error='')
            else:
                payload=dict(payload or {})
                if kind=='list':C.validate(payload['url']);C.pages(payload['pages'])
                if kind=='capture':
                    minutes=float(payload.get('minutes',60))
                    if not 0<=minutes<=1440:raise ValueError('수집 시간은 0~1440분 사이로 입력하세요.')
                jid=S.execute('INSERT INTO jobs(kind,payload,status,created,updated,request_key) VALUES(?,?,?,?,?,?)',
                    (kind,json.dumps(payload,ensure_ascii=False),'preparing',S.now(),S.now(),request_key))
                try:
                    self.prepare(jid,kind,payload)
                    self.update(jid,status='queued')
                except Exception as e:
                    self.update(jid,status='failed',error=str(e));raise
            if not S.rows('SELECT 1 FROM job_items WHERE job_id=? LIMIT 1',(jid,)):
                self.prepare(jid,kind,payload)
            if self.thread is None or not self.thread.is_alive():
                self.thread=threading.Thread(target=self.drain,daemon=True);self.thread.start()
            return jid

    def prepare(self,jid,kind,payload):
        if kind=='list':B.seed(jid,'list',[{'key':str(p),'page':p,'title':f'{p}페이지'} for p in C.pages(payload['pages'])])
        elif kind=='capture':
            if payload.get('posts'):
                for post in payload['posts']:B.save_page(jid,post.get('page',1),[post])
                B.seed(jid,'capture',[{'key':B_key(p),'title':p['title'],'page':p.get('page')} for p in payload['posts']])
            else:B.snapshot_selection(jid,kind,payload)
            if payload.get('auto_render'):
                with S.db() as db:
                    db.execute("INSERT OR IGNORE INTO job_items(job_id,stage,key,title,page,updated) SELECT job_id,'render',key,title,page,? FROM job_items WHERE job_id=? AND stage='capture'",(S.now(),jid))
        elif kind=='render':B.snapshot_selection(jid,kind,payload)
        elif kind=='upload':B.seed(jid,'upload',[{'key':pid}for pid in payload.get('ids',[])])
        elif kind=='merge':
            ids=payload.get('ids') or [r['id'] for r in S.rows('SELECT id FROM posts WHERE selected=1')]
            payload['ids']=ids
            self.update(jid,payload=json.dumps(payload,ensure_ascii=False))
            B.seed(jid,'merge',[{'key':pid} for pid in ids])
        else:raise ValueError('지원하지 않는 작업입니다.')
        total=S.rows('SELECT COUNT(*) n FROM job_items WHERE job_id=?',(jid,))[0]['n']
        if not total:raise ValueError('선택한 항목이 없습니다. 전체 선택 또는 체크 후 실행하세요.')
        self.update(jid,total=total,done=0)

    def halt(self,jid=None,all_jobs=True):
        with self.lock:
            if all_jobs:
                S.execute("UPDATE jobs SET status='paused',error='대기열을 멈췄습니다. 이어하기로 계속할 수 있습니다.',updated=? WHERE status='queued'",(S.now(),))
            if jid and jid!=self.current_id:
                S.execute("UPDATE jobs SET status='paused',error='대기 중단',updated=? WHERE id=? AND status='queued'",(S.now(),int(jid)))
            if jid is None or int(jid)==self.current_id:self.stop.set()

    def resume_all(self):
        ids=[r['id'] for r in S.rows("SELECT id FROM jobs WHERE status IN ('paused','failed','interrupted') ORDER BY id")]
        for jid in ids:self.start(None,None,jid)
        return ids

    def drain(self):
        while True:
            with self.lock:
                rows=S.rows("SELECT * FROM jobs WHERE status='queued' ORDER BY id LIMIT 1")
                if not rows:self.current_id=None;self.thread=None;return
                job=rows[0];self.current_id=job['id'];self.stop.clear()
                self.update(job['id'],status='running',error='')
            self.work(job['id'],job['kind'],json.loads(job['payload']))

    def progress(self,jid,stage,current=None):
        counts=S.rows('SELECT COUNT(*) total,COALESCE(SUM(status IN (\'done\',\'skipped\',\'failed\')),0) done FROM job_items WHERE job_id=? AND stage=?',(jid,stage))[0]
        values={'stage':stage,'total':counts['total'],'done':counts['done']}
        if current is not None:values['current']=current
        self.update(jid,**values)

    def pending(self,jid,stage):
        while True:
            rows=S.rows("SELECT * FROM job_items WHERE job_id=? AND stage=? AND status='pending' ORDER BY page DESC,CASE WHEN instr(key,':')>0 THEN CAST(substr(key,instr(key,':')+1) AS INTEGER) ELSE CAST(key AS INTEGER) END,key LIMIT 100",(jid,stage))
            if not rows:return
            yield from rows

    def work(self,jid,kind,payload):
        cfg=S.settings();cfg['use_bgm']=False
        try:
            if kind=='list':
                self.progress(jid,'list','목록 조회를 준비합니다.')
                completed={int(r['key']) for r in S.rows("SELECT key FROM job_items WHERE job_id=? AND stage='list' AND status IN ('done','skipped')",(jid,))}
                def page_saved(page,posts):
                    B.save_page(jid,page,posts);B.item(jid,'list',page,'done')
                    self.progress(jid,'list',f'{page}페이지 저장 · {len(posts)}개 발견')
                C.collect(payload['url'],payload['pages'],self.stop,
                    lambda text:self.update(jid,current=text),on_page=page_saved,skip_pages=completed,
                    on_start=lambda page:(B.item(jid,'list',page,'active'),self.progress(jid,'list',f'{page}페이지를 읽는 중')))
            elif kind=='capture':
                self.capture(jid,payload)
                if payload.get('auto_render'):self.render(jid,payload,cfg)
            elif kind=='render':self.render(jid,payload,cfg)
            elif kind=='merge':self.merge(jid,payload,cfg)
            elif kind=='upload':
                from . import youtube as Y
                for unit in self.pending(jid,'upload'):
                    B.item(jid,'upload',unit['key'],'active');post=S.rows('SELECT * FROM posts WHERE id=?',(unit['key'],))[0]
                    Y.upload(post,payload.get('privacy','private'),self.stop,lambda text:self.progress(jid,'upload',text))
                    B.item(jid,'upload',unit['key'],'done',post_id=post['id']);self.progress(jid,'upload')
            failed=S.rows("SELECT COUNT(*) n FROM job_items WHERE job_id=? AND status='failed'",(jid,))[0]['n']
            if failed:raise ValueError(f'실패한 단계 {failed}개가 있습니다. 실패 목록을 확인하고 이어하기로 재시도하세요.')
            self.update(jid,status='done',current='작업 완료',error='')
            S.log(f'{kind} 작업 #{jid} 완료')
        except (M.Cancelled,C.Blocked) as e:
            S.execute("UPDATE job_items SET status='pending' WHERE job_id=? AND status='active'",(jid,))
            self.update(jid,status='paused',error=str(e) or '사용자가 멈췄습니다. 이어하기로 계속할 수 있습니다.')
        except Exception as e:
            msg=str(e)
            for secret in S.load_secrets().values():
                if secret:msg=msg.replace(secret,'[숨김]')
            S.execute("UPDATE job_items SET status='failed',error=? WHERE job_id=? AND status='active'",(msg,jid))
            self.update(jid,status='failed',error=msg);S.log('작업 오류: '+msg)

    def capture(self,jid,payload):
        self.progress(jid,'capture','원본 수집 준비')
        total=S.rows("SELECT COUNT(*) n FROM job_items WHERE job_id=? AND stage='capture'",(jid,))[0]['n']
        interval=float(payload.get('minutes',60))*60/max(1,total)
        consecutive=0;rested=False;attempted=0
        def interactive():
            if payload.get('render_each')and S.rows("SELECT id FROM jobs WHERE status='queued' AND kind IN('render','merge','upload') LIMIT 1"):
                raise M.Cancelled('검수·수정·전송 작업을 먼저 처리한 뒤 자동 제작을 이어합니다.')
        for unit in self.pending(jid,'capture'):
            interactive()
            if self.stop.is_set():raise M.Cancelled()
            post=S.rows('SELECT * FROM candidates WHERE key=?',(unit['key'],))[0]
            known=S.rows('SELECT * FROM posts WHERE id=?',(post['post_id'],)) if post['post_id'] else []
            if known and Path(known[0]['folder']).is_dir():
                B.item(jid,'capture',unit['key'],'skipped',post_id=post['post_id'])
                self.progress(jid,'capture','이미 저장된 원본은 건너뜁니다.')
                if payload.get('render_each'):self.render(jid,payload,S.settings(),[unit['key']])
                continue
            if attempted and interval:
                wait=interval*random.uniform(.85,1.15)
                self.progress(jid,'capture',f'{wait:.0f}초 후 다음 글 · {post["title"]}')
                import time
                end=time.monotonic()+wait
                while time.monotonic()<end:
                    interactive()
                    if self.stop.wait(min(1,max(0,end-time.monotonic()))):raise M.Cancelled()
            attempted+=1;B.item(jid,'capture',unit['key'],'active')
            self.progress(jid,'capture',post['title'])
            post['page']=unit['page'];S.execute("UPDATE candidates SET capture_status='active',error='' WHERE key=?",(post['key'],))
            for attempt in range(2):
                try:
                    pid=C.capture(post,self.stop)
                    S.execute("UPDATE candidates SET post_id=?,capture_status='done',error='',updated=? WHERE key=?",(pid,S.now(),post['key']))
                    B.item(jid,'capture',post['key'],'done',post_id=pid);consecutive=0;break
                except (C.Blocked,M.Cancelled):
                    S.execute("UPDATE candidates SET capture_status='pending' WHERE key=?",(post['key'],));raise
                except Exception as e:
                    network=any(w in str(e) for w in ['net::','Timeout','closed','ERR_'])
                    if network and attempt==0:
                        self.update(jid,current='연결 오류 · 30초 후 한 번 다시 시도합니다.')
                        if self.stop.wait(30):raise M.Cancelled()
                        continue
                    B.item(jid,'capture',post['key'],'failed',str(e))
                    S.execute("UPDATE candidates SET capture_status='failed',error=? WHERE key=?",(str(e),post['key']))
                    consecutive=consecutive+1 if network else 0;break
            if payload.get('render_each')and S.rows("SELECT status FROM job_items WHERE job_id=? AND stage='capture' AND key=?",(jid,post['key']))[0]['status']=='done':
                self.render(jid,payload,S.settings(),[post['key']])
            self.progress(jid,'capture')
            if consecutive>=3:
                if rested:raise ValueError('연결 오류가 반복됩니다. 저장된 위치부터 나중에 이어하세요.')
                rested=True;consecutive=0;self.update(jid,current='연결 오류 3회 · 5분 쉬고 한 번 재개합니다.')
                if self.stop.wait(300):raise M.Cancelled()

    def render(self,jid,payload,cfg,keys=None):
        self.progress(jid,'render','영상 제작 준비 · 브금 없음')
        units=S.rows("SELECT * FROM job_items WHERE job_id=? AND stage='render' AND key=? AND status='pending'",(jid,keys[0]))if keys else self.pending(jid,'render')
        for unit in units:
            if self.stop.is_set():raise M.Cancelled()
            rows=S.rows('SELECT * FROM posts WHERE id=?',(unit['post_id'] or unit['key'],))
            if not rows:
                rows=S.rows('SELECT p.* FROM posts p JOIN candidates c ON c.post_id=p.id WHERE c.key=?',(unit['key'],))
            if not rows:
                B.item(jid,'render',unit['key'],'failed','수집된 원본이 없어 제작하지 않았습니다.');self.progress(jid,'render');continue
            post=rows[0]
            if post['status']=='deleted':
                B.item(jid,'render',unit['key'],'skipped',post_id=post['id']);self.progress(jid,'render');continue
            if (post['status']=='done' and post['output'] and Path(post['output']).is_file() or post['status']in('rejected','deleted')) and not payload.get('force'):
                B.item(jid,'render',unit['key'],'skipped',post_id=post['id']);self.progress(jid,'render');continue
            B.item(jid,'render',unit['key'],'active',post_id=post['id']);self.progress(jid,'render',post['title'])
            S.execute("UPDATE posts SET status='rendering',error='' WHERE id=?",(post['id'],))
            try:
                post_cfg={**cfg,**json.loads(post.get('edit_overrides')or'{}'),'use_bgm':False}
                path,_=M.make(post,post_cfg,self.stop)
                S.execute("UPDATE posts SET status='done',reviewed=0,output=?,sha1=?,bgm=NULL,seconds=?,error='',updated=? WHERE id=?",
                          (str(path),M.sha(path),M.duration(path),S.now(),post['id']))
                B.item(jid,'render',unit['key'],'done',post_id=post['id'])
            except M.Cancelled:
                S.execute("UPDATE posts SET status='ready' WHERE id=?",(post['id'],));raise
            except Exception as e:
                B.item(jid,'render',unit['key'],'failed',str(e),post['id'])
                S.execute("UPDATE posts SET status='failed',error=?,updated=? WHERE id=?",(str(e),S.now(),post['id']))
                if isinstance(e,M.VoiceError):raise
            self.progress(jid,'render')
        from .jobs import export_ratings
        export_ratings()

    def merge(self,jid,payload,cfg):
        ids=payload.get('ids') or [r['key'] for r in S.rows("SELECT key FROM job_items WHERE job_id=? AND stage='merge'",(jid,))]
        records=[p for pid in ids for p in S.rows('SELECT * FROM posts WHERE id=?',(pid,))]
        from .historic import rewrite
        title=rewrite(str(payload.get('title','')).strip())
        if not title or not records:raise ValueError('합본 제목과 원본을 선택하세요.')
        records.sort(key=lambda p:any(scene[1]!='image' for scene in M.scenes(p['folder'],cfg,comments=0)))
        voice=M.speech(title,cfg,self.stop)
        with tempfile.TemporaryDirectory(prefix='shorts_merge_',dir=S.tempdir()) as temp:
            work=Path(temp);parts=[]
            for i,post in enumerate(records):
                B.item(jid,'merge',post['id'],'active');self.progress(jid,'merge',post['title'])
                comments=2 if i==len(records)-1 and payload.get('last_comment',True) else 0
                for src,kind,q,a in M.scenes(post['folder'],cfg,comments):
                    part=work/f'{len(parts):05}.mp4';M.segment(src,kind,part,title,cfg,self.stop,q,a,payload.get('trims',{}).get(post['id'],(0,0)));parts.append(part)
                B.item(jid,'merge',post['id'],'done');self.progress(jid,'merge')
            if not parts:raise ValueError('합칠 장면이 없습니다.')
            joined=work/'joined.mp4';M.concat(parts,joined,self.stop)
            final=work/'final.mp4';M.audio(joined,final,cfg,voice=voice,music=None,stop=self.stop)
            dest=S.OUTPUT/(M.safe_name(title)+'.mp4');number=2
            while dest.exists():dest=S.OUTPUT/f'{M.safe_name(title)} ({number}).mp4';number+=1
            partial=dest.with_suffix('.partial.mp4');shutil.copy2(final,partial);os.replace(partial,dest)
            S.log('합본 저장: '+dest.name+' · 브금 없음')


def B_key(post):
    from urllib.parse import parse_qs,urlparse
    return parse_qs(urlparse(post['list_url']).query).get('id',[''])[0]+':'+str(post['no'])
