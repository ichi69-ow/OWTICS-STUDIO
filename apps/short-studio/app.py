import argparse
import json
import datetime as dt
import re
import secrets
import shutil
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from monitor import init_monitor, working, record
from editor import edit
from integrations import (UploadDenied, UploadLimited, UncertainUpload, authorize, bridge_tick, chat_worker,
                          next_slot, upload)
from media import analyse, render, probe
from store import (ASSETS, DATA, ROOT, add_source, clip_file, config, db, get_clip,
                   init, snapshot, status)

from local_export import export as export_mp4, copy_for_edit
import review_flow as R
import menu_edit as M
import premiere_markers as PM
import premiere_bridge as PB
import caption_rework as CR
import activity_log as AL
from extend_captions import prepare as prepare_captions

KEY=secrets.token_hex(24)
DEMO=ASSETS/"practice.mp4"

def keep_clips(req):
    ids=req.get('ids');kept=req.get('kept')
    if not isinstance(ids,list)or not 1<=len(ids)<=1000 or any(type(x)is not int or x<=0 for x in ids)or type(kept)is not bool:raise ValueError('클립 선택과 표시 상태를 확인하세요.')
    ids=list(dict.fromkeys(ids))
    with db()as c:
        c.execute('BEGIN IMMEDIATE')
        for cid in ids:
            row=get_clip(c,cid)
            if row['trashed']:raise ValueError('휴지통 클립은 복구 후 표시하세요.')
        for cid in ids:c.execute('INSERT OR REPLACE INTO clip_flags(clip,kept)VALUES(?,?)',(cid,int(kept)))
    AL.record('나중에 숏츠 표시'if kept else'나중에 숏츠 표시 해제',detail={'ids':ids,'kept':kept})
    return {'ids':ids,'kept':kept}

def first(query,args=()):
    with db() as c:
        row=c.execute(query,args).fetchone()
        return dict(row) if row else None

def clip_update(cid,state,note="",**fields):
    with db() as c:
        fields.update(state=state,note=note)
        c.execute("UPDATE clips SET "+",".join(f"{k}=?" for k in fields)+" WHERE id=?",(*fields.values(),cid))

    labels={"sent":"유튜브 전송 완료","uncertain":"유튜브 결과 확인 필요","blocked":"유튜브 연결 확인 필요","queue":"유튜브 자동 재시도 대기"}
    record("클립",cid,labels.get(state,state))

