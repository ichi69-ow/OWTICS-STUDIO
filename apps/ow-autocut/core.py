"""Pure timeline math. All export positions are quantized to source frames."""
from dataclasses import dataclass
from bisect import bisect_left,bisect_right
from fractions import Fraction
from pathlib import Path
import json
import re
import difflib
import xml.etree.ElementTree as ET

VERSION = '0.2.2-alpha'

@dataclass
class Settings:
    mode: str = 'reference'  # reference / mic / all
    audio_track: int = 0
    mic_track: int = 1
    reference: str = ''
    sample_seconds: float = 2.0
    min_break: float = 25.0
    boundary_pad: float = 3.0
    talk_pad: float = 1.5
    long_talk: float = 12.0
    talk_gap: float = 2.5
    speaker_accept: float = 0.82
    speaker_reject: float = 0.65
    online_lookup: bool = True
    search_budget: int = 20
    device: str = 'auto'  # auto / cuda (required) / cpu
    video_encoder: str = 'auto'  # NVENC -> AMF -> Quick Sync -> CPU fallback
    model: str = 'large-v3'
    render: bool = True
    crf: int = 16
    font_size: int = 80
    watch_seconds: int = 120

def merge(spans, gap=0.0):
    out = []
    for a, b in sorted((float(a), float(b)) for a, b in spans if b > a):
        if out and a <= out[-1][1] + gap:
            out[-1][1] = max(b, out[-1][1])
        else:
            out.append([a, b])
    return out

