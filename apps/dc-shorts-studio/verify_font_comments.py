"""Font geometry, real-comment filtering, one-screen ending, and actual renders."""
import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from studio import store as S,media as M,comments as C,typography as T

ROOT=S.ROOT
QA=ROOT/'_qa/font_comments'
QA.mkdir(parents=True,exist_ok=True)
cfg={**S.settings(),'use_tts':False,'use_bgm':False,'comments':2,
     'font_tracking':-10,'font_vertical_percent':110,'fps':60,'comment_seconds':6}
row=S.rows('SELECT * FROM posts WHERE id=?',('1926091',))[0]
results={}


def geometry():
    f=M.font(72);text='세로 비율 110% 자간 확인'
    assert abs(T.width(text,f,-10)-(f.getlength(text)-(len(text)-1)*72*.01))<.001
    heights=[]
    for scale in [1,1.1]:
        im=Image.new('RGBA',(1080,250));T.draw_line(im,text,f,540,30,'white',tracking=-10,scale_y=scale)
        im.save(QA/f'font-{scale}.png');bbox=im.getchannel('A').point(lambda a:255 if a>=128 else 0).getbbox();heights.append(bbox[3]-bbox[1])
    assert 1.06<heights[1]/heights[0]<1.16,heights
    title=QA/'title.png';M.overlay('증강 잘 뜨면 세상 재밌음\n옵치 아수라장',title,cfg=cfg)
    im=Image.open(title).convert('RGB')
    colored=[y for y in range(180,410) for x in range(1080)
             if (lambda r,g,b:r>160 and g>160 and b<120)(*im.getpixel((x,y)))]
    assert max(colored)<384,max(colored)
    return {'glyph_heights':heights,'ratio':round(heights[1]/heights[0],3),'title_bottom':max(colored)}


def filtering():
    originals=['ㅋㅋㅋㅋㅋㅋ','ㅎㅎㅎㅎ','ㄹㅇㅋㅋ','🤣🤣','라인은 방벽 타이밍이 중요하더라 ㅋㅋ',
               '라인은 방벽 타이밍이 중요하더라 ㅋㅋ','힐밴만 조정해도 탱커가 훨씬 편해질 듯']
    selected=C.select({'comments':originals},2)
    assert len(selected)==2 and selected[0]['raw']==originals[4] and selected[1]['raw']==originals[6]
    assert C.panel({'comments':['ㅋㅋㅋ','힐밴만 조정해도 괜찮을 것 같다']},cfg,2) is None
    counts={}
    for pj in S.SOURCE.glob('*/*/post.json'):
        meta=json.loads(pj.read_text(encoding='utf-8'));selected=C.select(meta,2)
        assert len(selected)==2,pj.name
        assert all(c['raw']==meta['comments'][c['index']] for c in selected)
        parts=M.scenes(pj.parent,cfg)
        assert sum(s[1]=='comments' for s in parts)==1
        assert not any('03_comments' in s[0].name for s in parts)
        counts[meta['no']]=len(selected)
    return {'recovered_posts':len(counts),'comments_per_post':2,'ending_scenes_per_post':1}


def render():
    out=QA/'output';out.mkdir(exist_ok=True)
    with patch.object(S,'OUTPUT',out):
        path,_=M.make(row,cfg)
    assert abs(M.duration(path)-10)<.1
    M.run([M.FF,'-v','error','-i',path,'-f','null','-'])
    first=QA/'first.png';last=QA/'last.png'
    for point,p in [(1,first),(7,last)]:
        M.run([M.FF,'-y','-ss',str(point),'-i',path,'-frames:v','1',p])
    shutil.copy2(first,ROOT/'assets/design/preview.png')
    shutil.copy2(last,ROOT/'assets/design/comments_preview.png')
    shutil.copy2(path,ROOT/'댓글2개_적용샘플.mp4')
    for name in ['프리미어스타일_샘플.mp4','샘플영상.mp4']:shutil.copy2(path,ROOT/name)
    shutil.copy2(last,ROOT/'댓글2개_미리보기.png')
    return {'seconds':M.duration(path),'size':[1080,1920],'fps':60,'ending_seconds':6}


with patch.object(S,'DATA',QA/'data'):
    S.DATA.mkdir(exist_ok=True)
    results['geometry']=geometry()
    results['selection']=filtering()
    results['render']=render()
(QA/'results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(results,ensure_ascii=False))
