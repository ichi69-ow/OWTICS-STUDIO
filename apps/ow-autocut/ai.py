"""Local inference only. Models are fetched once; no video is uploaded."""
import difflib
import re
import numpy as np
from core import merge
from media import frame_stream, Cancelled
from hardware import with_device_retry, release_gpu, whisper_compute_type
from glossary import select_terms, bounded_prompt, entries, normalize

PROMPTS={
 'game':[
  'A live Overwatch esports round in active play, heroes fighting around the objective with the live HUD.',
  'An Overwatch live match in progress, first person weapon view and objective indicators.',
  'A tournament spectator view of an active Overwatch team fight, abilities and eliminations on screen.',
  'The current live Overwatch round is underway, teams contesting the objective, not a replay.'],
 'break':[
  'An Overwatch round pause screen, countdown or scoreboard while players wait between rounds; no active fight.',
  'An Overwatch technical pause during a tournament match, paused game and waiting players.',
  'Players selecting heroes or waiting in spawn before the next Overwatch round begins.',
  'An esports broadcast intermission between maps, schedule or sponsor screen, no live round.'],
 'other':[
  'A replay or highlight package from a previous Overwatch fight, not the current live round.',
  'An esports analyst desk with commentators talking on camera.',
  'A wide tournament audience shot without an interview or active match.',
  'A streamer speaking to viewers on camera in a room.']}
PROMPTS['interview']=[
  'A post-match interview with an Overwatch esports player on stage after the match.',
  'An esports presenter interviewing a player immediately after an Overwatch match.',
  'A close-up of a professional Overwatch player answering interview questions after a game.',
  'A live tournament broadcast interview with players after the final round.']

def screens(source,duration,cfg,stop,log):
    return with_device_retry(lambda device:_screens(source,duration,cfg,stop,log,device),cfg.device,log,"화면 분석")

def _screens(source,duration,cfg,stop,log,device):
    import torch
    import open_clip
    from PIL import Image
    log('화면 모델 준비 — 처음에는 모델 다운로드로 시간이 걸립니다.')
    model,_,prep=open_clip.create_model_and_transforms('ViT-B-32',pretrained='laion2b_s34b_b79k',device=device)
    model.eval(); tokenizer=open_clip.get_tokenizer('ViT-B-32')
    labels=list(PROMPTS); texts=[p for label in labels for p in PROMPTS[label]]
    bounds={}; cursor=0
    for label in labels:
        bounds[label]=(cursor,cursor+len(PROMPTS[label])); cursor+=len(PROMPTS[label])
    with torch.inference_mode():
        features=model.encode_text(tokenizer(texts).to(device)); features/=features.norm(dim=-1,keepdim=True)
    results=[]
    for i,data in frame_stream(source,cfg.sample_seconds,stop):
        with torch.inference_mode():
            f=model.encode_image(prep(Image.frombytes('RGB',(384,216),data)).unsqueeze(0).to(device))
            f/=f.norm(dim=-1,keepdim=True); scores=(f@features.T)[0].tolist()
        # Maximum across a fixed set of prompts; scores are similarity, not confidence.
        values={label:max(scores[a:b]) for label,(a,b) in bounds.items()}
        results.append(dict(start=i*cfg.sample_seconds,end=min(duration,(i+1)*cfg.sample_seconds),**values))
        if i%12==0: log(f'화면 분석 {min(100,(i+1)*cfg.sample_seconds/duration*100):.0f}%')
    if not results or results[-1]['end']<duration-cfg.sample_seconds*1.5:
        raise RuntimeError('전체 화면 분석을 완료하지 못했습니다. 삭제 계획을 만들지 않습니다.')
    del model,features,f; release_gpu()
    return results

