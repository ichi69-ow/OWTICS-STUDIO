"""Isolated end-to-end checks. Never generates paid speech."""
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from studio import store as S, media as M, jobs as J, crawler as C

QA=S.ROOT/'_qa'
S.DATA=QA/'data';S.OUTPUT=QA/'output'
QA.mkdir(exist_ok=True);S.DATA.mkdir(exist_ok=True);S.OUTPUT.mkdir(exist_ok=True)
S.init();S.import_sources(S.SOURCE)
S.save_settings({'use_tts':False,'use_bgm':False})
results=[]


def check(name,fn):
    try:
        value=fn();results.append({'name':name,'status':'PASS','detail':value})
    except Exception as e:
        results.append({'name':name,'status':'FAIL','detail':str(e)})
    print(json.dumps(results[-1],ensure_ascii=False),flush=True)
    S.atomic_json(QA/('live_results.json' if '--live' in sys.argv else 'local_results.json'),results)


def job(kind,payload):
    jid=J.MANAGER.start(kind,payload)
    J.MANAGER.thread.join(180)
    assert not J.MANAGER.busy(),'job timeout'
    r=S.rows('SELECT * FROM jobs WHERE id=?',(jid,))[0]
    assert r['status']=='done',r['error']
    return r


def decode(path):
    p=subprocess.run([M.FF,'-v','error','-i',str(path),'-f','null','-'],capture_output=True)
    assert p.returncode==0,p.stderr.decode(errors='replace')[-300:]


def all_posts():
    ids=[p['id'] for p in S.rows('SELECT id FROM posts')]
    r=job('render',{'ids':ids,'force':True})
    for p in S.rows('SELECT * FROM posts'):
        assert p['status']=='done',p['title']
        decode(p['output'])
        info=subprocess.run([M.FF,'-hide_banner','-i',p['output']],capture_output=True,encoding='utf-8',errors='replace').stderr
        assert '1080x1920' in info
    return {'rendered':len(ids),'completed':r['done']}


def audio():
    source=Path(S.rows('SELECT output FROM posts WHERE output IS NOT NULL LIMIT 1')[0]['output'])
    music=QA/'music';music.mkdir(exist_ok=True)
    bgm=music/'test_instrumental.wav';voice=QA/'silent_voice.wav'
    M.run([M.FF,'-y','-f','lavfi','-i','sine=frequency=220:duration=50',bgm])
    M.run([M.FF,'-y','-f','lavfi','-i','anullsrc=r=44100:cl=mono','-t','3',voice])
    cfg=S.settings();cfg['use_bgm']=True;cfg['bgm_dirs']=[str(music)]
    assert M.scan_music(cfg)==1
    durations={}
    for name,v,b in [('voice',voice,None),('bgm',None,bgm),('both',voice,bgm)]:
        dest=QA/(name+'.mp4');M.audio(source,dest,cfg,v,b)
        decode(dest);durations[name]=M.duration(dest)
        assert abs(durations[name]-M.duration(source))<.15
    return durations


def flow():
    moving=next(S.SOURCE.glob('*/1927446*/media/*.mp4'))
    folder=QA/'guide';(folder/'media').mkdir(parents=True,exist_ok=True)
    for i in (1,2):shutil.copy2(moving,folder/'media'/f'{i:02}.mp4')
    S.atomic_json(folder/'post.json',{'no':'qa-guide','title':'질문과 답 확인','flow':[
        {'t':'text','v':'먼저 질문을 읽어보세요'},{'t':'media','idx':1},
        {'t':'text','v':'영상 바로 아래에 답이 보입니다'},{'t':'media','idx':2},
        {'t':'text','v':'두 번째 설명도 함께 보입니다'}]})
    cfg=S.settings();cfg['video_max_seconds']=1
    parts=M.scenes(folder,cfg)
    assert len(parts)==2 and all(p[1]=='flow' for p in parts)
    dest,_=M.make({'id':'qa-guide','title':'질문과 답 확인','folder':str(folder)},cfg)
    decode(dest);return {'scenes':len(parts),'seconds':M.duration(dest)}


