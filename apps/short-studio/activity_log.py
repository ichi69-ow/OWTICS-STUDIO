"""Local workflow audit. No credentials, source paths or network telemetry."""
import json,time
from store import db,get_clip
LABELS={'menu_edit':'편집 저장 · MP4 제작 요청','edit':'문장형 편집 저장','caption_rework':'자막 생성 요청','trash':'클립 휴지통 이동','restore':'클립 복구','approve':'검수 완료','export':'MP4 내보내기','local_copy':'로컬 편집본 생성'}

def init():
 with db()as c:
  c.execute('CREATE TABLE IF NOT EXISTS action_log(id INTEGER PRIMARY KEY,at REAL,session TEXT,clip INTEGER,action TEXT,detail TEXT)')
  c.execute('CREATE TABLE IF NOT EXISTS edit_snapshots(id INTEGER PRIMARY KEY,at REAL,clip INTEGER,rev INTEGER,before_json TEXT,after_json TEXT)')

def record(action,clip=None,detail=None,session='server'):
 with db()as c:
  c.execute('INSERT INTO action_log(at,session,clip,action,detail)VALUES(?,?,?,?,?)',(time.time(),str(session)[:80],clip,str(action)[:80],json.dumps(detail or{},ensure_ascii=False)))
  c.execute('DELETE FROM action_log WHERE id<=(SELECT MAX(id)-100000 FROM action_log)')

def snapshot(cid):
 if not cid:return None
 with db()as c:r=get_clip(c,int(cid))
 return {k:r[k]for k in ['id','rev','start','end','title','edit_data','state','trashed','approved_rev','rendered']}

def before(path,data):
 if path.rsplit('/',1)[-1]not in LABELS:return None
 try:return snapshot(data.get('id'))
 except (ValueError,TypeError):return None

def after(path,data,result,old):
 route=path.rsplit('/',1)[-1]
 if route not in LABELS:return
 cid=data.get('id');detail={'result_id':result.get('id')}
 if route in ('menu_edit','edit'):
  new=snapshot(cid)
  with db()as c:c.execute('INSERT INTO edit_snapshots(at,clip,rev,before_json,after_json)VALUES(?,?,?,?,?)',(time.time(),cid,new['rev'],json.dumps(old,ensure_ascii=False),json.dumps(new,ensure_ascii=False)))
  detail.update(revision=new['rev'],range_seconds=round(new['end']-new['start'],2))
 if route=='caption_rework':detail.update(front=data.get('front',0),back=data.get('back',0))
 record(LABELS[route],cid,detail)

def ui_batch(data):
 rows=data.get('events',[])
 if not isinstance(rows,list)or len(rows)>60:raise ValueError('작업 기록 묶음을 확인하세요.')
 for item in rows:
  detail={k:v for k,v in item.get('detail',{}).items()if k in ('target','field','value','length','duration_ms','error','from','to')and isinstance(v,(str,int,float,bool,type(None)))}
  detail={k:(v[:250]if isinstance(v,str)else v)for k,v in detail.items()}
  record(str(item.get('action','UI'))[:40],item.get('clip'),detail,data.get('session','browser'))
 return {'count':len(rows)}

def history(cid=None):
 with db()as c:
  rows=c.execute('SELECT id,at,clip,action,detail FROM action_log '+('WHERE clip=? 'if cid else'')+'ORDER BY id DESC LIMIT 100',(cid,)if cid else()).fetchall()
 return [{**dict(r),'detail':json.loads(r['detail'])}for r in rows]
