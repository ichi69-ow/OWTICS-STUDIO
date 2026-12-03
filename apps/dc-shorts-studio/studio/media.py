import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFont
from . import store as S
from . import typography as T
from . import comments as CMT

W, H, CW, CH, CY = 1080, 1920, 1080, 1152, 384
IMAGES = {'.png', '.jpg', '.jpeg', '.webp', '.bmp'}
VIDEOS = {'.mp4', '.gif', '.webm', '.mov', '.mkv', '.avi'}
AUDIO = {'.mp3', '.wav', '.m4a', '.ogg', '.flac'}
FF = str(S.ROOT / 'bin/ffmpeg.exe')
if not Path(FF).exists():
    import imageio_ffmpeg
    FF = imageio_ffmpeg.get_ffmpeg_exe()


class Cancelled(Exception):
    pass


class VoiceError(Exception):
    pass


def run(args, stop=None):
    # A file-backed stderr cannot fill a PIPE and deadlock a long FFmpeg job.
    with tempfile.TemporaryFile(dir=S.tempdir()) as err:
        p = subprocess.Popen([str(x) for x in args], stdout=subprocess.DEVNULL, stderr=err,
                             creationflags=0x08000000 if os.name == 'nt' else 0)
        try:
            while p.poll() is None:
                if stop is not None and stop.wait(0.15):
                    p.terminate()
                    try:
                        p.wait(5)
                    except subprocess.TimeoutExpired:
                        p.kill(); p.wait()
                    raise Cancelled('사용자가 작업을 멈췄습니다.')
                if stop is None:
                    time.sleep(0.1)
            if p.returncode:
                err.seek(0)
                raise RuntimeError(err.read().decode('utf-8', 'replace')[-1800:])
        finally:
            if p.poll() is None:
                p.kill(); p.wait()


def duration(path):
    p = subprocess.run([FF, '-hide_banner', '-i', str(path)], capture_output=True,
                       encoding='utf-8', errors='replace', creationflags=0x08000000 if os.name == 'nt' else 0)
    m = re.search(r'Duration: (\d+):(\d+):(\d+(?:\.\d+)?)', p.stderr)
    if not m:
        raise ValueError(f'길이를 읽을 수 없는 파일: {Path(path).name}')
    h, minute, second = map(float, m.groups())
    return h * 3600 + minute * 60 + second


def sha(path):
    h = hashlib.sha1()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def safe_name(value):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', value).strip().rstrip('. ')[:110] or '영상'


def natural(p):
    return [int(s) if s.isdigit() else s.lower() for s in re.split(r'(\d+)', str(p))]


def wrap(draw, text, font, width):
    lines, current = [], ''
    for ch in str(text):
        if ch == '\n' or (current and draw.textlength(current + ch, font=font) > width):
            lines.append(current.strip()); current = ''
        if ch != '\n':
            current += ch
    if current:
        lines.append(current.strip())
    return lines


def font(size):
    return ImageFont.truetype(str(S.ROOT / 'assets/fonts/NanumGothic-ExtraBold.ttf'), size)


def layout(cfg=None):
    if (cfg or {}).get('design','premiere2607')=='premiere2607':
        return json.loads((S.ROOT/'assets/design/premiere2607.json').read_text(encoding='utf-8'))
    return {'content':{'x':20,'y':600,'width':1040,'height':864},
            'title':{'size':70,'min_size':28,'top':330,'width':820,'line_height':84,'max_lines':3,
                     'fill':'#FFFFFF','stroke_fill':'#101010','stroke_width':0},
            'caption':{'size':38,'fill':'#FFE191','stroke_fill':'#101010','stroke_width':0},
            'flow':{'question_y':600,'video_y':770,'video_height':500,'answer_y':1300},
            'footer':{'top':1600,'size':36,'text':'구독  좋아요'}}


def title_lines(draw,text,f,width):
    result=[]
    for paragraph in text.replace('\r\n','\n').replace('\r','\n').split('\n'):
        line=''
        for word in paragraph.split(' '):
            candidate=(line+' '+word).strip()
            if draw.textlength(candidate,font=f)<=width:
                line=candidate;continue
            if line:result.append(line);line=''
            pieces=wrap(draw,word,f,width)
            if len(pieces)>1:result.extend(pieces[:-1])
            line=pieces[-1] if pieces else ''
        if line:result.append(line)
    return result


