from PIL import Image, ImageDraw, ImageFont
from pathlib import Path

OUT=Path('workspace/video_assets_2321321'); OUT.mkdir(exist_ok=True)
W,H=1920,1080
BG='#0b1020'; PANEL='#141d31'; PANEL2='#1a2740'; WHITE='#f4f7ff'; MUTED='#9eabc3'; TEAL='#55d6c2'; GOLD='#ffca65'; RED='#ff737d'; GREEN='#72dfad'; BLUE='#83aaff'; PURPLE='#c6a2ff'
font_path='C:/Windows/Fonts/malgun.ttf'; bold_path='C:/Windows/Fonts/malgunbd.ttf'
def f(n,b=False): return ImageFont.truetype(bold_path if b else font_path,n)
def base(kicker,title,sub):
 im=Image.new('RGB',(W,H),BG); d=ImageDraw.Draw(im)
 d.rounded_rectangle((64,52,370,104),24,fill='#1d2942'); d.text((86,59),kicker,font=f(24,True),fill=TEAL)
 d.text((72,135),title,font=f(58,True),fill=WHITE); d.text((76,220),sub,font=f(27),fill=MUTED)
 d.line((72,285,1848,285),fill='#27344d',width=2)
 return im,d
def card(d,box,fill=PANEL,r=24): d.rounded_rectangle(box,radius=r,fill=fill,outline='#273650',width=2)
def text(d,pos,s,size=28,color=WHITE,bold=False): d.text(pos,s,font=f(size,bold),fill=color)
def icon(im,name,size=160):
 for ext in ('.png','.webp'):
  p=Path('docs/hero')/(name+ext)
  if p.exists():
   try:
    x=Image.open(p).convert('RGBA'); x.thumbnail((size,size)); return x
   except: pass
 return None
def hero_chip(im,d,name,x,y,color=WHITE,caption=None):
 x0,y0=x,y; d.ellipse((x0,y0,x0+104,y0+104),fill='#202c44',outline=color,width=3)
 ic=icon(im,name,92)
 if ic: im.paste(ic,(x0+6,y0+6),ic)
 else: d.text((x0+10,y0+33),name[:4],font=f(23,True),fill=color)
 d.text((x0+120,y0+8),name,font=f(29,True),fill=WHITE)
 if caption: d.text((x0+120,y0+52),caption,font=f(20),fill=MUTED)
# 1: creator schedule context
im,d=base('영상 맥락 · 00:00–00:30','쉬는 공지와 업로드 계획','휴식이 필요한 일정 속에서도, 미리 작업한 콘텐츠로 공백을 줄이는 흐름')
card(d,(76,340,1120,920)); text(d,(120,375),'최근 일정',34,WHITE,True)
items=[('2주 전','목감기 · 5일',RED),('1주 전','예비군',GOLD),('이번 주','이사',BLUE),('다음 주','지스타',PURPLE)]
for i,(a,b,c) in enumerate(items):
 y=465+i*100; d.ellipse((130,y+4,174,y+48),fill=c); text(d,(205,y),a,25,MUTED,True); text(d,(395,y-4),b,32,WHITE,True); d.line((155,y+55,155,y+94),fill='#34415a',width=4)
card(d,(1170,340,1840,920),PANEL2); text(d,(1220,385),'업로드는 이렇게',30,TEAL,True)
text(d,(1220,470),'원래 계획',23,MUTED); text(d,(1220,510),'잠시 쉬기',41,WHITE,True)
d.line((1220,590,1780,590),fill='#35435c',width=2)
text(d,(1220,635),'준비해 둔 작업물',23,MUTED); text(d,(1220,675),'회원 전용 콘텐츠',35,WHITE,True); text(d,(1220,730),'쇼츠는 가능한 만큼만',27,GOLD,True)
text(d,(120,960),'※ 자막에서 언급한 일정과 업로드 설명을 요약',20,MUTED)
im.save(OUT/'01_rest_schedule.png')
# 2 patch changes vs observed meta
im,d=base('읽는 법 · 00:30–01:15','패치 노트 ≠ 메타 결과','대회 버전 패치를 확인한 뒤, 실제 플레이 통계로 반응을 다시 살펴봅니다')
for x,title_,sub,col in [(90,'패치 적용','영웅 능력치·기능 조정',BLUE),(700,'초기 반응','대회·랭크에서 선택 변화',GOLD),(1310,'통계 확인','며칠 누적된 데이터로 검토',TEAL)]:
 card(d,(x,410,x+500,740)); d.ellipse((x+35,450,x+120,535),fill=col); text(d,(x+150,450),title_,34,WHITE,True); text(d,(x+42,585),sub,25,MUTED)
for x in (610,1220):
 d.line((x,570,x+80,570),fill=WHITE,width=5); d.polygon([(x+80,559),(x+104,570),(x+80,581)],fill=WHITE)
