"""Structured title, timed speech captions, and shot framing controls."""
import json,math,time
import cut_timing as T
from extend_captions import added_ranges
from pathlib import Path
from store import db,get_clip

def finite(value,lo,hi,label):
 try:value=float(value)
 except(TypeError,ValueError):raise ValueError(label+' 값을 숫자로 입력하세요.')
 if not math.isfinite(value)or not lo<=value<=hi:raise ValueError(f'{label} 범위는 {lo}~{hi}입니다.')
 return value

def framing(raw):
 return {'scale':finite(raw.get('scale',100),0.01,math.inf,'확대 비율'),'x':finite(raw.get('x',50),0,100,'가로 중심'),'y':finite(raw.get('y',50),0,100,'세로 중심')}

def details(cid):
 with db()as c:row=get_clip(c,int(cid))
 meta=json.loads(row['meta']);saved=json.loads(row['edit_data']or'{}');subs=saved.get('captions',meta.get('subs',[]));a,b=row['start'],row['end']
 captions=[{'start':round(float(s['start'])-a,2),'end':round(float(s['end'])-a,2),'text':s['text']}for s in subs if float(s['end'])>a and float(s['start'])<b]
 captions=__import__('subtitle_layout').normalize(captions)
 visual={**{'scale':100,'x':50,'y':50,'cuts':[]},**saved.get('visual',{})}
 return {'id':row['id'],'source':row['source'],'rev':row['rev'],'title':row['title'],'start':a,'end':b,'length':b-a,'source_duration':row['duration'],'fps':__import__('media').source_fps(row['path']),'context_captions':[{'start':round(float(x['start'])-a,2),'end':round(float(x['end'])-a,2),'text':x['text']}for x in meta.get('subs',[]) if (float(x['end'])<=a or float(x['start'])>=b) and float(x['end'])>max(0,a-300) and float(x['start'])<min(row['duration'],b+300)],'captions':captions,'visual':visual,'sequence':None if saved.get('sequence')is None else[{**x,'a':x['start']-a,'b':x['end']-a}for x in saved['sequence']],'timeline_splits':[x-a for x in saved.get('timeline_splits',[])],'removed_ranges':[[x-a,y-a]for x,y in saved.get('removed_ranges',[])],'caption_token':saved.get('caption_token',0),'caption_position':saved.get('caption_position',{'x':540,'y':1360}),'silence_cut':T.settings(saved.get('silence_cut')),'preview_widgets':__import__('store').config().get('premiere_face_chat',True)}