def game_audio_evidence(program_wav,mic_wav,duration,cfg,stop,log):
    """Estimate game-only loudness from the program mix minus the isolated mic."""
    from scipy.io import wavfile
    import math
    sr,program=wavfile.read(program_wav,mmap=True)
    mic_sr,mic=wavfile.read(mic_wav,mmap=True)
    if sr!=mic_sr or sr!=16000:
        raise RuntimeError('게임 소리와 마이크 파형의 시간축이 맞지 않습니다.')
    step=max(1.0,float(cfg.sample_seconds)); windows=int(math.ceil(duration/step))
    program_levels=[]; mic_levels=[]
    def rms(data,a,b):
        x=np.asarray(data[a:b:4],dtype=np.float32)
        if x.ndim>1:x=x.mean(axis=1)
        if np.issubdtype(data.dtype,np.integer):
            x/=max(abs(np.iinfo(data.dtype).min),np.iinfo(data.dtype).max)
        return float(np.sqrt(np.mean(x*x)+1e-12)) if x.size else 0.0
    for i in range(windows):
        if stop.is_set():raise Cancelled()
        a=int(i*step*sr);b=min(len(mic),int((i+1)*step*sr))
        program_levels.append(rms(program,a,min(b,len(program))))
        mic_levels.append(rms(mic,a,b))
    # Estimate how loudly the isolated mic appears in the program mix, then
    # remove its estimated power so commentary alone is not called game audio.
    ratios=[p/m for p,m in zip(program_levels,mic_levels) if m>=.012 and p>0]
    voice_gain=float(np.quantile(ratios,.2)) if ratios else 1.0
    voice_gain=max(.15,min(5.0,voice_gain))
    residual=[math.sqrt(max(p*p-(voice_gain*m)**2,0.0))
              for p,m in zip(program_levels,mic_levels)]
    threshold=max(.025,float(np.quantile(residual,.3))*1.25)
    log(f'게임 소리 판정: 마이크 기여 추정 제거 / 기준 {threshold:.3f}')
    return [dict(game_sound=(v>=threshold),game_audio_rms=round(v,5)) for v in residual]

def mixed_audio_evidence(wav,samples,speech_spans,stop,log):
    """Use low-speech portions of a mixed track as a cautious game-audio hint."""
    from scipy.io import wavfile
    sr,data=wavfile.read(wav,mmap=True)
    if sr!=16000: raise RuntimeError('분석 오디오가 16kHz가 아닙니다.')
    result=[]
    for i,row in enumerate(samples):
        if stop.is_set(): raise Cancelled()
        a,b=float(row['start']),float(row['end']); duration=max(.001,b-a)
        voiced=sum(max(0.0,min(b,y)-max(a,x)) for x,y in speech_spans)
        if voiced/duration>.30:
            result.append(dict(game_audio_rms=None,game_sound=False)); continue
        x=np.asarray(data[int(a*sr):int(b*sr):4],dtype=np.float32)
        if np.issubdtype(data.dtype,np.integer): x/=max(abs(np.iinfo(data.dtype).min),np.iinfo(data.dtype).max)
        level=float(np.sqrt(np.mean(x*x)+1e-12)) if x.size else 0.0
        result.append(dict(game_audio_rms=round(level,5),game_sound=False))
        if i%1000==0: log(f'혼합 오디오 비발화 구간 분석 {i+1}/{len(samples)}')
    measured=[r['game_audio_rms'] for r in result if r['game_audio_rms'] is not None]
    threshold=float(np.quantile(measured,.6)) if measured else float('inf')
    for r in result:
        if r['game_audio_rms'] is not None: r['game_sound']=r['game_audio_rms']>=threshold
    log('혼합 오디오 판정: 발화와 겹치는 구간을 제외한 음량 참고치 사용')
    return result

def read_wav(path):
    from scipy.io import wavfile
    sr,data=wavfile.read(path,mmap=True)
    if sr!=16000 or data.ndim!=1: raise ValueError('분석 오디오는 16kHz mono여야 합니다.')
    return data

def audio_slice(data,a,b):
    return np.asarray(data[max(0,int(a*16000)):min(len(data),int(b*16000))],dtype=np.float32)/32768

def vad(wav,stop,log):
    from faster_whisper.vad import get_speech_timestamps, VadOptions
    data=read_wav(wav); duration=len(data)/16000; spans=[]
    # 5-minute blocks bound memory; 1-second overlap protects block boundaries.
    for start in range(0,int(duration)+1,299):
        if stop.is_set(): raise Cancelled()
        audio=audio_slice(data,start,min(duration,start+300))
        if not len(audio): continue
        rows=get_speech_timestamps(audio,VadOptions(threshold=.5,min_speech_duration_ms=250,min_silence_duration_ms=500,speech_pad_ms=150))
        spans.extend([[start+r['start']/16000,start+r['end']/16000] for r in rows])
        log(f'발화 구간 분석 {min(100,(start+300)/duration*100):.0f}%')
    del data
    return merge(spans,.15)

