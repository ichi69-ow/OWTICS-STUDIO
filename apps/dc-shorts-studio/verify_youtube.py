import json,tempfile,threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from studio import store as S,youtube as Y
qa=S.ROOT/'_qa/youtube';qa.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory(dir=qa)as t:
 S.DATA=Path(t)/'data';S.SOURCE=Path(t)/'sources';S.OUTPUT=Path(t)/'output';S.init()
 account=Path(t)/'account';account.mkdir();(account/'token.json').write_text('{}')
 video=S.OUTPUT/'test.mp4';video.write_bytes(b'fake-mp4')
 post={'id':'test','title':'오늘자 라인','output':str(video)}
 calls=[]
 class Response:
  def __init__(self,status,body=None,headers=None):self.status_code=status;self.body=body or{};self.headers=headers or{}
  def json(self):return self.body
 class Session:
  def __init__(self,*args):pass
  def __enter__(self):return self
  def __exit__(self,*args):pass
  def post(self,url,**kw):calls.append(('post',kw['json']));return Response(200,headers={'Location':'https://upload.example/session'})
  def put(self,url,**kw):
   calls.append(('put',len(kw['data'])))
   return Response(308)if not kw['data']else Response(200,{'id':'video_1'})
 with patch.object(Y,'account_dir',return_value=account),patch('google.oauth2.credentials.Credentials.from_authorized_user_file',return_value=SimpleNamespace(valid=True)),patch('google.auth.transport.requests.AuthorizedSession',Session):
  assert Y.upload(post,'private',threading.Event(),lambda x:None)=='video_1'
  before=len(calls);assert Y.upload(post,'private',threading.Event(),lambda x:None)=='video_1';assert len(calls)==before
 assert calls[0][1]['status']['privacyStatus']=='private'and calls[0][1]['snippet']['title']=='그시절 라인'
 try:Y.check(Response(403,{'error':{'errors':[{'reason':'accessNotConfigured'}]}}));raise AssertionError('ignored API disable')
 except Y.UploadError as e:assert 'YouTube Data API'in str(e)
 assert S.rows('SELECT video_id FROM youtube_uploads')[0]['video_id']=='video_1'
 print(json.dumps({'manual_upload_path':'PASS','default_private':'PASS','historical_spoken_title_shared':'PASS','duplicate_video_prevented':'PASS','api_disabled_explained':'PASS','live_uploads_performed':0}))