def save(cid,rev,data):
 with db()as c:
  c.execute('BEGIN IMMEDIATE');row=get_clip(c,int(cid))
  if row['rev']!=int(rev):raise ValueError('다른 수정이 반영됐습니다. 편집 메뉴를 다시 불러오세요.')
  if row['trashed']:raise ValueError('휴지통에서 먼저 복구하세요.')
  if row['session']or row['state']in('sent','uploading','uncertain'):raise ValueError('전송 기록을 보존하려면 로컬 편집본을 먼저 만드세요.')
  if not Path(row['path']).is_file():raise ValueError('원본 녹화를 다시 연결하세요.')
  title=str(data.get('title',row['title'])).strip()
  if not title or len(title)>100:raise ValueError('제목은 1~100자로 입력하세요.')
  front=finite(data.get('front',0),-300,300,'앞 구간');back=finite(data.get('back',0),-300,300,'뒤 구간');a=max(0,row['start']+front);b=min(row['duration'],row['end']-back)
  if b-a<1:raise ValueError('최종 영상은 1초 이상이어야 합니다.')
  visual=framing(data.get('visual',{}));cuts=data.get('visual',{}).get('cuts',[])
  if not isinstance(cuts,list)or len(cuts)>12:raise ValueError('확대 구간은 최대 12개입니다.')
  checked=[]
  for cut in cuts:
   item=framing(cut);item['from']=finite(cut.get('from'),0,b-a,'확대 시작');item['to']=finite(cut.get('to'),0,b-a,'확대 끝')
   if item['to']<=item['from']:raise ValueError('확대 종료는 시작보다 뒤여야 합니다.')
   checked.append(item)
  checked.sort(key=lambda x:x['from'])
  if any(x['to']>y['from']for x,y in zip(checked,checked[1:])):raise ValueError('확대 구간이 서로 겹치지 않게 정리하세요.')
  visual['cuts']=checked;subs=data.get('captions',[])
  if not isinstance(subs,list)or len(subs)>5000:raise ValueError('자막 행은 최대 5000개입니다.')
  captions=[]
  for sub in subs:
   start=finite(sub.get('start'),-row['start'],row['duration']-row['start'],'자막 시작');end=finite(sub.get('end'),-row['start'],row['duration']-row['start'],'자막 끝');text=str(sub.get('text','')).strip()
   if end<=start:raise ValueError('자막 종료는 시작보다 뒤여야 합니다.')
   if len(text)>500:raise ValueError('한 자막은 500자까지 입력하세요.')
   if text and row['start']+end>a and row['start']+start<b:captions.append({'start':row['start']+start,'end':row['start']+end,'text':text})
  old_splits=json.loads(row['edit_data']or'{}').get('timeline_splits',[])
  splits=[finite(x,-row['start'],row['duration']-row['start'],'분할 위치')+row['start']for x in data.get('timeline_splits',[x-row['start']for x in old_splits])]
  removed=[]
  for pair in data.get('removed_ranges',[[x-row['start'],y-row['start']]for x,y in json.loads(row['edit_data']or'{}').get('removed_ranges',[])]):
   if not isinstance(pair,list)or len(pair)!=2:raise ValueError('삭제 구간을 확인하세요.')
   lo=finite(pair[0],-row['start'],row['duration']-row['start'],'삭제 시작')+row['start'];hi=finite(pair[1],-row['start'],row['duration']-row['start'],'삭제 끝')+row['start']
   if hi<=lo:raise ValueError('삭제 구간 끝은 시작보다 뒤여야 합니다.')
   removed.append([lo,hi])
  old_sequence=json.loads(row['edit_data']or'{}').get('sequence')
  sequence_raw=data.get('sequence',None if old_sequence is None else[{**x,'a':x['start']-row['start'],'b':x['end']-row['start']}for x in old_sequence]);sequence=None
  if sequence_raw is not None:
   if not isinstance(sequence_raw,list)or len(sequence_raw)>5000:raise ValueError('편집 시퀀스를 확인하세요.')
   sequence=[]
   for item in sequence_raw:
    lo=finite(item.get('a'),-row['start'],row['duration']-row['start'],'클립 소스 시작')+row['start'];hi=finite(item.get('b'),-row['start'],row['duration']-row['start'],'클립 소스 끝')+row['start']
    if hi<=lo:raise ValueError('클립 끝은 시작보다 뒤여야 합니다.')
    lo,hi=max(a,lo),min(b,hi)
    if hi>lo:sequence.append({'start':lo,'end':hi,'gap':bool(item.get('gap',False)),'mute':bool(item.get('mute',False)),'id':str(item.get('id',''))[:100]})
   if not sequence:raise ValueError('재생할 장면이 없습니다. 실행 취소하거나 장면을 붙여넣으세요.')
  if sequence is None and not T.exclude([(a,b)],removed):raise ValueError('전체 영상을 지울 수는 없습니다. 클립 삭제는 휴지통을 이용하세요.')
  captions=__import__('subtitle_layout').normalize(captions)
  previous=json.loads(row['edit_data']or'{}')
  pending=added_ranges(a,b,row['start'],row['end'],previous.get('pending_captions',[]))
  from caption_rework import completed_ranges
  pending=T.exclude(pending,completed_ranges(int(cid),int(rev),data.get('caption_job')))
  pos=data.get('caption_position',json.loads(row['edit_data']or'{}').get('caption_position',{}))
  caption_position={'x':finite(pos.get('x',540),0,1080,'자막 가로 위치'),'y':finite(pos.get('y',1360),100,1900,'자막 세로 위치')}
  silence_cut=T.settings(data.get('silence_cut',json.loads(row['edit_data']or'{}').get('silence_cut')))
  if silence_cut['enabled']and not pending and not T.ranges(b-a,[{**s,'start':s['start']-a,'end':s['end']-a}for s in captions],silence_cut):raise ValueError('자막이 있는 구간이 없습니다. 자막을 추가하거나 무자막 컷을 꺼주세요.')
  c.execute('INSERT INTO edits(clip,start,end,title)VALUES(?,?,?,?)',(cid,row['start'],row['end'],row['title']))
  c.execute("UPDATE clips SET start=?,end=?,title=?,rev=rev+1,state='render',note='',approved_rev=0,hold=1,edit_priority=?,edit_data=?,attempts=0,retry_at=0 WHERE id=?",(a,b,title,time.time(),json.dumps({'captions':captions,'visual':visual,'silence_cut':silence_cut,'caption_position':caption_position,'pending_captions':pending,'removed_ranges':removed,'timeline_splits':sorted(set(splits)),'sequence':sequence},ensure_ascii=False),cid))
 return {'id':cid,'rev':int(rev)+1,'start':a,'end':b,'title':title}

def at(visual,second):
 return next((cut for cut in visual.get('cuts',[])if cut['from']<=second<cut['to']),visual)

def windows(visual,length):
 borders=sorted({0.0,float(length),*[float(n)for cut in visual.get('cuts',[])for n in[cut['from'],cut['to']]]})
 result=[]
 for a,b in zip(borders,borders[1:]):
  if b>a:result.append((a,b,at(visual,(a+b)/2)))
 return result