def step():
    if PB.process():return True
    if CR.process():return True
    cfg=config()
    src=first("SELECT * FROM sources WHERE state='waiting' AND trashed=0 ORDER BY id LIMIT 1")
    if src:
        with db() as c:c.execute("UPDATE sources SET state='processing' WHERE id=?",(src["id"],))
        try:
            with working("녹화",src["id"],"원본 트랙 확인"):
                analyse(src,cfg)
            record("녹화",src["id"],"분석 완료")
            if cfg.get('auto_premiere_markers',True)and not src['demo']and Path(src['path']).suffix.lower()=='.mp4':
                try:
                    result=PM.export_source(src['id'])
                    record('녹화',src['id'],f"프리미어 마커 {result['count']}개 기록 완료")
                except Exception as marker_error:
                    record('녹화',src['id'],f'프리미어 마커 기록 대기: {marker_error}')
        except Exception as e:
            record("녹화",src["id"],"분석 실패")
            with db() as c:c.execute("UPDATE sources SET state='error',note=? WHERE id=?",(str(e),src["id"]))
        return True
    row=first("SELECT id FROM clips WHERE state='render' AND trashed=0 ORDER BY edit_priority DESC,id LIMIT 1")
    if row:
        with db() as c:clip=get_clip(c,row["id"])
        try:
            with working("클립",clip["id"],"세로 영상 렌더링"):
                clip=prepare_captions(clip)
                if clip is None:return True
                render(clip)
            record("클립",clip["id"],"렌더링 완료")
            due=time.time()+(8 if clip["demo"] else 60*cfg["edit_minutes"])
            with db() as c:c.execute("""UPDATE clips SET rendered=rev,state='queue',note='',ready_at=?
                                         WHERE id=? AND rev=?""",(due,clip["id"],clip["rev"]))
        except Exception as e:
            record("클립",clip["id"],"렌더링 실패")
            with db() as c:c.execute("UPDATE clips SET state='error',note=? WHERE id=? AND rev=?",(str(e),clip["id"],clip["rev"]))
        return True
    if not R.can_upload():return False
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        r=c.execute("""SELECT c.id FROM clips c JOIN sources s ON s.id=c.source
          WHERE c.state='queue' AND hold=0 AND c.trashed=0 AND s.trashed=0 AND approved_rev=rev AND ready_at<=? AND retry_at<=?
          AND (s.demo=1 OR ? IN ('private','scheduled')) ORDER BY c.id LIMIT 1""",
          (time.time(),time.time(),cfg["publish_mode"])).fetchone()
        if not r:return False
        clip=get_clip(c,r["id"])
        if clip["demo"]:
            c.execute("UPDATE clips SET state='mocked',note='모의 업로드 완료 · 로컬 파일' WHERE id=?",(clip["id"],))
            return True
        if cfg["publish_mode"]=="scheduled" and not clip["session"] and (not clip["slot"] or clip["slot"]<=dt.datetime.now(dt.timezone.utc).isoformat()):
            clip["slot"]=next_slot(c,cfg["schedule_kst"])
        c.execute("UPDATE clips SET state='uploading',slot=? WHERE id=?",(clip["slot"],clip["id"]))
    try:
        with working("클립",clip["id"],"유튜브 인증 및 세션 확인"):
            video=upload(clip,cfg["publish_mode"])
        R.sent(clip["id"],video)
        clip_update(clip["id"],"sent",youtube=video)
    except UploadLimited as e:R.pause_limit();clip_update(clip["id"],"blocked",str(e))
    except UncertainUpload as e:clip_update(clip["id"],"uncertain",str(e))
    except (UploadDenied,ImportError) as e:clip_update(clip["id"],"blocked",str(e))
    except Exception as e:
        attempts=clip["attempts"]+1
        clip_update(clip["id"],"queue",f"전송 오류 ({type(e).__name__}) · 자동 재시도 대기",attempts=attempts,
                    retry_at=time.time()+min(3600,15*2**min(attempts,8)))
    return True

def worker():
    while True:
        try:
            if not step():time.sleep(1)
        except Exception as e:status("engine",f"처리 대기 · {e}");time.sleep(4)