def overlay(title, path, question='', answer='',cfg=None):
    from .historic import rewrite
    title=rewrite(title);question=rewrite(question);answer=rewrite(answer)
    cfg=cfg or S.settings();style=layout(cfg);ts=style['title'];cs=style['caption']
    frame=S.ROOT/'assets/design/frame_2607.png'
    im = Image.open(frame).convert('RGBA') if cfg.get('design')=='premiere2607' and frame.exists() else Image.new('RGBA',(W,H))
    d = ImageDraw.Draw(im)
    title = re.sub(r'\.(gif|jpg|jpeg|png|mp4|webp)$', '', title, flags=re.I)
    tracking=cfg.get('font_tracking',-10)
    scale_y=cfg.get('font_vertical_percent',110)/100
    for size in range(ts['size'],ts['min_size']-1,-2):
        f = font(size)
        lines = T.lines(title,f,ts['width'],tracking)
        if len(lines) <= ts['max_lines']:
            break
    if len(lines)>ts['max_lines']:
        raise ValueError('제목이 너무 깁니다. 두세 줄 안에 들어가도록 제목을 줄여 주세요.')
    y=ts['top'];stroke=round(ts['stroke_width']*size/ts['size'])
    for line in lines:
        T.draw_line(im,line,f,W/2,y,ts['fill'],ts['stroke_fill'],stroke,tracking,scale_y)
        y+=round(ts['line_height']*size/ts['size']*scale_y)
    if cfg.get('show_cta',False):
        footer=style['footer'];f=font(footer['size']);text=footer['text']
        T.draw_line(im,text,f,W/2,footer['top'],'#888888',tracking=tracking,scale_y=scale_y)
    if question or answer:
        f=font(cs['size']);flow=style['flow']
        for text,top in [(question,flow['question_y']),(answer,flow['answer_y'])]:
            for i,line in enumerate(T.lines(text,f,960,tracking)[:3]):
                T.draw_line(im,line,f,W/2,top+i*round((cs['size']+8)*scale_y),cs['fill'],
                            cs['stroke_fill'],cs['stroke_width'],tracking,scale_y)
    im.save(path)


def scenes(folder, cfg, comments=None):
    folder = Path(folder)
    pj = folder / 'post.json'
    meta = json.loads(pj.read_text(encoding='utf-8-sig')) if pj.exists() else {}
    shots = meta.get('shots', {})
    def shot_files(prefix):
        saved = shots.get(prefix)
        if saved:
            return [folder / n for n in saved if (folder / n).is_file()]
        parts = sorted(folder.glob(prefix + '_*.png'), key=natural)
        return parts or sorted(folder.glob(prefix + '.png'), key=natural)
    md = folder / 'media'
    vids = sorted([p for p in md.iterdir() if p.suffix.lower() in VIDEOS],key=natural) if md.exists() else []
    mp4_stems = {p.stem for p in vids if p.suffix.lower()=='.mp4'}
    vids = [p for p in vids if p.suffix.lower()=='.mp4' or p.stem not in mp4_stems]
    result = []
    # Preserve guide-style question / animation / answer groups when supplied.
    flow = meta.get('flow', [])
    indexed = {int(re.match(r'0*(\d+)',p.stem)[1]):p for p in vids if re.match(r'0*(\d+)',p.stem)}
    if flow and len(indexed) >= 2:
        for i, item in enumerate(flow):
            if item.get('t') not in ('media','gif','video','img'):
                continue
            idx = item.get('idx', item.get('i',item.get('n',0)))
            try:
                p=indexed.get(int(idx))
            except (ValueError,TypeError):
                p=None
            if p:
                q=flow[i-1].get('v','') if i and flow[i-1].get('t')=='text' else ''
                a=flow[i+1].get('v','') if i+1<len(flow) and flow[i+1].get('t')=='text' else ''
                result.append((p,'flow',q,a))
    if not result:
        if not vids or len(meta.get('body','').strip())>=15:
            result.extend((p,'image','','') for p in shot_files('02_body'))
        result.extend((p,'video','','') for p in vids)
    count = cfg['comments'] if comments is None else comments
    if count:
        comment_image=CMT.panel(meta,cfg,count,source_folder=folder)
        if comment_image:
            result.append((comment_image,'comments','',''))
        else:
            S.log(f'실제 댓글 생략: {meta.get("title",folder.name)} · 조건에 맞는 원문 댓글 {int(count)}개가 부족합니다.')
    if not result and not meta:
        result=[(p,'image' if p.suffix.lower() in IMAGES else 'video','','')
                for p in sorted(folder.iterdir(),key=natural) if p.suffix.lower() in IMAGES|VIDEOS]
    return result