def make_plan(duration, fps, samples, speech, cfg):
    # Aggregate noisy 2-second model outputs into 20-second match states.
    # Estimate the game-audio threshold from this recording's score-dominant
    # game and non-game samples so OBS gain does not require a fixed RMS.
    step=20.0
    rms=[s['game_audio_rms'] for s in samples if s.get('game_audio_rms') is not None]
    loud_game=sorted(s['game_audio_rms'] for s in samples
                     if s.get('game_audio_rms') is not None
                     and s['game']-max(s['break'],s['other'])>.01)
    loud_idle=sorted(s['game_audio_rms'] for s in samples
                     if s.get('game_audio_rms') is not None
                     and max(s['break'],s['other'])-s['game']>.01)
    if loud_game and loud_idle:
        qg=loud_game[min(len(loud_game)-1,int(len(loud_game)*.25))]
        qi=loud_idle[min(len(loud_idle)-1,int(len(loud_idle)*.75))]
        audio_threshold=(qg+qi)/2
    elif rms:
        ordered=sorted(rms); audio_threshold=ordered[int(len(ordered)*.45)]
    else:
        audio_threshold=float('inf')
    buckets=[]
    for start in range(0,int(duration+step),int(step)):
        rows=[s for s in samples if s['start']<start+step and s['end']>start]
        if not rows: continue
        visual=sum(s['game']>=max(s['break'],s['other']) for s in rows)/len(rows)
        interview=sum(s.get('interview',0)>=max(s['game'],s['break'],s['other'])-.01
                      and s.get('interview',0)>=.20 for s in rows)/len(rows)
        measured=[s['game_audio_rms'] for s in rows if s.get('game_audio_rms') is not None]
        sound=(sum(v>=audio_threshold for v in measured)/len(measured)
               if measured else 0.0)
        margin=sum(s['game']-max(s['break'],s['other']) for s in rows)/len(rows)
        buckets.append(dict(start=float(start),end=min(duration,start+step),
                            visual=visual,sound=sound,margin=margin,interview=interview))
    # A sustained 140-second low-game state catches pauses, set breaks, and
    # replay-heavy intermissions despite brief loud effects or score flicker.
    macro_idle=[]; count=max(1,round(140.0/step))
    for i in range(max(0,len(buckets)-count+1)):
        w=buckets[i:i+count]
        if (sum(x['visual'] for x in w)/len(w)<.20
                and sum(x['sound'] for x in w)/len(w)<.55):
            macro_idle.append([w[0]['start'],w[-1]['end']])
    macro_idle=merge(macro_idle)
    active=[]
    for x in buckets:
        live=(x['visual']>=.20 or (x['sound']>=.50 and x['margin']>=-.025))
        in_macro=any(a<=x['start'] and x['end']<=b for a,b in macro_idle)
        # Strong game-frame dominance always wins over the long-window pause
        # detector; quiet moments during real play must remain in the edit.
        if x['visual'] >= .50 or (live and not in_macro):
            active.append([x['start'],x['end']])
    active=merge(active,step)
    active=[p for p in active if p[1]-p[0]>=60.0]
    # Do not mistake pre-match screens/music for gameplay. Require one minute
    # of game-dominant visuals before declaring that the first match began.
    visual_runs=merge([[x['start'],x['end']] for x in buckets if x['visual']>=.70],step)
    first_game=next((a for a,b in visual_runs if b-a>=60.0),active[0][0] if active else duration)
    active=[[max(a,first_game),b] for a,b in active if b>first_game]
    talks=long_talks(speech,cfg)
    keep=[[max(0,a-cfg.boundary_pad),min(duration,b+cfg.boundary_pad)] for a,b in active]
    # Preserve post-match player interviews even when the gameplay has ended.
    interview_spans=merge([[x['start'],x['end']] for x in buckets if x['interview']>=.35],30.0)
    keep += [[max(0,a-cfg.boundary_pad),min(duration,b+cfg.boundary_pad)]
             for a,b in interview_spans]
    # Before the first live match, preserve meaningful commentary only.
    keep += [[max(0,a-cfg.talk_pad),min(first_game,b+cfg.talk_pad)]
             for a,b in talks if a<first_game and min(first_game,b)>a]
    # Shorter inter-round pauses keep long commentary. Long pauses/set breaks
    # of 150 seconds or more are removed in full, including replay audio.
    for (_,end),(start,_) in zip(active,active[1:]):
        if start-end<150.0:
            keep += [[max(end,a-cfg.talk_pad),min(start,b+cfg.talk_pad)]
                     for a,b in talks if b>end and a<start and min(start,b)>max(end,a)]
    keep=merge(keep)
    total = int(duration*fps)
    qkeep = merge([[max(0, int(a*fps)), min(total, int(round(b*fps)))] for a,b in keep])
    timeline = []
    dest = 0
    for a,b in qkeep:
        a,b = int(a),int(b)
        if b <= a: continue
        timeline.append({'source_in':a,'source_out':b,'start':dest,'end':dest+b-a})
        dest += b-a
    return timeline

def remap(a, b, plan, fps):
    parts=[]
    for p in plan:
        x,y=max(a,p['source_in']/fps), min(b,p['source_out']/fps)
        if y>x:
            parts.append((p['start']/fps+x-p['source_in']/fps,
                          p['start']/fps+y-p['source_in']/fps))
    return parts

def long_talks(speech, cfg):
    accepted = [(s['start'],s['end']) for s in speech if s['speaker']=='self']
    # Require actual voiced duration as well as wall-clock span.
    groups=merge(accepted,cfg.talk_gap)
    return [[a,b] for a,b in groups if b-a>=cfg.long_talk and
            sum(max(0,min(b,y)-max(a,x)) for x,y in accepted)>=cfg.long_talk*.55]

