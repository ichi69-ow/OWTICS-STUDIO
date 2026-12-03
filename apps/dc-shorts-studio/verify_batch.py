"""Isolated bulk-job regression checks; no real crawling or paid speech."""
import json,threading,time,tempfile
from pathlib import Path
from unittest.mock import patch
from studio import store as S,batch as B,crawler as C,media as M
from studio.worker import Manager
ROOT=S.ROOT
QA=ROOT/'_qa'/'batch';QA.mkdir(parents=True,exist_ok=True)
S.DATA=QA/'data';S.OUTPUT=QA/'output';S.SOURCE=QA/'sources'
# Fresh isolated DB each run; retain outputs for inspection.
S.DATA.mkdir(exist_ok=True)
for x in S.DATA.glob('studio.sqlite3*'):x.unlink()
S.init()
url='https://gall.dcinside.com/mgallery/board/lists/?id=owgenji&exception_mode=recommend'
def job(kind,payload,status='paused'):
    return S.execute('INSERT INTO jobs(kind,payload,status,created,updated) VALUES(?,?,?,?,?)',(kind,json.dumps(payload),status,S.now(),S.now()))
def post(no,page,gallery='owgenji'):
    base=url.replace('owgenji',gallery)
    return dict(no=str(no),title=f'테스트 글 {no}',rec=no%200,type='일반',url=base.replace('lists','view')+'&no='+str(no),list_url=base,page=page)
jid=job('list',{'url':url,'pages':'1-500'},'done');B.seed(jid,'list',[{'key':str(p),'page':p}for p in range(1,501)])
for page in range(1,501):B.save_page(jid,page,[post((page-1)*40+i,page)for i in range(1,41)]);B.item(jid,'list',page,'done')
assert B.listing('candidates',{'job_id':jid})['total']==20000
B.selection({'mode':'all','query':{'job_id':jid}})
assert B.listing('candidates',{'job_id':jid,'offset':19900})['matching_selected']==20000
assert len(B.listing('candidates',{'job_id':jid,'limit':10000})['items'])==200
B.selection({'mode':'none','query':{'job_id':jid,'page_to':250}})
assert B.listing('candidates',{'job_id':jid})['selected_total']==10000
B.selection({'mode':'invert','query':{'job_id':jid,'page_to':250}})
assert B.listing('candidates',{'job_id':jid})['selected_total']==20000
capture=job('capture',{})
assert B.snapshot_selection(capture,'capture',{'query':{'job_id':jid}})==20000
other=job('list',{'url':url.replace('owgenji','other'),'pages':'1'})
B.save_page(other,1,[post(1,1,'other')]);assert B.listing('candidates',{'job_id':other})['total']==1
assert S.rows('SELECT COUNT(*) n FROM candidates')[0]['n']==20001
assert C.pages('1000')==[1000] and len(C.pages('1000-1500'))==501
for spec in ['0','5-1','1-10001','a']:
    try:C.pages(spec);raise AssertionError(spec)
    except ValueError:pass
# Page checkpoint survives an interrupt; resume fetches only the remaining pages.
m=Manager();res=job('list',{'url':url,'pages':'700-702'});m.prepare(res,'list',{'url':url,'pages':'700-702'})
calls=[]
def interrupted(url,spec,stop,progress=None,on_page=None,skip_pages=None,on_start=None):
    assert not skip_pages;on_start(700);on_page(700,[post(70001,700)]);raise M.Cancelled()
with patch.object(C,'collect',interrupted):m.work(res,'list',{'url':url,'pages':'700-702'})
assert S.rows('SELECT status FROM jobs WHERE id=?',(res,))[0]['status']=='paused'
def resumed(url,spec,stop,progress=None,on_page=None,skip_pages=None,on_start=None):
    assert skip_pages=={700}
    for p in C.pages(spec):
        if p not in skip_pages:calls.append(p);on_start(p);on_page(p,[post(p*100+1,p)])
with patch.object(C,'collect',resumed):
    m.start(None,None,res);m.thread.join(10) if m.thread else None
assert calls==[701,702] and S.rows('SELECT status FROM jobs WHERE id=?',(res,))[0]['status']=='done'
# Queue and idempotent requests while another job is running.
entered=threading.Event();release=threading.Event()
def hold(*args,**kw):entered.set();release.wait(5);raise M.Cancelled()
with patch.object(C,'collect',hold):
    a=m.start('list',{'url':url,'pages':'800'},request_key='once');assert entered.wait(3)
    assert m.start('list',{'url':url,'pages':'800'},request_key='once')==a
    b=m.start('list',{'url':url,'pages':'801'});assert S.rows('SELECT status FROM jobs WHERE id=?',(b,))[0]['status']=='queued'
    m.halt(all_jobs=True);release.set();thread=m.thread
    if thread:thread.join(10)
assert S.rows('SELECT status FROM jobs WHERE id=?',(b,))[0]['status']=='paused'
# Old saved BGM options and explicit audio arguments must be ignored.
S.save_settings({'use_bgm':True});assert S.settings()['use_bgm'] is False
assert M.choose_music('title',{'use_bgm':True},'bogus.mp3') is None
video=QA/'tiny.mp4';silent=QA/'no_bgm.mp4';voice=QA/'voice.wav';voiced=QA/'voice_only.mp4'
M.run([M.FF,'-y','-f','lavfi','-i','color=c=black:s=128x224:r=30:d=2','-an','-c:v','libx264',video])
M.run([M.FF,'-y','-f','lavfi','-i','sine=frequency=440:duration=0.3',voice])
M.audio(video,silent,{**S.DEFAULT,'use_bgm':True},music=voice)
assert silent.read_bytes()==video.read_bytes()
M.audio(video,voiced,{**S.DEFAULT,'use_bgm':True},voice=voice,music=QA/'missing_music.mp3')
assert abs(M.duration(voiced)-2)<.1
# Reset large selection for UI testing only (the isolated database).
B.selection({'mode':'none','query':{'job_id':jid}})
report={'candidate_count':20000,'pages':500,'bulk_selection':'PASS','pagination':'PASS','selection_snapshot':'PASS','cross_gallery_ids':'PASS','checkpoint_resume':'PASS','queue_pause':'PASS','request_deduplication':'PASS','bgm_disabled':'PASS','voice_duration_seconds':M.duration(voiced)}
(QA/'results.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report))
