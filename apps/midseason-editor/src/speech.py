"""Local-only Korean caption drafts. Style statistics come exclusively from Midseason."""
import copy
import os
import sys
import uuid
from fractions import Fraction
from pathlib import Path
from reference import ROOT
from engine import validate,kept,fps,profile_info
from video import av,np,audio_at

MODEL=ROOT/'.models/whisper-medium' if (ROOT/'.models/whisper-medium/model.bin').is_file() else ROOT/'.models/whisper-small'
_model=None


def available():return (MODEL/'model.bin').is_file() and (ROOT/'.speech/faster_whisper').is_dir()


def waveform(plan,cancel=lambda:False):
    rate=fps(plan);pieces=[]
    for c in kept(plan):
        if cancel():raise InterruptedError('받아쓰기를 취소했습니다.')
        if c['blocked']:raise ValueError(c['blocked'])
        duration=float(Fraction(c['frames'],1)/rate);count=round(duration*48000)
        pieces.append(audio_at(c['path'],float(Fraction(c['source_frame'],1)/rate),duration,count,cancel) if c['path'] else np.zeros((2,count),np.float32))
    if not pieces:raise ValueError('유지 중인 컷이 없습니다.')
    raw=np.concatenate(pieces,axis=1);resampler=av.AudioResampler(format='fltp',layout='mono',rate=16000)
    converted=[]
    for offset in range(0,raw.shape[1],48000):
        if cancel():raise InterruptedError('받아쓰기를 취소했습니다.')
        f=av.AudioFrame.from_ndarray(np.ascontiguousarray(raw[:,offset:offset+48000]),format='fltp',layout='stereo');f.sample_rate=48000
        for f2 in resampler.resample(f):converted.append(f2.to_ndarray().flatten())
    for f2 in resampler.resample(None):converted.append(f2.to_ndarray().flatten())
    return np.concatenate(converted).astype(np.float32)


def apply_segments(plan,segments):
    """Split retained clips along caption boundaries; preserve source mapping and exclusions."""
    from studio_terms import correct
    segments=[{**s,'text':correct(s['text'])} for s in segments]
    p=copy.deepcopy(plan);rate=fps(p);out={c['id']:c for c in kept(p)};result=[]
    for c in p['clips']:
        if not c['keep']:result.append(c);continue
        start=out[c['id']]['output_frame'];end=start+c['frames'];bounds={0,c['frames']}
        spans=[]
        for segment in segments:
            a=max(start,round(segment['start']*rate));b=min(end,round(segment['end']*rate))
            if b>a:spans.append((a-start,b-start,segment['text']));bounds.update([a-start,b-start])
        bounds=sorted(bounds)
        for a,b in zip(bounds,bounds[1:]):
            part=copy.deepcopy(c);part['id']=uuid.uuid4().hex;part['frames']=b-a;part['source_frame']+=a
            part['caption']='\n'.join(dict.fromkeys(t for lo,hi,t in spans if lo<=(a+b)/2<hi))
            part['asr_draft']=True;part['reason']='로컬 받아쓰기 초안 · 오인식 검토 필요'
            result.append(part)
    p['clips']=result;p['transcription']=dict(engine='faster-whisper',local_only=True,language='ko',segments=segments)
    return p


def transcribe(plan,ref,progress=lambda p:None,cancel=lambda:False):
    global _model
    plan=validate(plan,ref)
    if not plan.get('input_path'):raise ValueError('새 본인 영상에서 받아쓰기를 사용하세요. 미드시즌 원본 자막은 그대로 보존합니다.')
    if not available():raise ValueError('로컬 받아쓰기 모델이 준비되지 않았습니다.')
    sys.path.insert(0,str(ROOT/'.speech'))
    os.environ['HF_HUB_OFFLINE']='1';os.environ['HF_HUB_DISABLE_TELEMETRY']='1'
    from faster_whisper import WhisperModel
    sound=waveform(plan,cancel);progress(.15)
    if _model is None:_model=WhisperModel(str(MODEL),device='cpu',compute_type='int8',cpu_threads=8,num_workers=1,local_files_only=True)
    if cancel():raise InterruptedError('받아쓰기를 취소했습니다.')
    info=profile_info(ref,plan['profile_id']);target_chars=max(12,min(36,round(info['caption_char_median'])))
    target_duration=max(1.0,min(5.0,float(info['caption_duration_median'])))
    segments,_=_model.transcribe(sound,language='ko',beam_size=3,word_timestamps=True,vad_filter=True,
                                condition_on_previous_text=False,initial_prompt='오버워치 미드시즌 패치',
                                vad_parameters=dict(min_silence_duration_ms=400))
    drafts=[]
    for seg in segments:
        if cancel():raise InterruptedError('받아쓰기를 취소했습니다.')
        words=seg.words or []
        if not words:
            if seg.text.strip():drafts.append(dict(start=float(seg.start),end=float(seg.end),text=seg.text.strip()))
        else:
            text='';start=None;end=None
            for word in words:
                if start is None:start=float(word.start)
                text+=word.word;end=float(word.end)
                if len(text.strip())>=target_chars or end-start>=target_duration:
                    if text.strip() and end>start:drafts.append(dict(start=start,end=end,text=text.strip()))
                    text='';start=None
            if start is not None and text.strip() and end>start:drafts.append(dict(start=start,end=end,text=text.strip()))
        progress(min(.98,.15+.8*float(seg.end)/max(.001,len(sound)/16000)))
    p=apply_segments(plan,drafts);p['transcription']['caption_target_chars']=target_chars;p['transcription']['caption_target_seconds']=target_duration
    p['transcription']['model']=MODEL.name
    progress(1);return p


if __name__=='__main__':
    import json,time
    from reference import Midseason
    from engine import new_video,save,srt
    ref=Midseason();row=next(r for r in ref.rows if r['sequence']==ref.main[0]['name'] and r['kind']=='video' and r['track']==0 and r['source'].endswith('.mp4'))
    p=new_video(ref,ref.main[0]['id'],row['source'],row['source_in'],12)
    started=time.monotonic();out=transcribe(p,ref)
    folder=ROOT/'exports'/('받아쓰기검증_'+time.strftime('%Y%m%d_%H%M%S'));folder.mkdir()
    save(folder/'초안.json',out,ref);(folder/'자막.srt').write_text(srt(out),encoding='utf-8-sig')
    result=dict(seconds=time.monotonic()-started,model=MODEL.name,segments=out['transcription']['segments'],source='미드시즌 연결 원본의 12초',local_only=True)
    (folder/'검증결과.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(result,ensure_ascii=False,indent=2))