def merge():
    cfg=S.settings()
    rows=S.rows('SELECT * FROM posts')
    moving=next(p for p in rows if any(x[1]=='video' for x in M.scenes(p['folder'],cfg)))
    still=next(p for p in rows if all(x[1] in ('image','comments') for x in M.scenes(p['folder'],cfg)))
    r=job('merge',{'ids':[moving['id'],still['id']],'title':'새 공장 합본 점검','last_comment':True})
    path=next(S.OUTPUT.glob('새 공장 합본 점검*.mp4'));decode(path)
    return {'clips':r['done'],'seconds':M.duration(path)}


def failure_and_resume():
    record=S.rows('SELECT * FROM posts LIMIT 1')[0]
    before=Path(record['output']).read_bytes()
    S.save_settings({'use_tts':True})
    with patch.object(S,'api_key',return_value='test-only-key'),patch.object(M.requests,'post',return_value=SimpleNamespace(status_code=402)):
        jid=J.MANAGER.start('render',{'ids':[record['id']],'force':True});J.MANAGER.thread.join(30)
    failed=S.rows('SELECT * FROM jobs WHERE id=?',(jid,))[0]
    assert failed['status']=='failed' and '크레딧' in failed['error']
    assert Path(record['output']).read_bytes()==before,'Failed speech replaced previous output'
    S.save_settings({'use_tts':False})
    J.MANAGER.start(None,None,jid);J.MANAGER.thread.join(60)
    assert S.rows('SELECT status FROM jobs WHERE id=?',(jid,))[0]['status']=='done'
    original=Path(record['output']).stat().st_mtime_ns
    J.MANAGER.start(None,None,jid);J.MANAGER.thread.join(10)
    assert Path(record['output']).stat().st_mtime_ns==original,'Completed job item was rendered twice'
    return '402 retains previous video; resume succeeds; completed items stay unchanged'


def feedback():
    r=S.rows('SELECT * FROM posts LIMIT 1')[0];p=Path(r['output'])
    dest=p.with_name(r['id']+'_좋은 영상.mp4');p.rename(dest)
    # Keep feedback's pass folders isolated from the real user's folders.
    J.feedback()
    assert S.rows('SELECT title FROM posts WHERE id=?',(r['id'],))[0]['title']=='좋은 영상'
    dest.unlink();J.feedback()
    assert S.rows('SELECT status FROM posts WHERE id=?',(r['id'],))[0]['status']=='rejected'
    job('render',{'ids':[r['id']]})
    assert not dest.exists(),'Rejected item was silently regenerated'
    return 'rename tracked; deletion marked rejected; automatic regeneration skipped'


def live():
    posts=C.collect(S.DEFAULT['list_url'],'1',threading.Event())
    assert posts
    picked=next((p for p in posts if 'pic' in p['type']),posts[0])
    # Keep fresh network downloads separate from the original source collection.
    with patch.object(S,'SOURCE',QA/'live_sources'):
        pid=C.capture(picked,threading.Event())
    row=S.rows('SELECT * FROM posts WHERE id=?',(pid,))[0]
    cfg=S.settings();cfg['use_tts']=False;cfg['use_bgm']=False
    path,_=M.make(row,cfg);decode(path)
    return {'list_count':len(posts),'post_id':pid,'seconds':M.duration(path)}


if __name__=='__main__':
    if '--live' in sys.argv:
        check('live_list_capture_render',live)
    else:
        check('all_14_posts_1080p',all_posts)
        check('audio_full_duration',audio)
        check('guide_caption_flow',flow)
        check('static_video_merge',merge)
        check('speech_failure_and_resume',failure_and_resume)
        check('file_feedback',feedback)
    raise SystemExit(any(r['status']=='FAIL' for r in results))