card(d,(230,820,1690,940),PANEL2); text(d,(285,853),'영상의 관점',26,TEAL,True); text(d,(560,845),'“오늘 대회만 보고 호들갑 내기보다, 통계를 보자”',30,WHITE,True)
im.save(OUT/'02_patch_to_meta.png')
# 3 hero trends, no numerical values
im,d=base('초기 지표 · 01:14–02:06','패치 직후, 눈에 띈 방향','영상에서 짚은 변화와 해석의 온도를 한 장에 정리')
card(d,(80,350,900,910)); text(d,(125,390),'상승 신호',32,GREEN,True)
hero_chip(im,d,'트레이서',130,470,GREEN,'상승 중으로 언급')
hero_chip(im,d,'일리아리',130,610,GREEN,'반등 신호 관찰')
hero_chip(im,d,'오리사',130,750,GREEN,'대회 영향도 함께 언급')
card(d,(1020,350,1840,910)); text(d,(1065,390),'하락·확인 필요',32,RED,True)
hero_chip(im,d,'독트린',1080,470,RED,'너프 영향 가능성')
hero_chip(im,d,'솜브라',1080,610,RED,'하락 중 추가 너프 의문')
hero_chip(im,d,'키리코',1080,750,GOLD,'급변: 추세 확인 필요')
text(d,(92,965),'※ 정량 순위표가 아니라 자막에 나온 관찰 요약입니다.',20,MUTED)
im.save(OUT/'03_early_signals.png')
# 4 tier polarization
im,d=base('티어 분포 · 02:07–03:34','선택지가 좁아진 탱커 메타','영상 속 5일 티어리스트 해석: 강한 선택은 적고, 하위권은 넓게 퍼짐')
card(d,(82,350,900,900)); text(d,(130,390),'탱커 풀',34,BLUE,True); text(d,(130,465),'상위 선택지가 제한적',30,WHITE,True)
# narrow cluster up, broad lower field
for i,n in enumerate(['윈스턴','시그마','오리사']): hero_chip(im,d,n,135,550+i*100,BLUE,'상성에 따라 선택' if i==0 else None)
card(d,(1020,350,1840,900)); text(d,(1070,390),'전체 분포의 인상',32,GOLD,True)
# tier bands
for i,(grade_,desc,col,count) in enumerate([('S–B','선택 가능한 영웅이 드묾',GREEN,2),('C','중간권',GOLD,5),('D','너프·낮은 기본 사용률이 함께 몰림',RED,10)]):
 y=485+i*120; d.rounded_rectangle((1080,y,1210,y+72),18,fill=col); text(d,(1100,y+13),grade_,29,BG,True); text(d,(1250,y+5),desc,26,WHITE,True); d.rounded_rectangle((1250,y+55,1250+count*42,y+69),7,fill=col)
text(d,(1100,860),'개수 표현은 분포를 설명하는 도식이며 실제 인원수 아님',18,MUTED)
im.save(OUT/'04_tank_and_spread.png')
# 5 how to read five day data
im,d=base('해석 가이드 · 03:34–05:10','5일 변화는 ‘후보 신호’로 읽기','짧은 구간의 등락만으로 영웅의 최종 티어를 확정하지 않습니다')
card(d,(80,350,1840,650)); text(d,(130,390),'추세를 볼 때',30,TEAL,True)
# simple illustrative graphs
for j,(x,title_,color,shape,caption) in enumerate([(160,'V자 반등',GREEN,[0,80,60,42,68,98],'하락 뒤 회복 → 추가 관찰'),(740,'연속 상승',GOLD,[20,32,46,62,79,96],'여러 구간 지속되는지 확인'),(1320,'일시 급등',RED,[20,30,95,42,50,48],'단기 표본일 수 있음')]):
 text(d,(x,455),title_,26,WHITE,True); bx=x; by=535
 pts=[]
 for k,v in enumerate(shape): pts.append((bx+k*65,by+80-v*0.55))
 d.line(pts,fill=color,width=5); [d.ellipse((px-6,py-6,px+6,py+6),fill=color) for px,py in pts]
 text(d,(x,590),caption,19,MUTED)
card(d,(80,720,1840,900),PANEL2); text(d,(130,757),'확인 순서',27,GOLD,True)
text(d,(390,750),'1. 5일 변동 확인   →   2. 여러 주 지속 여부 확인   →   3. 실제 플레이 체감과 대조',27,WHITE,True)
text(d,(130,830),'영상에서 언급한 사례: 일리아리의 상승 지속 여부, 키리코의 반등 여부를 더 지켜보기',23,MUTED)
im.save(OUT/'05_read_the_trend.png')
# 6 meta structure
im,d=base('메타 구도 · 04:26–05:10','지금 메타의 축은 뒷라인','탱커는 상성 싸움, 서포터는 선택 폭이 넓다는 영상의 요약')
card(d,(80,350,650,900)); text(d,(130,390),'탱커',32,BLUE,True); text(d,(130,465),'가위바위보 구도',27,WHITE,True)
hero_chip(im,d,'윈스턴',130,555,BLUE,'상성 선택')
hero_chip(im,d,'시그마',130,675,BLUE,'상성 선택')
hero_chip(im,d,'오리사',130,795,BLUE,'대회에서 강세 언급')
card(d,(720,350,1840,900)); text(d,(770,390),'뒷라인',32,GREEN,True); text(d,(770,465),'팀 조합의 선택지가 상대적으로 다양',27,WHITE,True)
for i,n in enumerate(['아나','키리코','브리기테','주노','제트팩 캣']):
 x=790+(i%3)*330; y=550+(i//3)*145; hero_chip(im,d,n,x,y,GREEN)
text(d,(770,850),'“탱커·딜러는 할 게 정해졌고, 메타의 축은 뒷라인”',26,TEAL,True)
im.save(OUT/'06_meta_axes.png')
# contact sheet
files=sorted(OUT.glob('*.png')); thumb=Image.new('RGB',(1200,675),'#080c16')
for i,p in enumerate(files):
 x=0 if i%2==0 else 600; y=(i//2)*225
 a=Image.open(p); a.thumbnail((590,215)); thumb.paste(a,(x,y))
thumb.save(OUT/'contact_sheet.jpg',quality=90)
print('\n'.join(str(x.resolve()) for x in files)); print((OUT/'contact_sheet.jpg').resolve())
