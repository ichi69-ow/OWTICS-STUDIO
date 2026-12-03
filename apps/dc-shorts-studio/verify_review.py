import json,tempfile,threading
from pathlib import Path
from unittest.mock import patch
from studio import store as S,batch as B,media as M,crawler as C,edits as E
from studio.archive import Archive,URL
from studio.historic import rewrite
from studio.worker import Manager
qa=S.ROOT/'_qa/review';qa.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory(dir=qa)as t:
 S.DATA=Path(t)/'data';S.SOURCE=Path(t)/'sources';S.OUTPUT=Path(t)/'output';S.init()
 class FakeManager:
  def busy(self):return False
  def start(self,kind,payload):
   jid=S.execute('INSERT INTO jobs(kind,payload,status,created,updated)VALUES(?,?,?,?,?)',(kind,json.dumps(payload),'done',S.now(),S.now()))
   if kind=='list':B.save_page(jid,int(payload['pages']),[dict(no=str(int(payload['pages'])*100),title='오늘자 경기',url=URL+'&no=1',list_url=URL)])
   if kind=='capture':assert payload['auto_render']and payload['render_each']
   return jid
 a=Archive(FakeManager());a.write(enabled=True);a.discover=lambda:1189;a.wait_job=lambda jid:S.rows('SELECT * FROM jobs WHERE id=?',(jid,))[0]
 for _ in range(200):a.tick()
 state=a.read();assert not state['enabled']and state['pages_done']==100 and state['next_page']==1089,state
 visited=[int(json.loads(j['payload'])['pages'])for j in S.rows("SELECT payload FROM jobs WHERE kind='list'ORDER BY id")];assert visited==list(range(1189,1089,-1))
 a.configure(True,next_batch=True);assert a.read()['batch_start']==1089 and a.read()['batch_end']==990
 a.write(enabled=False);a.stop.set()
 # Numeric oldest-first captures and immediate rendering, before the next download.
 m=Manager();events=[]
 posts=[dict(no=str(no),title=f'오늘자 경기 {no}',url=URL+'&no='+str(no),list_url=URL,page=1189)for no in [10,2,9]]
 def capture(post,stop):
  events.append(('capture',post['no']));folder=S.SOURCE/post['no'];folder.mkdir();S.atomic_json(folder/'post.json',dict(no=post['no'],title=post['title'],url=post['url']));return S.add_post(folder)
 def make(post,cfg,stop):
  events.append(('render',post['source_no']));dest=S.OUTPUT/(post['source_no']+'.mp4');dest.write_bytes(b'test');return dest,None
 with patch.object(C,'capture',capture),patch.object(M,'make',make),patch.object(M,'duration',return_value=10):
  jid=m.start('capture',{'posts':posts,'minutes':0,'auto_render':True,'render_each':True});thread=m.thread
  if thread:thread.join(10)
  assert S.rows('SELECT status FROM jobs WHERE id=?',(jid,))[0]['status']=='done'
 assert events==[('capture','2'),('render','2'),('capture','9'),('render','9'),('capture','10'),('render','10')],events
 p=S.rows("SELECT * FROM posts WHERE source_no='2'")[0]
 text=E.template(p,S.settings()).replace('이미지: 4초','이미지: 3초').replace('오늘자','옛날')
 E.save(p['id'],text,'나중에 리액션 중심으로 구성');p=S.rows('SELECT * FROM posts WHERE id=?',(p['id'],))[0]
 assert json.loads(p['edit_overrides'])['image_seconds']==3 and p['source_title']=='오늘자 경기 2'
 assert E.parse('제목: 그시절 경기\n댓글: 2개')[1]['comments']==2
 try:E.parse('댓글: 3개');raise AssertionError('invalid comments')
 except ValueError:pass
 S.execute("UPDATE posts SET kept=1,topic='방벽' WHERE id=?",(p['id'],));S.execute('INSERT INTO post_tags(post_id,tag)VALUES(?,?)',(p['id'],'라인'))
 assert B.listing('posts',{'kept':'1','topic':'방벽','tags':'라인'})['total']==1
 assert B.listing('posts',{'kept':'1','tags':'라'})['total']==0
 assert rewrite('오늘자 최근 패치 근황')=='그시절 당시 패치 근황'
 assert rewrite('요즘은 지금도 재미있음')=='그시절에는 그때도 재미있음'
 assert rewrite('최근접 판정')=='최근접 판정'
 print(json.dumps({'exact_100_pages_descending':'PASS','batch_stops':'PASS','next_batch':'PASS','numeric_oldest_first':'PASS','capture_render_interleaved':'PASS','per_video_edit_and_history':'PASS','keep_topic_exact_tags':'PASS','historical_wording':'PASS'}))
