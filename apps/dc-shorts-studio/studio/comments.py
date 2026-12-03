"""Use original comment text only; never fabricate a second response."""
import hashlib
import json
import re
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from . import store as S
from . import typography as T


def clean(text):
    text=str(text).strip()
    text=re.sub(r'\s*-\s*dc\s*App\s*$','',text,flags=re.I)
    return re.sub(r'\s+',' ',text).strip()


def meaningful(text):
    text=clean(text)
    core=re.sub(r'[ㄱ-ㅎㅏ-ㅣ\W_\d]+','',text,flags=re.UNICODE)
    if len(core)<4:return False
    if re.fullmatch(r'(?:l(?:ol)+|(?:lol)+|lmao+|rofl|(?:ha)+|w+|nice|good|wow)',core,flags=re.I):return False
    stock={'개웃기네','개웃기다','존나웃겨','너무웃겨','웃기네요','재밌네요','재미있다','이게맞나','이게뭐야'}
    return core not in stock


def select(meta,count=2):
    unique=[];seen=set()
    for index,item in enumerate(meta.get('comments',[])):
        raw=item.get('text','') if isinstance(item,dict) else str(item)
        text=clean(raw)
        key=re.sub(r'\s+','',text)
        if not meaningful(text) or key in seen:continue
        seen.add(key)
        unique.append({'index':index,'raw':raw,'text':text})
    # Readable, substantive comments in source order. Long ones are a fallback,
    # not truncated or rewritten to create a punchline.
    short=[c for c in unique if len(c['text'])<=80]
    long=[c for c in unique if len(c['text'])>80]
    return (short+long)[:min(2,max(0,int(count)))]


def original_images(meta,chosen,source_folder):
    if not source_folder:return []
    source_folder=Path(source_folder).resolve()
    assets=meta.get('comment_assets',[])
    index=source_folder/'comment_rows/index.json'
    if not assets and index.is_file():
        assets=json.loads(index.read_text(encoding='utf-8'))
    result=[]
    for comment in chosen:
        match=next((a for a in assets if clean(a.get('text',''))==clean(comment['raw'])),None)
        if not match:return []
        p=(source_folder/match['file']).resolve()
        if not p.is_relative_to(source_folder) or not p.is_file():return []
        result.append(p)
    return result


def compose_original(images):
    canvas=Image.new('RGB',(1080,1152),'black')
    rows=[]
    for path in images:
        with Image.open(path) as original:
            row=original.convert('RGB')
            row=row.resize((1080,max(1,round(row.height*1080/row.width))),Image.Resampling.LANCZOS)
            rows.append(row)
    height=sum(row.height for row in rows)+3
    table=Image.new('RGB',(1080,height),'white');d=ImageDraw.Draw(table)
    d.rectangle((0,0,1079,2),fill='#3B4891');y=3
    for i,row in enumerate(rows):
        table.paste(row,(0,y));y+=row.height
        if i<len(rows)-1:d.line((0,y-1,1079,y-1),fill='#E7E7E7',width=1)
    if table.height>920:
        table.thumbnail((1080,920),Image.Resampling.LANCZOS)
    canvas.paste(table,((1080-table.width)//2,(1152-table.height)//2))
    return canvas


def source_style(chosen,cfg):
    """Faithful table reflow when old sources contain text but no row screenshots.

    No invented nickname, date, vote count or profile image is inserted.
    """
    tracking=cfg.get('font_tracking',-10);scale=cfg.get('font_vertical_percent',110)/100
    fontpath=str(S.ROOT/'assets/fonts/NanumGothic-Regular.ttf')
    row_plans=[]
    for comment in chosen:
        for size in range(46,29,-2):
            f=ImageFont.truetype(fontpath,size);wrapped=T.lines(comment['text'],f,834,tracking)
            advance=round((size+13)*scale)
            if len(wrapped)*advance<=330:break
        if len(wrapped)*advance>330:raise ValueError('원문 댓글이 너무 깁니다. 더 짧은 실제 댓글이 필요합니다.')
        row_plans.append((f,wrapped,advance,max(154,len(wrapped)*advance+66)))
    height=sum(plan[3] for plan in row_plans)+4
    table=Image.new('RGBA',(1080,height),'#FFFFFF');d=ImageDraw.Draw(table)
    d.rectangle((0,0,1079,3),fill='#3B4891')
    y=4
    for f,wrapped,advance,row_height in row_plans:
        # Original DC layout: left author column, left-aligned regular text,
        # white background and a single fine separator; no cards or numbering.
        text_y=y+32
        for line in wrapped:
            line_width=T.width(line,f,tracking)
            T.draw_line(table,line,f,212+line_width/2,text_y,'#333333',tracking=tracking,scale_y=scale)
            text_y+=advance
        y+=row_height
        d.line((0,y-1,1079,y-1),fill='#E7E7E7',width=1)
    canvas=Image.new('RGB',(1080,1152),'black')
    canvas.paste(table.convert('RGB'),(0,(1152-height)//2))
    return canvas


def panel(meta,cfg,count=2,source_folder=None):
    chosen=select(meta,count)
    if not chosen or (int(count)>=2 and len(chosen)<2):return None
    tracking=cfg.get('font_tracking',-10);scale=cfg.get('font_vertical_percent',110)/100
    originals=original_images(meta,chosen,source_folder)
    asset_signature=[(str(p),p.stat().st_mtime_ns,p.stat().st_size) for p in originals]
    signature=json.dumps([meta.get('no'),meta.get('url'),chosen,tracking,scale,asset_signature,'original-table-v2'],ensure_ascii=False,sort_keys=True)
    folder=S.DATA/'comment_cards';folder.mkdir(parents=True,exist_ok=True)
    path=folder/(hashlib.sha256(signature.encode()).hexdigest()+'.png')
    if path.exists():return path
    im=compose_original(originals) if originals else source_style(chosen,cfg)
    im.save(path)
    S.atomic_json(path.with_suffix('.json'),{'source_url':meta.get('url'),
        'post_id':meta.get('no'),'selected_comments':chosen,'count':len(chosen),
        'appearance':'actual-row-screenshots' if originals else 'original-style-text-reflow',
        'original_images':[str(p) for p in originals],
        'selection':'단순 웃음·초성·상투적 반응·중복 제외, 읽기 쉬운 원문 우선'})
    return path
