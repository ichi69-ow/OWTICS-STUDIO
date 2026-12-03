"""Draft-only speech recognition requests; never render or upload here."""
import json,math
from pathlib import Path
from store import db,get_clip,config
from monitor import working

def init():
 with db()as c:
  c.execute("CREATE TABLE IF NOT EXISTS caption_jobs(id INTEGER PRIMARY KEY,clip INTEGER,rev INTEGER,a REAL,b REAL,spans TEXT,mode TEXT,state TEXT,result TEXT DEFAULT '[]',error TEXT DEFAULT '')")
  c.execute("UPDATE caption_jobs SET state='waiting' WHERE state='processing'")

def request(data):
 with db()as c:
  row=get_clip(c,int(data['id']));rev=int(data['rev'])
  if row['rev']!=rev:raise ValueError('클립이 변경됐습니다. 다시 선택하세요.')
  if row['trashed']or not Path(row['path']).is_file():raise ValueError('원본 영상이 있는 작업 클립을 선택하세요.')
  front=float(data.get('front',0));back=float(data.get('back',0))
  if not all(math.isfinite(x)and -300<=x<=300 for x in (front,back)):raise ValueError('앞뒤 구간은 -300~300초로 입력하세요.')
  a=max(0,row['start']+front);b=min(row['duration'],row['end']-back)
  if b-a<1:raise ValueError('작업 구간은 1초 이상이어야 합니다.')
  from extend_captions import added_ranges
  spans=added_ranges(a,b,row['start'],row['end']);mode='extension'if spans else 'full'
  if not spans:spans=[(a,b)]
  active=c.execute("SELECT id FROM caption_jobs WHERE clip=? AND state IN ('waiting','processing')",(row['id'],)).fetchone()
  if active:raise ValueError('이 클립의 자막 작업이 진행 중입니다.')
  job=c.execute("INSERT INTO caption_jobs(clip,rev,a,b,spans,mode,state)VALUES(?,?,?,?,?,?,'waiting')",(row['id'],rev,a,b,json.dumps(spans),mode)).lastrowid
 return {'id':job}

def result(job):
 with db()as c:
  row=c.execute('SELECT * FROM caption_jobs WHERE id=?',(int(job),)).fetchone()
  if not row:raise ValueError('자막 작업을 찾을 수 없습니다.')
  out=dict(row);out['result']=json.loads(out['result']);out['spans']=json.loads(out['spans']);return out

def completed_ranges(cid,rev,job):
 if not job:return []
 r=result(job)
 return r['spans']if r['clip']==cid and r['rev']==rev and r['state']=='done'else []

def process():
 with db()as c:
  if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='caption_jobs'").fetchone():return False
  row=c.execute("SELECT * FROM caption_jobs WHERE state='waiting' ORDER BY id LIMIT 1").fetchone()
  if not row:return False
  job=dict(row);c.execute("UPDATE caption_jobs SET state='processing' WHERE id=?",(job['id'],))
 try:
  import media
  with db()as c:clip=get_clip(c,job['clip'])
  if clip['rev']!=job['rev']or clip['trashed']:raise ValueError('클립이 변경돼 자막 작업을 취소했습니다.')
  with working('자막',job['id'],'추가 구간 자막 재작업'if job['mode']=='extension'else'현재 구간 자막 재작업'):
   count=sum(s['codec_type']=='audio'for s in media.probe(clip['path'])['streams'])
   if not count:raise ValueError('원본에 음성 트랙이 없습니다.')
   track=media.voice_track(media.probe(clip['path'])['streams']);spans=json.loads(job['spans'])
   subs=media.transcribe(Path(clip['path']),track,[(a,b,{'자막 재작업'})for a,b in spans]);checked=[]
   for sub in subs:
    for a,b in spans:
     lo=max(a,sub['start']);hi=min(b,sub['end'])
     if hi>lo and str(sub['text']).strip():checked.append({'start':lo,'end':hi,'text':sub['text']})
  with db()as c:c.execute("UPDATE caption_jobs SET state='done',result=? WHERE id=?",(json.dumps(checked,ensure_ascii=False),job['id']))
 except Exception as e:
  with db()as c:c.execute("UPDATE caption_jobs SET state='error',error=? WHERE id=?",(str(e),job['id']))
 return True