def segment(source, kind, dest, title, cfg, stop, q='', a='', trim=(0,0)):
    ov = dest.with_suffix('.png')
    overlay(title,ov,q,a,cfg)
    style=layout(cfg);box=style['content'];fps=int(cfg.get('fps',60))
    content_y,content_h=(style['flow']['video_y'],style['flow']['video_height']) if kind=='flow' else (box['y'],box['height'])
    content_w=box['width']
    if kind in ('image','comments'):
        sec=cfg.get('comment_seconds',6) if kind=='comments' else cfg['image_seconds']
        inputs=['-loop','1','-i',source]
    else:
        sec=max(0.1,min(duration(source)-sum(trim),cfg['video_max_seconds']))
        inputs=['-ss',str(trim[0]),'-i',source]
    # One complete image, centered and fit to the largest possible area. Never crop.
    fc=(f'color=c=black:s={W}x{H}:r={fps}:d={sec}[bg];'
        f'[0:v]scale={content_w}:{content_h}:force_original_aspect_ratio=decrease:flags=lanczos,setsar=1,fps={fps}[v];'
        f'[bg][v]overlay=(W-w)/2:{content_y}+({content_h}-h)/2:shortest=1[b];'
        f'[b][1:v]overlay=0:0,format=yuv420p[out]')
    run([FF,'-y',*inputs,'-i',ov,'-filter_complex',fc,'-map','[out]','-t',str(sec),
         '-an','-c:v','libx264','-preset','medium','-crf','18',dest],stop)


def concat(files,dest,stop=None):
    listing=dest.with_suffix('.txt')
    listing.write_text(''.join("file '"+p.as_posix().replace("'","'\\''")+"'\n" for p in files),encoding='utf-8')
    run([FF,'-y','-f','concat','-safe','0','-i',listing,'-c','copy',dest],stop)


def voices(cfg):
    key=S.api_key(cfg)
    if not key:
        raise VoiceError('API 키를 먼저 저장하세요.')
    tc=cfg['voice_engine']=='typecast'
    r=requests.get('https://api.typecast.ai/v3/voices' if tc else 'https://api.elevenlabs.io/v1/voices',
                   headers={'X-API-KEY' if tc else 'xi-api-key':key},timeout=30)
    if r.status_code!=200:
        raise VoiceError(f'음성 목록 조회 실패: HTTP {r.status_code}')
    data=r.json()
    items=data if isinstance(data,list) else data.get('voices',data.get('data',[]))
    if isinstance(items,dict):items=items.get('voices',[])
    custom=[]
    if tc:
        clone=requests.get('https://api.typecast.ai/v1/custom-voices',headers={'X-API-KEY':key},timeout=30)
        if clone.status_code==200:
            raw=clone.json()
            custom=raw if isinstance(raw,list) else raw.get('voices',raw.get('data',[]))
        else:S.log(f'개인 복제 음성 목록 조회: HTTP {clone.status_code}. 기본 음성 목록을 표시합니다.')
    result={}
    for v in custom+items:
        owned=v in custom or v.get('voice_type')=='custom'
        if owned and v.get('status','completed')!='completed':continue
        vid=v.get('voice_id',v.get('id',''))
        if not vid or vid in result:continue
        name=v.get('voice_name',v.get('name','음성'))
        if isinstance(name,dict):name=name.get('ko',name.get('en',next(iter(name.values()),'음성')))
        result[vid]={'id':vid,'name':('★ 내 복제 음성 · ' if owned else '')+str(name),
                     'model':v.get('model',''),'custom':owned}
    return sorted(result.values(),key=lambda v:(not v['custom'],v['name']))


def speech(title,cfg,stop=None):
    if not cfg['use_tts']:
        return None
    key=S.api_key(cfg)
    if not key or not cfg['voice_id']:
        raise VoiceError('제목 음성이 켜져 있습니다. 설정에서 API 키와 목소리를 선택하세요.')
    sig=hashlib.sha256(json.dumps([title,cfg['voice_engine'],cfg['voice_id'],cfg['voice_model']],ensure_ascii=False).encode()).hexdigest()
    path=S.DATA/'tts_cache'/f'{sig}.mp3'
    if path.exists():return path
    if stop is not None and stop.is_set():raise Cancelled()
    tc=cfg['voice_engine']=='typecast'
    if tc:
        url='https://api.typecast.ai/v1/text-to-speech'
        payload={'text':title,'model':cfg['voice_model'],'voice_id':cfg['voice_id'],'output':{'audio_format':'mp3'}}
    else:
        url=f"https://api.elevenlabs.io/v1/text-to-speech/{cfg['voice_id']}"
        payload={'text':title,'model_id':cfg['voice_model']}
    r=requests.post(url,headers={'X-API-KEY' if tc else 'xi-api-key':key},json=payload,timeout=60)
    if r.status_code!=200:
        explanation={402:'크레딧 부족입니다. 충전 후 이어하기를 누르세요.',401:'API 키 인증에 실패했습니다.',
                     403:'음성 사용 권한을 확인하세요.',429:'요청이 많습니다. 잠시 뒤 이어하기를 누르세요.'}
        raise VoiceError(explanation.get(r.status_code,f'음성 생성 실패: HTTP {r.status_code}'))
    path.parent.mkdir(exist_ok=True)
    tmp=path.with_suffix('.tmp.mp3');tmp.write_bytes(r.content)
    duration(tmp)
    os.replace(tmp,path)
    return path


