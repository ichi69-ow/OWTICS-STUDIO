import json,shutil,threading
from pathlib import Path
from unittest.mock import patch
from studio import store as S,batch as B,media as M,crawler as C
from studio.worker import Manager
QA=S.ROOT/'_qa/pipeline';QA.mkdir(parents=True,exist_ok=True)
S.DATA=QA/'data';S.OUTPUT=QA/'output';S.SOURCE=QA/'source';S.DATA.mkdir(exist_ok=True)
for x in S.DATA.glob('studio.sqlite3*'):x.unlink()
S.init()
S.save_settings({'use_tts':False,'use_bgm':True})
m=Manager()
def wait(jid):
 t=m.thread
 if t:t.join(60)
 r=S.rows('SELECT * FROM jobs WHERE id=?',(jid,))[0]
 assert r['status']=='done',r['error']
 return r
source=next((S.ROOT/'shorts_src').glob('*/1926091*/post.json')).parent
url='https://gall.dcinside.com/mgallery/board/lists/?id=test_pipeline&exception_mode=recommend'
jid=S.execute('INSERT INTO jobs(kind,payload,status,created,updated)VALUES(?,?,?,?,?)',('list','{}','done',S.now(),S.now()))
B.save_page(jid,1,[dict(no='1',title='파이프라인 검증',url=url.replace('lists','view')+'&no=1',list_url=url)])
B.selection({'mode':'all','query':{'job_id':jid}})
def capture(post,stop):
 folder=S.SOURCE/'copied';shutil.copytree(source,folder,dirs_exist_ok=True)
 meta=json.loads((folder/'post.json').read_text(encoding='utf-8'));meta.update(no=post['no'],url=post['url'],title=post['title']);S.atomic_json(folder/'post.json',meta)
 return S.add_post(folder)
with patch.object(C,'capture',capture):
 capture_id=m.start('capture',{'query':{'job_id':jid},'minutes':0,'auto_render':True});wait(capture_id)
counts=B.stages(capture_id);assert counts['capture']['done']==1 and counts['render']['done']==1
p=S.rows('SELECT * FROM posts')[0];assert p['bgm']is None and Path(p['output']).exists()
merge_id=m.start('merge',{'ids':[p['id']],'title':'브금 없는 합본 시험','music':'DOES_NOT_EXIST.mp3'});wait(merge_id)
merged=next(S.OUTPUT.glob('브금 없는 합본 시험*.mp4'));assert abs(M.duration(merged)-10)<.1
import subprocess
for path in [p['output'],merged]:
 info=subprocess.run([M.FF,'-hide_banner','-i',str(path)],capture_output=True).stderr.decode('utf-8',errors='replace');assert 'Audio:' not in info
print(json.dumps({'capture_and_render_stages':counts,'merge_seconds':M.duration(merged),'legacy_bgm_ignored':True,'audio_streams':0}))
