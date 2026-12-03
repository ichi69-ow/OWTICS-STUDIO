"""Premiere-style tracking (1/1000 em) and independent vertical glyph scale."""
import math
from PIL import Image, ImageDraw


def width(text, font, tracking=-10):
    return max(0, font.getlength(text) + max(0,len(text)-1)*font.size*tracking/1000)


def lines(text,font,max_width,tracking=-10):
    result=[]
    for paragraph in str(text).replace('\r\n','\n').replace('\r','\n').split('\n'):
        line=''
        for word in paragraph.split():
            candidate=(line+' '+word).strip()
            if width(candidate,font,tracking)<=max_width:
                line=candidate;continue
            if line:result.append(line);line=''
            for char in word:
                if line and width(line+char,font,tracking)>max_width:
                    result.append(line);line=''
                line+=char
        if line:result.append(line)
    return result


def draw_line(canvas,text,font,center_x,top,fill,stroke_fill='#101010',stroke=0,
              tracking=-10,scale_y=1.1):
    if not text:return (0,0,0,0)
    positions=[font.getlength(text[:i])+i*font.size*tracking/1000 for i in range(len(text))]
    boxes=[font.getbbox(char,anchor='ls') for char in text]
    left=math.floor(min(x+b[0] for x,b in zip(positions,boxes)))
    right=math.ceil(max(x+b[2] for x,b in zip(positions,boxes)))
    upper=min(b[1] for b in boxes);lower=max(b[3] for b in boxes)
    pad=stroke+3
    layer=Image.new('RGBA',(max(1,right-left+2*pad),max(1,lower-upper+2*pad)))
    painter=ImageDraw.Draw(layer)
    # All glyphs share the same baseline; mixed Korean, Latin and digits stay aligned.
    if stroke:
        for char,x in zip(text,positions):
            painter.text((x-left+pad,pad-upper),char,font=font,anchor='ls',fill=stroke_fill,
                         stroke_width=stroke,stroke_fill=stroke_fill)
    for char,x in zip(text,positions):
        painter.text((x-left+pad,pad-upper),char,font=font,anchor='ls',fill=fill)
    layer=layer.resize((layer.width,max(1,round(layer.height*scale_y))),Image.Resampling.LANCZOS)
    x=round(center_x-layer.width/2);y=round(top-pad*scale_y)
    canvas.alpha_composite(layer,(x,y))
    return (x,y,x+layer.width,y+layer.height)