def ingest():
    stable={};done={}
    while True:
        try:
            bridge_tick()
            for p in (ROOT/"inbox").iterdir():
                if not p.is_file() or p.suffix.lower() not in (".mp4",".mkv",".mov",".m4v"):continue
                stat=p.stat();sig=(stat.st_size,stat.st_mtime_ns)
                if done.get(p)==sig:continue
                last,when=stable.get(p,(None,0))
                if last!=sig:stable[p]=(sig,time.monotonic())
                elif time.monotonic()-when>=12:
                    add_source(p);done[p]=sig
            time.sleep(2)
        except Exception as e:status("obs",f"파일 확인 대기 · {e}");time.sleep(4)

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def host_ok(self):
        return self.headers.get("Host","")==f"127.0.0.1:{self.server.server_port}"
    def send_obj(self,obj,code=200):
        raw=json.dumps(obj,ensure_ascii=False).encode()
        self.reply(raw,"application/json; charset=utf-8",code)
    def reply(self,raw,mime,code=200):
        self.send_response(code);self.send_header("Content-Type",mime);self.send_header("Content-Length",str(len(raw)))
        self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff");self.end_headers()
        self.wfile.write(raw)
    def send_video(self,path):
        if not path.is_file():return self.send_error(404)
        size=path.stat().st_size;a,b=0,size-1;partial=self.headers.get("Range")
        if partial:
            match=re.fullmatch(r"bytes=(\d+)-(\d*)",partial)
            if not match:return self.send_error(416)
            a=int(match[1]);b=min(b,int(match[2])) if match[2] else b
            if a>b:return self.send_error(416)
        self.send_response(206 if partial else 200);self.send_header("Content-Type","video/mp4")
        self.send_header("Accept-Ranges","bytes");self.send_header("Content-Length",str(b-a+1))
        if partial:self.send_header("Content-Range",f"bytes {a}-{b}/{size}")
        self.end_headers()
        with path.open("rb") as f:
            f.seek(a);remain=b-a+1
            try:
                while remain:
                    buf=f.read(min(262144,remain))
                    if not buf:break
                    self.wfile.write(buf);remain-=len(buf)
            except (ConnectionAbortedError,BrokenPipeError,ConnectionResetError):pass
    def do_GET(self):
        if not self.host_ok():return self.send_error(403)
        route=urlsplit(self.path).path
        if route=="/":
            page=(ROOT/"web"/"index.html").read_text("utf-8").replace("{{TOKEN}}",KEY)
            return self.reply(page.encode(),"text/html; charset=utf-8")
        if route in ("/studio.css","/studio.js","/manual.js","/timeline.js","/workflow.js","/nle_engine.js"):
            p=ROOT/"web"/route[1:];return self.reply(p.read_bytes(),"text/css" if route.endswith("css") else "text/javascript; charset=utf-8")
        if route=='/premiere-panel.ccx':
            return self.reply((ROOT/'premiere_panel'/'OBS_Premiere_Bridge.ccx').read_bytes(),'application/octet-stream')
        if route=="/api/state":return self.send_obj(snapshot())
        if route=='/api/activity':
            from urllib.parse import parse_qs
            cid=parse_qs(urlsplit(self.path).query).get('clip',[None])[0]
            return self.send_obj(AL.history(int(cid)if cid else None))
        caption_job=re.fullmatch(r'/api/caption_job/(\d+)',route)
        if caption_job:return self.send_obj(CR.result(int(caption_job[1])))
        detail=re.fullmatch(r"/api/clip/(\d+)",route)
        if detail:return self.send_obj(M.details(int(detail[1])))
        original=re.fullmatch(r"/source/(\d+)",route)
        if original:
            with db()as c:clip=get_clip(c,int(original[1]))
            return self.send_video(Path(clip['path']))
        match=re.fullmatch(r"/media/(\d+)/(\d+)\.mp4",route)
        if match:
            cid,rev=map(int,match.groups());file=clip_file(cid,rev)
            if not file.exists():
                with db()as c:
                    entry=c.execute('SELECT stored FROM trash_files WHERE clip=? AND path=?',(cid,str(file))).fetchone()
                if entry:
                    stored=Path(entry['stored'])
                    if stored.resolve().is_relative_to((DATA/'trash').resolve()):file=stored
            return self.send_video(file)
        self.send_error(404)
    def do_POST(self):
        if not self.host_ok() or not secrets.compare_digest(self.headers.get("X-Studio-Key",""),KEY):return self.send_error(403)
        try:
            length=int(self.headers.get("Content-Length","0"))
            if not 0<length<=1048576:raise ValueError("잘못된 요청 크기")
            req=json.loads(self.rfile.read(length))
            old=AL.before(self.path,req)
            if self.path=="/api/demo":r={"id":add_source(DEMO,True)}
            elif self.path=="/api/edit":r=edit(int(req["id"]),int(req["rev"]),req["command"])
            elif self.path=="/api/ui_events":r=AL.ui_batch(req)
            elif self.path=="/api/caption_rework":r=CR.request(req)
            elif self.path=="/api/menu_edit":r=M.save(int(req['id']),int(req['rev']),req)
            elif self.path.startswith('/api/premiere/'):
                operation=self.path.rsplit('/',1)[-1]
                if operation=='list':r=PB.candidates()
                elif operation=='media':r=PB.media(int(req['clip']))
                elif operation=='create':r=PB.create(req)
                elif operation=='finish':r=PB.finish(req)
                elif operation=='status':r=PB.state(req['id'])
                elif operation=='cancel':r=PB.cancel(req['id'])
                else:raise ValueError('알 수 없는 프리미어 요청입니다.')
            elif self.path=="/api/approve":r=R.approve(int(req['id']))
            elif self.path=="/api/premiere_markers":
                r=PM.export_source(int(req['source']))
                AL.record('프리미어 마커 기록',detail={'source':int(req['source']),'count':r['count']})
            elif self.path=="/api/rescan":
                sid=int(req['source'])
                with db()as c:
                    c.execute('BEGIN IMMEDIATE')
                    src=c.execute('SELECT * FROM sources WHERE id=?',(sid,)).fetchone()
                    if not src or src['trashed']:raise ValueError('작업 클립의 방송을 선택하세요.')
                    if src['state']in('waiting','processing'):raise ValueError('이미 분석 대기 또는 진행 중입니다.')
                    if not Path(src['path']).is_file():raise ValueError('원본 녹화를 먼저 연결하세요.')
                    c.execute("UPDATE sources SET state='waiting',note='웃음 후보 추가 검색 대기 · 기존 편집 보존' WHERE id=?",(sid,))
                r={}
            elif self.path=="/api/keep_clips":r=keep_clips(req)
            elif self.path=="/api/trash":R.trash(int(req['id']));r={}
            elif self.path=="/api/restore":R.restore(int(req['id']));r={}
            elif self.path=="/api/export":r=export_mp4([req['id']]if req.get('id')else None)
            elif self.path=="/api/local_copy":r=copy_for_edit(req['id'])
            elif self.path=="/api/open_exports":
                folder=DATA/'exports';folder.mkdir(exist_ok=True);__import__('os').startfile(folder);r={}
            elif self.path=="/api/relink":
                path=Path(str(req['path']).strip().strip('"')).expanduser().resolve(strict=True)
                if not path.is_file()or path.suffix.lower()not in('.mp4','.mkv','.mov','.m4v'):raise ValueError('같은 녹화의 MP4·MKV 원본 경로를 입력하세요.')
                info=probe(path);duration=float(info['format']['duration'])
                if not any(x['codec_type']=='video'for x in info['streams']):raise ValueError('동영상 원본을 확인하세요.')
                with db()as c:
                    src=int(req['source']);end=c.execute('SELECT MAX(end) FROM clips WHERE source=?',(src,)).fetchone()[0]
                    if end is None:raise ValueError('연결할 원본이 없습니다.')
                    if duration+1<float(end):raise ValueError('기존 편집 구간보다 짧은 파일입니다. 같은 녹화 원본을 골라주세요.')
                    c.execute('UPDATE sources SET path=?,duration=?,note=? WHERE id=?',(str(path),duration,'원본 다시 연결됨',src))
                    c.execute("UPDATE clips SET state='render',note='',edit_priority=? WHERE source=? AND state='error' AND session=''",(time.time(),src))
                r={}
            elif self.path=="/api/hold":
                with db() as c:
                    changed=c.execute("""UPDATE clips SET hold=? WHERE id=? AND session=''
                      AND state IN ('queue','render','mocked','error')""",(int(bool(req["hold"])),int(req["id"]))).rowcount
                    if not changed:raise ValueError("현재 전송 상태에서는 변경할 수 없어.")
                r={}
            elif self.path=="/api/retry":
                with db() as c:
                    if req.get("source"):
                        c.execute("UPDATE sources SET state='waiting',note='' WHERE id=? AND state='error'",(int(req["source"]),))
                    else:c.execute("""UPDATE clips SET state=CASE WHEN rendered=rev THEN 'queue' ELSE 'render' END,
                              note='',retry_at=0 WHERE id=? AND state IN ('error','blocked')""",(int(req["id"]),))
                r={}
            else:return self.send_error(404)
            AL.after(self.path,req,r,old)
            self.send_obj(r)
        except (ValueError,KeyError,TypeError,OSError) as e:
            AL.record("요청 실패",locals().get("req",{}).get("id"),{"action":self.path.rsplit("/",1)[-1],"error":str(e)[:300]})
            self.send_obj({"error":str(e)},400)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--no-browser",action="store_true");parser.add_argument("--demo",action="store_true")
    parser.add_argument("--port",type=int,default=8765);parser.add_argument("--authorize",action="store_true")
    args=parser.parse_args()
    if args.authorize:DATA.mkdir(exist_ok=True,parents=True);authorize();return
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):sys.exit("FFmpeg / ffprobe가 필요해. Windows에서는 START.cmd를 사용해줘.")
    # Bind before recovery so a second instance never resets a running worker.
    server=ThreadingHTTPServer(("127.0.0.1",args.port),Handler)
    init()
    CR.init()
    AL.init()
    init_monitor()
    PB.init()
    if args.demo:add_source(DEMO,True)
    for job in (ingest,chat_worker,worker):threading.Thread(target=job,daemon=True).start()
    url=f"http://127.0.0.1:{server.server_port}/";print("Short Studio",url,flush=True)
    if not args.no_browser:webbrowser.open(url)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()

if __name__=="__main__":main()
