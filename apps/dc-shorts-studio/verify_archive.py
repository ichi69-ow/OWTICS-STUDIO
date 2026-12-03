import json,tempfile
from pathlib import Path
from unittest.mock import patch
from studio import store as S,batch as B,crawler as C
from studio.archive import Archive,URL
qa=S.ROOT/'_qa/archive';qa.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory(dir=qa)as t:
 S.DATA=Path(t)/'data';S.SOURCE=Path(t)/'sources';S.OUTPUT=Path(t)/'output';S.init()
 class Manager:
  def busy(self):return False
  def start(self,kind,payload):
   jid=S.execute('INSERT INTO jobs(kind,payload,status,created,updated)VALUES(?,?,?,?,?)',(kind,json.dumps(payload),'done',S.now(),S.now()))
   if kind=='list':B.save_page(jid,int(payload['pages']),[dict(no=str(int(payload['pages'])*100+i),title=f'원본 {i}',url=URL+'&no='+str(i),list_url=URL)for i in range(2)])
   else:assert payload['auto_render']is False and payload['minutes']==1.5
   return jid
 m=Manager();a=Archive(m);a.write(enabled=True)
 a.discover=lambda:3;a.wait_job=lambda jid:S.rows('SELECT * FROM jobs WHERE id=?',(jid,))[0]
 for expected in [3,2,1]:
  a.tick();assert a.read()['next_page']==expected and a.read()['job_id'];a.tick()
 assert a.read()['phase']=='latest' and a.read()['next_page']==1
 # Fresh controller keeps the saved cursor/enabled state.
 b=Archive(m);assert b.read()['enabled']and b.read()['phase']=='latest'
 a.write(enabled=False,retry_at=0);n=len(S.rows('SELECT id FROM jobs'));a.tick();assert len(S.rows('SELECT id FROM jobs'))==n
 for no in [50,10,30]:
  folder=Path(t)/str(no);folder.mkdir();S.atomic_json(folder/'post.json',{'no':no,'title':str(no),'url':URL+'&no='+str(no)});S.add_post(folder)
 result=B.listing('posts',{'status':'unreviewed'});assert [p['source_no']for p in result['items']]==['10','30','50']
 S.execute('UPDATE posts SET reviewed=1 WHERE source_no=?',('10',));assert B.listing('posts',{'status':'unreviewed'})['total']==2
 a.write(enabled=True)
 with patch('studio.archive.shutil.disk_usage',return_value=type('Disk',(),{'free':0})()):
  try:a.tick();raise AssertionError('disk guard missing')
  except ValueError:pass
 print(json.dumps({'oldest_first':'PASS','cursor_survives_restart':'PASS','disabled_does_not_run':'PASS','no_auto_paid_render':'PASS','review_oldest_first':'PASS','disk_guard':'PASS'}))
