"""Editable, per-video production prompts with explicit local rendering controls."""
import json,re
from . import store as S
FIELDS={'이미지':('image_seconds',1,30),'영상최대':('video_max_seconds',1,180),'댓글':('comments',0,2),'댓글시간':('comment_seconds',3,20),'세로':('font_vertical_percent',80,150),'자간':('font_tracking',-100,100)}
def template(post,cfg):
 return '\n'.join([f"제목: {post['title']}",f"이미지: {cfg['image_seconds']:g}초",f"영상최대: {cfg['video_max_seconds']:g}초",f"댓글: {int(cfg['comments'])}개",f"댓글시간: {cfg['comment_seconds']:g}초",f"세로: {cfg['font_vertical_percent']:g}%",f"자간: {cfg['font_tracking']:g}"])
def parse(text):
 values={};title=None
 for line in text.splitlines():
  if not line.strip():continue
  if ':'not in line:raise ValueError('제작 프롬프트는 항목: 값 형식입니다. 자유로운 요청은 추가 수정 요청 칸에 적어주세요.')
  key,value=map(str.strip,line.split(':',1))
  if key=='제목':
   if not value or len(value)>250:raise ValueError('제목은 1~250자로 입력하세요.')
   title=value;continue
  if key not in FIELDS:raise ValueError('자동 반영할 수 없는 항목: '+key+' · 추가 수정 요청 칸에 보관할 수 있습니다.')
  field,lo,hi=FIELDS[key];m=re.fullmatch(r'(-?\d+(?:\.\d+)?)\s*(?:초|개|%)?',value)
  if not m:raise ValueError(key+' 값을 숫자로 입력하세요.')
  number=float(m[1])
  if not lo<=number<=hi:raise ValueError(f'{key} 범위는 {lo}~{hi}입니다.')
  if field=='comments'and not number.is_integer():raise ValueError('댓글 수는 정수로 입력하세요.')
  values[field]=int(number)if field=='comments'else number
 return title,values

def save(pid,prompt,notes):
 if len(prompt)>8000 or len(notes)>8000:raise ValueError('각 요청은 8,000자까지 저장할 수 있습니다.')
 title,overrides=parse(prompt)
 with S.db()as db:
  db.execute('UPDATE posts SET title=COALESCE(?,title),edit_prompt=?,edit_notes=?,edit_overrides=?,updated=? WHERE id=?',(title,prompt,notes,json.dumps(overrides),S.now(),pid))
  db.execute('INSERT INTO edit_history(post_id,prompt,notes,overrides,created)VALUES(?,?,?,?,?)',(pid,prompt,notes,json.dumps(overrides),S.now()))
  db.execute('DELETE FROM edit_history WHERE post_id=? AND id NOT IN(SELECT id FROM edit_history WHERE post_id=? ORDER BY id DESC LIMIT 10)',(pid,pid))
 return overrides
