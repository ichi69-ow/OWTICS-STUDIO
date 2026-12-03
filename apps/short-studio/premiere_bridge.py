"""Revision-bound Premiere export -> verified local master -> reviewed upload queue."""
import hashlib,json,math,os,re,shutil,threading,time,uuid
from pathlib import Path
from fractions import Fraction
from store import DATA,db,get_clip,clip_file,config

_lock=threading.Lock()
class Pending(Exception):pass
def init():
 with db()as c:
  c.execute('''CREATE TABLE IF NOT EXISTS premiere_jobs(
   id TEXT PRIMARY KEY,request_id TEXT UNIQUE,request_hash TEXT,clip INTEGER,base_rev INTEGER,
   sequence_id TEXT,project_id TEXT,title TEXT,expected REAL,output TEXT,state TEXT,
   finish_requested INTEGER DEFAULT 0,created REAL,updated REAL,note TEXT DEFAULT '',
   observed_size INTEGER DEFAULT 0,observed_mtime INTEGER DEFAULT 0,stable_at REAL DEFAULT 0,
   result_rev INTEGER,sha256 TEXT DEFAULT '')''')
  c.execute("UPDATE premiere_jobs SET state='rendering' WHERE state='checking'")
def _cid(value):
 if type(value)is not int or value<=0:raise ValueError('클립 번호를 확인하세요.')
 return value
def _eligible(c,cid,rev):
 row=get_clip(c,cid)
 if row['rev']!=rev:raise ValueError('클립 버전이 바뀌었습니다. 새 상태로 다시 검수하세요.')
 if row['trashed']or row['state']in('sent','uploading','uncertain')or row['session']:raise ValueError('휴지통 또는 전송 시작된 클립입니다. 로컬 편집본을 만들어 연결하세요.')
 return row
def _job(c,jid):
 if not isinstance(jid,str)or not re.fullmatch('[a-f0-9]{32}',jid):raise ValueError('작업 번호를 확인하세요.')
 row=c.execute('SELECT * FROM premiere_jobs WHERE id=?',(jid,)).fetchone()
 if not row:raise ValueError('출력 작업을 찾을 수 없습니다.')
 return dict(row)
def state(jid):
 with db()as c:
  job=_job(c,jid);row=get_clip(c,job['clip'])
  job['upload_state']=row['state']if row['rev']==job['result_rev']else None
  job['youtube']=row['youtube']if row['rev']==job['result_rev']else ''
  job['delivery_note']=row['note']if row['rev']==job['result_rev']else ''
  job['delivery_mode']=config()['publish_mode']
 return {k:v for k,v in job.items()if k not in ('request_id','request_hash','observed_size','observed_mtime','stable_at')}
def candidates():
 from store import snapshot
 s=snapshot()
 return {'version':1,'mode':s['mode'],'clips':[{k:r[k]for k in ('id','rev','title','state','kept','demo')}for r in s['clips']if not r['trashed']and not r['has_session']and r['state']not in('sent','uploading','uncertain')],
         'policy':s['upload_policy']}
def media(cid):
 with db()as c:row=get_clip(c,_cid(cid))
 if row['trashed']:raise ValueError('휴지통 클립은 복구 후 사용하세요.')
 path=clip_file(cid,row['rendered'])
 if row['rendered']!=row['rev']or not path.is_file():raise ValueError('현재 편집본 MP4가 완성된 뒤 가져오세요.')
 return {'id':cid,'rev':row['rev'],'title':row['title'],'path':str(path.resolve()),'captions_baked':True}
