"""Caption-based keep ranges, in clip-relative source time."""
import math

def settings(raw=None):
 raw=raw or {};enabled=raw.get('enabled',False)
 if not isinstance(enabled,bool):raise ValueError('무자막 컷 사용 여부를 확인하세요.')
 def value(key,default,hi):
  try:v=float(raw.get(key,default))
  except(TypeError,ValueError):raise ValueError('무자막 컷 시간을 숫자로 입력하세요.')
  if not math.isfinite(v)or not 0<=v<=hi:raise ValueError('무자막 컷 시간 범위를 확인하세요.')
  return v
 return {'enabled':enabled,'padding':value('padding',.15,2),'min_gap':value('min_gap',.4,3)}

def ranges(length,captions,opts=None):
 opts=settings(opts)
 if not opts['enabled']:return [(0.,float(length))]
 spans=sorted((max(0.,float(s['start'])-opts['padding']),min(float(length),float(s['end'])+opts['padding']))for s in captions if str(s.get('text','')).strip()and float(s['end'])>0 and float(s['start'])<length)
 result=[]
 for a,b in spans:
  if b<=a:continue
  if result and a-result[-1][1]<=opts['min_gap']+1e-8:result[-1]=(result[-1][0],max(b,result[-1][1]))
  else:result.append((a,b))
 return result

def remap(captions,keep):
 result=[];offset=0.
 for a,b in keep:
  for sub in captions:
   lo=max(a,float(sub['start']));hi=min(b,float(sub['end']))
   if hi>lo:result.append({**sub,'start':offset+lo-a,'end':offset+hi-a})
  offset+=b-a
 return result


def exclude(keep,removed):
 out=list(keep)
 for x,y in removed:
  next_ranges=[]
  for a,b in out:
   if y<=a or x>=b:next_ranges.append((a,b));continue
   if x>a:next_ranges.append((a,min(x,b)))
   if y<b:next_ranges.append((max(y,a),b))
  out=next_ranges
 return out