def _jamo_units(value):
    cho='ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ'
    jung='ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ'
    jong=' ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ'
    tense={'ㄲ':'ㄱ','ㄸ':'ㄷ','ㅃ':'ㅂ','ㅆ':'ㅅ','ㅉ':'ㅈ'}
    out=[]
    for char in value:
        code=ord(char)-0xAC00
        if 0<=code<11172:
            first=cho[code//588]; middle=jung[(code%588)//28]; final=jong[code%28]
            out.extend((tense.get(first,first),middle))
            if final.strip():out.append(final)
        else:out.append(char.lower())
    return ''.join(out)

def clean_caption_text(value):
    """Remove SRT cue metadata accidentally recognized as spoken caption text."""
    text=str(value or '')
    # The recognition prompt can occasionally leak its glossary heading into speech.
    text=re.sub(r'고유\s*명사\s*(?:참조|참고)(?:\s*[:：])?',' ',text)
    # A cue number often sticks to the start time when a recognizer leaks a
    # serialized subtitle block into its transcript.
    text=re.sub(r'(?<!\S)\d{1,5}\s+(?=\d{1,2}:\d{2}(?::\d{2})?[,.]\d{1,3}\s*-->)',' ',text)
    text=re.sub(r'(?<!\d)\d{1,2}:\d{2}(?::\d{2})?[,.]\d{1,3}\s*-->\s*\d{1,2}:\d{2}(?::\d{2})?[,.]\d{1,3}(?!\d)',' ',text)
    # Also remove standalone millisecond timecodes left without an arrow.
    text=re.sub(r'(?<!\d)\d{1,2}:\d{2}(?::\d{2})?[,.]\d{1,3}(?!\d)',' ',text)
    return re.sub(r'\s+',' ',text).strip()

def _collapse_duplicate_name_endings(text,dictionary):
    """Collapse a repeated final syllable only when it follows a known name."""
    if not isinstance(dictionary,dict):return text
    particles=('들한테','들에서','들까지','들부터','들이','들은','들을','들도','들만','들과','들의','들',
               '에게','한테','에서','으로','까지','부터','하고','인데','은','는','이','가','을','를',
               '의','도','만','과','와','로','랑','야','죠','요','네')
    particle_re='|'.join(map(re.escape,sorted(particles,key=len,reverse=True)))
    names=set()
    for item in dictionary.get('entries',[]):
        if item.get('category') not in ('hero','player_or_staff','team','user'):continue
        name=re.sub(r'[^가-힣]','',str(item.get('canonical','')))
        if len(name)>=2:names.add(name)
    for name in sorted(names,key=len,reverse=True):
        repeated=name[-1]
        # Whisper may concatenate the name to adjacent Korean text or split
        # the repeated syllable into a separate word token. Match the known
        # name anywhere in the Hangul run and allow that token boundary space.
        pattern=re.compile(rf'({re.escape(name)})\s*{re.escape(repeated)}+(?=(?:{particle_re})(?:$|[^가-힣])|[^가-힣]|$)')
        text=pattern.sub(lambda m:m.group(1),text)
    return text

def _apply_contextual_aliases(text,dictionary):
    """Apply a contextual alias only when title/local team context supports it."""
    if not isinstance(dictionary,dict):return text
    raw_context=str(dictionary.get('_source_context',''))+' '+str(dictionary.get('_active_context',''))
    context=re.sub(r'[^a-z0-9가-힣]','',raw_context.lower())
    if not context:return text
    def context_has(term):
        value=re.sub(r'[^a-z0-9가-힣]','',str(term).lower())
        if len(value)<=2 and value.isascii() and value.isalnum():
            return bool(re.search(rf'(?<![a-z0-9]){re.escape(value)}(?![a-z0-9])',raw_context,re.I))
        return bool(value and value in context)
    entries=dictionary.get('entries',[])
    particles=('에게','한테','에서','으로','까지','부터','하고','인데','은','는','이','가','을','를',
               '의','도','만','과','와','로','랑','야','죠','요','네')
    particle_re='|'.join(map(re.escape,sorted(particles,key=len,reverse=True)))
    for item in entries:
        teams=item.get('team_context',[])
        canonical=str(item.get('canonical',''))
        for rule in item.get('contextual_aliases',[]):
            if rule.get('team_context') and not any(context_has(t) for t in rule['team_context']):continue
            if any(context_has(t) for t in rule.get('exclude_team_context',[])):continue
            if teams and not any(context_has(t) for t in teams):continue
            alias=str(rule.get('alias',''))
            if not alias or alias==canonical:continue
            pattern=re.compile(rf'(?<![가-힣]){re.escape(alias)}(?=(?:{particle_re})(?:$|[^가-힣])|[^가-힣]|$)')
            if pattern.search(text):
                text=pattern.sub(canonical,text)
                dictionary.setdefault('_name_harmonizations',[]).append(
                    {'from':alias,'to':canonical,'context':text,'reason':'팀 문맥 기반 고유명사 선택'})
    return text

def normalize_proper_name_endings(text,dictionary,context=''):
    had_context=isinstance(dictionary,dict) and '_active_context' in dictionary
    previous=dictionary.get('_active_context') if had_context else None
    if isinstance(dictionary,dict) and context:dictionary['_active_context']=context
    value=_apply_contextual_aliases(clean_caption_text(text),dictionary)
    value=_collapse_duplicate_name_endings(value,dictionary)
    if isinstance(dictionary,dict):
        if had_context:dictionary['_active_context']=previous
        else:dictionary.pop('_active_context',None)
    return value

def _harmonize_proper_names(text,dictionary):
    if not isinstance(dictionary,dict) or not dictionary.get('entries'):return text
    names=[]
    for item in dictionary['entries']:
        category=item.get('category')
        if category not in ('hero','player_or_staff','team','user','channel_or_jargon','ability'):continue
        name=re.sub(r'[^가-힣]','',item.get('canonical',''))
        threshold=.80 if category=='hero' else (.92 if category=='ability' else .88)
        if len(name)>=2:names.append((name,threshold,_jamo_units(name)))
    names=list(dict.fromkeys(names))
    if not names:return text
    changes=[]
    for match in re.finditer(r'[가-힣]+',text):
        run=match.group(); candidates=[]
        for start in range(len(run)):
            for canonical,threshold,canonical_units in names:
                size=len(canonical)
                for end in range(max(start+2,start+size-1),min(len(run),start+size+1)+1):
                    candidate=run[start:end]
                    candidate_units=_jamo_units(candidate)
                    if not candidate_units or candidate_units[0]!=canonical_units[0]:continue
                    score=difflib.SequenceMatcher(None,candidate_units,canonical_units).ratio()
                    if score>=threshold and candidate!=canonical:
                        candidates.append((score,start,end,canonical,candidate))
        candidates.sort(reverse=True)
        chosen=[]; occupied=[]
        for score,start,end,canonical,candidate in candidates:
            if any(start<y and end>x for x,y in occupied):continue
            runner=next((other for s2,x2,y2,other,_ in candidates
                         if other!=canonical and x2<end and y2>start),None)
            runner_score=max((s2 for s2,x2,y2,other,_ in candidates
                              if other!=canonical and x2<end and y2>start),default=0)
            if runner and score-runner_score<.08:continue
            chosen.append((start,end,canonical,candidate));occupied.append((start,end))
        for start,end,canonical,candidate in sorted(chosen,reverse=True):
            changes.append((candidate,canonical,match.start()+start,match.start()+end))
    for old,new,start,end in changes:
        text=text[:start]+new+text[end:]
    if isinstance(dictionary,dict):
        for old,new,_,_ in changes:
            dictionary.setdefault('_name_harmonizations',[]).append({'from':old,'to':new,'context':text})
    return text

def clean_text(text, dictionary):
    text=clean_caption_text(text)
    replacements=dictionary.get('replacements',{}) if isinstance(dictionary,dict) and 'replacements' in dictionary else dictionary
    explicit=[]
    for old,new in sorted(replacements.items(),key=lambda p:-len(p[0])):
        if old in text:
            text=text.replace(old,new);explicit.append((old,new))
    text=_apply_contextual_aliases(text,dictionary)
    text=_harmonize_proper_names(text,dictionary)
    text=_collapse_duplicate_name_endings(text,dictionary)
    if isinstance(dictionary,dict):
        for old,new in explicit:
            dictionary.setdefault('_name_harmonizations',[]).append({'from':old,'to':new,'context':text})
    return text

def _repeated_player_name_boundary(current, next_word, dictionary):
    """Start a fresh caption when a known player name is called again."""
    if not isinstance(dictionary,dict) or not current:return False
    before=''.join(str(w.get('word','')) for w in current)
    after=before+str(next_word.get('word',''))
    compact=lambda value:re.sub(r'[^가-힣a-z0-9]','',value.lower())
    before,after=compact(before),compact(after)
    if not before or not after:return False
    for item in dictionary.get('entries',[]):
        if item.get('category')!='player_or_staff':continue
        candidates=[item.get('canonical','')]+item.get('aliases',[])
        for candidate in candidates:
            name=compact(str(candidate))
            if len(name)<2:continue
            old_count=len(re.findall(re.escape(name),before))
            if old_count and len(re.findall(re.escape(name),after))>old_count:
                return True
    return False

def _repeated_word_boundary(current, next_word):
    """Split a stutter/repeated word into its own readable caption cue."""
    if not current:
        return False
    token = lambda value: re.sub(r'^[^가-힣a-z0-9]+|[^가-힣a-z0-9]+$', '', str(value).lower())
    previous = token(current[-1].get('word', ''))
    upcoming = token(next_word.get('word', ''))
    return len(previous) >= 2 and previous == upcoming


def _caption_clause_boundary(words):
    """Detect a natural Korean phrase ending from the last ASR word."""
    if not words:return False
    last=str(words[-1].get('word','')).strip()
    if re.search(r'[,.!?。！？…]+[\"”’)]*$',last):return True
    return bool(re.search(
        r'(?:는데요?|지만요?|니까요?|면서요?|다가요?|라서요?|아서요?|어서요?|'
        r'거든요?|잖아요?|더라고요|했고요?|하고요?|해서요?|였고요?|였는데요?)$',last))

def _caption_sentence_end(word):
    """Recognize a completed Korean sentence even when ASR omitted punctuation."""
    value=str(word or '').strip().rstrip('~〜ㅋㅎ…')
    if re.search(r'[.!?。！？…]+[\"”’)]*$',value):return True
    # Keep connective endings such as '하고요' and '는데요' inside the sentence.
    return bool(re.search(
        r'(?:습니다|니다|겠습니다|했어요|해요|이에요|예요|거예요|거에요|같아요|'
        r'있어요|없어요|돼요|되요|맞아요|아니에요|였어요|했죠|되죠|죠|네요|군요|'
        r'구나|거야|했다|한다|됐다|있다|없다|이다|다)$',value))

def build_captions(words, plan, fps, dictionary, limit=32):
    rows=[]; current=[]; ordered=sorted(words,key=lambda w:w['start'])
    starts=[w['start'] for w in ordered]
    def flush():
        if not current: return
        a,b=current[0]['start'],current[-1]['end']
        lo=bisect_left(starts,a-12);hi=bisect_right(starts,b+12)
        nearby=[w for w in ordered[lo:hi] if w['end']>=a-12]
        if isinstance(dictionary,dict):dictionary['_active_context']=''.join(w['word'] for w in nearby)
        text=clean_text(''.join(w['word'] for w in current),dictionary)
        if isinstance(dictionary,dict):dictionary.pop('_active_context',None)
        if text:
            for x,y in remap(a,b,plan,fps):
                if y-x>=.08: rows.append({'start':x,'end':y,'text':text})
        current.clear()
    for w in ordered:
        if current:
            current_text=''.join(v['word'] for v in current).strip()
            current_size=len(re.sub(r'\s+','',current_text))
            pause=w['start']-current[-1]['end']
            phrase_end=_caption_clause_boundary(current)
            overflow=current_size+len(re.sub(r'\s+','',w['word']))>limit
            if (_repeated_player_name_boundary(current,w,dictionary) or
                _repeated_word_boundary(current,w) or pause>.55 or
                _caption_sentence_end(current[-1].get('word','')) or
                (phrase_end and current_size>=5 and pause>=.04) or
                (current_size>=limit and w['word'][:1].isspace()) or overflow or
                w['end']-current[0]['start']>5.2): flush()
        current.append(w)
        if _caption_sentence_end(w.get('word','')): flush()
    flush()
    # Resolve small ASR word-time overlaps, never extend across removed time.
    for i in range(len(rows)-1): rows[i]['end']=min(rows[i]['end'],rows[i+1]['start'])
    return [r for r in rows if r['end']>r['start']]

def read_srt(path):
    content=Path(path).read_text(encoding='utf-8-sig').strip()
    if not content:return []
    rows=[]
    pattern=re.compile(r'(?:^|\n\s*\n)\s*\d+\s*\n(\d{2}:\d{2}:\d{2},\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2},\d{3})\s*\n(.*?)(?=\n\s*\n|\Z)',re.S)
    def seconds(stamp):
        h,m,rest=stamp.split(':');s,ms=rest.split(',')
        return int(h)*3600+int(m)*60+int(s)+int(ms)/1000
    for start,end,text in pattern.findall(content):
        start,end=seconds(start),seconds(end); text=clean_caption_text(text)
        if end<=start or not text:continue
        rows.append({'start':start,'end':end,'text':text})
    if not rows:raise ValueError('교정 자막을 읽지 못했습니다. SRT 번호와 시간 줄을 지우지 말고 글자만 수정해 주세요.')
    return rows

def srt_time(t):
    ms=max(0,round(t*1000)); s,ms=divmod(ms,1000); m,s=divmod(s,60); h,m=divmod(m,60)
    return f'{h:02}:{m:02}:{s:02},{ms:03}'

def split_captions_to_fit(rows,width,height,size):
    """Keep one fixed font size and divide overwide cues into timed chunks."""
    from PIL import ImageFont
    pixel_size=max(1,round(size*height/1080))
    font_path=Path(__file__).parent/'fonts'/'NanumGothic-ExtraBold.ttf'
    font=ImageFont.truetype(str(font_path),pixel_size)
    max_width=width*.78
    output=[]
    for row in rows:
        text=clean_caption_text(row.get('text',''))
        if not text:continue
        if font.getlength(text)<=max_width:
            output.append({**row,'text':text});continue
        chunks=[];line=''
        for unit in text.split(' '):
            if not unit:continue
            if font.getlength(unit)>max_width:
                if line:chunks.append(line);line=''
                for char in unit:
                    if line and font.getlength(line+char)>max_width:
                        chunks.append(line);line=char
                    else:line+=char
                continue
            candidate=(line+' ' if line else '')+unit
            if line and font.getlength(candidate)>max_width:
                chunks.append(line);line=unit
            else:line=candidate
        if line:chunks.append(line)
        chunks=[chunk.strip() for chunk in chunks if chunk.strip()]
        if len(chunks)<2:
            output.append({**row,'text':text});continue
        duration=row['end']-row['start'];weights=[max(1,font.getlength(chunk)) for chunk in chunks]
        total=sum(weights);cursor=row['start'];accumulated=0
        for i,(chunk,weight) in enumerate(zip(chunks,weights)):
            accumulated+=weight
            end=row['end'] if i==len(chunks)-1 else row['start']+duration*accumulated/total
            output.append({'start':cursor,'end':end,'text':chunk});cursor=end
    return output

def write_srt(path,rows):
    clean=[{**r,'text':clean_caption_text(r.get('text',''))} for r in rows]
    clean=[r for r in clean if r['text'] and r['end']>r['start']]
    target=Path(path);temporary=target.with_suffix(target.suffix+'.tmp')
    temporary.write_text('\n\n'.join(f"{i}\n{srt_time(r['start'])} --> {srt_time(r['end'])}\n{r['text']}"
                         for i,r in enumerate(clean,1))+'\n',encoding='utf-8-sig')
    temporary.replace(target)

def write_ass(path, rows, width, height, size):
    """ICHI caption style: Nanum ExtraBold, pale peach -> white, black stroke.
    libass has no native vertical fill gradient. Non-overlapping vector clips
    render 32 color bands, with a separate outline/shadow layer underneath.
    """
    def stamp(t):
        n=max(0,round(t*100)); s,c=divmod(n,100); m,s=divmod(s,60); h,m=divmod(m,60)
        return f'{h}:{m:02}:{s:02}.{c:02}'
    scale=height/1080
    size=round(size*scale)
    font_path=Path(__file__).parent/'fonts'/'NanumGothic-ExtraBold.ttf'
    if not font_path.is_file():
        raise RuntimeError('NanumGothic-ExtraBold.ttf가 없습니다. ZIP 전체를 압축 해제해 주세요.')
    # Keep subtitles in the lower safe area while leaving clearance for the
    # Overwatch HUD; all geometry follows the actual source resolution.
    cx=width/2; cy=height*.78
    outline=5.0*scale; shadow=4.0*scale
    header=f'''[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,NanumGothicExtraBold,{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H50000000,800,0,0,0,100,90,-10,0,1,{outline},{shadow},5,0,0,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
    lines=[]
    for row in rows:
        text=clean_caption_text(row.get('text','')).replace(chr(92),'').replace('{','').replace('}','').replace(chr(10),' ')
        if not text:continue
        start,end=stamp(row['start']),stamp(row['end'])
        common=rf'\an5\pos({cx:.3f},{cy:.3f})\fs{size}\fscx92\fscy90\fsp-10\b800\q2'
        def event(layer,tags):
            lines.append(f'Dialogue: {layer},{start},{end},Default,,0,0,0,,{{{common}{tags}}}{text}')
        event(0,rf'\1a&HFF&\bord{outline:.3f}\shad{shadow:.3f}\blur{.45*scale:.3f}')
        top=cy-size*.36; bottom=cy+size*.36
        for band in range(32):
            y0=0 if band==0 else round(top+(bottom-top)*band/32)
            y1=height if band==31 else round(top+(bottom-top)*(band+1)/32)
            if y1<=y0: continue
            t=band/31
            # Deliberately subtle: #FFF4E8 at top, #FFFFFF at bottom.
            red=255; green=round(244+11*t); blue=round(232+23*t)
            color=f'{blue:02X}{green:02X}{red:02X}'
            event(1,rf'\bord0\shad0\blur0\1a&H00&\1c&H{color}&\clip(0,{y0},{width},{y1})')
    Path(path).write_text(header+'\n'.join(lines)+'\n',encoding='utf-8-sig')

def write_xml(path, source, audio, meta, plan, tail_padding_frames=0, padding_image=None):
    """FCP7 interchange accepted by Premiere; video refers to original bytes.
    Separate full-length PCM audio avoids ambiguous multi-stream track indexing.
    """
    rate=Fraction(meta['fps']); fps=float(rate)
    timebase=round(fps); ntsc=abs(fps-timebase*1000/1001)<.001
    def e(parent,tag,value=None,**attrs):
        node=ET.SubElement(parent,tag,attrs)
        if value is not None: node.text=str(value)
        return node
    def add_rate(p):
        r=e(p,'rate'); e(r,'timebase',timebase); e(r,'ntsc','TRUE' if ntsc else 'FALSE')
    root=ET.Element('xmeml',version='5'); seq=e(root,'sequence',id='ow-sequence')
    kept_end=plan[-1]['end'] if plan else 0
    sequence_end=kept_end+int(tail_padding_frames)
    e(seq,'name','옵치 자동컷편집기'); e(seq,'duration',sequence_end); add_rate(seq)
    media=e(seq,'media'); video=e(media,'video'); vf=e(video,'format'); sc=e(vf,'samplecharacteristics')
    add_rate(sc); e(sc,'width',meta['width']); e(sc,'height',meta['height']); e(sc,'pixelaspectratio','square'); e(sc,'fielddominance','none')
    vt=e(video,'track'); am=e(media,'audio'); e(am,'numOutputChannels',meta['channels'])
    af=e(am,'format'); asc=e(af,'samplecharacteristics'); e(asc,'depth',24); e(asc,'samplerate',meta['sample_rate'])
    outputs=e(am,'outputs')
    for channel in range(1,meta['channels']+1):
        group=e(outputs,'group'); e(group,'index',channel); e(group,'numchannels',1); e(group,'downmix',0)
        ch=e(group,'channel'); e(ch,'index',channel)
    ats=[e(am,'track') for _ in range(meta['channels'])]
    for channel,track in enumerate(ats,1): e(track,'outputchannelindex',channel)
    def add_file(clip,kind,first):
        f=e(clip,'file',id='source-'+kind)
        if not first: return
        src=Path(source if kind=='video' else audio).resolve()
        e(f,'name',src.name); e(f,'pathurl',src.as_uri()); add_rate(f); e(f,'duration',int(meta['duration']*fps))
        fm=e(f,'media'); k=e(fm,kind)
        if kind=='video':
            ss=e(k,'samplecharacteristics'); add_rate(ss); e(ss,'width',meta['width']); e(ss,'height',meta['height']); e(ss,'pixelaspectratio','square'); e(ss,'fielddominance','none')
        else:
            e(k,'channelcount',meta['channels']); ss=e(k,'samplecharacteristics'); e(ss,'depth',24); e(ss,'samplerate',meta['sample_rate'])
    for i,p in enumerate(plan):
        ids=[f'v-{i}']+[f'a-{i}-{c}' for c in range(meta['channels'])]
        tracks=[(vt,'video',0)]+[(t,'audio',c) for c,t in enumerate(ats)]
        for j,(track,kind,c) in enumerate(tracks):
            clip=e(track,'clipitem',id=ids[j]); e(clip,'name',Path(source).name)
            e(clip,'enabled','TRUE'); e(clip,'duration',int(meta['duration']*fps)); add_rate(clip)
            for tag,key in [('start','start'),('end','end'),('in','source_in'),('out','source_out')]: e(clip,tag,p[key])
            add_file(clip,kind,i==0 and (kind=='video' or c==0))
            st=e(clip,'sourcetrack'); e(st,'mediatype',kind); e(st,'trackindex',c+1)
            for k,linkid in enumerate(ids):
                link=e(clip,'link'); e(link,'linkclipref',linkid); e(link,'mediatype','video' if k==0 else 'audio'); e(link,'trackindex',max(1,k)); e(link,'clipindex',i+1)
            if kind=='audio': e(clip,'channelcount',1)
    if tail_padding_frames and padding_image:
        start,end=kept_end,sequence_end
        clip=e(vt,'clipitem',id='v-tail-padding')
        e(clip,'name','결과 길이 보호용 검은 화면'); e(clip,'duration',int(tail_padding_frames)); add_rate(clip)
        e(clip,'in',0); e(clip,'out',1); e(clip,'start',start); e(clip,'end',end)
        e(clip,'enabled','TRUE'); e(clip,'stillframe','TRUE'); e(clip,'alphatype','black')
        f=e(clip,'file',id='tail-padding-image')
        image=Path(padding_image).resolve()
        e(f,'name',image.name); e(f,'pathurl',image.as_uri()); add_rate(f); e(f,'duration',2)
        fm=e(f,'media'); fv=e(fm,'video'); e(fv,'duration',2); e(fv,'stillframe','TRUE')
        fs=e(fv,'samplecharacteristics'); add_rate(fs); e(fs,'width',meta['width']); e(fs,'height',meta['height'])
        st=e(clip,'sourcetrack'); e(st,'mediatype','video'); e(st,'trackindex',1)
    ET.indent(root)
    Path(path).write_bytes(b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n'+ET.tostring(root,encoding='utf-8'))

def save_json(path,value):
    p=Path(path); tmp=p.with_suffix(p.suffix+'.tmp')
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8'); tmp.replace(p)