def create(req):
 cid=_cid(req.get('clip'));rev=_cid(req.get('rev'))
 if req.get('reviewed')is not True:raise ValueError('현재 시퀀스의 최종 검수를 확인하세요.')
 title=str(req.get('title','')).strip()
 if not title or len(title)>100:raise ValueError('업로드 제목은 1~100자로 입력하세요.')
 duration=float(req.get('duration',0))
 if not math.isfinite(duration)or not 1<=duration<=180:raise ValueError('이 출력은 1~180초 세로 숏츠용입니다.')
 sequence=str(req.get('sequence_id',''));project=str(req.get('project_id',''));nonce=str(req.get('request_id',''))
 if not sequence or not project or not re.fullmatch('[A-Za-z0-9_.:-]{8,100}',nonce):raise ValueError('프리미어 시퀀스와 요청 번호를 확인하세요.')
 identity=json.dumps([cid,rev,title,duration,sequence,project],ensure_ascii=False);digest=hashlib.sha256(identity.encode()).hexdigest()
 with db()as c:
  c.execute('BEGIN IMMEDIATE');old=c.execute('SELECT * FROM premiere_jobs WHERE request_id=?',(nonce,)).fetchone()
  if old:
   if old['request_hash']!=digest:raise ValueError('같은 요청 번호의 내용이 다릅니다.')
   return {k:old[k]for k in ('id','output','state','clip','base_rev')}
  _eligible(c,cid,rev)
  if c.execute("SELECT 1 FROM premiere_jobs WHERE clip=? AND state IN('rendering','checking')",(cid,)).fetchone():raise ValueError('이 클립의 프리미어 출력이 진행 중입니다. 작업 상태를 확인하거나 취소하세요.')
  jid=uuid.uuid4().hex;folder=DATA/'premiere_exports'/jid;folder.mkdir(parents=True,exist_ok=False);output=folder/'render.mp4';now=time.time()
  c.execute('''INSERT INTO premiere_jobs(id,request_id,request_hash,clip,base_rev,sequence_id,project_id,title,expected,output,state,created,updated)
   VALUES(?,?,?,?,?,?,?,?,?,?,'rendering',?,?)''',(jid,nonce,digest,cid,rev,sequence,project,title,duration,str(output.resolve()),now,now))
 from activity_log import record
 record('프리미어 최종검수 · 출력 승인',cid,{'job':jid,'base_rev':rev})
 return {'id':jid,'output':str(output.resolve()),'state':'rendering','clip':cid,'base_rev':rev}
def finish(req):
 with db()as c:
  c.execute('BEGIN IMMEDIATE');job=_job(c,req.get('id'))
  if (req.get('sequence_id'),req.get('project_id'))!=(job['sequence_id'],job['project_id']):raise ValueError('검수한 시퀀스와 출력 시퀀스가 다릅니다.')
  if job['state']in('rendering','checking'):c.execute("UPDATE premiere_jobs SET finish_requested=1,updated=?,note='출력 파일 확인 대기' WHERE id=?",(time.time(),job['id']))
 return state(job['id'])
def cancel(jid):
 with db()as c:
  c.execute('BEGIN IMMEDIATE');job=_job(c,jid)
  if job['state']in('ready','local_only'):
   row=get_clip(c,job['clip'])
   if row['state']in('uploading','sent','uncertain')or row['session']:raise ValueError('이미 전송을 시작한 작업입니다. 유튜브 결과를 확인하세요.')
   if row['rev']==job['result_rev']:c.execute('UPDATE clips SET hold=1,approved_rev=0 WHERE id=?',(job['clip'],))
  c.execute("UPDATE premiere_jobs SET state='cancelled',updated=?,note='사용자가 취소 · 출력 파일 보존' WHERE id=?",(time.time(),jid))
 return state(jid)
def _file(job):
 expected=(DATA/'premiere_exports'/job['id']/'render.mp4').resolve()
 if Path(job['output']).resolve()!=expected or not expected.is_relative_to((DATA/'premiere_exports').resolve()):raise ValueError('출력 경로가 일치하지 않습니다.')
 return expected
def _validate(path,expected):
 from media import probe,run
 from premiere_markers import exclusive
 try:
  with exclusive(path):pass
 except OSError as e:raise Pending('프리미어에서 파일 기록 중')from e
 info=probe(path);video=next((s for s in info['streams']if s['codec_type']=='video'),None);audio=any(s['codec_type']=='audio'for s in info['streams'])
 if not video or not audio:raise ValueError('영상과 소리가 있는 MP4가 필요합니다.')
 width,height=int(video['width']),int(video['height'])
 if height<=width or abs(width/height-9/16)>.04:raise ValueError('9:16 세로 출력 프리셋을 선택하세요.')
 duration=float(info['format']['duration']);rate=float(Fraction(video.get('avg_frame_rate','30/1')))
 if abs(duration-expected)>max(.2,2/max(1,rate)):raise ValueError('전체 시퀀스 길이와 출력 파일 길이가 다릅니다. In/Out 대신 전체 시퀀스를 출력하세요.')
 run([shutil.which('ffmpeg')or'ffmpeg','-nostdin','-v','error','-i',str(path),'-map','0:v:0','-map','0:a:0','-f','null','-'])
 return duration
