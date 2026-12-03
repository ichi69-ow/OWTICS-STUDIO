"""True negative caption spacing: libass clamps negative style spacing on Windows."""
import os,re
from pathlib import Path
from functools import lru_cache
from PIL import ImageFont
@lru_cache(maxsize=1)
def metrics():
    roots=[Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts',Path(os.environ.get('LOCALAPPDATA',''))/'Microsoft/Windows/Fonts']
    for root in roots:
        path=root/'NanumGothicExtraBold.ttf'
        if path.is_file():
            font=ImageFont.truetype(str(path),72);a,d=font.getmetrics();return font,72/(a+d)
    raise ValueError('말자막 자간에 필요한 NanumGothicExtraBold.ttf 폰트를 확인하세요.')

def events(start,end,text,position=None):
    position=position or {};center=float(position.get("x",540));baseline=float(position.get("y",1360))
    text=re.sub(r'[{}\\\\]','',str(text)).replace('\r',' ').replace('\n',' ')
    font,scale=metrics();spacing=-5
    width=lambda value:sum(font.getlength(ch)*scale for ch in value)+max(0,len(value)-1)*spacing
    lines=[];line=''
    for char in text:
        if line and width(line+char)>984:
            cut=line.rfind(' ')
            if cut>0:lines.append(line[:cut]);line=line[cut+1:]+char
            else:lines.append(line);line=char
        else:line+=char
    if line:lines.append(line)
    result=[]
    for number,line in enumerate(lines):
        x=center-width(line)/2;y=baseline-(len(lines)-1-number)*90
        for char in line:
            advance=font.getlength(char)*scale
            if not char.isspace():result.append(f'Dialogue: 0,{start},{end},Caption,,0,0,0,,{{\\an2\\pos({x+advance/2:.2f},{y})}}{char}\n')
            x+=advance+spacing
    return ''.join(result)
