"""Actual midseason-only render, image/audio alignment, and app restart verification."""
import copy
import hashlib
import json
import tempfile
import time
from fractions import Fraction
from pathlib import Path
from reference import ROOT,SOURCE,Midseason
from engine import from_reference,kept,save,load,srt,split,new_video
from video import av,np,render,image_at,draw,audio_at,silence_ranges,suggest

ref=Midseason();before=hashlib.sha256(SOURCE.read_bytes()).hexdigest()
dest=ROOT/'exports'/('검증_'+time.strftime('%Y%m%d_%H%M%S'));dest.mkdir()
p=from_reference(ref,ref.main[0]['id'],0,5)
save(dest/'미드시즌_실제구간.json',p,ref)
(dest/'미드시즌_실제자막.srt').write_text(srt(p),encoding='utf-8-sig')
receipt=render(p,dest/'미드시즌_실제구간.mp4',ref)
with av.open(str(dest/'미드시즌_실제구간.mp4')) as c:
    frames=list(c.decode(video=0));assert len(frames)==300
    first=frames[0].to_image();first.save(dest/'자막확인.jpg')
clip=kept(p)[0];target=draw(image_at(clip['path'],clip['source_frame']/60),p,clip['caption'])
mae=float(np.abs(np.asarray(first,dtype=float)-np.asarray(target,dtype=float)).mean());assert mae<15,mae
samples=min(48000,round(clip['frames']/60*48000))
expected=audio_at(clip['path'],clip['source_frame']/60,samples/48000,samples)
actual=audio_at(dest/'미드시즌_실제구간.mp4',0,samples/48000,samples)
corr=float(np.corrcoef(expected.flatten(),actual.flatten())[0,1]) if expected.std()>.00001 else None
assert corr is None or corr>.9,corr
cancel_path=dest/'취소검증.mp4'
try:render(p,cancel_path,ref,cancel=lambda:True)
except InterruptedError:pass
else:raise AssertionError('cancel failed')
assert not cancel_path.exists() and not list(dest.glob('.render-*'))
try:render(p,dest/'미드시즌_실제구간.mp4',ref)
except ValueError:pass
else:raise AssertionError('overwrite allowed')
source=next(c['path'] for c in p['clips'] if c['path'])
fresh=new_video(ref,ref.main[0]['id'],source,600,4)
proposal=suggest(fresh,ref);assert all(c['keep'] for c in proposal['clips'])
audio=np.ones((2,192000),dtype=np.float32)*.1;audio[:,48000:105600]=0
quiet=silence_ranges(audio,-38,.6,.1);assert len(quiet)==1 and abs(quiet[0][0]-1.1)<.021
# Test the app's callbacks with an isolated autosave location.
import app
with tempfile.TemporaryDirectory() as d:
    app.EXPORTS=Path(d);app.SESSION=Path(d)/'session.json'
    a=app.Studio();a.withdraw();a.update();a.adopt(fresh);a.position.set(1);a.split()
    cid=a.plan['clips'][0]['id'];a.table.selection_set(cid);a.selected();a.caption.delete('1.0','end');a.caption.insert('1.0','미드시즌 새 자막');a.apply_caption()
    deadline=time.monotonic()+20
    while a.busy and time.monotonic()<deadline:a.update();time.sleep(.04)
    assert not a.busy
    assert a.plan['clips'][0]['caption']=='미드시즌 새 자막'
    a.toggle();assert not a.plan['clips'][0]['keep'];a.undo();assert a.plan['clips'][0]['keep'];a.redo();assert not a.plan['clips'][0]['keep'];a.close()
    b=app.Studio();b.withdraw();b.update();assert not b.plan['clips'][0]['keep'];assert b.plan['clips'][0]['caption']=='미드시즌 새 자막';b.close()
assert before==hashlib.sha256(SOURCE.read_bytes()).hexdigest()
result=dict(reference='미드시즌.prproj',source_unchanged=True,reference_render=receipt,
            actual_frames=300,caption_frame_mae=mae,audio_correlation=corr,srt=True,
            silence_candidates_kept=True,synthetic_silence_padding=True,cancel_cleanup=True,
            overwrite_blocked=True,gui_edit_undo_redo_restart=True)
(dest/'검증결과.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(result,ensure_ascii=False,indent=2))