def scan_music(cfg,stop=None,progress=None):
    bad=['효과음','sfx','sound effect','사이렌','알람','가사','lyric','color coded']
    soft=['feat','노래','캐롤','동요','찬양','오프닝','ending','opening','주제곡']
    good=['instrumental','bgm','브금','piano','반주','노래방','inst.','오케스트라']
    count=0
    candidates=[]
    for d in cfg['bgm_dirs']:
        p=Path(d)
        if p.is_dir():candidates.extend(f for f in p.iterdir() if f.suffix.lower() in AUDIO)
    # Rebuild without discarding usage statistics.
    accepted=[]
    for number,p in enumerate(candidates,1):
        if stop is not None and stop.is_set():raise Cancelled()
        if progress and (number==1 or number%20==0):progress(f'음악 확인 {number} / {len(candidates)} · 선택 {count}곡')
        name=p.name.lower()
        if any(w in name for w in bad):continue
        if any(w in name for w in soft) and not any(w in name for w in good):continue
        try:
            sec=duration(p)
            if sec<45:continue
        except (ValueError,OSError):continue
        S.execute('INSERT INTO library(path,seconds) VALUES(?,?) ON CONFLICT(path) DO UPDATE SET seconds=excluded.seconds',(str(p),sec))
        accepted.append(str(p));count+=1
    for row in S.rows('SELECT path FROM library'):
        if row['path'] not in accepted:S.execute('DELETE FROM library WHERE path=?',(row['path'],))
    S.log(f'BGM {count}곡 준비 완료 (파일명·길이 기준)')
    return count


def choose_music(title,cfg,explicit=None):
    return None  # No BGM, even with old configuration or a theme-folder audio file.


def highlight(path,total):
    p=subprocess.run([FF,'-v','error','-i',str(path),'-t','600','-f','f32le','-ac','1','-ar','4000','-'],capture_output=True)
    values=np.frombuffer(p.stdout,dtype='<f4')
    if not len(values):return 0
    block=4000
    energy=np.array([np.mean(values[i:i+block]**2) for i in range(0,len(values)-block+1,block)])
    window=max(1,min(len(energy),int(total)))
    return float(np.argmax(np.convolve(energy,np.ones(window)/window,mode='valid'))) if len(energy)>=window else 0


def audio(video,dest,cfg,voice=None,music=None,stop=None):
    music=None  # Ignore legacy settings, theme directives and explicit music files.
    if not music and not voice:
        shutil.copy2(video,dest);return
    total=duration(video)
    run([FF,'-y','-i',video,'-i',voice,'-filter_complex',
         f"[1:a]adelay=300|300,volume={cfg['voice_volume']},apad[voice]",
         '-map','0:v','-map','[voice]','-c:v','copy','-c:a','aac','-b:a','192k',
         '-t',str(total),'-shortest',dest],stop)


def make(post,cfg,stop=None,title=None,comments=None,trim=(0,0)):
    from .historic import rewrite
    title=rewrite(title or post['title'])
    segments=scenes(post['folder'],cfg,comments)
    if not segments:raise ValueError('제작할 이미지·영상이 없습니다.')
    # Speech failure prevents publishing a falsely completed silent output.
    voice=speech(title,cfg,stop)
    music=choose_music(title,cfg)
    with tempfile.TemporaryDirectory(prefix='shorts_',dir=S.tempdir()) as tmp:
        tmp=Path(tmp);parts=[]
        for i,(src,kind,q,a) in enumerate(segments):
            part=tmp/f'{i:04}.mp4'
            segment(src,kind,part,title,cfg,stop,q,a,trim);parts.append(part)
        joined=tmp/'joined.mp4';concat(parts,joined,stop)
        final=tmp/'final.mp4';audio(joined,final,cfg,voice,music,stop)
        dest=S.OUTPUT/f"{safe_name(post['id'])}_{safe_name(title)}.mp4"
        previous=Path(post['output'])if post.get('output')else None
        if previous and previous.is_file()and previous.resolve().is_relative_to(S.OUTPUT.resolve()):dest=previous
        atomic=dest.with_suffix('.partial.mp4')
        try:
            shutil.copy2(final,atomic);os.replace(atomic,dest)
        finally:
            atomic.unlink(missing_ok=True)
    if music:S.execute('UPDATE library SET uses=uses+1 WHERE path=?',(str(music),))
    return dest,music
