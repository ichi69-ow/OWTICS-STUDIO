"""Midseason-only decisions. Frame integers are authoritative; originals are read-only."""
import copy
import json
import math
import os
import re
import tempfile
import uuid
from fractions import Fraction
from pathlib import Path
from reference import ROOT, SOURCE, Midseason

MAX_SECONDS=600
SIZES={'빠른 확인 · 960×540':(960,540),'Full HD · 1920×1080':(1920,1080),'원본 기준 · 2560×1440':(2560,1440)}


def atomic_json(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,temp=tempfile.mkstemp(prefix='.saving-',suffix='.json',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf8') as f:
            json.dump(data,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        os.replace(temp,path)
    finally:Path(temp).unlink(missing_ok=True)


def fps(plan):return Fraction(plan['fps'])


def kept(plan):
    cursor=0;result=[]
    for original in plan['clips']:
        if not original['keep']:continue
        c=copy.deepcopy(original);c['output_frame']=cursor;cursor+=c['frames'];result.append(c)
    return result


def validate(plan,reference):
    p=copy.deepcopy(plan)
    if p.get('version')!=1 or p.get('reference')!='미드시즌.prproj':raise ValueError('미드시즌 전용 초안이 아닙니다.')
    if p.get('reference_sha256')!=reference.digest:raise ValueError('미드시즌 원본이 변경되었습니다. 새 기준으로 구간을 다시 가져오세요. 기존 초안 파일은 보존됩니다.')
    if p.get('profile_id') not in {s['id'] for s in reference.main}:raise ValueError('미드시즌의 시퀀스를 선택하세요.')
    info=profile_info(reference,p['profile_id'])
    p['profile_name']=info['name']
    if p.get('subtitle_font','') not in {s[0] for s in info['font_candidates']}|{''}:raise ValueError('미드시즌에서 읽은 폰트 기준이 아닙니다.')
    if fps(p)!=Fraction(info['fps']):raise ValueError('미드시즌 시퀀스의 프레임률과 다릅니다.')
    if tuple(p.get('size',(960,540))) not in SIZES.values():raise ValueError('출력 크기를 확인하세요.')
    if not 12<=float(p.get('caption_size',40))<=140 or not .1<=float(p.get('caption_y',.8))<=.95:raise ValueError('자막 크기와 위치를 확인하세요.')
    if p.get('caption_color','white') not in ['white','yellow']:raise ValueError('자막 색상을 확인하세요.')
    if not isinstance(p.get('clips'),list) or not 1<=len(p['clips'])<=20000:raise ValueError('편집할 컷이 없습니다.')
    ids=set()
    for c in p['clips']:
        if not isinstance(c.get('id'),str) or c['id'] in ids:raise ValueError('컷 식별자가 중복됩니다.')
        ids.add(c['id'])
        if type(c.get('keep')) is not bool:raise ValueError('유지 설정이 잘못되었습니다.')
        for key in ['source_frame','frames']:
            if type(c.get(key)) is not int or c[key]<(1 if key=='frames' else 0):raise ValueError('컷의 프레임 범위가 잘못되었습니다.')
        if not isinstance(c.get('caption',''),str) or len(c.get('caption',''))>600:raise ValueError('컷 자막은 600자까지 입력하세요.')
        path=c.get('path')
        if path is not None and not isinstance(path,str):raise ValueError('원본 경로가 잘못되었습니다.')
        if path and '숏츠' in Path(path).parts:raise ValueError('숏츠 폴더는 제외됩니다.')
        if path and not Path(path).is_file():c['blocked']='원본을 다시 연결하세요.'
    if sum(c['frames'] for c in kept(p))/fps(p)>MAX_SECONDS:raise ValueError('현재 출력은 10분 이하 구간을 지원합니다.')
    return p


def profile_info(ref,profile_id):
    profile=next(s for s in ref.main if s['id']==profile_id)
    evidence=[e for e in ref.evidence if e['sequence_id']==profile_id]
    fonts={};positions={};captions={}
    for e in evidence:
        for p in e['params']:
            for s in p.get('strings',[]):
                t=s['text']
                if re.search('[가-힣]',t):captions.setdefault(e['clip_object_id'],[]).append(t.replace('\r\n','\n').replace('\r','\n'))
                elif re.fullmatch('[A-Za-z][A-Za-z0-9_-]{4,70}',t):fonts[t]=fonts.get(t,0)+1
            if e['effect']=='AE.ADBE Graphic Group' and p['name']=='위치':
                match=re.match(r'[^,]+,([\d.]+):([\d.]+)',p['start_keyframe'])
                if match:
                    point=tuple(round(float(x),5) for x in match.groups())
                    if all(0<=x<=1 for x in point):positions[str(point)]=positions.get(str(point),0)+1
    lengths=[len(t) for texts in captions.values() for t in texts]
    durations=[r['duration'] for r in ref.rows if r['sequence_id']==profile_id and r['object_id'] in captions and r['duration']>0]
    import statistics
    return dict(**profile,caption_char_median=statistics.median(lengths) if lengths else 20,
                caption_duration_median=statistics.median(durations) if durations else 2.5,
                font_candidates=sorted(fonts.items(),key=lambda x:x[1],reverse=True),
                group_position_candidates=sorted(positions.items(),key=lambda x:x[1],reverse=True),captions=captions)


def base_plan(ref,pid,rate):
    profile=profile_info(ref,pid)
    return dict(version=1,reference='미드시즌.prproj',reference_sha256=ref.digest,profile_id=pid,
                profile_name=profile['name'],fps=str(rate),size=[960,540],clips=[],
                subtitle_font=profile['font_candidates'][0][0] if profile['font_candidates'] else '',
                caption_size=40,caption_y=.80,caption_color='white',
                limitation='컷·읽힌 자막만 재구성. Premiere 확대/애니메이션/이미지 레이어/음성 믹스는 자동 복원 전.')


def new_video(ref,pid,path,start=0,length=30):
    from video import av
    path=Path(path).resolve()
    if '숏츠' in path.parts or not path.is_file():raise ValueError('사용할 본인 영상 파일을 확인하세요.')
    with av.open(str(path)) as c:
        if not c.streams.video:raise ValueError('영상 스트림이 없는 파일입니다.')
        v=c.streams.video[0];native_rate=v.average_rate or Fraction(60)
        duration=float(v.duration*v.time_base) if v.duration else (c.duration or 0)/1000000
    if not 0<=float(start)<duration or not 0<float(length)<=MAX_SECONDS:raise ValueError('시작과 길이를 영상 범위 안에서 선택하세요.')
    rate=Fraction(profile_info(ref,pid)['fps'])
    p=base_plan(ref,pid,rate);p['input_path']=str(path);p['input_native_fps']=str(native_rate)
    first=round(Fraction(str(start))*rate);count=min(round(Fraction(str(length))*rate),round(Fraction(str(duration))*rate)-first)
    p['clips']=[dict(id=uuid.uuid4().hex,path=str(path),source_frame=first,frames=count,keep=True,caption='',blocked=None,reason='직접 불러온 본인 영상')]
    return validate(p,ref)


def from_reference(ref,pid,start=0,length=30):
    info=profile_info(ref,pid);rate=Fraction(info['fps']);p=base_plan(ref,pid,rate)
    if not math.isfinite(float(start)) or not math.isfinite(float(length)) or not 0<=float(start)<info['end_seconds'] or not 0<float(length)<=MAX_SECONDS:raise ValueError('시퀀스 안에서 시작과 길이를 선택하세요.')
    begin=round(Fraction(str(start))*rate);end=min(begin+round(Fraction(str(length))*rate),round(Fraction(str(info['end_seconds']))*rate))
    rows=[r for r in ref.rows if r['sequence_id']==pid]
    base=[r for r in rows if r['kind']=='video' and r['track']==0 and r['duration']>0]
    captions=[r for r in rows if r['object_id'] in info['captions']]
    bounds={begin,end}
    for r in base+captions:
        for t in [r['start'],r['end']]:
            f=round(Fraction(str(t))*rate)
            if begin<f<end:bounds.add(f)
    bounds=sorted(bounds)
    for a,b in zip(bounds,bounds[1:]):
        mid=(a+b)/2
        source=next((r for r in base if round(r['start']*rate)<=mid<round(r['end']*rate)),None)
        texts=[]
        for r in sorted(captions,key=lambda r:r['track']):
            if round(r['start']*rate)<=mid<round(r['end']*rate):texts.extend(info['captions'][r['object_id']])
        path=source['source'] if source else None
        blocked=None
        if path and not Path(path).is_file():blocked='원본을 다시 연결하세요.'
        if source and (not path or not Path(path).suffix.lower() in ['.mp4','.mov','.mkv','.avi','.webm','.m4v']):blocked='중첩·이미지·생성 클립은 미지원입니다.'
        p['clips'].append(dict(id=uuid.uuid4().hex,path=path or None,source_frame=round(source['source_in']*rate)+a-round(source['start']*rate) if source else 0,
                               frames=b-a,keep=True,caption='\n'.join(dict.fromkeys(texts)),blocked=blocked,
                               reason='미드시즌 실제 컷/자막 경계',reference_object=source['object_id'] if source else None,reference_frame=a))
    return validate(p,ref)


def split(plan,output_frame):
    p=copy.deepcopy(plan)
    for c in kept(p):
        offset=output_frame-c['output_frame']
        if 0<offset<c['frames']:
            i=next(i for i,x in enumerate(p['clips']) if x['id']==c['id'])
            left,right=copy.deepcopy(p['clips'][i]),copy.deepcopy(p['clips'][i])
            left['frames']=offset;right['frames']-=offset;right['source_frame']+=offset;right['id']=uuid.uuid4().hex
            p['clips'][i:i+1]=[left,right];return p
    raise ValueError('컷 내부에서 나눌 위치를 선택하세요.')


def preview_window(plan,start_frame,length_frames):
    p=copy.deepcopy(plan);clips=[]
    for c in kept(plan):
        a=max(start_frame,c['output_frame']);b=min(start_frame+length_frames,c['output_frame']+c['frames'])
        if b>a:
            part=copy.deepcopy(c);part['source_frame']+=a-c['output_frame'];part['frames']=b-a;part['keep']=True;clips.append(part)
    if not clips:raise ValueError('재생할 구간이 없습니다.')
    p['clips']=clips;p['size']=[960,540];p['preview_only']=True
    return p


def srt(plan):
    def stamp(f):
        m=round(Fraction(f,1)/fps(plan)*1000)
        return f'{m//3600000:02}:{m//60000%60:02}:{m//1000%60:02},{m%1000:03}'
    out=[]
    for c in kept(plan):
        if c['caption'].strip():out.append(f"{len(out)+1}\n{stamp(c['output_frame'])} --> {stamp(c['output_frame']+c['frames'])}\n{c['caption'].strip()}\n")
    return '\n'.join(out)


def save(path,plan,ref):
    if Path(path).suffix.lower()!='.json':raise ValueError('초안은 .json으로 저장하세요.')
    atomic_json(path,validate(plan,ref))


def load(path,ref):return validate(json.loads(Path(path).read_text(encoding='utf-8-sig')),ref)
