"""Recoverable deletion of rendered files; originals and metadata stay intact."""
import json,os,time
from pathlib import Path
from . import store as S

def delete(pid):
 with S.db()as db:
  row=db.execute('SELECT * FROM posts WHERE id=?',(pid,)).fetchone()
  if not row:raise ValueError('영상을 찾을 수 없습니다.')
  post=dict(row)
  if post['status']=='deleted':return
  if post['status']=='rendering' or db.execute("SELECT 1 FROM job_items WHERE (post_id=? OR key=?) AND status='active' AND stage IN('render','upload')",(pid,pid)).fetchone():raise ValueError('이 영상의 제작·전송이 끝난 뒤 삭제하세요.')
  original=Path(post['output'])if post['output']else None;dest=None
  if original and original.is_file():
   if not any(original.resolve().is_relative_to(root.resolve())for root in[S.OUTPUT,S.ROOT/'.합격',S.ROOT/'합격']):raise ValueError('프로그램 밖의 파일은 삭제하지 않습니다.')
   trash=S.DATA/'trash';trash.mkdir(exist_ok=True)
   dest=trash/(str(time.time_ns())+'_'+original.name)
   os.replace(original,dest)
  try:
   db.execute('INSERT OR REPLACE INTO trash_entries(post_id,original_path,trash_path,previous_status,previous_reviewed,deleted_at)VALUES(?,?,?,?,?,?)',(pid,str(original)if original else'',str(dest)if dest else'',post['status'],post['reviewed'],S.now()))
   db.execute("UPDATE posts SET status='deleted',output=NULL,selected=0,updated=? WHERE id=?",(S.now(),pid))
  except BaseException:
   if dest and dest.exists():os.replace(dest,original)
   raise

def restore(pid):
 with S.db()as db:
  row=db.execute('SELECT * FROM trash_entries WHERE post_id=?',(pid,)).fetchone()
  if not row:raise ValueError('복구할 영상이 없습니다.')
  original=Path(row['original_path'])if row['original_path']else None
  trash=Path(row['trash_path'])if row['trash_path']else None
  if trash:
   if not trash.resolve().is_relative_to((S.DATA/'trash').resolve())or not trash.is_file():raise ValueError('휴지통 파일을 찾을 수 없습니다.')
   if not any(original.resolve().is_relative_to(root.resolve())for root in[S.OUTPUT,S.ROOT/'.합격',S.ROOT/'합격']):raise ValueError('복구 경로를 확인하세요.')
   if original.exists():raise ValueError('원래 위치에 같은 파일이 있습니다. 기존 파일을 먼저 확인하세요.')
   original.parent.mkdir(parents=True,exist_ok=True);os.replace(trash,original)
  try:
   db.execute('UPDATE posts SET status=?,output=?,reviewed=?,updated=? WHERE id=?',(row['previous_status'],str(original)if original else None,row['previous_reviewed'],S.now(),pid))
   db.execute('DELETE FROM trash_entries WHERE post_id=?',(pid,))
  except BaseException:
   if trash and original and original.exists():os.replace(original,trash)
   raise
