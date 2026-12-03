"""Generate subtitles for added source ranges without replacing edited captions."""
import json,time
from pathlib import Path
from store import db,config,get_clip
from monitor import progress

def added_ranges(a,b,old_a,old_b,previous=()):
 spans=[(max(a,float(x)),min(b,float(y)))for x,y in previous]
 if a<old_a:spans.append((a,min(b,old_a)))
 if b>old_b:spans.append((max(a,old_b),b))
 out=[]
 for x,y in sorted(spans):
  if y<=x:continue
  if out and x<=out[-1][1]:out[-1]=(out[-1][0],max(y,out[-1][1]))
  else:out.append((x,y))
 return out

def prepare(clip):
 data=json.loads(clip.get('edit_data')or'{}');spans=data.get('pending_captions',[])
 if not spans:return clip
 import media
 streams=media.probe(clip['path'])['streams'];count=sum(s['codec_type']=='audio'for s in streams)
 if not count:raise ValueError('추가 구간 자막을 만들 오디오 트랙이 없습니다.')
 track=media.voice_track(streams)
 progress('추가 구간 음성 분석 · 자막 생성')
 generated=media.transcribe(Path(clip['path']),track,[(a,b,{'추가 구간'})for a,b in spans])
 existing=list(data.get('captions',json.loads(clip['meta']).get('subs',[])))
 for sub in generated:
  for a,b in spans:
   lo=max(a,float(sub['start']));hi=min(b,float(sub['end']))
   if hi<=lo or not str(sub.get('text','')).strip():continue
   if any(float(old['start'])<hi and float(old['end'])>lo for old in existing):continue
   existing.append({'start':lo,'end':hi,'text':sub['text']})
 data['captions']=sorted(existing,key=lambda x:(x['start'],x['end']));data.pop('pending_captions',None);data['caption_token']=time.time_ns()
 with db()as c:
  c.execute('BEGIN IMMEDIATE')
  result=c.execute("UPDATE clips SET edit_data=?,note='추가 구간 자막 생성 완료 · MP4 제작 중' WHERE id=? AND rev=? AND trashed=0",(json.dumps(data,ensure_ascii=False),clip['id'],clip['rev']))
  if not result.rowcount:return None
  return get_clip(c,clip['id'])
