"""Short, sequential speech-caption pages with no overlapping blocks."""
import math,re,unicodedata
MAX_UNITS=28
MAX_SECONDS=3.0

def units(text):return sum(2 if unicodedata.east_asian_width(c)in'WF'else 1 for c in text)

def chunks(text):
 text=re.sub(r'\s+',' ',str(text)).strip();out=[];line=''
 for word in text.split(' '):
  pieces=[];part=''
  for char in word:
   if part and units(part+char)>MAX_UNITS:pieces.append(part);part=''
   part+=char
  if part:pieces.append(part)
  for piece in pieces:
   trial=(line+' '+piece).strip()
   if line and units(trial)>MAX_UNITS:out.append(line);line=piece
   else:line=trial
 if line:out.append(line)
 return out

def normalize(subs):
 groups=[]
 for s in sorted(subs,key=lambda x:(float(x['start']),float(x['end']))):
  a,b=float(s['start']),float(s['end']);text=str(s.get('text','')).strip()
  if not text or not math.isfinite(a+b)or b<=a:continue
  if groups and a<groups[-1]['end']-.001:
   g=groups[-1];g['end']=max(b,g['end'])
   if text not in g['texts']:g['texts'].append(text)
  else:groups.append({'start':a,'end':b,'texts':[text]})
 result=[]
 for g in groups:
  parts=chunks(' '.join(g['texts']));total=sum(units(p)for p in parts);cursor=g['start'];length=g['end']-g['start']
  for part in parts:
   span=length*units(part)/max(1,total);end=min(g['end'],cursor+span,cursor+MAX_SECONDS)
   if end>cursor:result.append({'start':round(cursor,4),'end':round(end,4),'text':part})
   cursor+=span
 return result

def from_words(words):
 out=[];current=[]
 def flush():
  if current:out.append({'start':current[0].start,'end':current[-1].end,'text':''.join(w.word for w in current).strip()});current.clear()
 for word in words:
  if not word.word.strip():continue
  if current and (word.end-current[0].start>MAX_SECONDS or word.start-current[-1].end>.45 or units(''.join(w.word for w in current)+word.word)>MAX_UNITS):flush()
  current.append(word)
  if re.search(r'[.!?。！？]$',word.word.strip()):flush()
 flush();return normalize(out)