class Speaker:
    def __init__(self,reference,log,device):
        import torch
        from transformers import Wav2Vec2FeatureExtractor, WavLMForXVector
        self.torch=torch; self.device=device
        log('목소리 비교 모델 준비 — 혼합 음성에서는 판별이 틀릴 수 있습니다.')
        self.extractor=Wav2Vec2FeatureExtractor.from_pretrained('microsoft/wavlm-base-plus-sv')
        self.model=WavLMForXVector.from_pretrained('microsoft/wavlm-base-plus-sv').eval().to(device)
        data=read_wav(reference)
        # Trimmed non-silent, sole-speaker reference is required by the UI/guide.
        if len(data)<16000*5: raise ValueError('목소리 샘플은 최소 5초, 권장 15~30초입니다.')
        embeddings=[]
        for a in range(0,min(len(data)//16000,60)-2,5):
            embeddings.append(self.embed(audio_slice(data,a,a+5)))
        self.reference=torch.stack(embeddings).mean(dim=0)
        self.reference=self.reference/self.reference.norm()
        del data
    def embed(self,audio):
        inputs=self.extractor(audio,sampling_rate=16000,return_tensors='pt',padding=True).to(self.device)
        with self.torch.inference_mode():
            emb=self.model(**inputs).embeddings[0]
        return (emb/emb.norm()).cpu()
    def score(self,audio): return float((self.embed(audio)*self.reference).sum())

def identify(wav,spans,reference,cfg,stop,log):
    if cfg.mode in ('mic','all'):
        return [dict(start=a,end=b,speaker='self',score=None) for a,b in spans]
    return with_device_retry(lambda device:_identify(wav,spans,reference,cfg,stop,log,device),cfg.device,log,'목소리 비교')

def _identify(wav,spans,reference,cfg,stop,log,device):
    data=read_wav(wav); verifier=Speaker(reference,log,device); result=[]
    total=sum(max(1,int((b-a)/5)+1) for a,b in spans); count=0
    for a,b in spans:
        x=a
        while x<b:
            if stop.is_set(): raise Cancelled()
            y=min(b,x+5)
            if y-x<1.5:
                score=None; who='unknown'
            else:
                score=verifier.score(audio_slice(data,x,y))
                who='self' if score>=cfg.speaker_accept else ('other' if score<cfg.speaker_reject else 'unknown')
            result.append(dict(start=x,end=y,speaker=who,score=score))
            x=y; count+=1
            if count%20==0: log(f'목소리 비교 {min(100,count/total*100):.0f}%')
    del verifier,data; release_gpu()
    return result

def transcribe(wav,spans,cfg,dictionary,stop,log,context="",online=None,candidate_sink=None):
    return with_device_retry(lambda device:_transcribe(wav,spans,cfg,dictionary,stop,log,context,device,online,candidate_sink),cfg.device,log,"한국어 자막")

def _entity_identity(word,dictionary,candidate_terms):
    """Return an entity key for exact names, aliases, or cautious near-matches."""
    token=normalize(word)
    if not token:return None
    alias_map={}
    for item in entries(dictionary):
        canonical=normalize(item.get('canonical',''))
        if not canonical:continue
        for alias in [item.get('canonical','')]+item.get('aliases',[]):
            alias_norm=normalize(alias)
            if alias_norm:alias_map[alias_norm]=canonical
            # Korean transcripts often omit the team prefix ("리퀴드") or
            # split English team names into separate ASR words.
            for part in re.findall(r'[가-힣A-Za-z0-9]+',alias):
                part_norm=normalize(part)
                if len(part_norm)>=2:alias_map.setdefault(part_norm,canonical)
    if token in alias_map:return alias_map[token]
    # Korean particles can be attached to a recognized name.
    for suffix in ('선수는','선수가','선수','팀은','팀이','팀','은','는','가','이','를','을','의','도','와','과'):
        if token.endswith(suffix) and len(token)>len(suffix)+1:
            base=token[:-len(suffix)]
            if base in alias_map:return alias_map[base]
            token=base;break
    for candidate in candidate_terms:
        c=normalize(candidate)
        if len(c)>=2 and abs(len(c)-len(token))<=2 and (c in token or token in c):
            return 'candidate:'+c
    for alias,canonical in alias_map.items():
        if len(alias)>=3 and abs(len(alias)-len(token))<=2 and difflib.SequenceMatcher(None,token,alias).ratio()>=.78:
            return canonical
    return None

def _sentence_window(segments,at):
    """Find the short sentence containing an uncertain entity time."""
    for seg in segments:
        words=seg.words or []
        if not words:continue
        if at < seg.start-.25 or at > seg.end+.25:continue
        index=min(range(len(words)),key=lambda i:abs((words[i].start+words[i].end)/2-at))
        left=index
        while left>0 and not words[left-1].word.rstrip().endswith(('.', '?','!','。','？','！')):
            left-=1
        right=index
        while right+1<len(words) and not words[right].word.rstrip().endswith(('.', '?','!','。','？','！')):
            right+=1
        a,b=words[left].start,words[right].end
        if 0 < b-a <= 8.0:return a,b
        # A punctuation-free long ASR segment should not hide a whole paragraph.
        return max(seg.start,at-1.5),min(seg.end,at+1.5)
    return max(0,at-1.5),at+1.5

def _ambiguous_entity_times(primary,alternate,dictionary,candidate_terms):
    """Flag only proper-name disagreements or low-confidence name candidates."""
    pwords=[w for seg in primary for w in (seg.words or [])]
    awords=[w for seg in alternate for w in (seg.words or [])]
    flagged=[]
    for word in pwords:
        center=(word.start+word.end)/2
        other=min(awords,key=lambda w:abs((w.start+w.end)/2-center),default=None)
        if other is not None and abs((other.start+other.end)/2-center)<=.55:
            left,right=normalize(word.word),normalize(other.word)
            same=left==right
            if not same:
                ek1=_entity_identity(word.word,dictionary,candidate_terms)
                ek2=_entity_identity(other.word,dictionary,candidate_terms)
                same=bool(ek1 and ek1==ek2)
                if not same and (ek1 or ek2):
                    flagged.append(center)
        for w in (word,other):
            if w is not None and getattr(w,'probability',1.0)<.50 and _entity_identity(w.word,dictionary,candidate_terms):
                flagged.append((w.start+w.end)/2)
    return sorted(set(round(x,3) for x in flagged))

def _transcribe(wav,spans,cfg,dictionary,stop,log,context,device,online=None,candidate_sink=None):
    from faster_whisper import WhisperModel
    compute=whisper_compute_type(device)
    log(f'한국어 자막 모델: {cfg.model} / {device} / {compute}')
    model=WhisperModel(cfg.model,device=device,compute_type=compute,cpu_threads= max(1,min(8,(__import__('os').cpu_count() or 4)//2)))
    data=read_wav(wav); words=[]; audit=[]
    # Context-aware chunks within accepted long speech groups; rerun doubtful chunks.
    chunks=[]
    for a,b in spans:
        group_start=a
        while a<b:
            end=min(a+25,b)
            chunks.append((a,end,max(group_start,a-.8),min(b,end+.8)))
            a=end
    if isinstance(dictionary,list):dictionary={'terms':dictionary}
    hint_audit=[]; proper_noun_candidates=[]
    for i,(core_a,core_b,a,b) in enumerate(chunks):
        if stop.is_set(): raise Cancelled()
        audio=audio_slice(data,a,b)
        # First decode is not biased by the full glossary. Retrieve only relevant
        # names and re-listen to the same audio with a bounded prompt.
        first=list(model.transcribe(audio,language='ko',beam_size=3,word_timestamps=True,
                    condition_on_previous_text=False,vad_filter=False)[0])
        draft=' '.join(seg.text.strip() for seg in first)
        from online import unknown_candidates
        candidates=unknown_candidates(first,dictionary,limit=12)[:12]
        chunk_candidates=[]
        for term in candidates:
            normalized=''.join(ch.lower() for ch in term if ch.isalnum())
            position=a
            for seg in first:
                match=next((w for w in (seg.words or [])
                            if normalized and normalized in ''.join(ch.lower() for ch in w.word if ch.isalnum())),None)
                if match is not None:
                    position=a+seg.start+match.start;break
            item=dict(term=term,start=position,end=b,example=draft[:180])
            proper_noun_candidates.append(item);chunk_candidates.append(item)
        if candidate_sink and chunk_candidates:candidate_sink(chunk_candidates)
        web_terms=[]
        if online is not None:
            for term in candidates[:3]:web_terms.extend(online.lookup(term))
        terms=list(dict.fromkeys(web_terms+select_terms(dictionary,draft,context,limit=36)))[:36]
        prompt,used=bounded_prompt(terms,getattr(model,'hf_tokenizer',None))
        second=list(model.transcribe(audio,language='ko',beam_size=5,word_timestamps=True,
                   initial_prompt=prompt,condition_on_previous_text=False,vad_filter=False)[0])
        hint_audit.append(dict(start=a,end=b,terms=used))
        t1=' '.join(s.text.strip() for s in first); t2=' '.join(s.text.strip() for s in second)
        similarity=difflib.SequenceMatcher(None,t1.replace(' ',''),t2.replace(' ','')).ratio()
        uncertain=similarity<.85 or any(s.avg_logprob<-.8 for s in first)
        chosen=first
        if similarity<.65 and second:
            chosen=second
            audit.append(dict(start=a,end=b,reason='사전 적용 후 변화가 커서 비편향 1차 인식 보존',first=t2,second=t1))
        if uncertain: audit.append(dict(start=a,end=b,reason='두 번의 음성 인식 결과 차이 또는 낮은 점수',first=t1,second=t2))
        alternate=second if chosen is first else first
        ambiguous=_ambiguous_entity_times(chosen,alternate,dictionary,candidates)
        suppressed_words=[]
        ambiguous_windows=[]
        all_chosen_words=[w for seg in chosen for w in (seg.words or [])]
        for at in ambiguous:
            x,y=_sentence_window(chosen,at)
            if y>x:ambiguous_windows.append((x,y))
            nearest=min(all_chosen_words,key=lambda w:abs((w.start+w.end)/2-at),default=None)
            if nearest is not None and abs((nearest.start+nearest.end)/2-at)<=.55:
                suppressed_words.append((nearest.start,nearest.end))
        for x,y in ambiguous_windows:
            sample=' '.join(seg.text.strip() for seg in chosen if seg.end>x and seg.start<y)
            audit.append(dict(start=a+x,end=a+y,reason='고유명사 후보 간 불일치 — 이름만 자막에서 제외, 주변 문장 보존',first=sample))
        for s in chosen:
            if s.no_speech_prob>.85:
                if s.avg_logprob<-.8:
                    audit.append(dict(start=a+s.start,end=a+s.end,reason='무음 환각 의심 — 자막에서 제외',first=s.text))
                    continue
                audit.append(dict(start=a+s.start,end=a+s.end,reason='무음 판정 점수가 높음 — 자막 확인',first=s.text))
            if not s.words and s.text.strip():
                start=max(a,a+s.start); end=min(b,a+s.end)
                center=(start+end)/2
                audit.append(dict(start=start,end=end,reason='단어별 시간 없음 — 구간 전체를 임시 자막으로 보존',first=s.text.strip()))
                if end>start and core_a<=center<core_b:
                    words.append(dict(start=start,end=end,word=s.text.strip(),probability=0.0))
                continue
            for w in s.words or []:
                start=max(a,a+w.start); end=min(b,a+w.end)
                center=(w.start+w.end)/2
                if any(x<=center<=y for x,y in suppressed_words):continue
                if end>start and core_a<=(start+end)/2<core_b:
                    words.append(dict(start=start,end=end,word=w.word,probability=w.probability))
                    if w.probability<.45: audit.append(dict(start=start,end=end,reason='단어 인식 점수 낮음',first=w.word))
        log(f'자막 작성·음성 재검수 {i+1}/{len(chunks)}')
    del data,model; release_gpu()
    return words,audit,hint_audit,proper_noun_candidates
