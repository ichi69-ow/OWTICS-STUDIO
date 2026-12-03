"""Persistent oldest-first archive controller; never generates paid speech."""
import json,shutil,threading,time
from urllib.parse import parse_qs
from . import store as S,crawler as C,batch as B
URL='https://gall.dcinside.com/mgallery/board/lists/?id=owgenji&exception_mode=recommend'
class Archive:
 def __init__(self,manager):self.manager=manager;self.stop=threading.Event();self.lock=threading.RLock();self.thread=None
 def read(self):
  path=S.DATA/'archive.json'
  return {'batch_size':100,'batch_start':None,'batch_end':None,'pages_done':0,'render_job_id':None,'enabled':False,'phase':'history','next_page':None,'last_page':None,'job_id':None,'list_id':None,'message':'자동 보관 꺼짐','retry_at':0,**(json.loads(path.read_text(encoding='utf-8'))if path.exists()else{})}
 def write(self,**values):
  with self.lock:
   cfg=self.read();cfg.update(values);S.atomic_json(S.DATA/'archive.json',cfg);return cfg
 def configure(self,enabled,next_batch=False):
  cfg=self.read()
  if next_batch and cfg.get('enabled')and cfg.get('pages_done',0)<100:raise ValueError('현재 100페이지 묶음을 먼저 완료하거나 멈춰주세요.')
  if enabled and (next_batch or cfg.get('batch_start')is None or cfg.get('pages_done',0)>=100):
   start=cfg.get('next_page')or cfg.get('last_page')
   self.write(batch_start=start,batch_end=max(1,start-99)if start else None,pages_done=0,batch_size=100)
  self.write(enabled=bool(enabled),retry_at=0,message='자동 보관 준비'if enabled else'자동 보관 멈춤')
  if not enabled:
   cfg=self.read();jid=cfg.get('job_id')or cfg.get('list_id')
   if jid:self.manager.halt(jid=jid,all_jobs=False)
  self.start();return self.read()
 def start(self):
  if self.thread and self.thread.is_alive():return
  self.stop.clear();self.thread=threading.Thread(target=self.loop,daemon=True);self.thread.start()
 def discover(self):
  with C.Browser()as page:
   response=page.goto(URL,wait_until='domcontentloaded');C.guard(page,response)
   href=page.locator('.bottom_paging_box a.page_end').first.get_attribute('href')if page.locator('.bottom_paging_box a.page_end').count()else None
   if not href:raise ValueError('마지막 페이지를 확인하지 못했습니다. 임의의 페이지에서 시작하지 않습니다.')
   return int(parse_qs(__import__('urllib.parse',fromlist=['urlparse']).urlparse(href).query)['page'][0])
 def wait_job(self,jid):
  while not self.stop.wait(1):
   r=S.rows('SELECT * FROM jobs WHERE id=?',(jid,))
   if not r:raise ValueError('자동 보관 작업 기록이 없습니다.')
   if r[0]['status']not in('running','queued','preparing'):return r[0]
  raise InterruptedError()
 def tick(self):
  cfg=self.read()
  if not cfg['enabled']or time.time()<cfg.get('retry_at',0)or self.manager.busy():return
  if shutil.disk_usage(S.SOURCE).free<2*1024**3:raise ValueError('남은 저장 공간이 2GB 미만이라 보관을 멈췄습니다.')
  if cfg.get('render_job_id'):
   render=S.rows('SELECT * FROM jobs WHERE id=?',(cfg['render_job_id'],))[0]
   if render['status']in('paused','interrupted'):self.manager.start(None,None,render['id']);return
   if render['status']in('done','failed'):self.write(render_job_id=None)
   return
  if cfg.get('job_id'):
   job=S.rows('SELECT * FROM jobs WHERE id=?',(cfg['job_id'],))[0]
   if job['status']in('paused','interrupted'):self.manager.start(None,None,job['id']);job=self.wait_job(job['id'])
   if job['status']=='failed' and any(x in job['error']for x in ['접근','403','429']):raise C.Blocked(job['error'])
   if job['status']=='failed'and S.rows("SELECT COUNT(*) n FROM job_items WHERE job_id=? AND status='pending'",(job['id'],))[0]['n']:
    self.write(enabled=False,message='남은 항목이 있는 제작 오류입니다. 상황판에서 오류를 해결한 뒤 이어하세요.');return
   if job['status']not in('done','failed'):return
   if job['kind']=='capture'and not json.loads(job['payload']).get('auto_render'):
    ids=[r['post_id']for r in S.rows("SELECT post_id FROM job_items WHERE job_id=? AND stage='capture' AND post_id IS NOT NULL",(job['id'],))]
    if ids:
     render=self.manager.start('render',{'ids':ids});self.write(render_job_id=render)
    with S.db()as db:
     payload=json.loads(job['payload']);payload['auto_render']=True;db.execute('UPDATE jobs SET payload=? WHERE id=?',(json.dumps(payload),job['id']))
    return
   page=cfg['next_page'];next_page=page-1 if cfg['phase']=='history'else page+1
   done=cfg.get('pages_done',0)+1
   if done>=100 or page<=int(cfg.get('batch_end')or 1):
    self.write(enabled=False,next_page=next_page,job_id=None,list_id=None,pages_done=done,message=f'{done}페이지 묶음 완료 · 검수 후 다음 100페이지를 시작하세요.');return
   self.write(pages_done=done)
   if cfg['phase']=='history'and next_page<1:self.write(phase='latest',next_page=1,job_id=None,list_id=None,retry_at=time.time()+900,message='과거 목록 완료 · 새 념글 대기');return
   if cfg['phase']=='latest'and cfg.get('overlap'):
    self.write(next_page=1,job_id=None,list_id=None,retry_at=time.time()+900,message='새 념글 확인 완료 · 15분 후 확인');return
   self.write(next_page=next_page,job_id=None,list_id=None,message=f'{page}페이지 처리 완료 · 실패 항목은 상황판에 기록')
   return
  if cfg['next_page']is None:
   last=self.discover();cfg=self.write(next_page=last,last_page=last,batch_start=last,batch_end=max(1,last-99),pages_done=0,message=f'가장 오래된 {last}페이지부터 보관')
  page=cfg['next_page']
  if not cfg.get('list_id'):
   jid=self.manager.start('list',{'url':URL,'pages':str(page)});self.write(list_id=jid,message=f'{page}페이지 목록 확인')
   job=self.wait_job(jid)
  else:
   jid=cfg['list_id'];job=S.rows('SELECT * FROM jobs WHERE id=?',(jid,))[0]
   if job['status']in('paused','interrupted','failed'):self.manager.start(None,None,jid);job=self.wait_job(jid)
  if job['status']!='done':
   message=job.get('error')or'목록 확인 중단'
   if any(x in message for x in ['접근','403','429']):raise C.Blocked(message)
   raise ValueError(message)
  if not self.read()['enabled']:return
  rows=B.listing('candidates',{'job_id':jid,'limit':200})['items']
  overlap=any(r['post_id']for r in rows)
  if not rows:
   self.write(job_id=jid,overlap=True,message=f'{page}페이지 비어 있음');return
  # Use the job snapshot directly; do not change the user's selection checkboxes.
  posts=[dict(no=r['no'],title=r['title'],url=r['url'],list_url=r['list_url'],page=page,rec=r['rec'],type=r['type'])for r in rows]
  capture=self.manager.start('capture',{'posts':posts,'minutes':len(posts)*45/60,'auto_render':True,'render_each':True})
  self.write(job_id=capture,overlap=overlap,message=f'{page}페이지 원본 저장 즉시 숏츠 제작 · 오래된 글부터 · 100페이지 묶음')
 def loop(self):
  while not self.stop.is_set():
   try:self.tick()
   except InterruptedError:return
   except C.Blocked as e:self.write(enabled=False,message=str(e));S.log('자동 보관 멈춤: '+str(e))
   except Exception as e:self.write(retry_at=time.time()+300,message='5분 후 재시도: '+str(e));S.log('자동 보관: '+str(e))
   self.stop.wait(3)
