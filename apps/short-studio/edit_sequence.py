"""Ordered source-edit sequence, shared by saved MP4 composition."""
import math
import cut_timing as T

def plan(custom,start,end,captions,fps=30):
 length=end-start;auto=T.ranges(length,captions,custom.get('silence_cut'))
 if custom.get('sequence')is None:
  return [{'a':a,'b':b,'gap':False}for a,b in T.exclude(auto,[(x-start,y-start)for x,y in custom.get('removed_ranges',[])])]
 out=[]
 for clip in custom['sequence']:
  a=max(0,round((float(clip['start'])-start)*fps)/fps);b=min(math.floor(length*fps+1e-6)/fps,round((float(clip['end'])-start)*fps)/fps)
  if b<=a:continue
  if clip.get('gap'):out.append({'a':a,'b':b,'gap':True,'mute':True});continue
  for x,y in auto:
   lo,hi=max(x,a),min(y,b)
   if hi>lo:out.append({'a':lo,'b':hi,'gap':False,'mute':bool(clip.get('mute',False))})
 return out

def captions_for_plan(captions,entries):
 out=[];offset=0
 for item in entries:
  a,b=item['a'],item['b']
  if not item.get('gap'):
   for sub in captions:
    lo=max(a,float(sub['start']));hi=min(b,float(sub['end']))
    if hi>lo:out.append({**sub,'start':offset+lo-a,'end':offset+hi-a})
  offset+=b-a
 return out
