import io
from functools import lru_cache
import array
import collections
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from monitor import AudioReader, progress
from store import DATA, clip_file, config, db

def run(args, **kw):
    p=subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw)
    if p.returncode:
        raise RuntimeError(p.stderr.decode("utf-8","replace")[-1200:] or "미디어 처리 실패")
    return p.stdout

def probe(path):
    return json.loads(run(["ffprobe","-v","error","-show_format","-show_streams","-of","json",str(path)]))

@lru_cache(maxsize=64)
def _source_fps(path,mtime):
    try:
        stream=next(s for s in probe(path)['streams']if s['codec_type']=='video')
        num,den=stream.get('avg_frame_rate','30/1').split('/');value=float(num)/float(den)
        return value if value>0 else 30.
    except (OSError,RuntimeError,ValueError,StopIteration,ZeroDivisionError):return 30.

def source_fps(path):
    p=Path(path)
    return _source_fps(str(p),p.stat().st_mtime_ns)if p.is_file()else 30.

def read_pcm(path,track):
    return subprocess.Popen(["ffmpeg","-v","error","-nostdin","-i",str(path),"-map",f"0:a:{track}",
                             "-ac","1","-ar","16000","-f","s16le","-"], stdout=subprocess.PIPE)

def rhythm(p):
    # Detect clusters of voiced pulses separated by short quiet gaps, not simple volume peaks.
    events=[]; onsets=collections.deque(); level=0; active=False; start=0; last=-99; i=0
    while block:=p.read(960):
        a=array.array("h"); a.frombytes(block[:len(block)//2*2])
        if sys.byteorder!="little": a.byteswap()
        if not a: break
        rms=math.sqrt(sum(x*x for x in a)/len(a))/32768
        t=i*.03; i+=1
        gate=max(.015,min(.12,level*.42))
        level=max(rms,level*.973)
        if rms>gate and not active:
            start=t; active=True
        if rms<=gate and active:
            active=False
            if .045<=t-start<=.55:
                onsets.append(start)
                while onsets and start-onsets[0]>1.45:onsets.popleft()
                gaps=[b-a for a,b in zip(onsets,list(onsets)[1:])]
                if len(gaps)>=2 and all(.09<=g<=.65 for g in gaps[-2:]) and start-last>.5:
                    events.append(start);last=start
    return events

def yamnet(p,threshold):
    import numpy as np
    import mediapipe as mp
    model=DATA/"models"/"yamnet.tflite"
    if not model.exists(): raise ValueError("CONNECT.cmd로 실제 방송용 웃음 모델을 먼저 설치해줘.")
    tasks=mp.tasks
    opts=tasks.audio.AudioClassifierOptions(base_options=tasks.BaseOptions(model_asset_path=str(model)),
                                              score_threshold=threshold)
    hits=[]; offset=0.; previous=b''; pending=None
    # Half-second overlap catches laughter split across old one-second boundaries.
    with tasks.audio.AudioClassifier.create_from_options(opts) as model:
        while chunk:=p.read(16000):
            block=previous+chunk
            if len(block)<32000:
                previous=block
                if len(chunk)==16000:continue
            a=np.frombuffer(block,dtype="<i2").astype(np.float32)/32768.
            a=np.pad(a,(0,max(0,16000-len(a))))
            x=tasks.components.containers.AudioData.create_from_array(a,16000)
            results=model.classify(x)
            laugh=False
            for res in results:
                for head in res.classifications:
                    for cat in head.categories:
                        label=(getattr(cat,'category_name','')or'').lower()
                        if any(word in label for word in ('laughter','laugh','giggle','chuckle','snicker')) or (not label and 13<=cat.index<=18):laugh=True
            if laugh and (not hits or offset+.5-hits[-1]>=.45):hits.append(offset+.5)
            previous=block[-16000:];offset+=.5
    return hits


def audio_events(path,track,detector,threshold,duration):
    proc=read_pcm(path,track)
    try:
        reader=AudioReader(proc.stdout,duration)
        hits=yamnet(reader,float(threshold)) if detector=="yamnet" else rhythm(reader)
        if proc.wait()!=0:raise ValueError("오디오 트랙 해석 실패")
        return hits
    finally:
        proc.stdout.close()
        if proc.poll() is None: proc.kill();proc.wait()

def chat_events(path,meta,duration):
    sidecar=path.with_suffix(".chat.jsonl")
    if sidecar.exists():
        out=collections.Counter()
        for line in sidecar.read_text("utf-8-sig").splitlines():
            if line.strip():
                r=json.loads(line);t=float(r["t"])
                if 0<=t<duration:out[int(t)]+=max(0,min(10000,int(r.get("n",1))))
        return out
    intervals=meta.get("intervals",[])
    counts=collections.Counter();offset=0
    with db() as c:
        for start,end in intervals:
            for sec,n in c.execute("SELECT sec,n FROM chat WHERE sec>=? AND sec<?",(start,end)):
                t=int(sec-start+offset)
                if 0<=t<duration:counts[t]+=n
            offset+=max(0,end-start)
    return counts

def find_segments(duration,hits,chat,opts):
    size=math.ceil(duration); marks=[]
    for t in hits:marks.append((t,"웃음"))
    baseline=collections.deque(maxlen=60);recent=collections.deque(maxlen=5)
    historic=0
    for s in range(size):
        if len(recent)==5:
            aged=recent.popleft()
            if len(baseline)==baseline.maxlen:historic-=baseline[0]
            baseline.append(aged); historic+=aged
        recent.append(chat.get(s,0))
        limit=max(opts["min_chat_per_5s"],(historic/max(1,len(baseline)))*5*2.7)
        if chat.get(s,0) and sum(recent)>=limit:
            marks.append((max(0,s-opts["chat_delay"]),"채팅 급증"))
    groups=[]
    for t,label in sorted(marks):
        if not groups or t-groups[-1][-1][0]>max(5,min(10,opts["pre_seconds"]*.7)) or t-groups[-1][0][0]>74:
            groups.append([])
        groups[-1].append((t,label))
    clips=[]
    for group in groups:
        a=max(0,group[0][0]-opts["pre_seconds"])
        b=min(duration,group[-1][0]+opts["post_seconds"])
        why={label for _,label in group}
        if clips and a<clips[-1][1] and b-clips[-1][0]<=95:
            old=clips.pop();a=old[0];b=max(b,old[1]);why.update(old[2])
        if b-a>=2:clips.append((round(a,2),round(b,2),why))
    return clips

def voice_track(streams,opts=None):
    opts=opts or config();index=int(opts.get('mic_track',2))-1
    count=sum(x['codec_type']=='audio'for x in streams)
    if not 0<=index<count:raise ValueError(f'마이크 전용 {index+1}번 오디오 트랙이 없습니다. 전체 소리로 대체하지 않습니다.')
    return index

def transcribe(path,track,segments):
    from faster_whisper import WhisperModel
    result=[]
    if not segments:return result
    progress("한국어 자막 모델 준비 · 첫 실행 시 다운로드")
    model=WhisperModel("small",device="cpu",compute_type="int8",download_root=str(DATA/"models"))
    with tempfile.TemporaryDirectory() as d:
        wav=Path(d)/"clip.wav"
        # Keep adjacent dialogue available when the editor extends a cut.
        spans = []
        for cut_start, cut_end, _ in segments:
            begin, finish = max(0, cut_start - 8), cut_end + 8
            if spans and begin <= spans[-1][1]:
                spans[-1] = (spans[-1][0], max(spans[-1][1], finish))
            else:
                spans.append((begin, finish))
        for index,(a,b) in enumerate(spans):
            progress("한국어 자막 생성",index,len(spans),"구간")
            run(["ffmpeg","-v","error","-y","-ss",str(a),"-i",str(path),"-t",str(b-a),
                 "-map",f"0:a:{track}","-ac","1","-ar","16000",str(wav)])
            segments,_=model.transcribe(str(wav),language="ko",vad_filter=True,beam_size=2,word_timestamps=True,condition_on_previous_text=False)
            import subtitle_layout as SL
            from studio_terms import correct
            for segment in segments:
                if getattr(segment,'no_speech_prob',0)>.8:continue
                timed=SL.from_words(segment.words)if getattr(segment,'words',None)else SL.normalize([{'start':segment.start,'end':segment.end,'text':segment.text}])
                timed=SL.normalize([{**x,'text':correct(x['text'])} for x in timed])
                result.extend({**x,'start':a+x['start'],'end':a+x['end']}for x in timed)
    return result

def analyse(src,opts):
    path=Path(src["path"]); meta=json.loads(src["meta"])
    info=probe(path);duration=float(info["format"]["duration"])
    aud=[s for s in info["streams"] if s["codec_type"]=="audio"]
    if not any(s["codec_type"]=="video" for s in info["streams"]):raise ValueError("영상 트랙이 없어.")
    mic=voice_track(info["streams"],opts)if aud else 0;warn=""if aud else"오디오 없이 채팅만 분석했습니다."
    detector="rhythm" if src["demo"] else opts["audio_detector"]
    progress("마이크 웃음 분석 모델 준비")
    hits=audio_events(path,mic,detector,opts["laugh_threshold"],duration) if aud else []
    progress("채팅 집계 및 후보 구간 선택")
    chat=chat_events(path,meta,duration)
    segments=find_segments(duration,hits,chat,opts)
    # Re-analysis adds new moments without duplicating, resurrecting trash or replacing edits.
    with db() as c:
        existing=[(r['start'],r['end'])for r in c.execute('SELECT start,end FROM clips WHERE source=?',(src['id'],))]
    segments=[seg for seg in segments if not any(max(0,min(seg[1],b)-max(seg[0],a))/max(.1,min(seg[1]-seg[0],b-a))>=.5 for a,b in existing)]
    subs_path=path.with_suffix(".captions.json")
    if subs_path.exists():subs=json.loads(subs_path.read_text("utf-8-sig"))
    elif opts["auto_captions"] and aud:subs=meta.get("subs",[])+transcribe(path,mic,segments)
    else:subs=[]
    progress("후보 및 자막 저장")
    meta.update(subs=subs,audio=len(aud),mix=max(0,min(len(aud)-1,int(opts["mix_track"])-1)))
    with db() as c:
        for i,(start,end,why) in enumerate(segments,1):
            title=next((s["text"] for s in subs if s["end"]>start and s["start"]<end and s["text"]),f"{path.stem} 하이라이트 {i}")
            c.execute("INSERT INTO clips(source,start,end,title,reason) VALUES(?,?,?,?,?)",
                      (src["id"],start,end,title[:90]," + ".join(sorted(why))))
        c.execute("UPDATE sources SET state='done',duration=?,meta=?,note=? WHERE id=?",
                  (duration,json.dumps(meta,ensure_ascii=False),f"신규 후보 {len(segments)}개 · 채팅 {sum(chat.values())}건 · 웃음 신호 {len(hits)}회. {warn}",src["id"]))

def ass_time(t):
    ticks=max(0,round(t*100))
    return f"{ticks//360000}:{ticks//6000%60:02}:{ticks//100%60:02}.{ticks%100:02}"

def safe_text(t):
    return re.sub(r"[{}\\]","",str(t)).replace("\r"," ").replace("\n"," ")

def title_lines(title):
    import unicodedata
    def width(value):
        return sum(1 if unicodedata.east_asian_width(c) in ("W","F") else .55 for c in value)
    text=" ".join(safe_text(title).split())
    if width(text)<=10:
        return [text],77
    breaks=[i for i,c in enumerate(text) if c==" "] or list(range(1,len(text)))
    split=min(breaks,key=lambda i:abs(width(text[:i])-width(text[i:])))
    lines=[text[:split].strip(),text[split:].strip()]
    size=min(77,int(880/max(width(x) for x in lines)))
    return lines,max(15,size)

def premiere_video(w,h,wide,widgets,visual=None,tag='',include_ass=True):
    visual=visual or {};zoom=float(visual.get('scale',100))/100
    fx=float(visual.get('x',50))/100;fy=float(visual.get('y',50))/100
    def even(px):return max(2,round(px*w/1080/2)*2)
    if wide:
        scale=f"scale=-2:{even(864*zoom)}"
        crop=f"crop=min(iw\\,{w}):min(ih\\,{even(864)}):max(0\\,min(iw-ow\\,iw*{fx}-ow/2)):max(0\\,min(ih-oh\\,ih*{fy}-oh/2))"
    else:
        scale=f"scale={round(w*zoom/2)*2}:{round(h*zoom/2)*2}:force_original_aspect_ratio=decrease:force_divisible_by=2"
        crop=f"crop=min(iw\\,{w}):min(ih\\,{h}):max(0\\,min(iw-ow\\,iw*{fx}-ow/2)):max(0\\,min(ih-oh\\,ih*{fy}-oh/2))"
    if zoom>2.5:
        # Crop source pixels before enlarging, so user zoom does not allocate a huge intermediate frame.
        target_h=even(864)if wide else h
        factor=f"({target_h}/ih*{zoom})"if wide else f"(min({w}/iw\\,{h}/ih)*{zoom})"
        cw=f"max(2\\,trunc(min(iw\\,{w}/{factor})/2)*2)"
        ch=f"max(2\\,trunc(min(ih\\,{target_h}/{factor})/2)*2)"
        scale=f"crop={cw}:{ch}:max(0\\,min(iw-ow\\,iw*{fx}-ow/2)):max(0\\,min(ih-oh\\,ih*{fy}-oh/2)),scale={w}:{target_h}:force_original_aspect_ratio=decrease:force_divisible_by=2"
        crop='null'
    base=scale+','+crop+f",pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black,setsar=1"
    if wide and widgets:
        base=(f"split=3[game][cam][chat];[game]{base}[canvas];"
              f"[cam]crop=trunc(iw*.21/2)*2:trunc(ih*.285/2)*2:iw-ow:ih*.355,scale={even(369)}:{even(253)},setsar=1[face];"
              f"[chat]crop=trunc(iw*.19/2)*2:trunc(ih*.16/2)*2:iw-ow:ih*.65,scale={even(553)}:{even(276)},setsar=1[messages];"
              f"[canvas][face]overlay={even(53)}:{even(1432)}[reaction];"
              f"[reaction][messages]overlay={even(459)}:{even(1434)}")
        for label in ['game','cam','chat','canvas','face','messages','reaction']:base=base.replace('['+label+']','['+tag+label+']')
    return base+(',ass=overlay.ass'if include_ass else '')


def filter_video(w,h,wide,widgets,visual,length):
    from menu_edit import windows
    shots=windows(visual,length)
    if len(shots)==1:return premiere_video(w,h,wide,widgets,shots[0][2]),False
    graph=['[0:v:0]split='+str(len(shots))+''.join(f'[in{i}]'for i in range(len(shots)))]
    for i,(a,b,view)in enumerate(shots):graph.append(f'[in{i}]trim=start={a}:end={b},setpts=PTS-STARTPTS,'+premiere_video(w,h,wide,widgets,view,f's{i}_',False)+f'[out{i}]')
    graph.append(''.join(f'[out{i}]'for i in range(len(shots)))+f'concat=n={len(shots)}:v=1:a=0,ass=overlay.ass[vout]')
    return ';'.join(graph),True


def stitched_filter(w,h,wide,widgets,visual,length,keep,audio_track=None,gaps=None,mutes=None):
    from menu_edit import windows
    shots=[]
    gaps=gaps or [False]*len(keep)
    mutes=mutes or gaps
    for n,(ka,kb) in enumerate(keep):
        for sa,sb,view in windows(visual,length):
            lo,hi=max(ka,sa),min(kb,sb)
            if hi>lo:shots.append((lo,hi,view,gaps[n]))
    graph=['[0:v:0]split='+str(len(shots))+''.join(f'[in{i}]'for i in range(len(shots)))]
    for i,(lo,hi,view,gap)in enumerate(shots):graph.append(f'[in{i}]trim=start={lo}:end={hi},setpts=PTS-STARTPTS,'+premiere_video(w,h,wide,widgets,view,f'k{i}_',False)+(',drawbox=color=black:t=fill'if gap else'')+f'[out{i}]')
    graph.append(''.join(f'[out{i}]'for i in range(len(shots)))+f'concat=n={len(shots)}:v=1:a=0,ass=overlay.ass[vout]')
    if audio_track is not None:
        graph.append(f'[0:a:{audio_track}]asplit='+str(len(keep))+''.join(f'[ai{i}]'for i in range(len(keep))))
        for i,(lo,hi)in enumerate(keep):graph.append(f'[ai{i}]atrim=start={lo}:end={hi},asetpts=PTS-STARTPTS'+(',volume=0'if mutes[i]else'')+f'[ao{i}]')
        graph.append(''.join(f'[ao{i}]'for i in range(len(keep)))+f'concat=n={len(keep)}:v=0:a=1[aout]')
    return ';'.join(graph)


def render(clip):
    a,b=clip["start"],clip["end"]; meta=json.loads(clip["meta"]);custom=json.loads(clip.get("edit_data")or"{}")
    if "captions"in custom:meta["subs"]=custom["captions"]
    dest=clip_file(clip["id"],clip["rev"])
    w,h=(540,960) if clip["demo"] else (1080,1920)
    font="NanumGothicExtraBold"
    if os.name!="nt":
        matched=run(["fc-match","-f","%{family}",font]).decode() if __import__("shutil").which("fc-match") else ""
        if "nanum" not in matched.lower():font="Noto Sans CJK KR"
    lines,title_size=title_lines(clip["title"])
    import cut_timing as T
    info=probe(clip['path']);source=next(x for x in info['streams']if x['codec_type']=='video')
    relative=[{**sub,'start':float(sub['start'])-a,'end':float(sub['end'])-a}for sub in meta.get('subs',[])]
    cut_options=T.settings(custom.get('silence_cut'));import edit_sequence as ES
    entries=ES.plan(custom,a,b,relative,source_fps(clip["path"]));keep=[(x['a'],x['b'])for x in entries];gaps=[x['gap']for x in entries];mutes=[x.get('mute',x['gap'])for x in entries]
    if not keep:raise ValueError('자막이 있는 구간이 없습니다. 무자막 컷을 꺼주세요.')
    output_length=sum(hi-lo for lo,hi in keep)
    output_subs=__import__("subtitle_layout").normalize(ES.captions_for_plan(relative,entries))
    audio_track=int(meta.get('mix',0));audio_count=sum(x['codec_type']=='audio'for x in info['streams'])
    if not 0<=audio_track<audio_count:audio_track=None
    wide=source["width"]/source["height"]>=1.5
    widgets=wide and not clip["demo"] and config().get("premiere_face_chat", True)
    header=f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Title,{font},{title_size},&H0040E0E0,&H000000FF,&H00101010,&H003F3F3F,-1,0,0,0,100,100,0,0,1,4,2,2,45,45,0,1
Style: Caption,{font},72,&H00FFFFFF,&H000000FF,&H00101010,&H003F3F3F,-1,0,0,0,100,110,-5,0,1,4,2,2,48,48,560,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    def event(s,e,style,txt):
        if style=='Caption':return __import__('captions').events(ass_time(s),ass_time(e),txt,custom.get('caption_position'))
        return f"Dialogue: 0,{ass_time(s)},{ass_time(e)},{style},,0,0,0,,{safe_text(txt)}\n"
    ass=header
    for i,line in enumerate(lines):
        y=380-(len(lines)-1-i)*88
        ass+=f"Dialogue: 0,0:00:00.00,{ass_time(output_length)},Title,,0,0,0,,{{\\an2\\pos(540,{y})\\b800}}{safe_text(line)}\n"
    for sub in output_subs:
        ass+=event(sub['start'],sub['end'],'Caption',sub['text'])
    with tempfile.TemporaryDirectory(dir=DATA) as d:
        d=Path(d); (d/"overlay.ass").write_text(ass,"utf-8-sig")
        vf,complex_filter=filter_video(w,h,wide,widgets,custom.get("visual",{}),b-a)
        audio_map=['-map',f'0:a:{meta.get("mix",0)}?']
        if cut_options['enabled']or custom.get('removed_ranges')or custom.get('sequence')is not None:
            vf=stitched_filter(w,h,wide,widgets,custom.get('visual',{}),b-a,keep,audio_track,gaps,mutes);complex_filter=True
            audio_map=['-map','[aout]']if audio_track is not None else ['-an']
        args=["ffmpeg","-nostdin","-v","error","-y","-ss",str(a),"-t",str(round(b-a,6)),"-i",clip["path"],"-t",str(round(output_length,6)),
              "-map","[vout]"if complex_filter else"0:v:0",*audio_map,"-filter_complex"if complex_filter else"-vf",vf,"-c:v","libx264","-threads","3",
              "-preset","veryfast","-crf","22","-pix_fmt","yuv420p","-c:a","aac","-b:a","128k","-movflags","+faststart",str(d/"short.mp4")]
        args[1:1]=["-progress","pipe:1","-nostats"]
        with tempfile.TemporaryFile() as errors:
            with subprocess.Popen(args,cwd=d,stdout=subprocess.PIPE,stderr=errors,text=True) as proc:
                for line in proc.stdout:
                    if line.startswith("out_time_us="):
                        value=line.partition("=")[2].strip()
                        if value.isdigit():
                            progress("세로 영상 렌더링",min(output_length,int(value)/1e6),output_length,"초")
                if proc.wait():
                    errors.seek(0)
                    raise RuntimeError(errors.read().decode("utf-8","replace")[-1200:])
        os.replace(d/"short.mp4",dest)