def _complete(job,path):
 from premiere_markers import exclusive
 from monitor import clip_busy
 if clip_busy(job['clip']):raise Pending('이 클립의 기존 작업 완료 대기')
 duration=_validate(path,job['expected']);before=path.stat();target=None;temporary=None;created_target=False
 try:
  with db()as c:
   c.execute('BEGIN IMMEDIATE');current=_job(c,job['id'])
   if current['state']not in('rendering','checking')or not current['finish_requested']:return
   row=_eligible(c,job['clip'],job['base_rev']);rev=row['rev']+1;target=clip_file(row['id'],rev);target.parent.mkdir(parents=True,exist_ok=True)
   if target.exists():raise ValueError('같은 버전 파일이 이미 있어 덮어쓰지 않았습니다.')
   temporary=target.with_suffix('.'+job['id']+'.partial');digest=hashlib.sha256();size=0
   with exclusive(path)as source,temporary.open('xb')as out:
    if (os.fstat(source.fileno()).st_size,os.fstat(source.fileno()).st_mtime_ns)!=(before.st_size,before.st_mtime_ns):raise Pending('파일이 변경돼 확인을 다시 기다립니다.')
    while chunk:=source.read(1024*1024):out.write(chunk);digest.update(chunk);size+=len(chunk)
    out.flush();os.fsync(out.fileno())
   os.replace(temporary,target);created_target=True;meta=json.loads(row['edit_data']or'{}')
   meta['premiere_master']={'job':job['id'],'sha256':digest.hexdigest(),'bytes':size,'duration':duration,'sequence_id':job['sequence_id'],'project_id':job['project_id']}
   local=config()['publish_mode']not in('private','scheduled');now=time.time()
   c.execute("UPDATE clips SET rev=?,rendered=?,title=?,state='queue',approved_rev=?,hold=?,ready_at=?,slot='',session='',retry_at=0,attempts=0,note='프리미어 최종본 · 검수 완료',edit_data=? WHERE id=?",(rev,rev,job['title'],rev,int(local),now,json.dumps(meta,ensure_ascii=False),row['id']))
   c.execute('UPDATE premiere_jobs SET state=?,result_rev=?,sha256=?,note=?,updated=? WHERE id=?',('local_only'if local else'ready',rev,digest.hexdigest(),'MP4 저장 완료 · 로컬 모드로 업로드 보류'if local else'검수된 프리미어 최종본 · 비공개 업로드 순서 대기',now,job['id']))
 except BaseException:
  if temporary and temporary.exists():temporary.unlink()
  if created_target and target and target.exists():
   # Only the file created by this transaction may be rolled back.
   with db()as c:committed=c.execute('SELECT result_rev FROM premiere_jobs WHERE id=?',(job['id'],)).fetchone()
   if not committed or committed['result_rev']!=job['base_rev']+1:
    if target==clip_file(job['clip'],job['base_rev']+1)and target.is_relative_to(DATA):target.unlink()
  raise
 from activity_log import record
 record('프리미어 최종본 확인 · 업로드 대기열 등록',job['clip'],{'job':job['id'],'revision':rev,'sha256':digest.hexdigest(),'local_only':local})
def resume_limited():
 from review_flow import can_upload
 if not can_upload():return
 with db()as c:
  c.execute("""UPDATE clips SET state='queue',retry_at=0,note='업로드 한도 대기 종료 · 검수 최종본 전송 재개'
   WHERE state='blocked' AND note LIKE 'YouTube 업로드 한도%' AND trashed=0 AND hold=0 AND approved_rev=rev
   AND EXISTS(SELECT 1 FROM premiere_jobs j WHERE j.clip=clips.id AND j.result_rev=clips.rev AND j.state='ready')""")
def process():
 if not _lock.acquire(False):return False
 try:
  resume_limited()
  with db()as c:row=c.execute("SELECT * FROM premiere_jobs WHERE state IN('rendering','checking') AND finish_requested=1 ORDER BY created LIMIT 1").fetchone()
  if not row:return False
  job=dict(row);path=_file(job)
  if not path.is_file():return False
  stat=path.stat()
  if (stat.st_size,stat.st_mtime_ns)!=(job['observed_size'],job['observed_mtime']):
   with db()as c:c.execute('UPDATE premiere_jobs SET observed_size=?,observed_mtime=?,stable_at=? WHERE id=?',(stat.st_size,stat.st_mtime_ns,time.time(),job['id']))
   return False
  if time.time()-job['stable_at']<2:return False
  try:_complete(job,path)
  except Pending:return False
  except (ValueError,OSError,RuntimeError)as e:
   with db()as c:c.execute("UPDATE premiere_jobs SET state='error',note=?,updated=? WHERE id=?",(str(e)[:1500],time.time(),job['id']))
  return True
 finally:_lock.release()
def verify_upload(clip):
 master=json.loads(clip.get('edit_data')or'{}').get('premiere_master')
 if not master:return
 path=clip_file(clip['id'],clip['rev'])
 if not path.is_file()or path.stat().st_size!=master['bytes']:raise ValueError('검수 후 프리미어 최종본 파일이 변경됐습니다. 다시 검수하세요.')
 digest=hashlib.sha256()
 with path.open('rb')as f:
  while chunk:=f.read(1024*1024):digest.update(chunk)
 if digest.hexdigest()!=master['sha256']:raise ValueError('검수한 MP4와 현재 파일이 다릅니다. 업로드를 보류했습니다.')
