import copy
import math
import os
import sys
import tempfile
import uuid
from fractions import Fraction
from pathlib import Path
from reference import ROOT
sys.path.insert(0,str(ROOT/'.runtime'))
import av
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from engine import kept,fps,validate,atomic_json,SIZES


def font_file(name):
    for filename in [name+'.ttf',name+'.otf',name+'.ttc']:
        for folder in [Path('C:/Windows/Fonts'),Path.home()/'AppData/Local/Microsoft/Windows/Fonts']:
            p=folder/filename
            if p.is_file():return str(p),False
    if name=='Batang' and Path('C:/Windows/Fonts/batang.ttc').is_file():return 'C:/Windows/Fonts/batang.ttc',False
    return 'C:/Windows/Fonts/malgunbd.ttf',True


def draw(image,plan,caption=''):
    size=tuple(plan.get('size',[960,540]));image=image.copy();image.thumbnail(size)
    canvas=Image.new('RGB',size);canvas.paste(image,((size[0]-image.width)//2,(size[1]-image.height)//2))
    if not caption.strip():return canvas
    path,_=font_file(plan.get('subtitle_font',''))
    sizefont=max(14,round(float(plan.get('caption_size',40))*size[0]/1920))
    painter=ImageDraw.Draw(canvas)
    while True:
        font=ImageFont.truetype(path,sizefont);lines=[]
        for paragraph in caption.splitlines():
            line=''
            for char in paragraph:
                if line and painter.textlength(line+char,font=font)>size[0]*.86:lines.append(line);line=''
                line+=char
            lines.append(line)
        if len(lines)<=4 or sizefont<=12:break
        sizefont-=2
    text='\n'.join(lines);stroke=max(1,round(sizefont/12))
    bounds=painter.multiline_textbbox((0,0),text,font=font,stroke_width=stroke,spacing=3)
    w,h=bounds[2]-bounds[0],bounds[3]-bounds[1]
    x=(size[0]-w)/2-bounds[0];y=float(plan.get('caption_y',.8))*size[1]-h/2-bounds[1]
    painter.multiline_text((x,y),text,font=font,fill=plan.get('caption_color','white'),stroke_fill='black',stroke_width=stroke,align='center',spacing=3)
    return canvas


def image_at(path,t):
    with av.open(str(path)) as c:
        v=c.streams.video[0];c.seek(max(0,int(t/v.time_base)),stream=v,backward=True)
        for f in c.decode(v):
            if f.time is not None and f.time+1e-6>=t:return f.to_image()
    raise ValueError('요청한 위치의 프레임이 없습니다.')


def audio_at(path,start,duration,count,cancel=lambda:False):
    result=np.zeros((2,count),dtype=np.float32)
    with av.open(str(path)) as c:
        if not c.streams.audio:return result
        a=c.streams.audio[0];c.seek(max(0,int(start/a.time_base)),stream=a,backward=True)
        resampler=av.AudioResampler(format='fltp',layout='stereo',rate=48000)
        def place(f):
            if f.time is None:raise ValueError('음성 타임스탬프가 없어 동기를 확인할 수 없습니다.')
            i=round((float(f.time)-start)*48000);lo=max(0,i);hi=min(count,i+f.samples)
            if hi>lo:result[:,lo:hi]=f.to_ndarray()[:,lo-i:hi-i]
        for f in c.decode(a):
            if cancel():raise InterruptedError('취소했습니다.')
            if f.time is not None and f.time>start+duration+.1:break
            for f2 in resampler.resample(f):place(f2)
        for f2 in resampler.resample(None):place(f2)
    return result


def silence_ranges(samples,db=-38,minimum=.6,padding=.12):
    if not -80<=db<=-10 or not .1<=minimum<=10 or not 0<=padding<=1:raise ValueError('무음 분석 기준을 확인하세요.')
    spans=[];start=None;n=samples.shape[1]
    for i in range(0,n,960):
        low=float(np.sqrt(np.mean(samples[:,i:i+960].astype(np.float64)**2)))<10**(db/20)
        if low and start is None:start=i
        if not low and start is not None:
            if (i-start)/48000>=minimum and i-start>padding*96000:spans.append((start/48000+padding,i/48000-padding))
            start=None
    if start is not None and (n-start)/48000>=minimum and n-start>padding*96000:spans.append((start/48000+padding,n/48000-padding))
    return spans


def suggest(plan,ref,db=-38,minimum=.6,padding=.12,progress=lambda p:None,cancel=lambda:False):
    p=validate(plan,ref);result=[]
    for i,c in enumerate(p['clips']):
        if cancel():raise InterruptedError('취소했습니다.')
        if not c['keep'] or not c['path']:result.append(c);continue
        if c['blocked']:raise ValueError(c['blocked'])
        with av.open(c['path']) as source:
            if not source.streams.audio:result.append(c);continue
        rate=fps(p);duration=float(Fraction(c['frames'],1)/rate)
        audio=audio_at(c['path'],float(Fraction(c['source_frame'],1)/rate),duration,round(duration*48000),cancel)
        spans=[(max(0,round(a*rate)),min(c['frames'],round(b*rate))) for a,b in silence_ranges(audio,db,minimum,padding)]
        spans=[(a,b) for a,b in spans if b>a]
        bounds=sorted({0,c['frames'],*(a for a,b in spans),*(b for a,b in spans)})
        for a,b in zip(bounds,bounds[1:]):
            part=copy.deepcopy(c);part['id']=uuid.uuid4().hex;part['source_frame']+=a;part['frames']=b-a
            part['quiet']=any(lo<=a and b<=hi for lo,hi in spans)
            if part['quiet']:part['reason']='낮은 음량 후보 · 아직 유지 중'
            result.append(part)
        progress((i+1)/len(p['clips']))
    p['clips']=result;return p


def render(plan,path,ref,progress=lambda p:None,cancel=lambda:False):
    p=validate(plan,ref);clips=kept(p)
    if not clips:raise ValueError('유지한 컷이 없습니다.')
    for c in clips:
        if c['blocked']:raise ValueError(c['blocked'])
    path=Path(path)
    if path.suffix.lower()!='.mp4':raise ValueError('.mp4로 저장하세요.')
    if path.exists() or path.with_suffix('.receipt.json').exists():raise ValueError('기존 출력 파일을 덮어쓰지 않습니다.')
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,temp=tempfile.mkstemp(prefix='.render-',suffix='.mp4',dir=path.parent);os.close(fd)
    rate=fps(p);total=sum(c['frames'] for c in clips);samples=round(Fraction(total,1)/rate*48000)
    audio=np.zeros((2,samples),dtype=np.float32);size=tuple(p.get('size',[960,540]))
    try:
        with av.open(temp,'w') as out:
            video=out.add_stream('libx264',rate=rate);video.width,video.height=size;video.pix_fmt='yuv420p';video.options={'preset':'veryfast','crf':'22'}
            sound=out.add_stream('aac',rate=48000);sound.layout='stereo';index=0
            for clip in clips:
                if cancel():raise InterruptedError('취소했습니다.')
                source=av.open(clip['path']) if clip['path'] else None
                try:
                    iterator=None;current=following=None;start=float(Fraction(clip['source_frame'],1)/rate)
                    if source:
                        v=source.streams.video[0];source.seek(max(0,int(start/v.time_base)),stream=v,backward=True)
                        iterator=iter(source.decode(v));following=next(iterator,None)
                    for i in range(clip['frames']):
                        if cancel():raise InterruptedError('취소했습니다.')
                        if iterator:
                            t=start+float(Fraction(i,1)/rate)
                            while following is not None and (following.time is None or following.time<=t+1e-6):current=following;following=next(iterator,None)
                            if current is None:current=following
                            if current is None or current.time is None or t-current.time>.15:raise ValueError('원본 프레임이 부족합니다.')
                            image=current.to_image()
                        else:image=Image.new('RGB',size)
                        frame=av.VideoFrame.from_image(draw(image,p,clip['caption']));frame.pts=index;frame.time_base=1/rate
                        for packet in video.encode(frame):out.mux(packet)
                        index+=1
                        if index%30==0:progress(index/total*.9)
                    if source:
                        lo=round(Fraction(clip['output_frame'],1)/rate*48000);hi=round(Fraction(clip['output_frame']+clip['frames'],1)/rate*48000)
                        audio[:,lo:hi]=audio_at(clip['path'],start,float(Fraction(clip['frames'],1)/rate),hi-lo,cancel)
                finally:
                    if source:source.close()
            for packet in video.encode():out.mux(packet)
            for i in range(0,samples,1024):
                if cancel():raise InterruptedError('취소했습니다.')
                f=av.AudioFrame.from_ndarray(np.ascontiguousarray(audio[:,i:i+1024]),format='fltp',layout='stereo');f.sample_rate=48000;f.pts=i;f.time_base=Fraction(1,48000)
                for packet in sound.encode(f):out.mux(packet)
            for packet in sound.encode():out.mux(packet)
        if path.exists():raise ValueError('동일한 파일 이름이 생성되어 저장하지 않았습니다.')
        Path(temp).rename(path)
    except BaseException:Path(temp).unlink(missing_ok=True);raise
    receipt=dict(frames=total,seconds=float(Fraction(total,1)/rate),size=size,
                 reference='미드시즌.prproj',reference_sha256=ref.digest,profile=p['profile_name'],
                 font=font_file(p.get('subtitle_font','')),captions=sum(bool(c['caption']) for c in clips),
                 limitation=p['limitation'])
    atomic_json(path.with_suffix('.receipt.json'),receipt);progress(1);return receipt
