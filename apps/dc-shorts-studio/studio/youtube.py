"""Manual YouTube uploads, sharing the editor's existing OAuth account."""
import json,re,threading
from pathlib import Path
from . import store as S,media as M
from .historic import rewrite
LOCK=threading.Lock()
class UploadError(Exception):pass

def account_dir():
 return Path(S.settings().get('youtube_account_dir',str(Path.home()/'Desktop/ShortStudio-Windows-Live/ShortStudio/data')))
def info():
 root=account_dir();project=''
 try:
  raw=json.loads((root/'client_secret.json').read_text(encoding='utf-8'));project=raw.get('installed',raw.get('web',{})).get('project_id','')
 except(OSError,ValueError):pass
 return {'connected':(root/'token.json').is_file(),'project':project,'settings_url':'https://console.cloud.google.com/apis/library/youtube.googleapis.com?project='+project}
def check(response):
 if response.status_code<400:return
 reason=''
 try:reason=response.json()['error']['errors'][0]['reason']
 except(ValueError,KeyError,IndexError,TypeError):pass
 if reason in('accessNotConfigured','SERVICE_DISABLED'):raise UploadError('YouTube Data API v3가 꺼져 있습니다. 유튜브 연결 설정의 API 활성화 페이지에서 사용 설정을 켜주세요. (HTTP 403 accessNotConfigured)')
 raise UploadError(f'유튜브 전송 오류 HTTP {response.status_code} · '+(reason if re.fullmatch('[A-Za-z_]+',str(reason))else'설정 확인 필요'))

def upload(post,privacy,stop,progress):
 if privacy not in('private','unlisted','public'):raise ValueError('공개 상태를 확인하세요.')
 path=Path(post['output']or'')
 if not path.is_file():raise UploadError('먼저 영상을 제작하세요.')
 sha=M.sha(path)
 with LOCK:
  old=S.rows('SELECT * FROM youtube_uploads WHERE post_id=? AND sha1=?',(post['id'],sha))
  if old and old[0]['video_id']:return old[0]['video_id']
  if old and old[0]['status']=='uncertain':raise UploadError('이 영상은 전송 결과 확인이 필요합니다. 중복 방지를 위해 YouTube Studio에서 먼저 확인하세요.')
  from google.oauth2.credentials import Credentials
  from google.auth.transport.requests import AuthorizedSession,Request
  token=account_dir()/'token.json'
  if not token.exists():raise UploadError('편집실에서 유튜브 계정을 먼저 연결하세요.')
  creds=Credentials.from_authorized_user_file(str(token))
  if not creds.valid:
   creds.refresh(Request())
   # Keep the existing shared token file; no copies are made into a distribution.
   tmp=token.with_suffix('.generator.tmp');tmp.write_text(creds.to_json(),encoding='utf-8');tmp.replace(token)
  S.execute('INSERT OR IGNORE INTO youtube_uploads(post_id,sha1,status,privacy,updated)VALUES(?,?,?,?,?)',(post['id'],sha,'pending',privacy,S.now()))
  row=S.rows('SELECT * FROM youtube_uploads WHERE post_id=? AND sha1=?',(post['id'],sha))[0]
  size=path.stat().st_size
  with AuthorizedSession(creds)as http:
   session=row['session']
   if not session:
    response=http.post('https://www.googleapis.com/upload/youtube/v3/videos',params={'uploadType':'resumable','part':'snippet,status','notifySubscribers':'false'},headers={'X-Upload-Content-Type':'video/mp4','X-Upload-Content-Length':str(size)},json={'snippet':{'title':rewrite(post['title'])[:100],'description':rewrite(post['title'])+'\n#Shorts','categoryId':'20'},'status':{'privacyStatus':privacy}},timeout=30)
    check(response);session=response.headers.get('Location')
    if not session:raise UploadError('업로드 세션을 확인하지 못했습니다.')
    S.execute('UPDATE youtube_uploads SET session=?,status=? WHERE post_id=? AND sha1=?',(session,'uploading',post['id'],sha))
   try:
    response=http.put(session,data=b'',headers={'Content-Length':'0','Content-Range':f'bytes */{size}'},allow_redirects=False,timeout=30)
    with path.open('rb')as source:
     while response.status_code==308:
      if stop.is_set():raise M.Cancelled()
      match=re.fullmatch(r'bytes=0-(\d+)',response.headers.get('Range',''))
      pos=int(match[1])+1 if match else 0
      source.seek(pos);chunk=source.read(8*1024*1024)
      if not chunk:raise UploadError('전송 결과를 확인해야 합니다. YouTube Studio에서 확인하세요.')
      progress(f'유튜브 전송 {round(pos/size*100)}% · {post["title"]}')
      response=http.put(session,data=chunk,headers={'Content-Range':f'bytes {pos}-{pos+len(chunk)-1}/{size}','Content-Type':'video/mp4'},allow_redirects=False,timeout=120)
    if response.status_code in(404,410):raise UploadError('업로드 세션이 만료되었습니다. 중복 방지를 위해 YouTube Studio에서 확인하세요.')
    check(response);video=response.json().get('id')
    if not video:raise UploadError('유튜브 영상 ID를 확인하지 못했습니다.')
    S.execute("UPDATE youtube_uploads SET video_id=?,status='done',updated=? WHERE post_id=? AND sha1=?",(video,S.now(),post['id'],sha));return video
   except M.Cancelled:raise
   except Exception:
    S.execute("UPDATE youtube_uploads SET status='uncertain',updated=? WHERE post_id=? AND sha1=?",(S.now(),post['id'],sha));raise
