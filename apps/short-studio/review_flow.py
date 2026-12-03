"""Review-gated delivery and recoverable clip trash."""
import os,time
from pathlib import Path
from store import DATA,db,get_clip,clip_file,config

def policy():
 cfg=config();now=time.time()
 with db()as c:
  values=dict(c.execute("SELECT key,val FROM status WHERE key LIKE 'youtube_%'"))
  sent=c.execute('SELECT COUNT(*) FROM delivery_log WHERE at>?',(now-86400,)).fetchone()[0]
  latest=c.execute('SELECT COALESCE(MAX(at),0) FROM delivery_log').fetchone()[0]
 return {'until':float(values.get('youtube_pause_until',0)),'reason':values.get('youtube_pause_reason',''),'sent24':sent,'daily_max':int(cfg.get('upload_daily_max',5)),'interval_minutes':float(cfg.get('upload_interval_minutes',30)),'next_at':latest+float(cfg.get('upload_interval_minutes',30))*60}

def can_upload():
 p=policy();return p['until']<=time.time()and p['sent24']<p['daily_max']and p['next_at']<=time.time()

def pause_limit():
 with db()as c:
  c.execute('INSERT OR REPLACE INTO status(key,val)VALUES(?,?)',('youtube_pause_until',str(time.time()+86400)))
  c.execute('INSERT OR REPLACE INTO status(key,val)VALUES(?,?)',('youtube_pause_reason','YouTube 업로드 한도 · 편집과 MP4 저장은 계속 가능'))

def sent(cid,video):
 with db()as c:c.execute('INSERT OR IGNORE INTO delivery_log(clip,video,at)VALUES(?,?,?)',(cid,video,time.time()))

def approve(cid):
 with db()as c:
  c.execute('BEGIN IMMEDIATE');row=get_clip(c,int(cid))
  if row['trashed']:raise ValueError('휴지통 클립은 먼저 복구하세요.')
  if row['state']in('sent','uploading','uncertain')or row['session']:raise ValueError('이미 전송을 시작한 영상입니다. 기존 결과를 확인하세요.')
  if row['rendered']!=row['rev']or not clip_file(cid,row['rev']).is_file():raise ValueError('현재 편집본의 MP4 제작이 끝난 뒤 검수 완료하세요.')
  c.execute("UPDATE clips SET approved_rev=rev,hold=0,state='queue',note='검수 완료 · 순서대로 전송 대기' WHERE id=?",(cid,))
 return policy()

def move_file(source,dest):
 # A cancelled browser range request may briefly retain a Windows file handle.
 for attempt in range(12):
  try:os.replace(source,dest);return
  except PermissionError:
   if attempt==11:raise ValueError('영상 파일이 다른 프로그램에서 사용 중입니다. 재생을 닫고 다시 시도하세요.')
   time.sleep(.1)

def trash(cid):
 from monitor import clip_busy
 if clip_busy(cid):raise ValueError('이 클립의 제작·전송이 끝난 뒤 휴지통으로 옮기세요.')
 with db()as c:
  c.execute('BEGIN IMMEDIATE');row=get_clip(c,int(cid))
  if row['trashed']:return
  if row['state']=='uploading':raise ValueError('전송 중인 클립은 완료 후 옮기세요.')
  folder=DATA/'trash'/f'{cid}_{time.time_ns()}';folder.mkdir(parents=True,exist_ok=True);moved=[]
  try:
   for root in[DATA/'clips',DATA/'exports']:
    for file in root.glob(f'{int(cid)}-v*.mp4'):
     dest=folder/(root.name+'_'+file.name);move_file(file,dest);moved.append((file,dest));c.execute('INSERT INTO trash_files(clip,path,stored)VALUES(?,?,?)',(cid,str(file),str(dest)))
   c.execute('UPDATE clips SET trashed=1,approved_rev=0,hold=1 WHERE id=?',(cid,))
   if not c.execute('SELECT 1 FROM clips WHERE source=? AND trashed=0',(row['source'],)).fetchone():c.execute('UPDATE sources SET trashed=1 WHERE id=?',(row['source'],))
  except BaseException:
   for file,dest in reversed(moved):os.replace(dest,file)
   raise

def restore(cid):
 with db()as c:
  c.execute('BEGIN IMMEDIATE');row=get_clip(c,int(cid));moves=[]
  if not row['trashed']:return
  try:
   for entry in c.execute('SELECT path,stored FROM trash_files WHERE clip=?',(cid,)).fetchall():
    dest,stored=Path(entry['path']),Path(entry['stored'])
    if not stored.resolve().is_relative_to((DATA/'trash').resolve())or not dest.resolve().is_relative_to(DATA.resolve()):raise ValueError('복구 경로를 확인하세요.')
    if not stored.exists():raise ValueError('휴지통 파일을 찾을 수 없습니다.')
    if dest.exists():raise ValueError('원래 위치에 같은 파일이 있습니다.')
    dest.parent.mkdir(parents=True,exist_ok=True);move_file(stored,dest);moves.append((dest,stored))
   c.execute('UPDATE clips SET trashed=0,approved_rev=0,hold=1 WHERE id=?',(cid,));c.execute('DELETE FROM trash_files WHERE clip=?',(cid,));c.execute('UPDATE sources SET trashed=0 WHERE id=?',(row['source'],))
  except BaseException:
   for dest,stored in reversed(moves):os.replace(dest,stored)
   raise
